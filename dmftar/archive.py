#
#   dmftar archive.py  WJ114
#   Copyright 2014 SURFsara
#

'''implements class Archive'''

import os
import sys
import subprocess
import shutil
import errno
import re

try:
    from typing import List, Union, Optional    # pylint: disable=I0011,W0611
except ImportError:
    pass

from dmftar.stdio import debug, stdout, error, warning
from dmftar.batch import Batch
from dmftar.volume import Volume, RemoteVolume
from dmftar.lib import make_cmd_arr, ExecError
from dmftar.tar_env import TarEnv
from dmftar.checksum import ChecksumError
from dmftar.remote import RemoteError
from dmftar import lib, remote, filesystem, bytesize

# only used for typing:
import dmftar.tar_env   # pylint: disable=I0011,W0611


class Archive(object):
    '''represents an archive'''

    # recognize a volume file
    REGEX_VOLUME = r'\.tar(-(\d+))?$'

    CMD_TAR_CREATE = ('$TAR_BINARY -c $VERBOSE -p -f $FIRST_VOLUME '
                      '-M -L $TAPELEN -F $VOLUME_CHANGER '
                      '$FORCE_LOCAL $TAR_OPTIONS')

    CMD_TAR_EXTRACT = ('$TAR_BINARY -x $VERBOSE -p -f $FIRST_VOLUME '
                       '-M -F $VOLUME_CHANGER $FORCE_LOCAL $FROM_FILE '
                       '$TAR_OPTIONS')

    def __init__(self, conf, archive_dir=None):
        # type: ('dmftar.config.Config', Optional[str]) -> None
        '''initialise instance'''

        self.config = conf
        if archive_dir is None:
            archive_dir = conf.archive_dir

        if archive_dir is None:
            self.path = self.name = None
        else:
            self.path = archive_dir
            # name is last path element of archive_dir
            self.name = os.path.basename(archive_dir.strip(os.sep))

        self.remote = conf.remote

        # tar_subcommand is set later
        self.tar_subcommand = None  # type: Optional[str]
        self.num_volumes = 0

    def __str__(self):
        # type: () -> str
        '''Returns string object: archive directory'''

        assert self.path is not None
        # the 'archive' equals the path to the archive
        return self.path

    def init_from_env(self, env):
        # type: ('dmftar.tar_env.TarEnv') -> None
        '''initialize from a TarEnv object'''

        # Note: does not set self.config;
        # must have been set by __init__(conf)

        assert env.tar_archive is not None
        arr = env.tar_archive.split(os.sep)
        if len(arr) < 3:
            raise EnvironmentError(errno.EINVAL, 'invalid path in TAR_ARCHIVE environment variable')

# NOTE we get the archive.path and archive.name from config
#
#        filename = arr.pop()
#        self.name, _ = os.path.splitext(filename)   # type: ignore # 'AnyStr'
#
#        # we don't need the numbered dir path component,
#        # but check that it's there
#        numbered_dir = arr.pop()
#        try:
#            _ = int(numbered_dir)
#        except ValueError:
#            raise EnvironmentError(errno.EINVAL, 'invalid path in TAR_ARCHIVE environment variable')
#
#        self.path = os.sep.join(arr)
        debug('archive.path = %s' % self.path)
        debug('archive.name = %s' % self.name)

        self.tar_subcommand = env.tar_subcommand    # type: ignore

        # set number of volumes (if available)
        if 'DMFTAR_NUMVOLS' in os.environ:
            try:
                self.num_volumes = int(os.environ['DMFTAR_NUMVOLS'])
            except ValueError:
                raise EnvironmentError(errno.EINVAL, "invalid value for DMFTAR_NUMVOLS: '%s'" % os.environ['DMFTAR_NUMVOLS'])
        else:
            self.num_volumes = 0
        debug('archive.num_volumes = %d' % self.num_volumes)

    def mkdir(self):
        # type: () -> None
        '''make archive directory
        May raise OSError
        '''

        dstdir = '%s' % self
        lib.mkdir_p(dstdir)

    def volume_bynumber(self, num, local=False):
        # type: (int, bool) -> Optional[Union[Volume, RemoteVolume]]
        '''Returns Volume object, with given seq number
        or Returns RemoteVolume object when REMOTE is set
        '''

        if self.tar_subcommand != '-c':
            # when not creating a new archive, disallow erroneous
            # volume numbers
            if num <= 0:
                return None

            if num > self.num_volumes:
                return None

        # pylint doesn't like that volume v may be both
        # of type Volume or RemoteVolume
        # But it's object-oriented programming;
        # a RemoteVolume is also a Volume
        if local or self.remote is None:
            v = Volume(self)
        else:
            v = RemoteVolume(self)

        v.number = num
        return v

    def count_volumes(self, count_local=False):
        # type: (bool) -> None
        '''get number of volumes
        This initialises self.num_volumes
        May raise OSError, ValueError, RemoteError
        '''

        if count_local or self.remote is None:
            self._local_count()
        else:
            self._remote_count()

        debug('archive.num_volumes = %d' % self.num_volumes)

        # put into environment for volume-changer
        os.environ['DMFTAR_NUMVOLS'] = '%d' % self.num_volumes

    def _remote_count(self):
        # type: () -> None
        '''get the number of remote volumes stored on the server
        May raise RemoteError, ValueError
        '''

        # find out how many volumes there are
        output = remote.command(self.remote, 'count %s' % self)

        assert output is not None
        try:
            self.num_volumes = int(output)
        except ValueError:
            raise ValueError("got invalid value from server: '%s'" % output.strip())

        if self.num_volumes <= 0:
            raise ValueError('invalid number of volumes: %d' % self.num_volumes)

    def _local_count(self):
        # type: () -> None
        '''get the number of local volumes
        May raise OSError, ValueError
        '''

        if self.remote is None:
            local_dir = str(self)
        else:
            # FIXME ugly fix for local cache for remote archives
            local_dir = os.environ['DMFTAR_CACHEDIR']

        if not os.path.isdir(local_dir):
            raise OSError(errno.ENOENT, 'No such directory', local_dir)

        if not os.path.isdir(os.path.join(local_dir, '0000')):
            raise ValueError('%s: not an archive directory' % local_dir)

        # we don't use 'find | wc -l' because it's slow for large archives
        # and it wouldn't work if the cached files are already removed, so
        # try find the highest numbered subdir in archive
        try:
            subdirs = os.listdir(local_dir)
        except OSError as err:
            raise OSError(err.errno, 'listdir failed: %s' % err.strerror, local_dir)

        # get the highest numbered subdir
        subdirs = sorted(subdirs, reverse=True)
        sub = -1
        for dirname in subdirs:
            try:
                sub = int(dirname)
            except ValueError:
                continue
            else:
                break

        if sub < 0:
            raise ValueError('%s: not an archive directory' % local_dir)

        # sub is highest numbered subdir under archive/
        archive_subdir = os.path.join(local_dir, '%04d' % sub)
        try:
            files = os.listdir(archive_subdir)
        except OSError as err:
            raise OSError('listdir failed: %s' % err.strerror, archive_subdir)

        prog = re.compile(Archive.REGEX_VOLUME)

        highest = 0
        for filename in files:
            m = prog.search(filename)
            if m is None:
                continue

            _, s_num = m.groups()
            if s_num is None:
                num = 1
            else:
                try:
                    num = int(s_num)
                except ValueError:
                    # shouldn't happen because regex has pattern \d+
                    continue

            if num > highest:
                highest = num

        if highest < 1:
            raise ValueError('%s: no volumes found' % local_dir)

        # volume count equals the highest volume number
        self.num_volumes = highest

    def create(self, patterns):
        # type: (List[str]) -> None
        '''create the archive
        May raise ExecError, IOError
        '''

        self.tar_subcommand = '-c'
        self._do_create(patterns)
        self.cleanup_environment()

    def _do_create(self, patterns):
        # type: (List[str]) -> None
        '''create an archive from files or directory
        May raise ExecError, IOError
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
                error("cowardly refusing to delete '%s'" % self.path)
                return

            # delete entire tree
            debug('deleting broken archive: %s' % archive_path)
            try:
                shutil.rmtree(archive_path)
            except OSError as err:
                error(err.strerror)
                return
            #return (local func ends here)

        debug('creating archive: %s' % self)

        if self.remote is None:
            vol = Volume(self)
            tarvolume_filename = str(vol)
            assert self.path    # this helps mypy
            archive_dir = self.path
            batch_dir = self.path
        else:
            # remote archive gets created in a local cache dir
            vol = RemoteVolume(self)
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
        batch = Batch(batch_dir, self.config)
        try:
            batch.make(patterns)
        except (ExecError, IOError) as err:
            _cleanup_broken_archive(archive_dir)
            raise err

        # dmget the first batch
        batch.dmget(1)
        # run dmget for second batch, too (DMF gets a head start)
        batch.dmget(2)

        if self.remote is None:
            stdout('tarring %s to %s' % (' '.join(patterns), self))
        else:
            stdout('tarring %s to %s:%s' % (' '.join(patterns), self.remote, self))
        # exec tar
        try:
            self._run_tar_create(patterns, tarvolume_filename)
            self._create_final_volume()
        except ExecError as err:
            warning('leaving behind a half-finished archive in %s' % archive_dir)
            raise err

    def _run_tar_create(self, patterns, tarvolume_filename):
        # type: (List[str], str) -> None
        '''execute tar command to create volume
        May raise ExecError
        '''

        verbose = ''
        if self.config.verbose:
            verbose = '-v'

        force_local = ''
        if self.config.force_local:
            force_local = '--force-local'

        # tar expects tape-length in KiB
        tape_length = self.config.volume_size / 1024
        if tape_length <= 0:
            tape_length = 1

        cmd_arr = make_cmd_arr(Archive.CMD_TAR_CREATE,
                               {'$TAR_BINARY': self.config.tar_binary,
                                '$VERBOSE': verbose,
                                '$FIRST_VOLUME': tarvolume_filename,
                                '$TAPELEN': '%d' % tape_length,
                                '$VOLUME_CHANGER': self.config.volume_changer,
                                '$FORCE_LOCAL': force_local,
                                '$TAR_OPTIONS': self.config.tar_options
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

    def _create_final_volume(self):
        # type: () -> None
        '''run volume-changer for the final volume
        because tar does not run it by itself
        May raise ExecError
        '''

        # how many volumes do we have?
        self.count_volumes(count_local=True)

        vol = self.volume_bynumber(self.num_volumes)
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
            ret = subprocess.call([self.config.volume_changer,], shell=False)
        except OSError as err:
            raise ExecError('failed to run %s: %s' % (self.config.volume_changer, err.strerror))

        # this cleanup is run by the final volume-changer
        #vol.cleanup_cache()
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

        if ret != 0:
            prog = os.path.basename(self.config.volume_changer)
            raise ExecError('%s exited with return code %d' % (prog, ret))

    def do_list(self):
        # type: () -> None
        '''list archive contents
        May raise IOError, RemoteError
        '''

        self.tar_subcommand = '-t'
        # no cleanup needed; only displaying index files
        self.list_index()

    def list_index(self):
        # type: () -> None
        '''display archive contents
        This displays all index files
        May raise IOError, RemoteError
        '''

        # first find out how many volumes or index files there are
        self.count_volumes()

        # cat index files

        if self.remote is None:
            # dmget first volume.idx
            vol = self.volume_bynumber(1)
            assert vol is not None
            vol.dmget_idx()

        volnum = 1
        while volnum <= self.num_volumes:
            # cat the index
            stdout('volume #%d' % volnum)
            vol = self.volume_bynumber(volnum)

            if self.remote is None:
                if volnum + 1 <= self.num_volumes:
                    # dmget the next volume.idx
                    next_vol = self.volume_bynumber(volnum + 1)
                    if next_vol is not None:
                        next_vol.dmget_idx()

                lib.cat_file('%s.idx' % vol)

            else:
                # list remote index
                assert isinstance(vol, RemoteVolume)    # this helps mypy
                output = remote.command(self.remote, 'index %s' % vol.remote_filename())
                if output is not None:
                    sys.stdout.write(output)
                    sys.stdout.flush()

            volnum += 1

    def extract(self, patterns=None):
        # type: (List[str]) -> None
        '''extract the archive
        patterns can be a list of globbing patterns to extract
        May raise ExecError
        '''

        self.tar_subcommand = '-x'
        self._do_extract(patterns)
        self.cleanup_environment()

    def _do_extract(self, patterns=None):
        # type: (Optional[List[str]]) -> None
        '''extract an archive
        patterns can be a list of globbing patterns to extract
        May raise ExecError
        '''

        debug('extracting archive: %s' % self)

        # first find out how many volumes there are
        self.count_volumes()

        # start by bringing volume online
        vol = self.volume_bynumber(1)
        assert vol is not None

        # stage the first volume
        # this will automatically dmget volume #2
        vol.stage()

        stdout('extracting %s' % self)

        # make tar -x command and execute it
        verbose = ''
        if self.config.verbose:
            verbose = '-v'

        if self.config.force_local:
            force_local = '--force-local'
        else:
            force_local = ''

        if self.config.from_file:
            from_file = '--files-from=' + self.config.from_file
        else:
            from_file = ''

        # FIXME so much for OOP
        if isinstance(vol, RemoteVolume):
            tarfile = vol.cache_filename()
        else:
            tarfile = str(vol)

        cmd_arr = make_cmd_arr(Archive.CMD_TAR_EXTRACT,
                               {'$TAR_BINARY': self.config.tar_binary,
                                '$VERBOSE': verbose,
                                '$FIRST_VOLUME': tarfile,
                                '$FORCE_LOCAL': force_local,
                                '$FROM_FILE': from_file,
                                '$TAR_OPTIONS': self.config.tar_options,
                                '$VOLUME_CHANGER': self.config.volume_changer})

        if from_file and self.config.opt_null:
            # also pass these options when --files-from0= is used
            # they must come before --files-from=
            cmd_arr.insert(1, '--no-unquote')
            cmd_arr.insert(2, '--null')

        if patterns:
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

        # cleanup cache of final volume
        vol = self.volume_bynumber(self.num_volumes)
        assert vol is not None
        vol.cleanup_cache()
        vol.cleanup_cachedir()

    def download(self):
        # type: () -> None
        '''download the archive
        May raise ValueError, IOError, ChecksumError, OSError
        '''

        self.tar_subcommand = '--download'
        self._do_download()
        self.cleanup_environment()

    def _do_download(self):
        # type: () -> None
        '''download archive to local disk
        May raise ValueError, IOError, ChecksumError, OSError
        '''

        if self.remote is None:
            raise ValueError('no remote address given')

        # first find out how many volumes there are
        self.count_volumes()

        vol = self.volume_bynumber(1)
        assert isinstance(vol, RemoteVolume)    # this helps mypy
        stdout('downloading %d volumes to %s' % (self.num_volumes, vol.cache_dir))

        volnum = 1
        while volnum <= self.num_volumes:
            vol = self.volume_bynumber(volnum)
            assert vol is not None
            vol.stage()
            volnum += 1

        stdout('%s download finished' % self.name)

        # this will move the cache to destination dir
        self.config.keep_cache = True
        vol.cleanup_cachedir()

    def verify(self):
        # type: () -> bool
        '''verify all volume checksums
        Returns True if checksums check out
        May raise OSError, IOError, ValueError, RuntimeError, RemoteError
        '''

        self.tar_subcommand = '--verify'
        try:
            ret = self._do_verify()
            return ret
        finally:
            self.cleanup_environment()

    def _do_verify(self):
        # type: () -> bool
        '''verify checksum of all volumes in archive
        Returns True if checksums are OK
        May raise OSError, IOError, ValueError, RuntimeError, RemoteError
        '''

        # first find out how many volumes there are
        self.count_volumes()

        stdout('verifying checksum for %d volumes' % self.num_volumes)
        vol = None
        try:
            volnum = 1
            while volnum <= self.num_volumes:
                vol = self.volume_bynumber(volnum)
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

    def regenerate(self):
        # type: () -> None
        '''re-create index and/or checksum files
        May raise OSError, IOError, ValueError, RuntimeError, ChecksumError, RemoteError
        '''

        self.tar_subcommand = '--regen'
        self._do_regenerate()
        self.cleanup_environment()

    def _do_regenerate(self):
        # type: () -> None
        '''recreate index + checksum files
        May raise OSError, IOError, ValueError, RuntimeError, ChecksumError, RemoteError
        '''

        # FIXME implement server-side regenerate
        if self.remote is not None:
            raise RuntimeError('regenerate is not yet implemented for remote archives')

        # first find out how many volumes there are
        self.count_volumes()

        options = 0
        if self.config.regen_index:
            options += 1
        if self.config.regen_checksum:
            options += 2
        assert options != 0
        text_options = ('', 'index', 'checksum', 'index and checksum')
        stdout('regenerating %s files for %d volumes' % (text_options[options],
                                                         self.num_volumes))
        vol = None
        volnum = 1
        while volnum <= self.num_volumes:
            vol = self.volume_bynumber(volnum)
            assert vol is not None

            vol.unlock_directory()

            try:
                vol.stage()

                if self.config.regen_index:
                    vol.recreate_index()

                if self.config.regen_checksum:
                    vol.recreate_chksum()

            except (OSError, IOError, ValueError, RuntimeError, ChecksumError, RemoteError) as err:
                vol.lock_directory()
                vol.cleanup_cache()
                raise err

            vol.lock_directory()
            vol.cleanup_cache()
            volnum += 1

        assert vol is not None
        vol.cleanup_cachedir()

    def delete(self):
        # type: () -> None
        '''delete archive
        May raise OSError, ExecError, RemoteError
        '''

        self.tar_subcommand = '--delete-archive'

        if self.remote is not None:
            debug('delete remote archive')
            self._do_delete_remote()
        else:
            debug('delete local archive')
            self._do_delete_local()

    def _do_delete_local(self):
        # type: () -> None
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
        self.count_volumes()

        unlock_dir = True

        # delete 'back to front'
        volnum = self.num_volumes
        while volnum >= 1:
            vol = self.volume_bynumber(volnum)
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
        dirname = str(self)
        # because the first volume is 1 (and not zero) the last subdir
        # is not removed by the loop above. So remove it now
        _remove_dir(os.path.join(dirname, '0000'))
        _remove_dir(dirname)

    def _do_delete_remote(self):
        # type: () -> None
        '''let server delete remote archive
        May raise ExecError, RemoteError
        '''

        assert self.remote is not None

        archive_dir = str(self)
        output = remote.command(self.remote, 'delete-archive %s' % archive_dir)

        # workaround; stdout() will add an extra newline
        if output and output[-1] == '\n':
            output = output[:-1]
        if output:
            stdout(output)

    def cleanup_environment(self):
        # type: () -> None
        '''unset TAR_xxx environment variables'''

        for var in ('TAR_SUBCOMMAND', 'TAR_ARCHIVE', 'TAR_VOLUME', 'TAR_FD'):
            try:
                del os.environ[var]
            except KeyError:
                pass

    def make_volume_batch(self, start_number):
        # type: (int) -> List[Volume]
        '''make list of volumes to get as a single batch of volumes'''

        if self.remote is not None:
            # will not do remote dmget;
            # dmftar-server will do it "locally" for the remote server
            return []

        volume_list = []   # type: List[Volume]

        # only get volumes for which no dmget has been issued yet
        # volbatch_start is a var passed to volume-changer through
        # a temp config file
        if start_number < self.config.volbatch_start:
            debug('dmget already issued for volume #%d' % start_number)
            return []

        batch_size = 0

        idx = start_number
        while idx <= self.num_volumes:
            vol = self.volume_bynumber(idx)
            if vol is None:
                break

            size = vol.getsize()
            if (batch_size > 0 and
                    batch_size + size > self.config.volbatch_size):
                break

            batch_size += size
            volume_list.append(vol)
            idx += 1

        debug('batch_size == %s' % bytesize.sprint(batch_size))

        if idx > self.config.volbatch_start:
            # save the volume number where we left off
            # the next batch starts at the next volume index
            debug('next volbatch_start := %d' % idx)
            self.config.volbatch_start = idx
            self.config.putenv()

        return volume_list

    def dmget_volume_batch(self, volume_list, index_only=False):
        # type: (List['Volume'], Optional[bool]) -> None
        '''issue dmget to bring list of volumes online
        May raise ExecError, IOError
        '''

        # Note: we only do dmget here
        # checksum verification is handled elsewhere

        if not volume_list:
            debug('volume list is empty')
            return

        if self.config.pipe_cmd_dmget_batch is None:
            debug('config.pipe_cmd_dmget_batch is None')
            return

        filename = str(volume_list[0])
        if not filesystem.dmf_capable(filename):
            debug('not a DMF capable filesystem')
            return

        # make list of null-terminated filenames
        # bring online both volume + index files
        # checksum files are too small to be migrated
        arr = []    # type: List[str]
        for vol in volume_list:
            if vol is None:
                # how did this happen (defensive programming)
                continue

            arr.append(str(vol) + '.idx')
            if not index_only:
                arr.append(str(vol))
        input_str = '\0'.join(arr) + '\0'

        cmd_xargs = self.config.pipe_cmd_dmget_batch.split()
        debug('running ' + ' '.join(cmd_xargs))
        sys.stdout.flush()
        try:
            proc = subprocess.Popen(cmd_xargs, bufsize=-1, shell=False,
                                    stdin=subprocess.PIPE)
        except OSError as err:
            raise lib.ExecError('failed to run %s: %s' % (cmd_xargs[0], err.strerror))

        # any output from dmget will appear on stdout/stderr
        # because we didn't redirect those
        proc.communicate(input_str)
        proc.wait()

# EOB
