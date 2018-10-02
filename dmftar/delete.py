#
#   dmftar delete.py  WJ117
#   Copyright 2017 SURFsara
#

'''delete archive'''

# this code is really an extension of class Archive,
# rewritten as simple function

import os
import errno

from dmftar.stdio import stdout, error, debug
from dmftar import remote

# only used for typing:
import dmftar.archive   # pylint: disable=I0011,W0611

def delete(arch):
    # type: (dmftar.archive.Archive) -> bool
    '''delete the archive
    Returns True on success
    '''

    if arch.remote is not None:
        debug('delete remote archive')
        return delete_remote(arch)
    else:
        debug('delete local archive')
        return delete_local(arch)


def delete_local(arch):
    # type: (dmftar.archive.Archive) -> bool
    '''delete local archive from disk
    Returns True on success
    '''

    def _remove_dir(dirname):
        # type: (str) -> bool
        '''local func: delete directory
        Returns True on success
        '''

        stdout('deleting %s' % dirname)
        try:
            debug('rmdir %s' % dirname)
            os.rmdir(dirname)
        except OSError as err:
            if err.errno == errno.ENOENT:
                # silently ignore (unless debug mode)
                debug('rmdir %s: error: %s' % (dirname, err.strerror))
            else:
                error('failed to remove directory %s: %s' % (dirname,
                                                             err.strerror))
                return False
        return True

    # first find out how many volumes there are
    if not arch.count_volumes():
        return False

    unlock_dir = True

    # delete 'back to front'
    volnum = arch.num_volumes
    while volnum >= 1:
        vol = arch.volume_bynumber(volnum)
        assert vol is not None

        if unlock_dir:
            # set directory writeable
            vol.unlock_directory()
            unlock_dir = False

        filename = str(vol)

        # delete checksum file
        try:
            debug('unlink %s.chksum' % filename)
            os.unlink('%s.chksum' % filename)
        except OSError as err:
            # silently ignore any error (unless debug mode)
            debug('unlink %s.chksum: error: %s' % (filename, err.strerror))

        # delete index
        try:
            debug('unlink %s.idx' % filename)
            os.unlink('%s.idx' % filename)
        except OSError as err:
            # silently ignore any error (unless debug mode)
            debug('unlink %s.idx: error: %s' % (filename, err.strerror))

        # delete volume file
        try:
            debug('unlink %s' % filename)
            os.unlink(filename)
        except OSError as err:
            if err.errno == errno.ENOENT:
                # silently ignore (unless debug mode)
                debug('unlink %s: error: %s' % (filename, err.strerror))
            else:
                error('failed to delete %s: %s' % (filename, err.strerror))
                return False

        if volnum % 1000 == 0:
            # delete the volume directory
            dirname = os.path.dirname(filename)
            if not _remove_dir(dirname):
                return False

            unlock_dir = True

        volnum -= 1

    # delete the toplevel archive directory
    dirname = str(arch)

    # because the first volume is 1 (and not zero) the last subdir
    # is not removed by the loop above. So remove it now
    if not _remove_dir(os.path.join(dirname, '0000')):
        return False

    if not _remove_dir(dirname):
        return False

    return True


def delete_remote(arch):
    # type: (dmftar.archive.Archive) -> bool
    '''let server delete remote archive
    Returns True on success
    '''

    assert arch.remote is not None

    archive_dir = str(arch)
    output, ok = remote.command(arch.remote, ('delete-archive %s' %
                                              archive_dir))
    if not ok:
        return False

    # workaround; stdout() will add an extra newline
    if output and output[-1] == '\n':
        output = output[:-1]
    if output:
        stdout(output)
    return True

# EOB
