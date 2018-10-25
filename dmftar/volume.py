#
#   dmftar volume.py  WJ114
#   Copyright 2014 SURFsara
#

'''implements class Volume'''

import os
import stat
import subprocess
import errno

try:
    from typing import Optional # pylint: disable=I0011,W0611
except ImportError:
    pass

from dmftar.stdio import stdout, warning, error, debug
from dmftar.checksum import Checksum
from dmftar.filesystem import dmf_capable

import dmftar.index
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
        # type: () -> bool
        '''make directory where to put this volume'''

        dstdir = os.path.dirname(str(self))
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
        or -1 on error (probably no such volume or permission denied)
        '''

        filename = str(self)
        try:
            return os.path.getsize(filename)
        except OSError:
            return -1

    def stage(self, missing_checksum_is_error=False):
        # type: (bool) -> bool
        '''get files here
        Returns True on success
        '''

        # prefetch: dmget next bunch of volumes
        self.prefetch()

        if not self.verify_chksum(missing_checksum_is_error):
            return False

        return True

    def store(self):
        # type: () -> bool
        '''put files on server
        Returns True on success
        '''

        self.make_readonly()

        if not self.create_index():
            return False

        if not self.create_chksum():
            return False

        if not self.dmput():
            return False

        return True

    def dmget(self):
        # type: () -> bool
        '''get files from tape
        Returns True on success
        '''

        return self._dmputget(self.archive.config.cmd_dmget)

    def dmput(self):
        # type: () -> bool
        '''put files to tape
        Returns True on success
        '''

        return self._dmputget(self.archive.config.cmd_dmput)

    def _dmputget(self, cmd_putget):
        # type: (Optional[str]) -> bool
        '''dmput or dmget a volume + index file
        Returns True on success
        '''

        filename = str(self)
        if not os.path.isfile(filename):
            error('no such file: %s' % filename)
            return False

        if cmd_putget is None:
            # no dmput/dmget command found on this system
            return True

        # is filename on a (r)DMF filesystem?
        if not dmf_capable(filename):
            # can not use dmput/dmget here
            return True

        cmd_arr = cmd_putget.split()
        cmd_arr.append(filename)

        if not os.access(cmd_arr[0], os.X_OK):
            # dmget/dmput command not found
            # pretend it's OK
            debug('%s: command not found' % cmd_arr[0])
            return True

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
            error('failed to run %s: %s' % (cmd_arr[0], err.strerror))
            return False

        return True

    def dmget_idx(self):
        # type: () -> bool
        '''dmget only the volume index
        This is used by do_list() to prefetch next index file
        '''

        volume_idx = '%s.idx' % self
        if not os.path.isfile(volume_idx):
            error('no such file: %s' % volume_idx)
            return False

        if self.archive.config.cmd_dmget is None:
            # no dmget command on this system
            return True

        # is volume_idx on a (r)DMF filesystem?
        if not dmf_capable(volume_idx):
            # can not use dmget here
            return True

        cmd_arr = self.archive.config.cmd_dmget.split()
        cmd_arr.append(volume_idx)

        if not os.access(cmd_arr[0], os.X_OK):
            # dmget/dmput command not found
            # pretend it's OK
            debug('%s: command not found' % cmd_arr[0])
            return True

        debug('running %s' % ' '.join(cmd_arr))
        try:
            # return code of dmget/dmput is ignored
            subprocess.call(cmd_arr, shell=False)
        except OSError as err:
            error('failed to run %s: %s' % (cmd_arr[0], err.strerror))
            return False

        return True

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
        # type: () -> bool
        '''create an index file for volume
        Returns True on success
        '''

        ret = dmftar.index.create(self.archive, self.number)
        if ret:
            self.make_index_readonly()
        return ret

    def create_chksum(self):
        # type: () -> bool
        '''create a checksum file for volume
        Returns True on success
        '''

        if (not self.archive.config.checksumming and
                not self.archive.config.regen_checksum):
            # skip checksumming because cmd-line option --no-chksum
            return True

        stdout('checksumming volume #%d' % self.number)

        chksum = Checksum(str(self), self.archive.config.algorithm)
        if not chksum.calc():
            # error message already printed
            return False

        if not chksum.save():
            # error message already printed
            return False

        self.make_checksum_readonly()
        return True

    def verify_chksum(self, missing_is_error=False):
        # type: (bool) -> bool
        '''verify volume data against .chksum file
        Returns True if OK, or False on error
        '''

        if not self.archive.config.checksumming:
            # skip checksumming because cmd-line option --no-chksum
            return True

        stdout('verifying checksum for volume #%d' % self.number)

        chksum1 = Checksum(str(self))
        if not chksum1.load():
            if missing_is_error:
                error('unable to verify checksum: %s' % self)
                return False
            else:
                warning('unable to verify checksum: %s' % self)
                return True

        chksum2 = Checksum(str(self), chksum1.algorithm)
        if not chksum2.calc():
            # error message already printed
            return False

        if chksum1 != chksum2:
            error('checksum failure: %s' % self)
            return False

        return True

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
        # type: () -> bool
        '''re-create the volume index file'''

        self.make_index_writeable()
        return self.create_index()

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
        # type: () -> bool
        '''re-create the volume checksum file'''

        self.make_checksum_writeable()
        return self.create_chksum()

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

    def lock_previous_directory(self):
        # type: () -> None
        '''sets the directory of the previous volume as read-only'''

        if self.number % 1000 != 0:
            return

        path = os.path.join(str(self.archive),
                            '%04d' % ((self.number - 1) / 1000))
        try:
            statbuf = os.lstat(path)
            mode = stat.S_IMODE(statbuf.st_mode)
            if mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH) != 0:
                # clear write access bits
                mode &= ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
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

    def lock_previous_cache(self):
        # type: () -> None
        '''lock previous local cache dir'''

        # This is a no-op for local volumes;
        # it is only implemented for remote volumes
        pass

    def lock_cache(self):
        # type: () -> None
        '''lock local cache dir'''

        # This is a no-op for local volumes;
        # it is only implemented for remote volumes
        pass

    def unlock_cache(self):
        # type: () -> None
        '''unlock local cache dir'''

        # This is a no-op for local volumes;
        # it is only implemented for remote volumes
        pass

# EOB
