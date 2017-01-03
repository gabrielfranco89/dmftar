#
#   dmftar extract.py  WJ114
#   Copyright 2014 SURFsara
#

'''functions for extracting an archive'''

# this code is really an extension of class Archive,
# rewritten as simple functions

import os
import sys
import subprocess

from dmftar.stdio import stdout, debug
from dmftar.lib import make_cmd_arr

CMD_TAR_EXTRACT = ('$TAR_BINARY -x $VERBOSE -p -f $FIRST_VOLUME '
                   '-M -F $VOLUME_CHANGER $FORCE_LOCAL $FROM_FILE '
                   '$TAR_OPTIONS')


def extract(arch, patterns=None):
    '''extract an archive
    patterns can be a list of globbing patterns to extract
    Returns True on success, False on error
    '''

    debug('extracting archive: %s' % arch)

    # first find out how many volumes there are
    if not arch.count_volumes():
        return False

    # put REMOTE in environment (for volume-changer)
    if arch.remote is not None:
        os.environ['DMFTAR_REMOTE'] = arch.remote

    # start by bringing volume online
    vol = arch.volume_bynumber(1)
    vol.dmget()

    # stage the first volume
    # this will automatically dmget volume #2
    if not vol.stage():
        return False

    stdout('extracting %s' % arch)

    # make tar -x command and execute it
    verbose = ''
    if arch.config.verbose:
        verbose = '-v'

    if arch.config.force_local:
        force_local = '--force-local'
    else:
        force_local = ''

    if arch.config.from_file:
        from_file = ('--no-unquote --null --files-from=%s' %
                     arch.config.from_file)
    else:
        from_file = ''

    cmd_arr = make_cmd_arr(CMD_TAR_EXTRACT,
                           {'$TAR_BINARY': arch.config.tar_binary,
                            '$VERBOSE': verbose,
                            '$FIRST_VOLUME': '%s' % vol,
                            '$FORCE_LOCAL': force_local,
                            '$FROM_FILE': from_file,
                            '$TAR_OPTIONS': arch.config.tar_options,
                            '$VOLUME_CHANGER': arch.config.volume_changer})
    if patterns is not None:
        if len(patterns) > 0:
            cmd_arr.extend(patterns)

    debug('running ' + ' '.join(cmd_arr))
    sys.stdout.flush()
    ret = subprocess.call(cmd_arr, shell=False)

    # cleanup cache of final volume
    vol = arch.volume_bynumber(arch.num_volumes)
    vol.cleanup_cache()

    return ret == 0

# EOB
