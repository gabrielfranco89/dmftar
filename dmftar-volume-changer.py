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
#   TAR_SUBCOMMAND is -c, -t, or -x
#   TAR_ARCHIVE is the filename of the current volume
#   TAR_VOLUME is the number of the next volume
#   TAR_FD is file descriptor to write new name to
#

'''volume changer script for 'dmftar' and 'tar --multi-volume' '''

import os
import sys

from dmftar import stdio
from dmftar.stdio import stdout, error, fatal, debug
from dmftar.archive import Archive
from dmftar.batch import Batch
from dmftar import env

# const list of relevant TAR_xxx environment vars
VARS = ('TAR_SUBCOMMAND', 'TAR_ARCHIVE', 'TAR_VOLUME', 'TAR_FD')

# passed as environment var by GNU 'tar'
TAR_FD = -1


def get_vars():
    '''get relevant TAR_xxx environment variables
    Returns True on success, False on error
    '''

    global TAR_FD

    # try setting debug mode
    # This is done first so that debug() will work ...!!
    try:
        if os.environ['DMFTAR_DEBUG'] in ('1', 'yes', 'on', 'true'):
            stdio.DEBUG = True
            debug('start')
    except KeyError:
        pass

    errs = 0
    for var in VARS:
        if not var in os.environ:
            error('environment variable %s not set' % var)
            errs += 1
        elif not os.environ[var]:
            error('environment variable %s is empty' % var)
            errs += 1

    if errs > 0:
        return False

    # TAR_SUBCOMMAND is not dealt with here; see change_volume()

# Archive.init_environ()
#    TAR_ARCHIVE = os.environ['TAR_ARCHIVE']
#    debug('TAR_ARCHIVE = %s' % TAR_ARCHIVE)

    try:
        env.TAR_VOLUME = int(os.environ['TAR_VOLUME'])
    except ValueError:
        error("invalid value for TAR_VOLUME '%s'" % vars['TAR_VOLUME'])
        return False
    debug('TAR_VOLUME = %d' % env.TAR_VOLUME)

    try:
        TAR_FD = int(os.environ['TAR_FD'])
    except ValueError:
        error("invalid value for TAR_FD '%s'" % vars['TAR_FD'])
        return False
    debug('TAR_FD = %d' % TAR_FD)

    # try setting tar binary
    try:
        binary = os.environ['DMFTAR_BINARY']
    except KeyError:
        pass
    else:
        env.TAR_BINARY = binary
        debug('TAR_BINARY = %s' % env.TAR_BINARY)

    # try setting quiet mode
    try:
        if os.environ['DMFTAR_QUIET'] in ('1', 'yes', 'on', 'true'):
            stdio.QUIET = True
    except KeyError:
        pass
    else:
        debug('DMFTAR_QUIET = %s' % os.environ['DMFTAR_QUIET'])

    # try setting no-checksum mode
    try:
        if os.environ['DMFTAR_NO_CHKSUM'] in ('1', 'yes', 'on', 'true'):
            env.OPT_NO_CHKSUM = True
    except KeyError:
        pass
    else:
        debug('DMFTAR_NO_CHKSUM = %s' % os.environ['DMFTAR_NO_CHKSUM'])

# Note: Archive.init_environ() reads this, too
#    # set address of remote server
#    if 'DMFTAR_REMOTE' in os.environ:
#        REMOTE = os.environ['DMFTAR_REMOTE']
#    else:
#        REMOTE = None
#    debug('REMOTE = %s' % REMOTE)
#
#    # max number of volumes
#    if 'DMFTAR_NUMVOLS' in os.environ:
#        try:
#            NUM_VOLUMES = int(os.environ['DMFTAR_NUMVOLS'])
#        except ValueError:
#            error("invalid value for DMFTAR_NUMVOLS: '%s'" %
#                  os.environ['DMFTAR_NUMVOLS'])
#            return False
#
#    debug('NUM_VOLUMES = %d' % NUM_VOLUMES)
    return True


def tell_tar(arch, volnum):
    '''tell tar name of next volume
    Returns True on success, False on error
    '''

    vol = arch.volume_bynumber(volnum)
    if vol is None:
        # this is not an error;
        # can happen at the end of a run, no more volumes
        return True

    # write status of next volume to status file
    arch.write_status(vol.number)

    if TAR_FD < 0:
        # no running tar, probably dmftar is just using us
        # it's OK
        return True

    stdout('switching to volume #%d' % vol.number)

    # write name to TAR_FD
    # I do it like this because os.write() may return a short write count
    # (which never goes wrong really, but hey)
    try:
        f = os.fdopen(TAR_FD, 'wb')
    except OSError as err:
        error('failed to open TAR_FD %d: %s' % (TAR_FD, err.strerror))
        return False

    with f:
        f.write('%s' % vol)

    return True


# main program
# Note: putting it in a separate function scopes the local vars
def change_volume():
    '''main program for volume-changer
    Tell tar the name of the next volume
    Returns True on success, False on error
    '''

    arch = Archive()
    arch.init_environ()

    try:
        tar_subcommand = os.environ['TAR_SUBCOMMAND']
    except KeyError:
        fatal('no such environment variable: TAR_SUBCOMMAND')
    else:
        debug('TAR_SUBCOMMAND = ' + tar_subcommand)

    # if creating an archive ...
    if tar_subcommand == '-c':
        # note that the TAR_VOLUME number is always 1 ahead
        vol = arch.volume_bynumber(env.TAR_VOLUME - 1)
        if vol is None:
            fatal('invalid volume seq number: %d' % (env.TAR_VOLUME - 1))

        # dmget the next-next batch of files
        # DMF is running ahead of tar
        batch = Batch('%s' % arch)  # use archive directory
        batch.dmget(env.TAR_VOLUME + 1)

        # store files
        if not vol.store():
            return False

    elif tar_subcommand in ('-t', '-x', '-d'):
        # get volume
        vol = arch.volume_bynumber(env.TAR_VOLUME)
        if vol is not None:
            if not vol.stage():
                return False

        # on success, cleanup local cache
        vol = arch.volume_bynumber(env.TAR_VOLUME - 1)
        if vol is not None:
            vol.cleanup_cache()

    else:
        fatal('invalid TAR_SUBCOMMAND: %s' % tar_subcommand)

    # tell 'tar' name of next volume
    if not tell_tar(arch, env.TAR_VOLUME):
        return False

    return True


if __name__ == '__main__':
    if not get_vars():
        sys.exit(-1)

#    debug('start')

    if not change_volume():
        debug('end: error status')
        sys.exit(-1)

    debug('end: success')
    # exit code 0

# EOB
