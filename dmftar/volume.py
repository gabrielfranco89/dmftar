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
from dmftar import env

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

        return self.archive.volume_filename(self.number)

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

    def dmget_batch(self):
        '''invoke dmget to get a batch of files online
        Returns True on success, False on error
        '''

        # FIXME this should be a method of class Batch

        dmget_binary = CMD_DMGET.split()[0]
        if not os.access(dmget_binary, os.X_OK):
            # dmget: command not found
            # ignore it; this is not a hard error
            debug('%s: command not found' % dmget_binary)
            return True

        # get the batch file
        filename = os.path.join(self.archive.tmpdir,
                                TEMPFILE + '%d' % self.number)
        if not os.path.isfile(filename):
            # no such file
            # pretend it's OK, this is no hard error
            return True

        stdout('dmgetting batch #%d' % self.number)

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
            cmd_xargs = CMD_DMGET_BATCH.split()
            debug('running ' + ' '.join(cmd_xargs))
            sys.stdout.flush()
            try:
                proc = subprocess.Popen(cmd_xargs, shell=False,
                                        stdin=subprocess.PIPE)
            except OSError as err:
                error('failed to start %s: %s' % (cmd_xargs[0], err.strerror))
                return False

            while True:
                data = f.read(4096)
                if not data:
                    break

                proc.stdin.write(data)

            proc.stdin.close()
            proc.wait()

        # afterwards, delete the temp file
        try:
            os.unlink(filename)
        except OSError:
            # silently ignore this error
            pass

        return proc.returncode == 0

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

        try:
            f = open(self.archive.status_file, 'w+b')
        except IOError as err:
            fatal('failed to write %s: %s' % (self.archive.status_file,
                                              err.sterror))
        with f:
            f.write('TAR_SUBCOMMAND %s\x00'
                    'TAR_ARCHIVE %s\x00'
                    'TAR_VOLUME %d\x00' % (env.TAR_SUBCOMMAND, '%s' % self,
                                           self.number))

# EOB
