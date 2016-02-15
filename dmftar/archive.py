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
from dmftar import lib, remote
import dmftar.create
import dmftar.index
import dmftar.extract
import dmftar.download
import dmftar.verify


class Archive(object):
    '''represents an archive'''

    # recognize a volume file
    REGEX_VOLUME = r'\.tar(-(\d+))?$'

    def __init__(self, conf, archive_dir=None, remote_addr=None):
        '''initialise instance'''

        self.config = conf
        if archive_dir is None:
            self.path = self.name = None
        else:
            self.path = archive_dir
            # name is last path element of archive_dir
            self.name = os.path.basename(archive_dir.strip(os.sep))

        self.remote = remote_addr
        self.tar_subcommand = None
        self.num_volumes = 0

    def __str__(self):
        '''Returns string object: archive directory'''

        # the 'archive' equals the path to the archive
        return self.path

    def getenv(self):
        '''set members from environment variables'''

        # FIXME is this double code in regards to class tar_env.TarEnv ?
        if 'TAR_SUBCOMMAND' in os.environ:
            self.tar_subcommand = os.environ['TAR_SUBCOMMAND']
            if self.tar_subcommand not in ('-c', '-t', '-x', '-d',
                                           '--verify'):
                debug('TAR_SUBCOMMAND = %s' % self.tar_subcommand)
                fatal('invalid value in TAR_SUBCOMMAND environment variable')
        debug('archive.tar_subcommand = %s' % self.tar_subcommand)

        try:
            tar_archive = os.environ['TAR_ARCHIVE']
        except KeyError:
            fatal('environment variable TAR_ARCHIVE is not set')
        debug('TAR_ARCHIVE = %s' % tar_archive)

        arr = tar_archive.split(os.sep)
        if len(arr) < 3:
            fatal('invalid path in TAR_ARCHIVE environment variable')

        filename = arr.pop()
        self.name, _ = os.path.splitext(filename)

        # we don't need the numbered dir path component,
        # but check that it's there
        numbered_dir = arr.pop()
        try:
            _ = int(numbered_dir)
        except ValueError:
            fatal('invalid path in TAR_ARCHIVE environment variable')

        self.path = os.sep.join(arr)
        debug('archive.path = %s' % self.path)
        debug('archive.name = %s' % self.name)

        if 'DMFTAR_REMOTE' in os.environ:
            self.remote = os.environ['DMFTAR_REMOTE']
        else:
            self.remote = None
        debug('archive.remote = %s' % self.remote)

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

        if self.tar_subcommand != '-c':
            # when not creating a new archive, disallow erroneous
            # volume numbers
            if num <= 0:
                return None

            if num > self.num_volumes:
                return None

        # pylint doesn't like that volume v may be both
        # of type Volume or RemoteVolume
        # But it's object-oriented programming;
        # a RemoteVolume is also a Volume
        # pylint: disable=I0011,R0204
        if local or self.remote is None:
            v = Volume(self)
        else:
            v = RemoteVolume(self)

        v.number = num
        return v

    def count_volumes(self, count_local=False):
        '''get number of volumes
        This initialises self.num_volumes and
        sets environment variable DMFTAR_NUMVOLS
        '''

        if count_local or self.remote is None:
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
        # and it wouldn't work if the cached files are already removed, so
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

    def create(self, patterns):
        '''create the archive
        Returns True on success, False on error
        '''

        self.tar_subcommand = '-c'
        ret = dmftar.create.create(self, patterns)
        self.cleanup_environment()
        return ret

    def do_list(self):
        '''list archive contents'''

        self.tar_subcommand = '-t'
        # no cleanup needed; only displaying index files
        return dmftar.index.do_list(self)

    def extract(self, patterns=None):
        '''extract the archive
        patterns can be a list of globbing patterns to extract
        Returns True on success, False on error
        '''

        self.tar_subcommand = '-x'
        ret = dmftar.extract.extract(self, patterns)
        self.cleanup_environment()
        return ret

    def download(self):
        '''download the archive'''

        self.tar_subcommand = '-d'
        ret = dmftar.download.download(self)
        self.cleanup_environment()
        return ret

    def verify(self):
        '''verify all volume checksums'''

        self.tar_subcommand = '--verify'
        ret = dmftar.verify.verify(self)
        self.cleanup_environment()
        return ret

    def cleanup_environment(self):
        '''unset TAR_xxx environment variables'''

        for var in ('TAR_SUBCOMMAND', 'TAR_ARCHIVE', 'TAR_VOLUME', 'TAR_FD'):
            try:
                del os.environ[var]
            except KeyError:
                pass

# EOB
