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
import subprocess
import urllib
import zlib

# constants
PROG = 'volume-changer'
EXTENSION = '.archived'
EXTENSION_LEN = len(EXTENSION)
TEMPFILE = '_dmftar_.tmp.'
CMD_DMGET_BATCH = '/usr/bin/xargs -0 /usr/bin/dmget -n -q'
CMD_DMGET = '/usr/bin/dmget -n -q'
CMD_DMPUT = '/usr/bin/dmput -n'

# remote copy: stage / store
REMOTE = None
# TODO pass option -q to scp
CMD_RCP = ('/usr/bin/scp -c arcfour -o ConnectTimeout=10 '
           '-o BatchMode=yes -p $QUIET --')
CMD_RSH = ('/usr/bin/ssh -c arcfour -o ConnectTimeout=10 '
           '-o BatchMode=yes -q --')
CMD_REMOTE_SERVER = 'src/python/dmftar/dmftar-server.py'
SERVER_IDENT = 'dmftar-server'

# Note: This must be a GNU tar command
TAR_BINARY = 'tar'

# const list of relevant TAR_xxx environment vars
VARS = ('TAR_SUBCOMMAND', 'TAR_ARCHIVE', 'TAR_VOLUME', 'TAR_FD')

# for checksumming
IOSIZE = 4 * 1024 * 1024

OPT_DEBUG = False
OPT_QUIET = False
OPT_NO_CHKSUM = False
NUM_VOLUMES = 0

# passed as environment vars by GNU 'tar'
TAR_SUBCOMMAND = None
TAR_ARCHIVE = None
TAR_VOLUME = -1
TAR_FD = -1


class Checksum(object):
    '''represents a checksum of a file
    Current implementation is adler32
    '''

    def __init__(self, filename):
        '''initialise object'''

        self.type = 'adler32'
        self.sum = None
        self.filename = filename

    def __str__(self):
        '''Returns string object'''

        return '%s %s %s' % (self.type, self.sum, self.filename)

    def __eq__(self, other):
        '''Returns True if checksums match'''

        if type(self) is type(other):
            if self.sum == other.sum and self.type == other.type:
                debug('checksums match')
                return True

        debug('checksums do not match')
        return False

    def __ne__(self, other):
        '''Returns True if checksums do not match'''

        return not self.__eq__(other)

    def calc(self):
        '''Calculate checksum of file data
        Returns True on success, or False on error
        '''

        debug('checksumming %s' % self.filename)
        self.sum = None
        try:
            f = open(self.filename, 'rb')
        except IOError as err:
            error('failed to open %s: %s' % (self.filename, err.strerror))
            return False

        val = 1
        with f:
            while True:
                data = f.read(IOSIZE)
                if not data:
                    break

                val = zlib.adler32(data, val) & 0xffffffff

        self.sum = '%08x' % val
        return True

    def load(self):
        '''load checksum file
        Returns True on success, or False on error
        '''

        checksum_file = self.filename + '.chksum'
        debug('loading checksum from %s' % checksum_file)

        try:
            f = open(checksum_file, 'rb')
        except IOError as err:
            error('failed to open %s: %s' % (checksum_file, err.strerror))
            return False

        with f:
            line = f.readline()
            if not line:
                error('no data in checksum file: %s' % checksum_file)
                return False

            line = line.strip()
            if not line:
                error('invalid checksum file format: %s' % checksum_file)
                return False

            # line should be "adler32 abcd volume"
            arr = line.split(' ', 2)
            if len(arr) != 3:
                error('invalid checksum file format: %s' % checksum_file)
                return False

            if arr[2] != self.filename:
                error('wrong filename in checksum file: %s' % checksum_file)
                return False

            if arr[0] != 'adler32':
                # can not handle other types of encryption (yet)
                error('unsupported checksum type: %s' % arr[0])
                return False

            self.type = arr[0]
            self.sum = arr[1]

        return True

    def save(self):
        '''save checksum file
        Returns True on success, or False on error
        '''

        checksum_file = self.filename + '.chksum'
        debug('saving checksum as %s' % checksum_file)

        if self.sum is None:
            error('checksum is None, not saving it')
            return False

        try:
            f = open(checksum_file, 'w+b')
        except IOError as err:
            error('failed to create %s: %s' % (checksum_file, err.strerror))
            return False

        with f:
            f.write('%s\n' % self)

        return True


class Archive(object):
    '''represents an archive'''

    def __init__(self):
        '''initialise instance'''

        self.name = 'x'
        self.path = ''
        self.num_volumes = 0
        self.remote = None
        self.tmpdir = None
        self.status_file = None

    def __str__(self):
        '''Returns string object: archive directory'''

        return os.path.join(self.path, self.name + EXTENSION)

    def init_environ(self):
        '''initialise from environment variables'''

        try:
            tar_archive = os.environ['TAR_ARCHIVE']
        except KeyError:
            fatal('TAR_ARCHIVE is missing from environment')
#        debug('TAR_ARCHIVE = %s' % tar_archive)

        # go get 'name' part from TAR_ARCHIVE
        arr = tar_archive.split(os.sep)
        if len(arr) < 3:
            fatal('invalid path in TAR_ARCHIVE environment variable')

        # discard last filename
        _ = arr.pop()

        # we don't need the numbered dir path component,
        # but check that it's there
        numbered_dir = arr.pop()
        try:
            _ = int(numbered_dir)
        except ValueError:
            fatal('invalid path in TAR_ARCHIVE environment variable')

        # set tmpdir
        self.tmpdir = os.path.join(os.sep.join(arr), 'tmp')
        debug('archive.tmpdir = %s' % self.tmpdir)

        # set status_file filename
        self.status_file = os.path.join(self.tmpdir, 'status')
        debug('archive.status_file = %s' % self.status_file)

        # get the archive name
        name = arr.pop(0)
        if len(name) <= EXTENSION_LEN:
            fatal('invalid path in TAR_ARCHIVE environment variable')
        self.name = name[:-EXTENSION_LEN]
        debug('archive.name = %s' % self.name)

        # any leading part left => archive path
        if len(arr) > 0:
            self.path = os.sep.join(arr)
        else:
            self.path = ''
        debug('archive.path = %s' % self.path)

        # set number of volumes (if available)
        if 'DMFTAR_NUMVOLS' in os.environ:
            try:
                self.num_volumes = int(os.environ['DMFTAR_NUMVOLS'])
            except ValueError:
                fatal("invalid value for DMFTAR_NUMVOLS: '%s'" %
                      os.environ['DMFTAR_NUMVOLS'])
        else:
            self.num_volumes = 0
        debug('archive.num_volumes = %d' % self.num_volumes)

        # set remote
        if 'DMFTAR_REMOTE' in os.environ:
            self.remote = os.environ['DMFTAR_REMOTE']
        else:
            self.remote = None
        debug('archive.remote = %s' % self.remote)

    def mkdir(self):
        '''make archive directory'''

        dstdir = '%s' % self
        if not os.path.exists(dstdir):
            try:
                os.makedirs(dstdir, 0750)
            except OSError as err:
                error('failed to create dir %s: %s' % (dstdir, err.strerror))
                return False

        return True

    def volume_bynumber(self, num, local=False):
        '''Returns Volume object, with given seq number
        or Returns RemoteVolume object when REMOTE is set
        '''

        if TAR_SUBCOMMAND != '-c':
            # when not creating a new archive, disallow erroneous
            # volume numbers
            if num <= 0:
                return None

            if num > self.num_volumes:
                return None

        if local or self.remote is None:
            v = Volume(self)
        else:
            v = RemoteVolume(self)

        v.number = num
        return v

    def volume_filename(self, num):
        '''Returns filename for volume with seq number'''

        # make path with a numbered subdirectory
        if num <= 1:
            return os.path.join('%s' % self, '0000', self.name + '.tar')

        return os.path.join('%s' % self, '%04d' % (num / 1000),
                            self.name + '.tar-%d' % num)

    def remote_cmd(self, cmd):
        '''issue a remote command
        The command is handled by dmftar-server

        Returns pair: output, ok_boolean
        '''

        debug('issue remote cmd: ' + cmd)
        if self.remote is None:
            fatal('Archive.remote is None')

        cmd_arr = CMD_RSH.split()
        cmd_arr.append(self.remote)
        cmd_arr.append(CMD_REMOTE_SERVER)
        if OPT_DEBUG:
            cmd_arr.append('--debug')

        debug('running ' + ' '.join(cmd_arr))
        sys.stdout.flush()
        try:
            proc = subprocess.Popen(cmd_arr, shell=False,
                                    stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE)
        except OSError as err:
            error('failed to run %s: %s' % (cmd_arr[0], err.strerror))
            return None, False

        # URI encode the command argument (if any)
        arr = cmd.split(' ', 1)
        if len(arr) > 1:
            input_str = arr[0] + ' ' + urllib.quote(arr[1])
        else:
            input_str = arr[0]

        debug('URI encoded remote cmd = ' + input_str)
        output, _ = proc.communicate(input_str)

        # server greeted us with a line; strip it
        arr = output.split('\n', 1)
        if len(arr) == 1:
            greeting = arr[0]
            output = ''
        else:
            greeting = arr[0]
            output = arr[1]

        # greeting must be "dmftar-server <version>"
        arr = greeting.split(' ', 1)
        if arr[0] != SERVER_IDENT:
            debug('server responded: ' + greeting)
            error('invalid server response')
            return None, False

        if proc.returncode != 0:
            # error message will have been printed
            return output, False

        return output, True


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
        # TAR_VOLUME is number of _next_ volume
        # so we take TAR_VOLUME - 1

        try:
            tar_volume = os.environ['TAR_VOLUME']
        except KeyError:
            fatal('TAR_VOLUME is missing from environment')
        debug('TAR_VOLUME = %s' % TAR_VOLUME)

        try:
            self.number = int(tar_volume) - 1
        except ValueError:
            fatal('invalid value in TAR_VOLUME environment variable')

        if self.number < 1:
            fatal('invalid value in TAR_VOLUME environment variable')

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

        if OPT_NO_CHKSUM:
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
                cmd_arr = [TAR_BINARY, '-t', '-v', '-f', '%s' % self]
                debug('running ' + ' '.join(cmd_arr))
                sys.stdout.flush()
                try:
                    # redirect output of tar tvf into the index file
                    # redirect stderr to /dev/null; we ignore errors
                    # because tar always prints errors for multi-volumes
                    subprocess.call(cmd_arr, shell=False, stdout=f,
                                    stderr=f_devnull)
                except OSError as err:
                    error('failed to run %s tvf: %s' % (TAR_BINARY,
                                                        err.strerror))
                    return False

        return True

    def create_chksum(self):
        '''create a checksum file for volume
        Returns True on success, False on error
        '''

        if OPT_NO_CHKSUM:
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
                    'TAR_VOLUME %d\x00' % (TAR_SUBCOMMAND, '%s' % self,
                                           self.number))


class RemoteVolume(Volume):
    '''represents a remote volume in a remote archive
    RemoteVolume inherits from Volume, and overrides stage()/store()
    so that it copies volume files from and to the remote server
    '''

    def __init__(self, archive):
        '''initialise instance'''

        super(RemoteVolume, self).__init__(archive)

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

        # copy file to here
        if not self.remote_copy_stage():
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

        # copy files to server
        if not self.remote_copy_store():
            return False

        # issue remote dmput
        if not self.dmput():
            return False

        return True

    def dmget(self):
        '''issue remote dmget command and
        copy the file over to local cache
        Returns True on success, False on error
        '''

        # issue remote dmget
        _, ret = self.archive.remote_cmd('dmget %s' % self)
        if not ret:
            return False

        return True

    def dmput(self):
        '''copy the file over to remote server and
        issue remote dmput command
        Returns True on success, False on error
        '''

        # issue remote dmput
        _, ret = self.archive.remote_cmd('dmput %s' % self)
        return ret

    def remote_copy_stage(self):
        '''run remote-copy-cmd to copy remote files to here
        Returns True on success, False on error
        '''

        filename = '%s' % self

        if TAR_SUBCOMMAND == '-t':
            # list command only stages the index file
            filelist = [filename + '.idx',]
        else:
            filelist = [filename, filename + '.idx']
            if not OPT_NO_CHKSUM:
                filelist.append(filename + '.chksum')

        # make sure directory exists
        if not self.mkdir():
            return False

        # make command array
        if OPT_QUIET:
            opt_q = '-q'
        else:
            opt_q = ''

        cmd_arr = CMD_RCP.replace('$QUIET', opt_q).split()
        for filename in filelist:
            cmd_arr.append(self.archive.remote + ':' + filename)

        dstdir = os.path.dirname('%s' % self)
        cmd_arr.append(dstdir)      # copy files to dstdir
        debug('running ' + ' '.join(cmd_arr))
        sys.stdout.flush()
        # run remote copy
        ret = subprocess.call(cmd_arr, shell=False)
        if ret != 0:
            # scp will have printed a message about this
            debug('remote-copy error code: %d' % ret)
            return False

        return True

    def remote_copy_store(self):
        '''copy volume, index, and checksum files to remote server
        Returns True on success, False on error
        '''

        filename = '%s' % self
        filelist = []
        if os.path.isfile(filename):
            filelist.append(filename)

        if os.path.isfile(filename + '.idx'):
            filelist.append(filename + '.idx')

        if os.path.isfile(filename + '.chksum'):
            filelist.append(filename + '.chksum')

        if not filelist:
            debug('Volume.remote_copy_store(): filelist is empty')
            error('%s: no such file' % filename)
            return False

        dstdir = os.path.dirname(filename)
        # remote mkdir -p
        # because the destination dir has to exist
        _, ret = self.archive.remote_cmd('mkdir ' + dstdir)
        if not ret:
            # error message already printed
            return False

        # run remote copy
        if OPT_QUIET:
            opt_q = '-q'
        else:
            opt_q = ''

        cmd_arr = CMD_RCP.replace('$QUIET', opt_q).split()
        cmd_arr.extend(filelist)
        cmd_arr.append(REMOTE + ':' + dstdir)
        debug('running ' + ' '.join(cmd_arr))
        sys.stdout.flush()
        ret = subprocess.call(cmd_arr, shell=False)
        if ret != 0:
            # scp will have printed a message about this
            return False

        # remote dmput will be issued later

        # on success, cleanup local cache
        self.cleanup_cache()
        return True

    def cleanup_cache(self):
        '''delete local cache'''

        if TAR_SUBCOMMAND == '-d':
            # download files; keep cache
            return

        filename = '%s' % self
        debug('cleanup cache: deleting %s' % filename)
        try:
            os.unlink(filename)
        except OSError:
            # silently ignore any errors
            pass
        else:
            # try cleanup directory
            try:
                os.rmdir(os.path.dirname(filename))
            except OSError:
                # silently ignore if dir can't be removed now
                pass


def stdout(msg):
    '''print message, if not quiet'''

    if not OPT_QUIET:
        print msg


def stderr(msg):
    '''print message to stderr'''

    sys.stdout.flush()
    sys.stderr.write(msg + '\n')
    sys.stderr.flush()


def warning(msg):
    '''print warning message'''

    if not OPT_QUIET:
        stderr('warning: ' + msg)


def error(msg):
    '''print error message'''

    stderr(PROG + ': error: ' + msg)


def fatal(msg):
    '''print fatal error message and exit'''

    stderr('\n\n' + PROG + ': fatal: ' + msg + '\n')
    sys.exit(-1)


def debug(msg):
    '''print debug message'''

    if OPT_DEBUG:
        stderr('TD ' + PROG + ': ' + msg)


def get_vars():
    '''get relevant TAR_xxx environment variables
    Returns True on success, False on error
    '''

    global TAR_SUBCOMMAND, TAR_ARCHIVE, TAR_VOLUME, TAR_FD
    global TAR_BINARY, OPT_DEBUG, OPT_QUIET, OPT_NO_CHKSUM
    global REMOTE, NUM_VOLUMES

    # try setting debug mode
    # This is done first so that debug() will work ...!!
    try:
        if os.environ['DMFTAR_DEBUG'] in ('1', 'yes', 'on', 'true'):
            OPT_DEBUG = True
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

    TAR_SUBCOMMAND = os.environ['TAR_SUBCOMMAND']
    debug('TAR_SUBCOMMAND = %s' % TAR_SUBCOMMAND)
    if not TAR_SUBCOMMAND in ('-c', '-t', '-x', '-d'):
        error("unknown TAR_SUBCOMMAND '%s'" % TAR_SUBCOMMAND)
        return False

    TAR_ARCHIVE = os.environ['TAR_ARCHIVE']
    debug('TAR_ARCHIVE = %s' % TAR_ARCHIVE)

    try:
        TAR_VOLUME = int(os.environ['TAR_VOLUME'])
    except ValueError:
        error("invalid value for TAR_VOLUME '%s'" % vars['TAR_VOLUME'])
        return False
    debug('TAR_VOLUME = %d' % TAR_VOLUME)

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
        TAR_BINARY = binary
        debug('TAR_BINARY = %s' % TAR_BINARY)

    # try setting quiet mode
    try:
        if os.environ['DMFTAR_QUIET'] in ('1', 'yes', 'on', 'true'):
            OPT_QUIET = True
    except KeyError:
        pass
    else:
        debug('DMFTAR_QUIET = %s' % os.environ['DMFTAR_QUIET'])

    # try setting no-checksum mode
    try:
        if os.environ['DMFTAR_NO_CHKSUM'] in ('1', 'yes', 'on', 'true'):
            OPT_NO_CHKSUM = True
    except KeyError:
        pass
    else:
        debug('DMFTAR_NO_CHKSUM = %s' % os.environ['DMFTAR_NO_CHKSUM'])

    # set address of remote server
    if 'DMFTAR_REMOTE' in os.environ:
        REMOTE = os.environ['DMFTAR_REMOTE']
    else:
        REMOTE = None
    debug('REMOTE = %s' % REMOTE)

    # max number of volumes
    if 'DMFTAR_NUMVOLS' in os.environ:
        try:
            NUM_VOLUMES = int(os.environ['DMFTAR_NUMVOLS'])
        except ValueError:
            error("invalid value for DMFTAR_NUMVOLS: '%s'" %
                  os.environ['DMFTAR_NUMVOLS'])
            return False

    debug('NUM_VOLUMES = %d' % NUM_VOLUMES)
    return True


def tell_tar(vol):
    '''tell tar name of next volume
    Returns True on success, False on error
    '''

    if vol is None:
        # this is not an error;
        # can happen at the end of a run, no more volumes
        return True

    # write status of next volume to status file
    vol.update_status()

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

    # if creating an archive ...
    if TAR_SUBCOMMAND == '-c':
        # note that the TAR_VOLUME number is always 1 ahead
        vol = arch.volume_bynumber(TAR_VOLUME - 1)
        if vol is None:
            fatal('invalid volume seq number: %d' % (TAR_VOLUME - 1))

        # dmget the next batch of files
        next_vol = arch.volume_bynumber(TAR_VOLUME)
        if next_vol is None:
            fatal('invalid volume seq number: %d' % TAR_VOLUME)
        next_vol.dmget_batch()

        # store files
        if not vol.store():
            return False

    elif TAR_SUBCOMMAND in ('-t', '-x', '-d'):
        # get volume
        vol = arch.volume_bynumber(TAR_VOLUME)
        if vol is not None:
            if not vol.stage():
                return False

        # on success, cleanup local cache
        vol = arch.volume_bynumber(TAR_VOLUME - 1)
        if vol is not None:
            vol.cleanup_cache()

    else:
        fatal('invalid TAR_SUBCOMMAND: %s' % TAR_SUBCOMMAND)

    # tell 'tar' name of next volume
    vol = arch.volume_bynumber(TAR_VOLUME)
    if not tell_tar(vol):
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
