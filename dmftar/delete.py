#
#   dmftar delete.py  WJ117
#   Copyright 2017 SURFsara
#

'''delete archive'''

# this code is really an extension of class Archive,
# rewritten as simple function

import os
import errno

from dmftar.stdio import stdout, debug
from dmftar import remote

# only used for typing:
import dmftar.archive   # pylint: disable=I0011,W0611


def delete(arch):
    # type: (dmftar.archive.Archive) -> None
    '''delete the archive
    May raise OSError, ExecError, RemoteError
    '''

    if arch.remote is not None:
        debug('delete remote archive')
        delete_remote(arch)
    else:
        debug('delete local archive')
        delete_local(arch)


def delete_local(arch):
    # type: (dmftar.archive.Archive) -> None
    '''delete local archive from disk
    May raise OSError
    '''

    def _remove_dir(dirname):
        # type: (str) -> None
        '''local func: delete directory
        May raise OSError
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
                raise OSError(err.errno, 'failed to remove directory %s: %s' % (dirname, err.strerror))
        #return; local func ends here

    # first find out how many volumes there are
    arch.count_volumes()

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
                raise OSError(err.errno, 'failed to delete %s: %s' % (filename, err.strerror))

        if volnum % 1000 == 0:
            # delete the volume directory
            dirname = os.path.dirname(filename)
            _remove_dir(dirname)
            unlock_dir = True

        volnum -= 1

    # delete the toplevel archive directory
    dirname = str(arch)
    # because the first volume is 1 (and not zero) the last subdir
    # is not removed by the loop above. So remove it now
    _remove_dir(os.path.join(dirname, '0000'))
    _remove_dir(dirname)


def delete_remote(arch):
    # type: (dmftar.archive.Archive) -> None
    '''let server delete remote archive
    Returns True on success
    May raise ExecError, RemoteError
    '''

    assert arch.remote is not None

    archive_dir = str(arch)
    output = remote.command(arch.remote, 'delete-archive %s' % archive_dir)

    # workaround; stdout() will add an extra newline
    if output and output[-1] == '\n':
        output = output[:-1]
    if output:
        stdout(output)

# EOB
