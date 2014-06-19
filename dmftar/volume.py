#
#   dmftar volume.py  WJ114
#   Copyright 2014 SURFsara
#

'''implements class Volume'''

import os
import sys
import subprocess

from dmftar.stdio import stdout, warning, error, fatal, debug
from dmftar.checksum import Checksum
from dmftar import lib, env

# constants
CMD_DMGET_BATCH = '/usr/bin/xargs -0 /usr/bin/dmget -n -q'
CMD_DMGET = '/usr/bin/dmget -n -q'
CMD_DMPUT = '/usr/bin/dmput -n'
TEMPFILE = '_dmftar_.tmp.'


class Volume(object):
    '''represents a single volume in an archive'''

    def __init__(self, archive):
        '''initialise instance'''

        self.archive = archive
        self.number = 1

    def __str__(self):
        '''Returns string object: volume filename'''

        if self.number <= 1:
            return os.path.join('%s' % self.archive, '0000',
                                self.archive.name + '.tar')

        return os.path.join('%s' % self.archive,
                            '%04d' % (self.number / 1000),
                            self.archive.name + '.tar-%d' % self.number)

    def init_environ(self):
        '''initialise from environment variables'''

        # TAR_ARCHIVE is path to current volume
        # env.TAR_VOLUME is number of _next_ volume
        # so we take env.TAR_VOLUME - 1

        try:
            tar_volume = os.environ['env.TAR_VOLUME']
        except KeyError:
            fatal('env.TAR_VOLUME is missing from environment')
        debug('env.TAR_VOLUME = %s' % env.TAR_VOLUME)

        try:
            self.number = int(tar_volume) - 1
        except ValueError:
            fatal('invalid value in env.TAR_VOLUME environment variable')

        if self.number < 1:
            fatal('invalid value in env.TAR_VOLUME environment variable')

        debug('volume.number = %d' % self.number)

    def mkdir(self):
        '''make directory where to put this volume'''

        dstdir = os.path.dirname('%s' % self)
        if not os.path.exists(dstdir):
            try:
                os.makedirs(dstdir, 0750)
            except OSError as err:
                error('failed to create dir %s: %s' % (dstdir, err.strerror))
                return False

        return True

    def stage(self):
        '''get files here
        Returns True on success, False on error
        '''

        # prefetch: dmget the _next_ volume (if it exists)
        next_vol = self.archive.volume_bynumber(self.number + 1)
        if next_vol is not None:
            if not next_vol.dmget():
                # Note: should we ignore this error?
                return False

        if not self.verify_chksum():
            return False

        return True

    def store(self):
        '''put files on server
        Returns True on success, False on error
        '''

        if not self.create_index():
            return False

        if not self.create_chksum():
            return False

        if not self.dmput():
            return False

        return True

    def dmget(self):
        '''get files from tape
        Returns True on success, False on error
        '''

        return self._dmputget(CMD_DMGET)

    def dmput(self):
        '''put files to tape
        Returns True on success, False on error
        '''

        return self._dmputget(CMD_DMPUT)

    def _dmputget(self, cmd_putget):
        '''dmput or dmget a volume + index file
        Returns True on success, False on error
        '''

        filename = '%s' % self
        if not os.path.isfile(filename):
            error('no such file: %s' % filename)
            return False

        cmd_arr = cmd_putget.split()
        cmd_arr.append(filename)

        if not os.access(cmd_arr[0], os.X_OK):
            # dmget/dmput command not found
            # pretend it's OK
            debug('%s: command not found' % cmd_arr[0])
            return True

        # the index file too
        filename_idx = filename + '.idx'
        if os.path.isfile(filename_idx):
            cmd_arr.append(filename_idx)

        # NB. the checksum file is too small to be migrated by DMF

        debug('running %s' % ' '.join(cmd_arr))
        try:
            # return code of dmget/dmput is ignored
            subprocess.call(cmd_arr, shell=False)
        except OSError as err:
            error('failed to run %s: %s' % (cmd_arr[0], err.strerror))
            return False

        return True

    def dmget_idx(self):
        '''dmget only the volume index
        This is used by do_list() to prefetch next index file
        '''

        volume_idx = '%s.idx' % self
        if not os.path.isfile(volume_idx):
            error('no such file: %s' % volume_idx)
            return False

        cmd_arr = CMD_DMGET.split()
        cmd_arr.append(volume_idx)

        if not os.access(cmd_arr[0], os.X_OK):
            # dmget/dmput command not found
            # pretend it's OK
            debug('%s: command not found' % cmd_arr[0])
            return True

        debug('running %s' % ' '.join(cmd_arr))
        try:
            # return code of dmget/dmput is ignored
            subprocess.call(cmd_arr, shell=False)
        except OSError as err:
            error('failed to run %s: %s' % (cmd_arr[0], err.strerror))
            return False

        return True

    def cleanup_cache(self):
        '''delete caches'''

        # this is a no-op for local volumes
        pass

    def verify_chksum(self):
        '''verify volume data against .chksum file
        Returns True if OK, or False on error
        '''

        if env.OPT_NO_CHKSUM:
            # skip checksumming because cmd-line option --no-chksum
            return True

        stdout('verifying checksum for volume #%d' % self.number)

        chksum1 = Checksum('%s' % self)
        if not chksum1.load():
            warning('unable to verify checksum: %s' % self)
            return True

        chksum2 = Checksum('%s' % self)
        if not chksum2.calc():
            # error message already printed
            return False

        if chksum1 != chksum2:
            error('checksum failure: %s' % self)
            return False

        return True

    def create_index(self):
        '''create an index file for volume
        Returns True on success, False on error
        '''

        index_file = '%s.idx' % self
        debug('create index: %s' % index_file)
        try:
            f = open(index_file, 'w+b')
        except IOError as err:
            error('failed to write %s: %s' % (index_file, err.strerror))
            return False

        with f:
            stdout('indexing volume #%d' % self.number)

            f_devnull = open(os.devnull, 'w')
            with f_devnull:
                cmd_arr = [env.TAR_BINARY, '-t', '-v', '-f', '%s' % self]
                debug('running ' + ' '.join(cmd_arr))
                sys.stdout.flush()
                try:
                    # redirect output of tar tvf into the index file
                    # redirect stderr to /dev/null; we ignore errors
                    # because tar always prints errors for multi-volumes
                    subprocess.call(cmd_arr, shell=False, stdout=f,
                                    stderr=f_devnull)
                except OSError as err:
                    error('failed to run %s tvf: %s' % (env.TAR_BINARY,
                                                        err.strerror))
                    return False

        return True

    def create_chksum(self):
        '''create a checksum file for volume
        Returns True on success, False on error
        '''

        if env.OPT_NO_CHKSUM:
            # skip checksumming because cmd-line option --no-chksum
            return True

        stdout('checksumming volume #%d' % self.number)

        chksum = Checksum('%s' % self)
        if not chksum.calc():
            # error message already printed
            return False

        if not chksum.save():
            # error message already printed
            return False

        return True

    def update_status(self):
        '''write TAR_xxx variables to status file'''

        debug('writing %s' % self.archive.status_file)
        try:
            f = open(self.archive.status_file, 'w+b')
        except IOError as err:
            fatal('failed to write %s: %s' % (self.archive.status_file,
                                              err.strerror))
        with f:
            f.write('TAR_SUBCOMMAND %s\x00'
                    'TAR_ARCHIVE %s\x00'
                    'TAR_VOLUME %d\x00' % (env.TAR_SUBCOMMAND, '%s' % self,
                                           self.number))
            debug('update_status: TAR_VOLUME = %d' % self.number)

    def read_status(self):
        '''read TAR_xxx variables from status file
        and put them in the environment
        Returns True on success, and False on error
        '''

        debug('reading %s' % self.archive.status_file)
        try:
            f = open(self.archive.status_file, 'rb')
        except IOError:
            error('failed to open: %s' % self.archive.status_file)
            return False

        self.number = -1
        with f:
            for line in lib.read_nul_strings(f):
                if not line:
                    continue

                debug('status line [%s]' % line)
                arr = line.split(' ', 1)
                if len(arr) != 2:
                    # invalid input
                    error('invalid data in status file')
                    return False

                var = arr[0]
                val = arr[1]

#                if var in ('TAR_SUBCOMMAND', 'TAR_ARCHIVE', 'TAR_VOLUME'):
#                    # put it in the environment
#                    os.environ[var] = val
#                else:
#                    error('invalid variable in status file')
#                    return False

                if var == 'TAR_VOLUME':
                    try:
                        self.number = int(val)
                    except ValueError:
                        error('invalid value in status file')
                        return False
                    else:
                        debug('read_status: TAR_VOLUME = %d' % self.number)

        if self.number < 1:
            error('invalid data in status file')
            return False

        return True

# EOB
