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

from dmftar.stdio import stdout, debug, fatal
from dmftar.batch import Batch
from dmftar.volume import Volume
from dmftar import env, lib, remote

CMD_TAR_CREATE = ('$TAR_BINARY -c $VERBOSE -f $FIRST_VOLUME '
                  '-M -L $TAPELEN -F $VOLUME_CHANGER '
                  '$TAR_OPTIONS $SRCDIR')


def create(arch):
    '''create an archive from files in source dir
    Returns True on success, False on error
    '''

    debug('creating archive: %s' % arch)

    # first make sure the files in srcdir are online
    # so make a batch of files and dmget them

    batch = Batch('%s' % arch, arch.volume_size)
    if not batch.make(arch.srcdir):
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

    if arch.remote is not None:
        # remote mkdir -p
        # because the destination dir has to exist
        first_dir = os.path.dirname('%s' % vol)
        _, ret = remote.command(arch.remote, 'mkdir ' + first_dir)
        if not ret:
            # error message already printed
            return False

    # write status file
    arch.write_status(1)

    if arch.remote is None:
        stdout('tarring %s to %s' % (arch.srcdir, '%s' % arch))
    else:
        stdout('tarring %s to %s:%s' % (arch.srcdir, arch.remote,
                                        '%s' % arch))
    # exec tar
    if run_tar_create(arch, vol) != 0:
        return False

    if not create_final_volume(arch):
        return False

    return True


def run_tar_create(arch, vol):
    '''execute tar command to create volume
    Returns exit code
    '''

    verbose = ''
    if env.OPT_VERBOSE:
        verbose = '-v'

    # tar expects tape-length in KiB
    tape_length = arch.volume_size / 1024
    if tape_length <= 0:
        tape_length = 1

    cmd_arr = lib.make_cmd_arr(CMD_TAR_CREATE,
                           {'$TAR_BINARY': env.TAR_BINARY,
                            '$VERBOSE': verbose,
                            '$FIRST_VOLUME': '%s' % vol,
                            '$TAR_OPTIONS': env.TAR_OPTIONS,
                            '$TAPELEN': '%d' % tape_length,
                            '$VOLUME_CHANGER': env.VOLUME_CHANGER,
                            '$SRCDIR': arch.srcdir})
    debug('running ' + ' '.join(cmd_arr))
    sys.stdout.flush()
    return subprocess.call(cmd_arr, shell=False)


def create_final_volume(arch):
    '''run volume-changer for the final volume
    because tar does not run it by itarch
    Returns True on success, False on error
    '''

    # read final volume number from status file
    if not arch.read_status():
        return False

    vol = arch.volume_bynumber(arch.num_volumes)
    if vol is None:
        fatal('unexpected error: volume is None')

    os.environ['TAR_ARCHIVE'] = '%s' % vol
    os.environ['TAR_SUBCOMMAND'] = '-c'
    os.environ['TAR_FD'] = '-1'
    os.environ['TAR_VOLUME'] = '%d' % (vol.number + 1)

    debug('running final volume-changer')
    sys.stdout.flush()
    ret = subprocess.call([env.VOLUME_CHANGER,], shell=False)
    return ret == 0

# EOB
