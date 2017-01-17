#
#   dmftar regen.py  WJ117
#   Copyright 2017 SURFsara
#

'''regenerate index + checksums of all volumes in an archive'''

# this code is really an extension of class Archive,
# rewritten as simple function

import sys
import subprocess

from dmftar.stdio import stdout, error, debug
from dmftar.tar_env import TarEnv


def regenerate(arch, regen_index, regen_checksum):
    '''recreate index + checksum files
    Returns True on success
    '''

    # first find out how many volumes there are
    if not arch.count_volumes():
        return False

    options = 0
    if regen_index:
        options += 1
    if regen_checksum:
        options += 2
    assert options != 0

    text_options = ('', 'index', 'checksum', 'index and checksum')

    stdout('regenerating %s files for %d volumes' % (text_options[options],
                                                     arch.num_volumes))
    # bring first volume online
    vol = arch.volume_bynumber(1)
    vol.dmget()
    if not vol.stage():
        return False

    env = TarEnv()
    errs = 0
    volnum = 1
    while volnum <= arch.num_volumes:
        vol = arch.volume_bynumber(volnum)

        # put params in environment variables
        env.tar_subcommand = '--regen'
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
    vol.cleanup_cache()

    # return True on success
    return errs == 0

# EOB
