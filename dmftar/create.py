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

from dmftar.stdio import stdout, error, debug, warning
from dmftar.batch import Batch
from dmftar.lib import make_cmd_arr, ExecError
from dmftar.tar_env import TarEnv
from dmftar.volume import Volume
from dmftar.remotevolume import RemoteVolume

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
        # type: (str) -> None
        '''delete (broken) archive
        This will delete the entire archive directory

        May print error message, but these errors are considered non-fatal
        '''

        if not os.path.isdir(archive_path):
            return

        if archive_path == '/' or archive_path == '.':
            error("cowardly refusing to delete '%s'" % arch.path)
            return

        # delete entire tree
        debug('deleting broken archive: %s' % archive_path)
        try:
            shutil.rmtree(archive_path)
        except OSError as err:
            error(err.strerror)
            return
        #return (local func ends here)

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
    try:
        vol.mkdir()
    except (OSError, RuntimeError) as err:
        _cleanup_broken_archive(archive_dir)
        # re-raise the exception
        raise err

    # bring files online
    # make a batch of files and dmget them
    batch = Batch(batch_dir, arch.config)
    try:
        batch.make(patterns)
    except (ExecError, IOError) as err:
        _cleanup_broken_archive(archive_dir)
        raise err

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
    try:
        run_tar_create(arch, patterns, tarvolume_filename)
    except ExecError as err:
        warning('leaving behind a half-finished archive in %s' % archive_dir)
        raise err

    if not create_final_volume(arch):
        warning('leaving behind a half-finished archive in %s' % archive_dir)
        return False

    return True


def run_tar_create(arch, patterns, tarvolume_filename):
    # type: (dmftar.archive.Archive, List[str], str) -> None
    '''execute tar command to create volume
    May raise ExecError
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

    try:
        ret = subprocess.call(cmd_arr, shell=False)
    except OSError as err:
        raise ExecError('failed to run %s: %s' % (cmd_arr[0], err.strerror))

    if ret >= 2:
        prog = os.path.basename(cmd_arr[0])
        raise ExecError('%s exited with return code %d' % (prog, ret))

    if ret == 1:
        prog = os.path.basename(cmd_arr[0])
        warning('%s exited with a warning' % prog)


def create_final_volume(arch):
    # type: (dmftar.archive.Archive) -> bool
    '''run volume-changer for the final volume
    because tar does not run it by itself
    Returns True on success, False on error
    '''

    # how many volumes do we have?
    arch.count_volumes(count_local=True)

    vol = arch.volume_bynumber(arch.num_volumes)
    if vol is None:
        raise RuntimeError('unexpected error: volume is None')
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
        raise OSError(err.errno, 'failed to run command: %s' % err.strerror, arch.config.volume_changer)

#   this cleanup is run by the final volume-changer
#    vol.cleanup_cache()
    vol.cleanup_cachedir()

    # volume-changer potentially leaves behind an empty volume subdir
    # if so, clean it up
    subdir = os.path.dirname(str(vol))
    try:
        os.rmdir(subdir)
    except OSError:
        pass
    if os.path.exists(subdir):
        vol.lock_directory()

    return ret == 0

# EOB
