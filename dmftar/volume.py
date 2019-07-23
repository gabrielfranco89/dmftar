#
#   dmftar volume.py  WJ114
#   Copyright 2014 SURFsara
#

'''implements classes Volume and RemoteVolume'''

import os
import sys
import stat
import subprocess
import shutil
import errno

try:
    from typing import Optional # pylint: disable=I0011,W0611
except ImportError:
    pass

from dmftar.stdio import stdout, warning, error, debug
from dmftar.lib import ExecError
from dmftar.checksum import Checksum, ChecksumError
from dmftar.filesystem import dmf_capable
from dmftar import remote

# only used for typing:
import dmftar.archive   # pylint: disable=I0011,W0611


class Volume(object):
    '''represents a single volume in an archive'''

    def __init__(self, arch):
        # type: (dmftar.archive.Archive) -> None
        '''initialise instance'''

        self.archive = arch
        self.number = 1

    def __str__(self):
        # type: () -> str
        '''Returns string object: volume filename'''

        if self.number <= 1:
            return os.path.join(str(self.archive), '0000',
                                self.archive.name + '.tar')

        return os.path.join(str(self.archive),
                            '%04d' % (self.number / 1000),
                            self.archive.name + '.tar-%d' % self.number)

    def mkdir(self):
        # type: () -> None
        '''make directory where to put this volume
        May raise OSError, RuntimeError
        '''

        dstdir = os.path.dirname(str(self))
        try:
            os.makedirs(dstdir, 0750)
        except OSError as err:
            if err.errno == errno.EEXIST:
                # already exists (which is fine)
                return

            raise RuntimeError('failed to create dir %s: %s' % (dstdir, err.strerror))

    def getsize(self):
        # type: () -> int
        '''Return size of this volume
        May raise OSError
        '''

        filename = str(self)
        return os.path.getsize(filename)

    def stage(self, missing_checksum_is_error=False):
        # type: (bool) -> None
        '''get files here
        May raise IOError, ValueError, ChecksumError, OSError
        '''

        # prefetch: dmget next bunch of volumes
        self.prefetch()

        self.verify_chksum(missing_checksum_is_error)

    def store(self):
        # type: () -> None
        '''put files on server
        May raise OSError, IOError, ValueError
        '''

        self.make_readonly()
        self.create_index()
        self.create_chksum()
        self.dmput()

    def dmget(self):
        # type: () -> None
        '''get files from tape
        May raise OSError
        '''

        self._dmputget(self.archive.config.cmd_dmget)

    def dmput(self):
        # type: () -> None
        '''put files to tape
        May raise OSError
        '''

        self._dmputget(self.archive.config.cmd_dmput)

    def _dmputget(self, cmd_putget):
        # type: (Optional[str]) -> None
        '''dmput or dmget a volume + index file
        May raise OSError
        '''

        if cmd_putget is None:
            # no dmput/dmget command found on this system
            return

        filename = str(self)
        if not os.path.isfile(filename):
            raise OSError(errno.ENOENT, 'No such file', filename)

        # is filename on a DMF filesystem?
        if not dmf_capable(filename):
            # can not use dmput/dmget here
            return

        cmd_arr = cmd_putget.split()
        cmd_arr.append(filename)

        if not os.access(cmd_arr[0], os.X_OK):
            # dmget/dmput command not found
            # pretend it's OK; do not issue an error here
            debug('%s: command not found' % cmd_arr[0])
            return

        # the index file too
        filename_idx = filename + '.idx'
        if os.path.isfile(filename_idx):
            cmd_arr.append(filename_idx)

        # NB. the checksum file is too small to be migrated by DMF

        debug('running %s' % ' '.join(cmd_arr))
        try:
            # return code of dmget/dmput is ignored
            subprocess.call(cmd_arr, shell=False)
        except OSError as err:
            raise ExecError('failed to run %s: %s' % (cmd_arr[0], err.strerror))

    def dmget_idx(self):
        # type: () -> None
        '''dmget only the volume index
        This is used by do_list() to prefetch next index file
        May raise OSError
        '''

        volume_idx = '%s.idx' % self
        if not os.path.isfile(volume_idx):
            raise OSError(errno.ENOENT, 'No such file', volume_idx)

        if self.archive.config.cmd_dmget is None:
            # no dmget command on this system
            return

        # is volume_idx on a DMF filesystem?
        if not dmf_capable(volume_idx):
            # can not use dmget here
            return

        cmd_arr = self.archive.config.cmd_dmget.split()
        cmd_arr.append(volume_idx)

        if not os.access(cmd_arr[0], os.X_OK):
            # dmget/dmput command not found
            # pretend it's OK; do not raise an error
            debug('%s: command not found' % cmd_arr[0])
            return

        debug('running %s' % ' '.join(cmd_arr))
        try:
            # return code of dmget/dmput is ignored
            subprocess.call(cmd_arr, shell=False)
        except OSError as err:
            raise ExecError('failed to run %s: %s' % (cmd_arr[0], err.strerror))

    def prefetch(self):
        # type: () -> None
        '''issue dmget to fetch bunch of volumes'''

        if self.number <= self.archive.num_volumes:
            volume_batch = self.archive.make_volume_batch(self.number)
            self.archive.dmget_volume_batch(volume_batch)

    def cleanup_cache(self):
        # type: () -> None
        '''delete caches'''

        # this is a no-op for local volumes
        pass

    def cleanup_cachedir(self):
        # type: () -> None
        '''delete top-level directory'''

        # this is a no-op for local volumes
        pass

    def create_index(self):
        # type: () -> None
        '''create an index file for volume
        May raise OSError, IOError, ValueError, ExecError
        '''

        volume_filename = str(self)
        index_filename = volume_filename + '.idx'
        debug('create index: %s' % index_filename)
        try:
            f = open(index_filename, 'w+b')
            with f:
                stdout('indexing volume #%d' % self.number)

                f_devnull = open(os.devnull, 'w')
                with f_devnull:
                    cmd_arr = [self.archive.config.tar_binary, '-t', '-v', '-f', volume_filename]

                    if self.archive.config.force_local:
                        cmd_arr.append('--force-local')

                    debug('running ' + ' '.join(cmd_arr))
                    sys.stdout.flush()
                    try:
                        # redirect output of tar tvf into the index file
                        # redirect stderr to /dev/null; we ignore errors
                        # because tar always prints errors for multi-volumes
                        subprocess.call(cmd_arr, shell=False, stdout=f, stderr=f_devnull)
                    except OSError as err:
                        raise ExecError('failed to run %s tvf: %s' % (cmd_arr[0], err.strerror))

        except IOError as err:
            raise IOError(err.errno, 'write error: %s' % err.strerror, index_filename)

        self.make_index_readonly()

    def create_chksum(self):
        # type: () -> None
        '''create a checksum file for volume
        May raise IOError, ValueError
        '''

        if (not self.archive.config.checksumming and
                not self.archive.config.regen_checksum):
            # skip checksumming because cmd-line option --no-chksum
            return

        stdout('checksumming volume #%d' % self.number)

        chksum = Checksum(str(self), self.archive.config.algorithm)
        chksum.calc()
        chksum.save()
        self.make_checksum_readonly()

    def verify_chksum(self, missing_is_error=False):
        # type: (bool) -> None
        '''verify volume data against .chksum file
        May raise IOError, ValueError, ChecksumError
        '''

        if not self.archive.config.checksumming:
            # skip checksumming because cmd-line option --no-chksum
            return

        stdout('verifying checksum for volume #%d' % self.number)

        chksum1 = Checksum(str(self))
        try:
            chksum1.load()
        except (IOError, ValueError) as err:
            if missing_is_error:
                raise err
            else:
                # print the error message
                if isinstance(err, IOError):
                    if hasattr(err, 'filename') and err.filename is not None:
                        error('%s: %s' % (err.filename, err.strerror))
                    else:
                        error('%s: %s' % (self, err.strerror))
                else:
                    error(str(err))

                warning('unable to verify checksum: %s' % self)
                # ignore error; return here
                return

        chksum2 = Checksum(str(self), chksum1.algorithm)
        chksum2.calc()
        if chksum1 != chksum2:
            raise ChecksumError('checksum failure: %s' % self)

    def make_readonly(self):
        # type: () -> None
        '''remove write access bit'''

        filename = str(self)
        try:
            statbuf = os.lstat(filename)
            mode = stat.S_IMODE(statbuf.st_mode)
            # clear write access bits
            mode &= ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
            debug('chmod %04o %s' % (mode, filename))
            os.chmod(filename, mode)
        except OSError as err:
            warning('failed to make volume #%d read-only: %s' %
                    (self.number, err.strerror))

    def make_index_readonly(self):
        # type: () -> None
        '''remove write access bit from index file'''

        filename = '%s.idx' % self
        try:
            statbuf = os.lstat(filename)
            mode = stat.S_IMODE(statbuf.st_mode)
            # clear write access bits
            mode &= ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
            debug('chmod %04o %s' % (mode, filename))
            os.chmod(filename, mode)
        except OSError as err:
            warning('failed to make volume index #%d read-only: %s' %
                    (self.number, err.strerror))

    def make_checksum_readonly(self):
        # type: () -> None
        '''remove write access bit from checksum file'''

        filename = '%s.chksum' % self
        try:
            statbuf = os.lstat(filename)
            mode = stat.S_IMODE(statbuf.st_mode)
            # clear write access bits
            mode &= ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
            debug('chmod %04o %s' % (mode, filename))
            os.chmod(filename, mode)
        except OSError as err:
            warning('failed to make volume checksum #%d read-only: %s' %
                    (self.number, err.strerror))

    def recreate_index(self):
        # type: () -> None
        '''re-create the volume index file'''

        self.make_index_writeable()
        self.create_index()

    def make_index_writeable(self):
        # type: () -> None
        '''set write access bit on index file
        (so that it can be rewritten, regenerated)
        '''

        filename = '%s.idx' % self
        try:
            statbuf = os.lstat(filename)
            mode = stat.S_IMODE(statbuf.st_mode)
            # set user write access bit
            mode |= stat.S_IWUSR
            debug('chmod %04o %s' % (mode, filename))
            os.chmod(filename, mode)
        except OSError as err:
            # silently ignored (unless debug mode)
            debug('failed to set write access bit on volume index '
                  '#%d : %s' % (self.number, err.strerror))

    def recreate_chksum(self):
        # type: () -> None
        '''re-create the volume checksum file'''

        self.make_checksum_writeable()
        self.create_chksum()

    def make_checksum_writeable(self):
        # type: () -> None
        '''set write access bit on checksum file
        (so that it can be rewritten, regenerated)
        '''

        filename = '%s.chksum' % self
        try:
            statbuf = os.lstat(filename)
            mode = stat.S_IMODE(statbuf.st_mode)
            # set user write access bit
            mode |= stat.S_IWUSR
            debug('chmod %04o %s' % (mode, filename))
            os.chmod(filename, mode)
        except OSError as err:
            # silently ignored (unless debug mode)
            debug('failed to set write access bit on volume checksum '
                  '#%d : %s' % (self.number, err.strerror))

    def lock_directory(self):
        # type: () -> None
        '''sets the directory as read-only'''

        path = os.path.dirname(str(self))
        try:
            statbuf = os.lstat(path)
        except OSError:
            # stat failed
            # most likely ENOENT no such directory
            # or EACCES permission denied
            # silently ignored
            return

        mode = stat.S_IMODE(statbuf.st_mode)
        if mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH) != 0:
            # clear write access bits
            mode &= ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
            try:
                debug('chmod %04o %s' % (mode, path))
                os.chmod(path, mode)
            except OSError as err:
                warning('failed to set directory %s read-only: %s' %
                        (path, err.strerror))

    def unlock_directory(self):
        # type: () -> None
        '''sets the directory as writeable (by user)'''

        path = os.path.dirname(str(self))
        try:
            statbuf = os.lstat(path)
        except OSError:
            # stat failed
            # most likely ENOENT no such directory
            # or EACCES permission denied
            # silently ignored
            return

        mode = stat.S_IMODE(statbuf.st_mode)
        if mode & stat.S_IWUSR == 0:
            # set user write access bit
            mode |= stat.S_IWUSR
            try:
                debug('chmod %04o %s' % (mode, path))
                os.chmod(path, mode)
            except OSError as err:
                # should this be an error?
                warning('failed to set write access on directory %s : '
                        '%s' % (path, err.strerror))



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

        assert self.archive.name is not None    # this helps mypy

        if self.number <= 1:
            return os.path.join(self.cache_dir, '0000',
                                self.archive.name + '.tar')

        return os.path.join(self.cache_dir, '%04d' % (self.number / 1000),
                            self.archive.name + '.tar-%d' % self.number)

    def cache_filename(self):
        # type: () -> str
        '''Returns path+filename of volume in local cache'''

        return str(self)

    def remote_filename(self):
        # type: () -> str
        '''Returns remote path+filename
        (but without leading user@server part)
        '''

        # same as str(Volume), but use remote_filename() for clarity

        return super(RemoteVolume, self).__str__()

    def mkdir(self):
        # type: () -> None
        '''make cache directory where to put this volume
        May raise RuntimeError, OSError
        '''

        dstdir = os.path.dirname(self.cache_filename())
        try:
            os.makedirs(dstdir, 0750)
        except OSError as err:
            if err.errno == errno.EEXIST:
                # already exists, ignore
                return

            raise RuntimeError('failed to create dir %s: %s' % (dstdir, err.strerror))

    def getsize(self):
        # type: () -> int
        '''Return size of this volume
        May raise RemoteError, ValueError
        '''

        output = remote.command(self.archive.remote, 'size %s' % self.remote_filename())
        assert output is not None
        try:
            return int(output)
        except ValueError:
            raise ValueError('invalid server response: %s' % output)

    def stage(self, missing_checksum_is_error=False):
        # type: (bool) -> None
        '''get files here
        May raise IOError, ValueError, ChecksumError, RemoteError
        '''

        # issue remote pre-stage of list of volumes
        self.prefetch()
        # copy file to here
        self.remote_copy_stage()
        self.verify_chksum(missing_checksum_is_error)

    def store(self):
        # type: () -> None
        '''put files on server
        May raise OSError, IOError, ValueError, RemoteError
        '''

        self.make_readonly()
        self.create_index()
        self.create_chksum()
        # copy files to server
        self.remote_copy_store()
        # issue remote dmput
        self.dmput()

    def dmget(self):
        # type: () -> None
        '''issue remote dmget command and
        copy the file over to local cache
        May raise OSError, RemoteError
        '''

        # issue remote dmget
        remote.command(self.archive.remote, 'dmget %s' % self.remote_filename())

    def dmput(self):
        # type: () -> None
        '''copy the file over to remote server and
        issue remote dmput command
        May raise OSError, RemoteError
        '''

        # issue remote dmput
        remote.command(self.archive.remote, 'dmput %s' % self.remote_filename())

    def dmget_idx(self):
        # type: () -> None
        '''dmget only the volume index'''

        # this is a no-op for remote volumes
        # There is no purpose in issueing a remote dmget just before
        # a remote index command. The server will prefetch any further
        # index files 'locally' on the remote side
        pass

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
            num = self.archive.num_volumes - start_number + 1
            if num <= 0:
                # more no volumes to get
                return

        # make argument string
        num_plus_archivedir = '%d+%d+%s' % (start_number, num,
                                            str(self.archive))
        # return value is ignored (don't care)
        try:
            remote.command(self.archive.remote, 'prefetch ' + num_plus_archivedir)
        except remote.RemoteError:
            pass

    def remote_copy_stage(self):
        # type: () -> None
        '''run remote-copy-cmd to copy remote files to here
        May raise RuntimeError, OSError, RemoteError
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
                raise RuntimeError('failed to create dir %s: %s' % (dstdir, err.strerror))

        assert self.archive.remote is not None  # this helps mypy

        remote.copy_stage(self.archive.remote, filelist, dstdir)

        # this volume is now cached
        self.cached = True

    def remote_copy_store(self):
        # type: () -> None
        '''copy volume, index, and checksum files to remote server
        May raise OSError, RemoteError
        '''

        filename = self.cache_filename()
        filelist = []
        if not os.path.isfile(filename):
            raise OSError(errno.ENOENT, 'No such file', filename)

        filelist.append(filename)

        if os.path.isfile(filename + '.idx'):
            filelist.append(filename + '.idx')

        if os.path.isfile(filename + '.chksum'):
            filelist.append(filename + '.chksum')

        assert self.archive.remote is not None  # this helps mypy

        dstdir = os.path.dirname(self.remote_filename())
        # remote mkdir -p
        # because the remote destination dir has to exist
        remote.command(self.archive.remote, 'mkdir ' + dstdir)
        remote.copy_store(filelist, self.archive.remote, dstdir)
        # remote dmput will be issued later

        # on success, cleanup local cache
        self.cleanup_cache()

    def verify_chksum(self, missing_is_error=False):
        # type: (bool) -> None
        '''verify volume data against .chksum file
        May raise IOError, ValueError, ChecksumError
        '''

        # can only work on cache
        assert self.cached

        if not self.archive.config.checksumming:
            # skip checksumming because cmd-line option --no-chksum
            return

        stdout('verifying checksum for volume #%d' % self.number)

        # use the cached file
        filename = self.cache_filename()

        chksum1 = Checksum(filename)
        try:
            chksum1.load()
        except (IOError, ValueError) as err:
            if missing_is_error:
                raise err
            else:
                # print the error message
                if isinstance(err, IOError):
                    if hasattr(err, 'filename') and err.filename is not None:
                        error('%s: %s' % (err.filename, err.strerror))
                    else:
                        error('%s: %s' % (self, err.strerror))
                else:
                    error(str(err))

                warning('unable to verify checksum: %s' % self)
                # ignore error; return here
                return

        chksum2 = Checksum(filename, chksum1.algorithm)
        chksum2.calc()
        if chksum1 != chksum2:
            raise ChecksumError('checksum failure: %s' % self)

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

        # Note that the numbered subdir still exists
        # we may still need it;
        # it will finally be cleaned up by cleanup_cachedir()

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

            # the toplevel cache_dir is still there
            # we will remove that next

        # remove cache_dir and everything under it
        # this is a little scary so we do an extra safety check
        cache_dir = os.path.dirname(self.cache_dir)
        if (cache_dir.startswith('dmftar-cache.') and
                os.path.isdir(cache_dir)):
            try:
                debug('rmdir %s' % cache_dir)
                shutil.rmtree(cache_dir)
            except OSError as err:
                warning('failed to cleanup %s/ : %s' %
                        (cache_dir, err.strerror))

    def lock_directory(self):
        # type: () -> None
        '''locks remote directory'''

        path = os.path.dirname(self.remote_filename())
        try:
            remote.command(self.archive.remote, 'lock %s' % path)
        except remote.RemoteError:
            warning('failed to set remote directory %s read-only' % path)

    def unlock_directory(self):
        # type: () -> None
        '''unlocks remote directory'''

        path = os.path.dirname(self.remote_filename())
        try:
            remote.command(self.archive.remote, 'unlock %s' % path)
        except remote.RemoteError:
            warning('failed to set write access on directory %s' % path)

# EOB
