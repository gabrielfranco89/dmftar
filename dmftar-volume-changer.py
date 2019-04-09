#! /usr/bin/env python
#
#   dmftar-volume-changer.py    WJ114
#   Copyright 2014 SURFsara
#
#   - volume changer script for 'dmftar.py' and 'tar --multi-volume'
#   - it takes environment variables TAR_xxx as input
#   - writes the name of the next volume to TAR_FD
#   - set TAR_FD=1 for debugging (write to stdout)
#
#   TAR_SUBCOMMAND is -c, -t, -x
#   TAR_ARCHIVE is the filename of the current volume
#   TAR_VOLUME is the number of the next volume
#   TAR_FD is file descriptor to write new name to
#

'''volume changer script for 'dmftar' and 'tar --multi-volume' '''

import os
import sys
import errno

try:
    from typing import Optional # pylint: disable=I0011,W0611
except ImportError:
    pass

from dmftar.stdio import stdout, error, debug
from dmftar.archive import Archive
from dmftar.batch import Batch
from dmftar.config import Config
from dmftar.tar_env import TarEnv
from dmftar.checksum import ChecksumError
from dmftar.remotevolume import RemoteVolume
from dmftar.remote import RemoteError
# used for typing:
from dmftar.volume import Volume

import dmftar.stdio
dmftar.stdio.PROG = 'dmftar-volume-changer'


def tell_tar(tar_fd, vol):
    # type: (int, Optional[Volume]) -> None
    '''tell tar name of next volume
    May raise RuntimeError, OSError, IOError
    '''

    if vol is None:
        # this is not an error;
        # can happen at the end of a run, no more volumes
        return

    if tar_fd < 0:
        # no running tar, probably dmftar is just using us
        # it's OK
        return

    stdout('switching to volume #%d' % vol.number)

    # write name to tar_fd
    # I do it like this because os.write() may return a short write count
    # (which never goes wrong really, but hey)
    # FIXME bad coding style, but OK for now
    if isinstance(vol, RemoteVolume):
        tarfile = vol.cache_filename()
    else:
        tarfile = str(vol)
    try:
        f = os.fdopen(tar_fd, 'wb')
    except OSError as err:
        raise RuntimeError('failed to open TAR_FD %d: %s' % (tar_fd, err.strerror))

    with f:
        f.write(tarfile)


# main program
# Note: putting it in a separate function scopes the local vars
def change_volume():
    # type: () -> bool
    '''main program for volume-changer
    Tell tar the name of the next volume
    Returns True on success
    '''

    conf = Config()
    # get parameters from tempfile in environment var
    conf.getenv()

    # get TAR_xxx environment variables
    env = TarEnv()
    env.check()
    env.getenv()

    # make archive object and initialise it from environment vars
    arch = Archive(conf)
    arch.init_from_env(env)

    # if creating an archive ...
    if env.tar_subcommand == '-c':
        # note that the TAR_VOLUME number is always 1 ahead
        vol = arch.volume_bynumber(env.tar_volume - 1)
        if vol is None:
            raise ValueError('invalid volume seq number: %d' % (env.tar_volume - 1))
        assert vol is not None  # this helps mypy

        # FIXME so much for OOP
        if isinstance(vol, RemoteVolume):
            batch_dir = os.path.dirname(vol.cache_dir)
        else:
            batch_dir = str(arch)

        # dmget the next-next batch of files
        # DMF is running ahead of tar
        batch = Batch(batch_dir, conf)    # use archive directory
        batch.dmget(env.tar_volume + 1)

        # store files
        if not vol.store():
            return False

        # Note: remote store volume will call cleanup_cache()

        # create new volume subdir if we have to
        old_subdir_number = (env.tar_volume - 1) / 1000
        next_subdir_number = env.tar_volume / 1000
        if old_subdir_number != next_subdir_number:
            # we are switching volume subdir
            # lock the previous subdir
            vol.lock_directory()
            # make new subdir
            # note that this potentially leaves behind an empty subdir
            # which needs to be cleaned up by dmftar
            next_vol = arch.volume_bynumber(env.tar_volume)
            assert next_vol is not None     # this helps mypy
            next_vol.mkdir()

    elif env.tar_subcommand in ('-t', '-x'):
        # get volume
        vol = arch.volume_bynumber(env.tar_volume)
        if vol is not None:
            vol.stage()

        # on success, cleanup local cache
        vol = arch.volume_bynumber(env.tar_volume - 1)
        if vol is not None:
            vol.cleanup_cache()

    else:
        raise EnvironmentError(errno.EINVAL, 'invalid TAR_SUBCOMMAND: %s' % arch.tar_subcommand)

    # tell 'tar' name of next volume
    vol = arch.volume_bynumber(env.tar_volume)
    assert vol is None or isinstance(vol, Volume)
    tell_tar(env.tar_fd, vol)

    return True



if __name__ == '__main__':
#    debug('start')
    try:
        if not sys.stdout.isatty():
            # turn off debug color codes
            dmftar.stdio.DEBUG_COLORS = False

        if not change_volume():
            debug('volume-changer: end: error status')
            sys.exit(-1)

    except (RuntimeError, ValueError, ChecksumError, RemoteError) as _err:
        error(str(_err))
        sys.exit(-1)
    except (IOError, OSError) as _err:
        if hasattr(_err, 'filename') and _err.filename is not None:
            error('%s: %s' % (_err.filename, _err.strerror))
        else:
            error(_err.strerror)
        sys.exit(-1)
    except EnvironmentError as _err:
        error(_err.strerror)
        sys.exit(-1)
    except KeyboardInterrupt:   # user hit Ctrl-C
        print
        sys.exit(127)

    debug('volume-changer: end: success')
    # exit code 0

# EOB
