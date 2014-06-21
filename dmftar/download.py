#
#   dmftar download.py  WJ114
#   Copyright 2014 SURFsara
#

'''download an archive'''

# this code is really an extension of class Archive,
# rewritten as simple function

import os
import sys
import subprocess

from dmftar.stdio import stdout, error, debug
from dmftar.tar_env import TarEnv


def download(arch):
    '''download archive to local disk
    Returns True on success, False on error
    '''

    if arch.remote is None:
        error('no remote address given')
        return False

    # first find out how many volumes there are
    if not arch.count_volumes():
        return False

    # put REMOTE in environment (for volume-changer)
    if arch.remote is not None:
        os.environ['DMFTAR_REMOTE'] = arch.remote

    stdout('downloading %d volumes to %s' % (arch.num_volumes, arch))

    # bring first volume online
    vol = arch.volume_bynumber(1)
    vol.dmget()
    if not vol.stage():
        return False

    env = TarEnv()
    ret = 0
    volnum = 1
    while volnum <= arch.num_volumes:
        vol = arch.volume_bynumber(volnum)

        # put params in environment variables
        env.tar_subcommand = '-d'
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
            return False

        volnum += 1

    return True

# EOB
