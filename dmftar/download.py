#
#   dmftar download.py  WJ114
#   Copyright 2014 SURFsara
#

'''download an archive'''

# this code is really an extension of class Archive,
# rewritten as simple function

import os

from dmftar.stdio import stdout, error, debug, warning

# only used for typing:
import dmftar.archive   # pylint: disable=I0011,W0611
from dmftar.remotevolume import RemoteVolume


def download(arch):
    # type: (dmftar.archive.Archive) -> bool
    '''download archive to local disk
    Returns True on success, False on error
    '''

    if arch.remote is None:
        error('no remote address given')
        return False

    # first find out how many volumes there are
    if not arch.count_volumes():
        return False

    vol = arch.volume_bynumber(1)
    assert isinstance(vol, RemoteVolume)    # this helps mypy
    stdout('downloading %d volumes to %s' % (arch.num_volumes, vol.cache_dir))

    volnum = 1
    while volnum <= arch.num_volumes:
        vol = arch.volume_bynumber(volnum)
        assert vol is not None

        if not vol.stage():
            # leave cache dir in place
            return False

        volnum += 1

    # after download finished, move the cache to destination
    assert isinstance(vol, RemoteVolume)    # this helps mypy
    assert arch.name is not None            # this helps mypy
    try:
        debug('rename %s -> %s' % (vol.cache_dir, arch.name))
        os.rename(vol.cache_dir, arch.name)
    except OSError as err:
        error('failed to move %s/ to %s/ : %s' % (vol.cache_dir, arch.name,
                                                  err.strerror))
        return False
    else:
        stdout('%s download finished' % arch.name)

    # remove left-behind toplevel cachedir
    cache_dir = os.path.dirname(vol.cache_dir)
    try:
        debug('rmdir %s' % cache_dir)
        os.rmdir(cache_dir)
    except OSError as err:
        warning('failed to cleanup %s/' % cache_dir)

    return True

# EOB
