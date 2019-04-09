#
#   dmftar regen.py  WJ117
#   Copyright 2017 SURFsara
#

'''regenerate index + checksums of all volumes in an archive'''

# this code is really an extension of class Archive,
# rewritten as simple function

from dmftar.stdio import stdout, error
from dmftar.checksum import ChecksumError
from dmftar.remote import RemoteError

# only used for typing:
import dmftar.archive   # pylint: disable=I0011,W0611


def regenerate(arch):
    # type: (dmftar.archive.Archive) -> bool
    '''recreate index + checksum files
    Returns True on success
    '''

    # FIXME implement server-side regenerate
    if arch.remote is not None:
        error('regenerate is not yet implemented for remote archives')
        return False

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
    vol = None
    volnum = 1
    while volnum <= arch.num_volumes:
        vol = arch.volume_bynumber(volnum)
        assert vol is not None

        vol.unlock_directory()

        try:
            vol.stage()
        except (OSError, IOError, ValueError, RuntimeError, ChecksumError, RemoteError) as err:
            vol.lock_directory()
            raise err

        if arch.config.regen_index:
            if not vol.recreate_index():
                vol.lock_directory()
                vol.cleanup_cache()
                return False

        if arch.config.regen_checksum:
            try:
                vol.recreate_chksum()
            except (IOError, ValueError) as err:
                vol.lock_directory()
                vol.cleanup_cache()
                raise err

        vol.lock_directory()
        vol.cleanup_cache()
        volnum += 1

    assert vol is not None
    vol.cleanup_cachedir()
    return True

# EOB
