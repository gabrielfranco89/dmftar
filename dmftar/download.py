#
#   dmftar download.py  WJ114
#   Copyright 2014 SURFsara
#

'''download an archive'''

# this code is really an extension of class Archive,
# rewritten as simple functions

import os
import sys
import subprocess

from dmftar.stdio import stdout, error, debug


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

    stdout('downloading %d volumes to %s' % (arch.num_volumes, arch))

    # bring first volume online
    vol = arch.volume_bynumber(1)
    vol.dmget()
    if not vol.stage():
        return False

    ret = 0
    volnum = 1
    while volnum <= arch.num_volumes:
        vol = arch.volume_bynumber(volnum)

        os.environ['TAR_ARCHIVE'] = '%s' % vol
        os.environ['TAR_VOLUME'] = '%d' % (volnum + 1)
        os.environ['TAR_SUBCOMMAND'] = '-d'
        os.environ['TAR_FD'] = '-1'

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
