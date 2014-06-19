#
#   dmftar extract.py  WJ114
#   Copyright 2014 SURFsara
#

'''functions for extracting an archive'''

# this code is really an extension of class Archive,
# rewritten as simple functions

import sys
import subprocess

from dmftar.stdio import stdout, debug
from dmftar import env, lib

CMD_TAR_EXTRACT = ('$TAR_BINARY -x $VERBOSE -f $FIRST_VOLUME '
                   '-M -F $VOLUME_CHANGER $TAR_OPTIONS')


def extract(arch):
    '''extract an archive
    Returns True on success, False on error
    '''

    debug('extracting archive: %s' % arch)

    # first find out how many volumes there are
    if not arch.count_volumes():
        return False

    # start by bringing volume online
    vol = arch.volume_bynumber(1)
    vol.dmget()

    # stage the first volume
    # this will automatically dmget volume #2
    if not vol.stage():
        return False

    stdout('extracting %s' % arch)

    # write status file
    vol.update_status()

    # make tar -x command and execute it
    verbose = ''
    if env.OPT_VERBOSE:
        verbose = '-v'

    cmd_arr = lib.make_cmd_arr(CMD_TAR_EXTRACT,
                           {'$TAR_BINARY': env.TAR_BINARY,
                            '$VERBOSE': verbose,
                            '$FIRST_VOLUME': '%s' % vol,
                            '$TAR_OPTIONS': env.TAR_OPTIONS,
                            '$VOLUME_CHANGER': env.VOLUME_CHANGER})
    debug('running ' + ' '.join(cmd_arr))
    sys.stdout.flush()
    ret = subprocess.call(cmd_arr, shell=False)

    # cleanup cache of final volume
    vol = arch.volume_bynumber(arch.num_volumes)
    vol.cleanup_cache()

    # cleanup status file
    arch.cleanup_status()

    return ret == 0

# EOB
