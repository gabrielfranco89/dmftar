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

try:
    from typing import List, Optional   # pylint: disable=I0011,W0611
except ImportError:
    pass

from dmftar.stdio import stdout, debug, warning
from dmftar.lib import make_cmd_arr, ExecError
from dmftar.remotevolume import RemoteVolume

# only used for typing:
import dmftar.archive   # pylint: disable=I0011,W0611

CMD_TAR_EXTRACT = ('$TAR_BINARY -x $VERBOSE -p -f $FIRST_VOLUME '
                   '-M -F $VOLUME_CHANGER $FORCE_LOCAL $FROM_FILE '
                   '$TAR_OPTIONS')


def extract(arch, patterns=None):
    # type: (dmftar.archive.Archive, Optional[List[str]]) -> None
    '''extract an archive
    patterns can be a list of globbing patterns to extract
    May raise ExecError
    '''

    debug('extracting archive: %s' % arch)

    # first find out how many volumes there are
    arch.count_volumes()

    # start by bringing volume online
    vol = arch.volume_bynumber(1)
    assert vol is not None

    # stage the first volume
    # this will automatically dmget volume #2
    vol.stage()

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
        from_file = '--files-from=' + arch.config.from_file
    else:
        from_file = ''

    # FIXME so much for OOP
    if isinstance(vol, RemoteVolume):
        tarfile = vol.cache_filename()
    else:
        tarfile = str(vol)

    cmd_arr = make_cmd_arr(CMD_TAR_EXTRACT,
                           {'$TAR_BINARY': arch.config.tar_binary,
                            '$VERBOSE': verbose,
                            '$FIRST_VOLUME': tarfile,
                            '$FORCE_LOCAL': force_local,
                            '$FROM_FILE': from_file,
                            '$TAR_OPTIONS': arch.config.tar_options,
                            '$VOLUME_CHANGER': arch.config.volume_changer})

    if from_file and arch.config.opt_null:
        # also pass these options when --files-from0= is used
        # they must come before --files-from=
        cmd_arr.insert(1, '--no-unquote')
        cmd_arr.insert(2, '--null')

    if patterns:
        cmd_arr.extend(patterns)

    debug('running ' + ' '.join(cmd_arr))
    sys.stdout.flush()
    try:
        ret = subprocess.call(cmd_arr, shell=False)
    except OSError as err:
        raise ExecError('failed to run %s: %s' % (cmd_arr[0], err.strerror))

    if ret >= 2:
        prog = os.path.basename(cmd_arr[0])
        raise ExecError('%s exited with return code %d' % (prog, ret))

    if ret == 1:
        prog = os.path.basename(cmd_arr[0])
        warning('%s exited with a warning' % prog)

    # cleanup cache of final volume
    vol = arch.volume_bynumber(arch.num_volumes)
    assert vol is not None
    vol.cleanup_cache()
    vol.cleanup_cachedir()

# EOB
