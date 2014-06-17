#
#   dmftar checksum.py  WJ114
#   Copyright 2014 SURFsara
#

'''implements class Archive'''

import os

from dmftar.stdio import error, fatal, debug
from dmftar.volume import Volume
from dmftar.remotevolume import RemoteVolume
from dmftar import env


class Archive(object):
    '''represents an archive'''

    EXTENSION = '.archived'
    EXTENSION_LEN = len(EXTENSION)

    def __init__(self):
        '''initialise instance'''

        self.name = 'x'
        self.path = ''
        self.num_volumes = 0
        self.remote = None
        self.tmpdir = None
        self.status_file = None

    def __str__(self):
        '''Returns string object: archive directory'''

        return os.path.join(self.path, self.name + Archive.EXTENSION)

    def init_environ(self):
        '''initialise from environment variables'''

        try:
            tar_archive = os.environ['TAR_ARCHIVE']
        except KeyError:
            fatal('TAR_ARCHIVE is missing from environment')
#        debug('TAR_ARCHIVE = %s' % tar_archive)

        # go get 'name' part from TAR_ARCHIVE
        arr = tar_archive.split(os.sep)
        if len(arr) < 3:
            fatal('invalid path in TAR_ARCHIVE environment variable')

        # discard last filename
        _ = arr.pop()

        # we don't need the numbered dir path component,
        # but check that it's there
        numbered_dir = arr.pop()
        try:
            _ = int(numbered_dir)
        except ValueError:
            fatal('invalid path in TAR_ARCHIVE environment variable')

        # set tmpdir
        self.tmpdir = os.path.join(os.sep.join(arr), 'tmp')
        debug('archive.tmpdir = %s' % self.tmpdir)

        # set status_file filename
        self.status_file = os.path.join(self.tmpdir, 'status')
        debug('archive.status_file = %s' % self.status_file)

        # get the archive name
        name = arr.pop(0)
        if len(name) <= Archive.EXTENSION_LEN:
            fatal('invalid path in TAR_ARCHIVE environment variable')
        self.name = name[:-Archive.EXTENSION_LEN]
        debug('archive.name = %s' % self.name)

        # any leading part left => archive path
        if len(arr) > 0:
            self.path = os.sep.join(arr)
        else:
            self.path = ''
        debug('archive.path = %s' % self.path)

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

        # set remote
        if 'DMFTAR_REMOTE' in os.environ:
            self.remote = os.environ['DMFTAR_REMOTE']
        else:
            self.remote = None
        debug('archive.remote = %s' % self.remote)

    def mkdir(self):
        '''make archive directory'''

        dstdir = '%s' % self
        if not os.path.exists(dstdir):
            try:
                os.makedirs(dstdir, 0750)
            except OSError as err:
                error('failed to create dir %s: %s' % (dstdir, err.strerror))
                return False

        return True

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

    def volume_filename(self, num):
        '''Returns filename for volume with seq number'''

        # make path with a numbered subdirectory
        if num <= 1:
            return os.path.join('%s' % self, '0000', self.name + '.tar')

        return os.path.join('%s' % self, '%04d' % (num / 1000),
                            self.name + '.tar-%d' % num)

# EOB
