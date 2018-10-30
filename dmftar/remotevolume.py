#
#   dmftar remotevolume.py  WJ114
#   Copyright 2014 SURFsara
#

'''implements class RemoteVolume'''

import os
import errno

try:
    from typing import Optional # pylint: disable=I0011,W0611
except ImportError:
    pass

from dmftar.stdio import stdout, error, warning, debug
from dmftar.volume import Volume
from dmftar.checksum import Checksum
from dmftar import remote

# only used for typing:
import dmftar.archive   # pylint: disable=I0011,W0611


class RemoteVolume(Volume):
    '''represents a remote volume in a remote archive
    RemoteVolume inherits from Volume, and overrides stage()/store()
    so that it copies volume files from and to the remote server
    '''

    def __init__(self, arch):
        # type: (dmftar.archive.Archive) -> None
        '''initialise instance'''

        super(RemoteVolume, self).__init__(arch)

        self.cached = False

        # we use the environment because of volume-changer process
        # FIXME this should be a config.cache_dir temp variable instead
        # FIXME cache_dir should be a property of Archive rather than RemoteVolume
        try:
            self.cache_dir = os.environ['DMFTAR_CACHEDIR']
        except KeyError:
            assert arch.name is not None    # this helps mypy
            # place cache under current dir
            self.cache_dir = os.path.join('dmftar-cache.%u' % os.getpid(),
                                          arch.name)
            os.environ['DMFTAR_CACHEDIR'] = self.cache_dir
        debug('cache_dir = %s' % self.cache_dir)

    def __str__(self):
        # type: () -> str
        '''Returns path+filename of volume in local cache'''

        return self.cache_filename()

    def cache_filename(self):
        # type: () -> str
        '''Returns path+filename of volume in local cache'''

        assert self.archive.name is not None    # this helps mypy

        if self.number <= 1:
            return os.path.join(self.cache_dir, '0000',
                                self.archive.name + '.tar')

        return os.path.join(self.cache_dir, '%04d' % (self.number / 1000),
                            self.archive.name + '.tar-%d' % self.number)

    def remote_filename(self):
        # type: () -> str
        '''Returns remote path+filename
        (but without leading user@server part)
        '''

        # same as str(Volume), but use remote_filename() for clarity

        return super(RemoteVolume, self).__str__()

    def mkdir(self):
        # type: () -> bool
        '''make cache directory where to put this volume'''

        dstdir = os.path.dirname(self.cache_filename())
        try:
            os.makedirs(dstdir, 0750)
        except OSError as err:
            if err.errno != errno.EEXIST:
                error('failed to create dir %s: %s' % (dstdir, err.strerror))
                return False

        return True

    def getsize(self):
        # type: () -> int
        '''Return size of this volume
        or -1 on error
        '''

        output, ok = remote.command(self.archive.remote, 'size %s' %
                                    self.remote_filename())
        if not ok:
            return -1

        assert output is not None
        try:
            return int(output)
        except ValueError:
            return -1

    def stage(self, missing_checksum_is_error=False):
        # type: (bool) -> bool
        '''get files here
        Returns True on success
        '''

        # issue remote pre-stage of list of volumes
        self.prefetch()

        # copy file to here
        if not self.remote_copy_stage():
            return False

        if not self.verify_chksum(missing_checksum_is_error):
            return False

        return True

    def store(self):
        # type: () -> bool
        '''put files on server
        Returns True on success
        '''

        # FIXME TODO all this stuff should work on local cache
        self.make_readonly()

        if not self.create_index():
            return False

        if not self.create_chksum():
            return False

        # copy files to server
        if not self.remote_copy_store():
            return False

        # issue remote dmput
        if not self.dmput():
            return False

        return True

    def dmget(self):
        # type: () -> bool
        '''issue remote dmget command and
        copy the file over to local cache
        Returns True on success
        '''

        # issue remote dmget
        _, ret = remote.command(self.archive.remote, 'dmget %s' %
                                self.remote_filename())
        if not ret:
            return False

        return True

    def dmput(self):
        # type: () -> bool
        '''copy the file over to remote server and
        issue remote dmput command
        Returns True on success
        '''

        # issue remote dmput
        _, ret = remote.command(self.archive.remote, 'dmput %s' %
                                self.remote_filename())
        return ret

    def dmget_idx(self):
        # type: () -> bool
        '''dmget only the volume index'''

        # this is a no-op for remote volumes
        # There is no purpose in issueing a remote dmget just before
        # a remote index command. The server will prefetch any further
        # index files 'locally' on the remote side
        return True

    def prefetch(self):
        # type: () -> None
        '''issue remote prefetch to dmget next bunch of volumes'''

        # calc number of volumes to stage
        try:
            num = (self.archive.config.volbatch_size /
                   self.archive.config.volume_size)
        except ZeroDivisionError:
            num = 10
        if num < 1:
            num = 1

        if self.number > 1 and self.number % num != 0:
            # only issue in multiples of 'num'
            # do not issue intermediate gets
            return

        start_number = self.number
        if start_number + num > self.archive.num_volumes:
            num = self.archive.num_volumes - start_number
            if num <= 0:
                # more no volumes to get
                return

        # make argument string
        num_plus_archivedir = '%d+%d+%s' % (start_number, num,
                                            str(self.archive))
        # return value is ignored (don't care)
        _, _ = remote.command(self.archive.remote,
                              'prefetch ' + num_plus_archivedir)

    def remote_copy_stage(self):
        # type: () -> bool
        '''run remote-copy-cmd to copy remote files to here
        Returns True on success
        '''

        filename = self.remote_filename()
        filelist = [filename, filename + '.idx']
        if self.archive.config.checksumming:
            filelist.append(filename + '.chksum')

        dstdir = os.path.dirname(self.cache_filename())
        try:
            os.makedirs(dstdir, 0750)
        except OSError as err:
            if err.errno != errno.EEXIST:
                error('failed to create dir %s: %s' % (dstdir, err.strerror))
                return False

        assert self.archive.remote is not None  # this helps mypy

        if not remote.copy_stage(self.archive.remote, filelist, dstdir):
            # error message already printed
            return False

        # this volume is now cached
        self.cached = True
        return True

    def remote_copy_store(self):
        # type: () -> bool
        '''copy volume, index, and checksum files to remote server
        Returns True on success
        '''

        filename = self.cache_filename()
        filelist = []
        if os.path.isfile(filename):
            filelist.append(filename)

        if os.path.isfile(filename + '.idx'):
            filelist.append(filename + '.idx')

        if os.path.isfile(filename + '.chksum'):
            filelist.append(filename + '.chksum')

        if not filelist:
            debug('Volume.remote_copy_store(): filelist is empty')
            error('%s: no such file' % filename)
            return False

        assert self.archive.remote is not None  # this helps mypy

        dstdir = os.path.dirname(self.remote_filename())
        # remote mkdir -p
        # because the remote destination dir has to exist
        _, ret = remote.command(self.archive.remote, 'mkdir ' + dstdir)
        if not ret:
            # error message already printed
            return False

        if not remote.copy_store(filelist, self.archive.remote, dstdir):
            # error message already printed
            return False

        # remote dmput will be issued later

        # on success, cleanup local cache
        self.cleanup_cache()
        return True

    def verify_chksum(self, missing_is_error=False):
        # type: (bool) -> bool
        '''verify volume data against .chksum file
        Returns True if OK, or False on error
        '''

        # can only work on cache
        assert self.cached

        if not self.archive.config.checksumming:
            # skip checksumming because cmd-line option --no-chksum
            return True

        stdout('verifying checksum for volume #%d' % self.number)

        # use the cached file
        filename = self.cache_filename()

        chksum1 = Checksum(filename)
        if not chksum1.load():
            if missing_is_error:
                error('unable to verify checksum: %s' % filename)
                return False
            else:
                warning('unable to verify checksum: %s' % filename)
                return True

        chksum2 = Checksum(filename, chksum1.algorithm)
        if not chksum2.calc():
            # error message already printed
            return False

        if chksum1 != chksum2:
            error('checksum failure: %s' % filename)
            return False

        return True

    def cleanup_cache(self):
        # type: () -> None
        '''delete local cache'''

        filename = self.cache_filename()

        if self.archive.config.keep_cache:
            debug('keep-cache, not deleting %s' % filename)
            return

        debug('cleanup cache: deleting %s' % filename)
        try:
            os.unlink(filename)
        except OSError:
            # silently ignore any errors
            pass

        filename_idx = filename + '.idx'
        debug('cleanup cache: deleting %s' % filename_idx)
        try:
            os.unlink(filename_idx)
        except OSError:
            # silently ignore any errors
            pass

        filename_chksum = filename + '.chksum'
        debug('cleanup cache: deleting %s' % filename_chksum)
        try:
            os.unlink(filename_chksum)
        except OSError:
            # silently ignore any errors
            pass

        # try cleanup directory
        try:
            os.rmdir(os.path.dirname(filename))
        except OSError:
            # silently ignore if dir can't be removed now
            pass
        else:
            debug('cleanup cache: rmdir %s' % os.path.dirname(filename))

    def cleanup_cachedir(self):
        # type: () -> None
        '''remove top-level local cache dir'''

        if self.archive.config.keep_cache:
            debug('keep-cache, not removing %s' % self.cache_dir)
            assert self.archive.name    # this helps mypy
            debug('rename %s -> %s' % (self.cache_dir, self.archive.name))
            try:
                os.rename(self.cache_dir, self.archive.name)
            except OSError as err:
                error('failed to move %s/ to %s/ : %s' %
                      (self.cache_dir, self.archive.name, err.strerror))
                return

            # remove left-behind toplevel cachedir
            cache_dir = os.path.dirname(self.cache_dir)
            try:
                debug('rmdir %s' % cache_dir)
                os.rmdir(cache_dir)
            except OSError as err:
                warning('failed to cleanup %s/' % cache_dir)
        else:
            # try cleanup directories;
            # the cache_dir is "dmftar-cache.$pid/$archive_name"
            debug('cleanup cache: rmdir %s' % self.cache_dir)
            try:
                os.rmdir(self.cache_dir)
                os.rmdir(os.path.dirname(self.cache_dir))
            except OSError as err:
                # silently ignore if dir can't be removed
                debug('failed to remove %s: %s' %
                      (self.cache_dir, err.strerror))

    def lock_directory(self):
        # type: () -> None
        '''locks remote directory'''

        path = os.path.dirname(self.remote_filename())
        _, ok = remote.command(self.archive.remote, 'lock %s' % path)
        if not ok:
            warning('failed to set remote directory %s read-only' % path)

    def lock_previous_directory(self):
        # type: () -> None
        '''locks remote directory of previous volume'''

        if self.number % 1000 != 0:
            return

        # get path of the previous volume; my volume number minus 1
        previous_vol = RemoteVolume(self.archive)
        previous_vol.number = self.number - 1
        path = os.path.dirname(previous_vol.remote_filename())

        _, ok = remote.command(self.archive.remote, 'lock %s' % path)
        if not ok:
            warning('failed to set remote directory %s read-only' % path)

    def unlock_directory(self):
        # type: () -> None
        '''unlocks remote directory'''

        path = os.path.dirname(self.remote_filename())
        _, ok = remote.command(self.archive.remote, 'unlock %s' % path)
        if not ok:
            warning('failed to set write access on directory %s' % path)

# EOB
