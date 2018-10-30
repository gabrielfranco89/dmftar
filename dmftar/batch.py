#
#   dmftar batch.py  WJ114
#   Copyright 2014 SURFsara
#

'''implements class Batch, which is a list of files that is to be
staged online with dmget before they can be tarred
'''

import os
import sys
import subprocess

try:
    from typing import List # pylint: disable=I0011,W0611
except ImportError:
    pass

from dmftar.stdio import stdout, error, fatal, debug
from dmftar.filesystem import dmf_capable
from dmftar import lib

# only used for typing:
import dmftar.config        # pylint: disable=I0011,W0611


class Batch(object):
    '''represents a list of files for a volume,
    that are to be read from tape with dmget'''

    TAR_HEADER_SIZE = 512

    def __init__(self, path, conf):
        # type: (str, dmftar.config.Config) -> None
        '''initialise instance'''

        self.path = path
        self.config = conf
        self.volnum = 1
        self.size = Batch.TAR_HEADER_SIZE
        self.filelist = []  # type: List[str]

    def __str__(self):
        # type: () -> str
        '''Returns string object; the filename'''

        return os.path.join(self.path, 'tmp', '%04d' % (self.volnum / 1000),
                            'batch-%d.tmp' % self.volnum)

    def make(self, patterns):
        # type: (List[str]) -> bool
        '''make set of 'batch' files
        These are file lists, needed for dmget to get to work
        Returns True on success, False on error
        '''

        stdout('analyzing fileset')

        for pattern in patterns:
            # exec find -print0
            cmd_arr = lib.make_cmd_arr(self.config.cmd_find_batch, {'$SRCDIR':
                                                                    pattern})
            debug('running ' + ' '.join(cmd_arr))
            sys.stdout.flush()
            try:
                proc = subprocess.Popen(cmd_arr, bufsize=-1, shell=False,
                                        stdout=subprocess.PIPE)
            except OSError as err:
                error('failed to run command: %s: %s' % (cmd_arr[0],
                                                         err.strerror))
                return False

            access_errors = 0

            # type of f is really 'file'
            # but type of proc.stdout is Optional[IO[Any]]
            # so we have a bunch of type:ignore annotations here
            f = proc.stdout
            with f:     # type: ignore
                # read nul-terminated filenames
                # add them to this batch
                # sync the batch to disk (temp file)

                for filename in lib.read_nul_strings(f):    # type: ignore
                    if not filename:
                        continue

                    if not self.access(filename):
                        # register error, but continue for now
                        access_errors += 1

                    if not self.add(filename):
                        return False

                if not self.sync():
                    return False

            proc.wait()

            if access_errors != 0:
                # there were (a number of) Permission denied errors
                return False

            if proc.returncode != 0:
                debug('find: return code %d' % proc.returncode)
                return False

        return True

    def access(self, filename):
        # type: (str) -> bool
        '''check access to file or directory
        Returns True if OK, or False on error
        '''

        # check readability of the file
        # No access to a file or directory is an error
        if os.path.isdir(filename):
            if not os.access(filename, os.R_OK|os.X_OK):
                error('%s: Permission denied' % filename)
                return False
        elif os.path.islink(filename):
            # ignore mode on symbolic links
            # In Linux, the mode of the symlink is always 0777
            # Also note that it may be a dead symlink
            pass
        else:
            if not os.access(filename, os.R_OK):
                error('%s: Permission denied' % filename)
                return False

        return True

    def add(self, filename):
        # type: (str) -> bool
        '''add filename to filelist, splitting the volume as appropriate
        Returns True on success, False on error
        '''

        if self.config.volume_size < 0:
            fatal('illegal volume size: %d' % self.config.volume_size)

        # Note: it's sufficient to put only offline (OFL) files on this list
        # but getting the migration state in Python is not efficient
        # Luckily, dmget will not complain if state is REG or DUL
        if os.path.isfile(filename):
            self.filelist.append(filename)

        size = tarred_size(filename)
#        debug('%12u  %s' % (size, filename))

        # split volume
        # note that a file may stretch over multiple volumes if
        # it is a very large file
        self.size += size
        while self.size >= self.config.volume_size:
            if not self.sync():
                return False

            # remaining size
            size = self.size - self.config.volume_size

            # FIXME why is this duplicate code with tarred_size() ?
            # take tar blocks into account
            if size % 1024 > 0:
                n = size / 1024
                size = (n + 1) * 1024

            if len(filename) <= 100:
                size += 512             # plus header
            else:
                size += 3 * 512         # extended header

            # reset this batch
            self.size = Batch.TAR_HEADER_SIZE + size
            self.volnum += 1

            # current file is continued in the next volume
            # but no need to put it on filelist again
            # because DMF will already dmget it
            self.filelist = []

        return True

    def sync(self):
        # type: () -> bool
        '''write filelist to (temp) file
        Returns True on success, False on error
        '''

        debug('creating batch #%d' % self.volnum)

        filename = str(self)

        # make directory
        dirname = os.path.dirname(filename)
        if not lib.mkdir_p(dirname):
            return False

        # write the file
        try:
            f = open(filename, 'w+b')
        except OSError as err:
            error('failed to write %s: %s' % (filename, err.strerror))
            return False

        with f:
            for line in self.filelist:
                if not dmf_capable(line):
                    # no need to run dmget for this file
                    continue

                # write nul-terminated filenames to file
                f.write(line + '\x00')

        # no need to keep this in memory
        self.filelist = []
        return True

    def dmget(self, volnum):
        # type: (int) -> bool
        '''invoke dmget for volume number to get a batch of files online
        Returns True on success, False on error
        '''

        debug('dmgetting batch #%d' % volnum)
        self.volnum = volnum

        # local function
        # the reason for a local function is that it ensures that cleanup()
        # is always called, whether dmget returns early or not
        def _do_dmget(self):
            '''dmget a batch of files'''

            if self.config.cmd_dmget is None:
                # no dmget command on this system
                return True

            arr = self.config.cmd_dmget.split()
            if not os.access(arr[0], os.X_OK):
                # dmget: command not found
                # this is not a hard error; ignore it
                return True

            filename = '%s' % self
            if not os.path.isfile(filename):
                # no such file
                # this may happen because batch.dmget() is far ahead of tar
                # it's OK, this is no hard error
                return True

            # batches may be empty if the files are not
            # on a (r)DMF capable filesystem
            try:
                filesize = os.path.getsize(filename)
                if filesize <= 0:
                    debug('batch #%d is empty; no files to dmget' %
                          self.volnum)
                    return True
            except OSError as err:
                debug('getsize(%s): %s' % (filename, err.strerror))

            # is this file on a (r)DMF filesystem?
            if not dmf_capable(filename):
                # can not use dmget here
                return True

            stdout('dmgetting batch #%d' % self.volnum)

            # open the batch data file
            try:
                f = open(filename, 'rb')
            except IOError as err:
                error('failed to open %s: %s' % (filename, err.strerror))
                return False

            with f:
                # go run xargs -0 dmget
                # the input to xargs are nul-terminated strings from
                # the batch data file
                # Note: sgi dmget has option '-0' nowadays, but
                # we still need xargs for rDMF dmget

                cmd_xargs = self.config.pipe_cmd_dmget_batch.split()
                debug('running ' + ' '.join(cmd_xargs))
                sys.stdout.flush()
                try:
                    proc = subprocess.Popen(cmd_xargs, bufsize=-1, shell=False,
                                            stdin=subprocess.PIPE)
                except OSError as err:
                    error('failed to start %s: %s' % (cmd_xargs[0],
                                                      err.strerror))
                    return False

                while True:
                    # copy data from batch file to xargs -0
                    # note that self.filelist is never used
                    try:
                        data = f.read(4096)
                    except IOError as err:
                        error('read error %s: %s' % (filename, err.strerror))
                        return False

                    if not data:
                        break

                    proc.stdin.write(data)

                proc.stdin.close()
                proc.wait()
                return proc.returncode == 0

        ret = _do_dmget(self)
        # afterwards, delete the temp file
        self.cleanup()
        return ret

    def cleanup(self):
        # type: () -> None
        '''delete batch file'''

        filename = str(self)
        debug('cleanup: deleting %s' % filename)
        try:
            os.unlink(filename)
        except OSError:
            # silently ignore unlink errors
            pass
        else:
            # try cleanup empty dir
            number_dir = os.path.dirname(filename)
            try:
                os.rmdir(number_dir)
            except OSError:
                # silently ignore error
                # probably directory not empty
                pass
            else:
                # try cleanup empty tmp dir
                tmp_dir = os.path.join(self.path, 'tmp')
                try:
                    os.rmdir(tmp_dir)
                except OSError:
                    # silently ignore error
                    # probably directory not empty
                    pass



def tarred_size(filename):
    # type: (str) -> int
    '''Returns the size of file + tar header
    It is a rough estimate
    '''

    size = 0

    if os.path.isfile(filename) and not os.path.islink(filename):
        try:
            size = os.path.getsize(filename)
        except OSError as err:
            error('%s: %s' % (filename, err.strerror))

    # tar uses blocks
    if size % 1024 > 0:
        n = size / 1024
        size = (n + 1) * 1024

    if len(filename) <= 100:
        size += 512             # plus header
    else:
        size += 3 * 512         # extended header

    return size

# EOB
