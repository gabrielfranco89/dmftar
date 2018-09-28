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
#   TAR_SUBCOMMAND is -c, -t, -x, --download, --verify
#   TAR_ARCHIVE is the filename of the current volume
#   TAR_VOLUME is the number of the next volume
#   TAR_FD is file descriptor to write new name to
#

'''volume changer script for 'dmftar' and 'tar --multi-volume' '''

import os
import sys

try:
    from typing import Optional # pylint: disable=I0011,W0611
except ImportError:
    pass

from dmftar.stdio import stdout, error, fatal, debug
from dmftar.archive import Archive
from dmftar.batch import Batch
from dmftar.config import Config
from dmftar.tar_env import TarEnv
# used for typing:
from dmftar.volume import Volume

import dmftar.stdio
dmftar.stdio.PROG = 'dmftar-volume-changer'


def tell_tar(tar_fd, vol):
    # type: (int, Optional[Volume]) -> bool
    '''tell tar name of next volume
    Returns True on success
    '''

    if vol is None:
        # this is not an error;
        # can happen at the end of a run, no more volumes
        return True

    if tar_fd < 0:
        # no running tar, probably dmftar is just using us
        # it's OK
        return True

    stdout('switching to volume #%d' % vol.number)

    # write name to tar_fd
    # I do it like this because os.write() may return a short write count
    # (which never goes wrong really, but hey)
    try:
        f = os.fdopen(tar_fd, 'wb')
    except OSError as err:
        error('failed to open TAR_FD %d: %s' % (tar_fd, err.strerror))
        return False

    with f:
        f.write('%s' % vol)

    return True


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
    if not env.check():
        return False

    env.getenv()

    # make archive object and initialise it from environment vars
    arch = Archive(conf)
    arch.init_from_env(env)

    # if creating an archive ...
    if env.tar_subcommand == '-c':
        # note that the TAR_VOLUME number is always 1 ahead
        vol = arch.volume_bynumber(env.tar_volume - 1)
        if vol is None:
            fatal('invalid volume seq number: %d' % (env.tar_volume - 1))
        assert vol is not None  # this helps mypy

        # dmget the next-next batch of files
        # DMF is running ahead of tar
        batch = Batch('%s' % arch, conf)    # use archive directory
        batch.dmget(env.tar_volume + 1)

        # store files
        if not vol.store():
            return False

        # Note: remote store volume will call cleanup_cache()

        vol.lock_previous_directory()

    elif env.tar_subcommand in ('-t', '-x', '--download', '--verify'):
        # get volume
        vol = arch.volume_bynumber(env.tar_volume)
        if vol is not None:
            missing_checksum_is_error = env.tar_subcommand == '--verify'
            if not vol.stage(missing_checksum_is_error):
                return False

        if env.tar_subcommand == '--download':
            # after download, do not call cleanup_cache()
            # but do lock the local cache dir
            if vol is not None:
                vol.lock_previous_cache()
        else:
            # on success, cleanup local cache
            vol = arch.volume_bynumber(env.tar_volume - 1)
            if vol is not None:
                vol.cleanup_cache()

    elif env.tar_subcommand == '--regen':
        # get volume
        vol = arch.volume_bynumber(env.tar_volume)
        if vol is not None:
            vol.unlock_directory()

            if not vol.stage():
                return False

            if conf.regen_index:
                if not vol.recreate_index():
                    return False

            if conf.regen_checksum:
                if not vol.recreate_chksum():
                    return False

            vol.lock_previous_directory()

    else:
        fatal('invalid TAR_SUBCOMMAND: %s' % arch.tar_subcommand)

    # tell 'tar' name of next volume
    vol = arch.volume_bynumber(env.tar_volume)
    assert vol is None or isinstance(vol, Volume)
    if not tell_tar(env.tar_fd, vol):
        return False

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

    except KeyboardInterrupt:   # user hit Ctrl-C
        print
        sys.exit(127)

    debug('volume-changer: end: success')
    # exit code 0

# EOB
