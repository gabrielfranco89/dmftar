#
#   dmftar verify.py  WJ116
#   Copyright 2016 SURFsara
#

'''verify checksum of all volumes in an archive'''

# this code is really an extension of class Archive,
# rewritten as simple function

from dmftar.stdio import stdout
from dmftar.checksum import ChecksumError
from dmftar.remote import RemoteError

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

    vol = None

    volnum = 1
    while volnum <= arch.num_volumes:
        vol = arch.volume_bynumber(volnum)
        assert vol is not None

        # the act of staging verifies the volume checksum
        try:
            vol.stage(missing_checksum_is_error=True)
        except (OSError, IOError, ValueError, RuntimeError, ChecksumError, RemoteError) as err:
            vol.cleanup_cache()
            vol.cleanup_cachedir()
            raise err

        # verify was done, cleanup the cached copy
        vol.cleanup_cache()
        volnum += 1

    assert vol is not None
    vol.cleanup_cachedir()
    return True

# EOB
