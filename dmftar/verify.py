#
#   dmftar verify.py  WJ116
#   Copyright 2016 SURFsara
#

'''verify checksum of all volumes in an archive'''

# this code is really an extension of class Archive,
# rewritten as simple function

from dmftar.stdio import stdout, error
from dmftar.checksum import ChecksumError

# only used for typing:
import dmftar.archive   # pylint: disable=I0011,W0611


def verify(arch):
    # type: (dmftar.archive.Archive) -> bool
    '''verify checksum of all volumes in archive
    Returns True if checksums are OK
    May raise OSError, IOError, ValueError, RuntimeError, RemoteError
    '''

    # first find out how many volumes there are
    arch.count_volumes()

    stdout('verifying checksum for %d volumes' % arch.num_volumes)
    vol = None
    try:
        volnum = 1
        while volnum <= arch.num_volumes:
            vol = arch.volume_bynumber(volnum)
            assert vol is not None

            # the act of staging verifies the volume checksum
            try:
                vol.stage(missing_checksum_is_error=True)
            except ChecksumError as err:
                error(str(err))
                return False
            finally:
                vol.cleanup_cache()

            volnum += 1
    finally:
        if vol is not None:
            vol.cleanup_cachedir()

    stdout('OK')
    return True

# EOB
