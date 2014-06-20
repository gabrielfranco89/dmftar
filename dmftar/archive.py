#
#   dmftar archive.py  WJ114
#   Copyright 2014 SURFsara
#

'''implements class Archive'''

import os
import re

from dmftar.stdio import error, fatal, debug
from dmftar.volume import Volume
from dmftar.remotevolume import RemoteVolume
from dmftar import env, lib, remote
import dmftar.create
import dmftar.index
import dmftar.extract
import dmftar.download

# FIXME everything in module 'env' should be passed as 'options'

class Archive(object):
    '''represents an archive'''

    EXTENSION = '.archived'
    EXTENSION_LEN = len(EXTENSION)

    # recognize a volume file
    REGEX_VOLUME = r'\.tar(-(\d+))?$'

    def __init__(self, fullpath=None, srcdir=None, remote_addr=None,
                 volume_size=-1):
        '''initialise instance'''

        # define attributes; real init is done by .reset()
        self.path = None
        self.name = None
        self.srcdir = None
        self.remote = None
        self.status_file = None
        self.volume_size = -1
        self.num_volumes = 0

        self.reset(fullpath, srcdir, remote_addr, volume_size)

    def reset(self, fullpath, srcdir, remote_addr, volume_size=-1):
        '''re-initialise instance'''

        if fullpath is None:
            self.path = self.name = self.status_file = None
        else:
            self.path, self.name = os.path.split(fullpath.strip(os.sep))
            self.status_file = os.path.join('%s' % self, 'status.tmp')
        self.srcdir = srcdir
        self.remote = remote_addr
        self.volume_size = volume_size
        self.num_volumes = 0

        debug('archive.path = %s' % self.path)
        debug('archive.name = %s' % self.name)
        debug('archive.srcdir = %s' % self.srcdir)
        debug('archive.remote = %s' % self.remote)
        debug('archive.status_file = %s' % self.status_file)
#        debug('archive.volume_size = %d' % self.volume_size)
#        debug('archive.num_volumes = %d' % self.num_volumes)

    def __str__(self):
        '''Returns string object: archive directory'''

        # FIXME for now; it should be plain: return self.path
        if not self.path:
            return self.name + Archive.EXTENSION

        return self.path

    def init_environ(self):
        '''initialise from environment variables'''

        try:
            tar_archive = os.environ['TAR_ARCHIVE']
        except KeyError:
            fatal('TAR_ARCHIVE is missing from environment')
        debug('archive.init_environ: TAR_ARCHIVE = ' + tar_archive)

        arr = tar_archive.split(os.sep)
        if len(arr) < 3:
            fatal('invalid path in TAR_ARCHIVE environment variable')

        filename = arr.pop()
        name, _ = os.path.splitext(filename)

        # we don't need the numbered dir path component,
        # but check that it's there
        numbered_dir = arr.pop()
        try:
            _ = int(numbered_dir)
        except ValueError:
            fatal('invalid path in TAR_ARCHIVE environment variable')

        path = os.sep.join(arr)
        fullpath = os.path.join(path, name)

        if 'DMFTAR_REMOTE' in os.environ:
            remote_addr = os.environ['DMFTAR_REMOTE']
        else:
            remote_addr = None

        # reset the members
        # Note that self.srcdir is unknown at this point;
        # srcdir is not shared in any environment vars
        # Also, volume_size is not known
        self.reset(fullpath, self.srcdir, remote_addr)

        # set number of volumes (if available)
        if 'DMFTAR_NUMVOLS' in os.environ:
            try:
                self.num_volumes = int(os.environ['DMFTAR_NUMVOLS'])
            except ValueError:
                fatal("invalid value for DMFTAR_NUMVOLS: '%s'" %
                      os.environ['DMFTAR_NUMVOLS'])
        else:
            self.num_volumes = 0
        debug('archive.num_volumes = %d' % self.num_volumes)

    def mkdir(self):
        '''make archive directory'''

        dstdir = '%s' % self
        return lib.mkdir_p(dstdir)

    def volume_bynumber(self, num, local=False):
        '''Returns Volume object, with given seq number
        or Returns RemoteVolume object when REMOTE is set
        '''

        if env.TAR_SUBCOMMAND != '-c':
            # when not creating a new archive, disallow erroneous
            # volume numbers
            if num <= 0:
                return None

            if num > self.num_volumes:
                return None

        if local or self.remote is None:
            v = Volume(self)
        else:
            v = RemoteVolume(self)

        v.number = num
        return v

    def count_volumes(self):
        '''get number of volumes
        This initialises self.num_volumes and
        sets environment variable DMFTAR_NUMVOLS
        '''

        if self.remote is None:
            if not self._local_count():
                return False
        else:
            if not self._remote_count():
                return False

        debug('archive.num_volumes = %d' % self.num_volumes)

        # put into environment for volume-changer
        os.environ['DMFTAR_NUMVOLS'] = '%d' % self.num_volumes
        return True

    def _remote_count(self):
        '''get the number of remote volumes stored on the server'''

        # find out how many volumes there are
        output, ret = remote.command(self.remote, 'count %s' % self)
        if not ret:
            # error message should already have been printed
            return False

        try:
            self.num_volumes = int(output)
        except ValueError:
            error("got invalid value from server: '%s'" % output.strip())
            return False

        if self.num_volumes <= 0:
            error('invalid number of volumes: %d' % self.num_volumes)
            return False

        return True

    def _local_count(self):
        '''get the number of local volumes'''

        if not os.path.isdir('%s' % self):
            error('%s: no such directory' % self)
            return False

        if not os.path.isdir(os.path.join('%s' % self, '0000')):
            error('%s: not an archive directory' % self)
            return False

        # we don't use 'find | wc -l' because it's slow for large archives
        # try find the highest numbered subdir in archive
        try:
            subdirs = os.listdir('%s' % self)
        except OSError as err:
            error('failed to list %s: %s' % (self, err.strerror))
            return False

        sub = 0
        for dirname in subdirs:
            try:
                num = int(dirname)
            except ValueError:
                continue

            if num > sub:
                sub = num

        # sub is highest numbered subdir under archive/
        archive_subdir = os.path.join('%s' % self, '%04d' % sub)
        try:
            files = os.listdir(archive_subdir)
        except OSError as err:
            error('failed to list %s: %s' % (archive_subdir, err.strerror))
            return False

        prog = re.compile(Archive.REGEX_VOLUME)

        highest = 0
        for filename in files:
            m = prog.search(filename)
            if m is None:
                continue

            _, num = m.groups()
            if num is None:
                num = 1
            else:
                try:
                    num = int(num)
                except ValueError:
                    # shouldn't happen because regex has pattern \d+
                    continue

            if num > highest:
                highest = num

        if highest < 1:
            error('%s: no volumes found' % self)
            return False

        # volume count equals the highest volume number
        self.num_volumes = highest
        return True

    def create(self):
        '''create the archive'''

        ret = dmftar.create.create(self)
        self.cleanup_environment()
        self.cleanup_status()
        return ret

    def extract(self):
        '''extract the archive'''

        ret = dmftar.extract.extract(self)
        self.cleanup_environment()
        self.cleanup_status()
        return ret

    def do_list(self):
        '''list archive contents'''

        # no cleanup needed; only displaying index files
        return dmftar.index.do_list(self)

    def download(self):
        '''download the archive'''

        ret = dmftar.download.download(self)
        self.cleanup_environment()
        self.cleanup_status()
        return ret

    def write_status(self, volnum):
        '''write "TAR_VOLUME volnum" to status file'''

        debug('writing %s' % self.status_file)
        try:
            f = open(self.status_file, 'w+b')
        except IOError as err:
            fatal('failed to write %s: %s' % (self.status_file,
                                              err.strerror))
        with f:
            f.write('TAR_VOLUME %d\n' % volnum)
            debug('update_status: TAR_VOLUME = %d' % volnum)

    def read_status(self):
        '''read number of volumes from status file
        Returns True on success, and False on error
        '''

        debug('reading %s' % self.status_file)
        try:
            f = open(self.status_file, 'rb')
        except IOError:
            error('failed to open: %s' % self.status_file)
            return False

        self.num_volumes = -1
        with f:
            for line in f:
                if not line:
                    continue

                line = line.strip()
                if not line:
                    continue

                debug('status line [%s]' % line)
                arr = line.split(' ', 1)
                if len(arr) != 2:
                    # invalid input
                    error('invalid data in status file')
                    return False

                var = arr[0]
                val = arr[1]

                if var == 'TAR_VOLUME':
                    try:
                        self.num_volumes = int(val)
                    except ValueError:
                        error('invalid value in status file')
                        return False
                    else:
                        debug('read_status: TAR_VOLUME = %d' %
                              self.num_volumes)
                else:
                    error('invalid variable in status file')
                    return False

        if self.num_volumes < 1:
            error('invalid data in status file')
            return False

        return True

    def cleanup_status(self):
        '''delete status file'''

        debug('deleting %s' % self.status_file)
        try:
            os.unlink(self.status_file)
        except OSError:
            # silently ignored
            pass

    def cleanup_environment(self):
        '''unset TAR_xxx environment variables'''

        for var in ('TAR_SUBCOMMAND', 'TAR_ARCHIVE', 'TAR_VOLUME', 'TAR_FD'):
            try:
                del os.environ[var]
            except KeyError:
                pass

# EOB
