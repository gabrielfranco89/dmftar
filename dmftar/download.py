#
#   dmftar download.py  WJ114
#   Copyright 2014 SURFsara
#

'''download an archive'''

# this code is really an extension of class Archive,
# rewritten as simple function

from dmftar.stdio import stdout, error

# only used for typing:
import dmftar.archive   # pylint: disable=I0011,W0611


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

    stdout('downloading %d volumes to %s' % (arch.num_volumes, arch))

    volnum = 1
    while volnum <= arch.num_volumes:
        vol = arch.volume_bynumber(volnum)
        assert vol is not None

        if not vol.stage():
            return False

        volnum += 1

    # after download, do not call cleanup_cache()
    return True

# EOB
