#
#   dmftar create.py  WJ114
#   Copyright 2014 SURFsara
#

'''functions for creating an archive'''

# this code is really an extension of class Archive,
# rewritten as simple functions

import os
import sys
import shutil
import subprocess

try:
    from typing import List # pylint: disable=I0011,W0611
except ImportError:
    pass

from dmftar.stdio import stdout, error, debug, fatal, warning
from dmftar.batch import Batch
from dmftar.lib import make_cmd_arr
from dmftar.tar_env import TarEnv
from dmftar.volume import Volume
from dmftar.remotevolume import RemoteVolume
from dmftar import remote

# only used for typing:
import dmftar.archive   # pylint: disable=I0011,W0611

CMD_TAR_CREATE = ('$TAR_BINARY -c $VERBOSE -p -f $FIRST_VOLUME '
                  '-M -L $TAPELEN -F $VOLUME_CHANGER '
                  '$FORCE_LOCAL $TAR_OPTIONS')


def create(arch, patterns):
    # type: (dmftar.archive.Archive, List[str]) -> bool
    '''create an archive from files or directory
    Returns True on success, False on error
    '''

    # first, define a local cleanup function
    def _cleanup_broken_archive(archive_path):
        # type: (str) -> bool
        '''delete (broken) archive
        This will delete the entire archive directory
        Returns False on error
        '''

        if not os.path.isdir(archive_path):
            return True

        if archive_path == '/' or archive_path == '.':
            error("cowardly refusing to delete '%s'" % arch.path)
            return False

        # delete entire tree
        debug('deleting broken archive: %s' % archive_path)
        try:
            shutil.rmtree(archive_path)
        except OSError as err:
            error(err.strerror)
            return False

        return True

    debug('creating archive: %s' % arch)

    if arch.remote is None:
        vol = Volume(arch)
        tarvolume_filename = str(vol)
        assert arch.path    # this helps mypy
        archive_dir = arch.path
        batch_dir = arch.path
    else:
        # remote archive gets created in a local cache dir
        vol = RemoteVolume(arch)
        tarvolume_filename = vol.cache_filename()
        archive_dir = vol.cache_dir
        batch_dir = os.path.dirname(vol.cache_dir)
    if not vol.mkdir():
        _cleanup_broken_archive(archive_dir)
        return False

    if arch.remote is not None:
        # remote mkdir -p
        # because the destination dir has to exist
        first_dir = os.path.dirname('%s' % vol)
        _, ret_rc = remote.command(arch.remote, 'mkdir ' + first_dir)
        if not ret_rc:
            # error message already printed
            _cleanup_broken_archive(archive_dir)
            return False

    # bring files online
    # make a batch of files and dmget them
    batch = Batch(batch_dir, arch.config)
    if not batch.make(patterns):
        _cleanup_broken_archive(archive_dir)
        return False
    # dmget the first batch
    batch.dmget(1)
    # run dmget for second batch, too (DMF gets a head start)
    batch.dmget(2)

    if arch.remote is None:
        stdout('tarring %s to %s' % (' '.join(patterns), arch))
    else:
        stdout('tarring %s to %s:%s' % (' '.join(patterns), arch.remote,
                                        arch))
    # exec tar
    ret = run_tar_create(arch, patterns, tarvolume_filename)
    if ret >= 2:
        error('tar exited with an error')
        warning('leaving behind a half-finished archive in %s' % archive_dir)
        return False

    if ret == 1:
        warning('tar exited with a warning')

    if not create_final_volume(arch):
        warning('leaving behind a half-finished archive in %s' % archive_dir)
        return False

    return True


def run_tar_create(arch, patterns, tarvolume_filename):
    # type: (dmftar.archive.Archive, List[str], str) -> int
    '''execute tar command to create volume
    Returns exit code
    '''

    verbose = ''
    if arch.config.verbose:
        verbose = '-v'

    force_local = ''
    if arch.config.force_local:
        force_local = '--force-local'

    # tar expects tape-length in KiB
    tape_length = arch.config.volume_size / 1024
    if tape_length <= 0:
        tape_length = 1

    cmd_arr = make_cmd_arr(CMD_TAR_CREATE,
                           {'$TAR_BINARY': arch.config.tar_binary,
                            '$VERBOSE': verbose,
                            '$FIRST_VOLUME': tarvolume_filename,
                            '$TAPELEN': '%d' % tape_length,
                            '$VOLUME_CHANGER': arch.config.volume_changer,
                            '$FORCE_LOCAL': force_local,
                            '$TAR_OPTIONS': arch.config.tar_options
                           })
    # append files/directories to tar command
    cmd_arr.extend(patterns)
    debug('running ' + ' '.join(cmd_arr))
    sys.stdout.flush()
    return subprocess.call(cmd_arr, shell=False)


def create_final_volume(arch):
    # type: (dmftar.archive.Archive) -> bool
    '''run volume-changer for the final volume
    because tar does not run it by itself
    Returns True on success, False on error
    '''

    # how many volumes do we have?
    if not arch.count_volumes(count_local=True):
        return False

    vol = arch.volume_bynumber(arch.num_volumes)
    if vol is None:
        fatal('unexpected error: volume is None')
    assert vol is not None  # this helps mypy

    # put params in environment variables
    env = TarEnv()
    env.tar_subcommand = '-c'
    # FIXME so much for OOP
    if isinstance(vol, RemoteVolume):
        env.tar_archive = vol.cache_filename()
    else:
        env.tar_archive = str(vol)
    env.tar_volume = vol.number + 1
    env.tar_fd = -1
    env.putenv()

    debug('running final volume-changer')
    sys.stdout.flush()
    try:
        ret = subprocess.call([arch.config.volume_changer,], shell=False)
    except OSError as err:
        error('failed to run %s: %s' % (arch.config.volume_changer,
                                        err.strerror))
        return False

#   this cleanup is run by the final volume-changer
#    vol.cleanup_cache()
    vol.cleanup_cachedir()
    vol.lock_directory()

    return ret == 0

# EOB
