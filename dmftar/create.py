#
#   dmftar create.py  WJ114
#   Copyright 2014 SURFsara
#

'''functions for creating an archive'''

# this code is really an extension of class Archive,
# rewritten as simple functions

import os
import sys
import subprocess

from dmftar.stdio import stdout, error, debug, fatal
from dmftar.batch import Batch
from dmftar.tar_env import TarEnv
from dmftar.volume import Volume
from dmftar import lib, remote

CMD_TAR_CREATE = ('$TAR_BINARY -c $VERBOSE -f $FIRST_VOLUME '
                  '-M -L $TAPELEN -F $VOLUME_CHANGER '
                  '$TAR_OPTIONS $SRCDIR')


def create(arch, srcdir, dstdir, remote_addr=None):
    '''create an archive from files in source dir
    Returns True on success, False on error
    '''

    debug('creating archive: %s' % arch)

    # first make sure the files in srcdir are online
    # so make a batch of files and dmget them

    batch = Batch('%s' % arch, arch.config.volume_size)
    if not batch.make(srcdir):
        return False

    # dmget the first batch
    batch.dmget(1)
    # run dmget for second batch, too (DMF gets a head start)
    batch.dmget(2)

    # note: dir should already exist, because Batch.make() created it
    # but put this here anyway for good measure
    vol = Volume(arch)
    if not vol.mkdir():
        return False

    if remote_addr is not None:
        # put REMOTE in environment
        os.environ['DMFTAR_REMOTE'] = remote_addr

        # remote mkdir -p
        # because the destination dir has to exist
        first_dir = os.path.dirname('%s' % vol)
        _, ret = remote.command(remote_addr, 'mkdir ' + first_dir)
        if not ret:
            # error message already printed
            return False

    if remote_addr is None:
        stdout('tarring %s to %s' % (srcdir, dstdir))
    else:
        stdout('tarring %s to %s:%s' % (srcdir, remote_addr, dstdir))
    # exec tar
    if run_tar_create(arch, srcdir, vol) != 0:
        return False

    if not create_final_volume(arch):
        return False

    return True


def run_tar_create(arch, srcdir, vol):
    '''execute tar command to create volume
    Returns exit code
    '''

    verbose = ''
    if arch.config.verbose:
        verbose = '-v'

    # tar expects tape-length in KiB
    tape_length = arch.config.volume_size / 1024
    if tape_length <= 0:
        tape_length = 1

    cmd_arr = lib.make_cmd_arr(CMD_TAR_CREATE,
                           {'$TAR_BINARY': arch.config.tar_binary,
                            '$VERBOSE': verbose,
                            '$FIRST_VOLUME': '%s' % vol,
                            '$TAR_OPTIONS': arch.config.tar_options,
                            '$TAPELEN': '%d' % tape_length,
                            '$VOLUME_CHANGER': arch.config.volume_changer,
                            '$SRCDIR': srcdir})
    debug('running ' + ' '.join(cmd_arr))
    sys.stdout.flush()
    return subprocess.call(cmd_arr, shell=False)


def create_final_volume(arch):
    '''run volume-changer for the final volume
    because tar does not run it by itself
    Returns True on success, False on error
    '''

    # how many volumes do we have?
    if not arch.count_volumes(count_local=True):
        return False

    vol = arch.volume_bynumber(arch.num_volumes)
    if vol is None:
        fatal('unexpected error: volume is None')

    # put params in environment variables
    env = TarEnv()
    env.tar_subcommand = '-c'
    env.tar_archive = '%s' % vol
    env.tar_volume = vol.number + 1
    env.tar_fd = -1
    env.putenv()

    debug('running final volume-changer')
    sys.stdout.flush()
    try:
        ret = subprocess.call([arch.config.volume_changer,], shell=False)
    except OSError as err:
        error('failed to run %s: %s' % (arch.config.volume_changer,
                                        err.strerror))
        return False

    return ret == 0

# EOB
