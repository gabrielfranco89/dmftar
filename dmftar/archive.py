#
#   dmftar checksum.py  WJ114
#   Copyright 2014 SURFsara
#

'''implements class Archive'''

import os
import sys
import subprocess

from dmftar.stdio import stdout, fatal, debug
from dmftar.batch import Batch
from dmftar.volume import Volume
from dmftar.remotevolume import RemoteVolume
from dmftar import env, lib, remote

# FIXME everything in module 'env' should be passed as 'options'

class Archive(object):
    '''represents an archive'''

    EXTENSION = '.archived'
    EXTENSION_LEN = len(EXTENSION)

    CMD_TAR_CREATE = ('$TAR_BINARY -c $VERBOSE -f $ARCHIVE '
                      '-M -L $TAPELEN -F $VOLUME_CHANGER '
                      '$TAR_OPTIONS $SRCDIR')

    VOLUME_CHANGER = 'dmftar-volume-changer.py'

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

    def volume_filename(self, num):
        '''Returns filename for volume with seq number'''

        # FIXME doesn't this belong in class Volume??

        # make path with a numbered subdirectory
        if num <= 1:
            return os.path.join('%s' % self, '0000', self.name + '.tar')

        return os.path.join('%s' % self, '%04d' % (num / 1000),
                            self.name + '.tar-%d' % num)

    def create(self):
        '''create an archive from files in source dir
        Returns True on success, False on error
        '''

        debug('creating archive: %s' % self)

        # first make sure the files in srcdir are online
        # so make a batch of files and dmget them

        batch = Batch('%s' % self, self.volume_size)
        if not batch.make(self.srcdir):
            sys.exit(-1)

        # dmget the first batch
        batch.dmget(1)
        # run dmget for second batch, too (DMF gets a head start)
        batch.dmget(2)

        # note: dir should already exist, because Batch.make() created it
        # but put this here anyway for good measure
        vol = Volume(self)
        if not vol.mkdir():
            return False

        if self.remote is not None:
            # remote mkdir -p
            # because the destination dir has to exist
            first_dir = os.path.dirname('%s' % vol)
            _, ret = remote.command(self.remote, 'mkdir ' + first_dir)
            if not ret:
                # error message already printed
                return False

        # write status file
        vol.update_status()

        if self.remote is None:
            stdout('tarring %s to %s' % (self.srcdir, '%s' % self))
        else:
            stdout('tarring %s to %s:%s' % (self.srcdir, self.remote,
                                            '%s' % self))
        # exec tar
        if self.run_tar_create(vol) != 0:
            return False

        if not self.create_final_volume():
            return False

        self.cleanup_status()
        return True

    def run_tar_create(self, vol):
        '''execute tar command to create volume
        Returns exit code
        '''

        verbose = ''
        if env.OPT_VERBOSE:
            verbose = '-v'

        # tar expects tape-length in KiB
        tape_length = self.volume_size / 1024
        if tape_length <= 0:
            tape_length = 1

        cmd_arr = lib.make_cmd_arr(Archive.CMD_TAR_CREATE,
                               {'$TAR_BINARY': env.TAR_BINARY,
                                '$VERBOSE': verbose,
                                '$ARCHIVE': '%s' % vol,
                                '$TAR_OPTIONS': env.TAR_OPTIONS,
                                '$TAPELEN': '%d' % tape_length,
                                '$VOLUME_CHANGER': Archive.VOLUME_CHANGER,
                                '$SRCDIR': self.srcdir})
        debug('running ' + ' '.join(cmd_arr))
        sys.stdout.flush()
        return subprocess.call(cmd_arr, shell=False)

    def create_final_volume(self):
        '''run volume-changer for the final volume
        because tar does not run it by itself
        Returns True on success, False on error
        '''

        vol = Volume(self)
        # read final volume number from status file
        if not vol.read_status():
            return False

        os.environ['TAR_ARCHIVE'] = '%s' % vol
        os.environ['TAR_SUBCOMMAND'] = env.TAR_SUBCOMMAND
        os.environ['TAR_FD'] = '-1'
        os.environ['TAR_VOLUME'] = '%d' % (vol.number + 1)

        debug('running final volume-changer')
        sys.stdout.flush()
        ret = subprocess.call([Archive.VOLUME_CHANGER,], shell=False)

        self.cleanup_environment()
        return ret == 0

    def cleanup_environment(self):
        '''unset TAR_xxx environment variables'''

        # FIXME cleanup_environment() belongs somewhere else?

        for var in ('TAR_SUBCOMMAND', 'TAR_ARCHIVE', 'TAR_VOLUME', 'TAR_FD'):
            try:
                del os.environ[var]
            except KeyError:
                pass

    def cleanup_status(self):
        '''delete status file'''

        debug('deleting %s' % self.status_file)
        try:
            os.unlink(self.status_file)
        except OSError:
            # silently ignored
            pass

# EOB
