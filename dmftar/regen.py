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

# only used for typing:
import dmftar.archive   # pylint: disable=I0011,W0611


def regenerate(arch):
    # type: (dmftar.archive.Archive) -> bool
    '''recreate index + checksum files
    Returns True on success
    '''

    # first find out how many volumes there are
    if not arch.count_volumes():
        return False

    options = 0
    if arch.config.regen_index:
        options += 1
    if arch.config.regen_checksum:
        options += 2
    assert options != 0

    text_options = ('', 'index', 'checksum', 'index and checksum')

    stdout('regenerating %s files for %d volumes' % (text_options[options],
                                                     arch.num_volumes))
    # bring first volume online
    vol = arch.volume_bynumber(1)
    assert vol is not None
    vol.unlock_directory()
    vol.dmget()

    # this will dmget the next volume
    if not vol.stage():
        return False

    # do the first volume
    # any other volumes are done by dmftar-volume-changer
    if arch.config.regen_index:
        if not vol.recreate_index():
            return False

    if arch.config.regen_checksum:
        if not vol.recreate_chksum():
            return False

    env = TarEnv()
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
            return False

        volnum += 1

    # handle final volume
    vol = arch.volume_bynumber(arch.num_volumes)
    assert vol is not None
    vol.lock_directory()

    return True

# EOB
