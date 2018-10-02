#
#   dmftar verify.py  WJ116
#   Copyright 2016 SURFsara
#

'''verify checksum of all volumes in an archive'''

# this code is really an extension of class Archive,
# rewritten as simple function

import sys
import subprocess

from dmftar.stdio import stdout, error, debug
from dmftar.tar_env import TarEnv

# only used for typing:
import dmftar.archive   # pylint: disable=I0011,W0611


def verify(arch):
    # type: (dmftar.archive.Archive) -> bool
    '''verify checksum of all volumes in archive
    Returns True on success, False on error
    '''

    # first find out how many volumes there are
    if not arch.count_volumes():
        return False

    stdout('verifying checksum for %d volumes' % arch.num_volumes)

    # bring first volume online
    vol = arch.volume_bynumber(1)
    assert vol is not None
    vol.dmget()
    if not vol.stage(missing_checksum_is_error=True):
        return False

    env = TarEnv()
    errs = 0
    volnum = 1
    while volnum <= arch.num_volumes:
        vol = arch.volume_bynumber(volnum)

        # put params in environment variables
        env.tar_subcommand = '--verify'
        env.tar_archive = '%s' % vol
        env.tar_volume = volnum + 1
        env.tar_fd = -1
        env.putenv()

        # run volume-changer to stage index file
        debug('running volume-changer to stage #%d' % volnum)
        sys.stdout.flush()
        try:
            ret = subprocess.call([arch.config.volume_changer,], shell=False)
        except OSError as err:
            error('failed to run %s: %s' % (arch.config.volume_changer,
                                            err.strerror))
            return False

        if ret != 0:
            # there was some kind of error (like eg. checksum failure)
            # keep it in mind, but continue nevertheless
            errs += 1

        volnum += 1

    # cleanup cache of final volume
    vol = arch.volume_bynumber(arch.num_volumes)
    assert vol is not None
    vol.cleanup_cache()
    vol.cleanup_cachedir()

    # return True on success
    return errs == 0

# EOB
