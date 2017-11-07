#
#   dmftar delete.py  WJ117
#   Copyright 2017 SURFsara
#

'''delete archive'''

# this code is really an extension of class Archive,
# rewritten as simple function

import os

from dmftar.stdio import stdout, error


def delete(arch):
    # type: (dmftar.Archive) -> bool
    '''delete the archive
    Returns True on success
    '''

    if arch.remote is not None:
        return delete_remote(arch)
    else:
        return delete_local(arch)


def delete_local(arch):
    # type: (dmftar.Archive) -> bool
    '''delete local archive from disk
    Returns True on success
    '''

    # first find out how many volumes there are
    if not arch.count_volumes():
        return False

    # delete 'back to front'
    volnum = arch.num_volumes
    while volnum >= 1:
        vol = arch.volume_bynumber(volnum)

        filename = str(vol)
        try:
            os.chmod(filename, 0600)
            os.unlink(filename)
        except OSError as err:
            error('failed to delete %s: %s' % (filename, err.strerror))
            return False

        volnum -= 1
        if volnum % 1000 == 0:
            # delete the volume directory
            dirname = os.path.dirname(filename)
            stdout('deleting %s' % dirname)
            try:
                os.chmod(dirname, 0700)
                os.rmdir(dirname)
            except OSError as err:
                error('failed to remove directory %s: %s' % (dirname,
                                                             err.strerror))
                return False

    # delete the toplevel archive directory
    dirname = str(arch)
    stdout('deleting %s' % dirname)
    try:
        os.chmod(dirname, 0700)
        os.rmdir(dirname)
    except OSError as err:
        error('failed to remove directory %s: %s' % (dirname, err.strerror))
        return False

    return True


def delete_remote(arch):
    # type: (dmftar.Archive) -> bool
    '''let server delete remote archive
    Returns True on success
    '''

    return True

# EOB
