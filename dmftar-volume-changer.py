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
import re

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

# recognize a volume file
REGEX_VOLUME = r'\.tar(-(\d+))?$'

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

TMPDIR = None
# status file contains name of "last" processed volume
STATUS_FILE = None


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

    def __str__(self):
        '''Returns string object: archive directory'''

        return os.path.join(self.path, self.name + EXTENSION)

    def init_environ(self):
        '''initialise from environment variables'''

        try:
            tar_archive = os.environ['TAR_ARCHIVE']
        except KeyError:
            fatal('TAR_ARCHIVE is missing from environment')
        debug('TAR_ARCHIVE = %s' % tar_archive)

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

        if not self.dmget():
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
        filename = os.path.join(TMPDIR, TEMPFILE + '%d' % self.number)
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


class RemoteVolume(Volume):
    '''represents a remote volume in a remote archive
    RemoteVolume inherits from Volume, and overrides dmget()/dmput()
    so that it copies volume files from and to the remote server
    '''

    def __init__(self, archive):
        '''initialise instance'''

        super(RemoteVolume, self).__init__(archive)

    def dmget(self):
        '''issue remote dmget command and
        copy the file over to local cache
        Returns True on success, False on error
        '''

        # issue remote dmget
        _, ret = remote_cmd('dmget %s' % self)
        if not ret:
            return False

        # copy file to here
        if not self.remote_copy_stage():
            return False

        return True

    def dmput(self):
        '''copy the file over to remote server and
        issue remote dmput command
        Returns True on success, False on error
        '''

        # copy file to server
        if not self.remote_copy_store():
            return False

        # issue remote dmput
        _, ret = remote_cmd('dmput %s' % self)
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
        _, ret = remote_cmd('mkdir ' + dstdir)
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
    if not TAR_SUBCOMMAND in ('-c', '-t', '-x', '-d'):
        error("unknown TAR_SUBCOMMAND '%s'" % TAR_SUBCOMMAND)
        return False

    TAR_ARCHIVE = os.environ['TAR_ARCHIVE']

    try:
        TAR_VOLUME = int(os.environ['TAR_VOLUME'])
    except ValueError:
        error("invalid value for TAR_VOLUME '%s'" % vars['TAR_VOLUME'])
        return False

    try:
        TAR_FD = int(os.environ['TAR_FD'])
    except ValueError:
        error("invalid value for TAR_FD '%s'" % vars['TAR_FD'])
        return False

    # try setting tar binary
    try:
        binary = os.environ['DMFTAR_BINARY']
    except KeyError:
        pass
    else:
        TAR_BINARY = binary

    # try setting debug mode
    try:
        if os.environ['DMFTAR_DEBUG'] in ('1', 'yes', 'on', 'true'):
            OPT_DEBUG = True
    except KeyError:
        pass

    # try setting quiet mode
    try:
        if os.environ['DMFTAR_QUIET'] in ('1', 'yes', 'on', 'true'):
            OPT_QUIET = True
    except KeyError:
        pass

    # try setting no-checksum mode
    try:
        if os.environ['DMFTAR_NO_CHKSUM'] in ('1', 'yes', 'on', 'true'):
            OPT_NO_CHKSUM = True
    except KeyError:
        pass

    # set address of remote server
    if 'DMFTAR_REMOTE' in os.environ:
        REMOTE = os.environ['DMFTAR_REMOTE']
    else:
        REMOTE = None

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


def tell_tar(volume):
    '''tell tar name of next volume
    Returns True on success, False on error
    '''

    # write status of next volume to status file
    update_status(volume)

    if TAR_FD < 0:
        # no running tar, probably dmftar is just using us
        # it's OK
        return True

    if vol is None:
        return False

    stdout('switching to volume #%d' % volume.number)

    # write name to TAR_FD
    # I do it like this because os.write() may return a short write count
    # (which never goes wrong really, but hey)
    try:
        f = os.fdopen(TAR_FD, 'wb')
    except OSError as err:
        error('failed to open TAR_FD %d: %s' % (TAR_FD, err.strerror))
        return False

    with f:
        f.write('%s' % volume)

    return True


def make_names():
    '''make name of tmpdir and statusfile from TAR_ARCHIVE'''

    global TMPDIR, STATUS_FILE

    arr = TAR_ARCHIVE.split(os.sep)
    if not arr:
        error("TAR_ARCHIVE has invalid name '%s'" % TAR_ARCHIVE)
        sys.exit(-1)

    # take off volume name
    _ = arr.pop()

    # we don't need to have the numbered dir
    # but do check that it's there
    numbered_dir = arr.pop()
    try:
        _ = int(numbered_dir)
    except ValueError:
        # it's not a number
        error("TAR_ARCHIVE has invalid name '%s' (no numbered dir found)" %
              TAR_ARCHIVE)
        sys.exit(-1)

    TMPDIR = os.path.join(os.sep.join(arr), 'tmp')
    STATUS_FILE = os.path.join(TMPDIR, 'status')

    debug('TMPDIR = ' + TMPDIR)
    debug('STATUS_FILE = ' + STATUS_FILE)


def update_status(volume):
    '''write TAR_xxx variables to status file'''

    if volume is None:
        fatal('volume is None')

    try:
        f = open(STATUS_FILE, 'w+b')
    except IOError as err:
        fatal('failed to write %s: %s' % (STATUS_FILE, err.sterror))

    with f:
        f.write('TAR_SUBCOMMAND %s\x00'
                'TAR_ARCHIVE %s\x00'
                'TAR_VOLUME %d\x00' % (TAR_SUBCOMMAND, '%s' % volume,
                                       volume.number))


def run_dmget_batch(volnum):
    '''invoke dmget for volume number to get a batch of files online
    Returns exit code
    '''

    if not os.access(CMD_DMGET.split()[0], os.X_OK):
        # dmget: command not found
        return 1

    filename = os.path.join(TMPDIR, TEMPFILE + '%d' % volnum)
    if not os.path.isfile(filename):
        # no such file
        # pretend it's OK, this is no hard error
        return 0

    stdout('dmgetting batch #%d' % volnum)

    # open the batch data file
    try:
        f = open(filename, 'rb')
    except IOError as err:
        error('failed to open %s: %s' % (filename, err.strerror))
        return -1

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
            return -1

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

    return proc.returncode


def run_dmget_volume_bynumber(volnum):
    '''invoke dmget to get a volume file online
    Returns exit code
    '''

    if NUM_VOLUMES > 0 and volnum > NUM_VOLUMES:
        # can't go beyond max. # of volumes
        return True

    volume = volume_bynumber(volnum)
    return run_dmget_volume(volume)


def run_dmget_volume(volume):
    '''invoke dmget to get a volume file online
    Returns True on success, False on error
    '''

    stdout('dmgetting volume #%d' % volume_number(volume))

    if REMOTE is None:
        ret = do_dmputget(CMD_DMGET, volume)
    else:
        # issue remote dmget
        _, ret = remote_cmd('dmget ' + volume)

    return ret


def run_dmput_volume(volume):
    '''invoke dmput to copy volume to tape
    Returns True on success, False on error
    '''

    stdout('dmputting volume #%d' % volume_number(volume))

    if REMOTE is None:
        ret = do_dmputget(CMD_DMPUT, volume)
    else:
        # issue remote dmput
        _, ret = remote_cmd('dmput ' + volume)

    return ret


def do_dmputget(cmd_putget, volume):
    '''dmput or dmget a volume + index file
    Returns True on success, False on error

    Only runs locally (no remote server stuff)
    '''

    if not os.path.isfile(volume):
        # no such file
        # pretend it's OK
        return True

    if not os.path.isfile(volume):
        error('%s: no such file' % volume)
        return False

    cmd_arr = cmd_putget.split()
    cmd_arr.append(volume)

    if not os.access(cmd_arr[0], os.X_OK):
        # dmget/dmput command not found
        # pretend it's OK
        debug('%s: command not found' % cmd_arr[0])
        return True

    # the index file too
    volume_idx = volume + '.idx'
    if os.path.isfile(volume_idx):
        cmd_arr.append(volume_idx)

    debug('running %s' % ' '.join(cmd_arr))
    try:
        # return code of dmget/dmput is ignored
        subprocess.call(cmd_arr, shell=False)
    except OSError as err:
        error('failed to run %s: %s' % (cmd_arr[0], err.strerror))
        return False

    return True


def create_index():
    '''create index file for TAR_ARCHIVE
    Returns True on success, False on error
    '''

    index_file = TAR_ARCHIVE + '.idx'
    try:
        f = open(index_file, 'w+b')
    except IOError as err:
        error('failed to write %s: %s' % (index_file, err.strerror))
        return False

    with f:
        stdout('indexing volume #%d' % volume_number(TAR_ARCHIVE))

        f_devnull = open(os.devnull, 'w')
        with f_devnull:
            cmd_arr = [TAR_BINARY, '-t', '-v', '-f', TAR_ARCHIVE]
            debug('running ' + ' '.join(cmd_arr))
            sys.stdout.flush()
            try:
                # redirect output of tar tvf into the index file
                # redirect stderr to /dev/null; we ignore errors
                # because tar always prints errors for multi-volumes
                subprocess.call(cmd_arr, shell=False, stdout=f,
                                stderr=f_devnull)
            except OSError as err:
                error('failed to run %s tvf: %s' % (TAR_BINARY, err.strerror))
                return False

    return True


def checksum(volume):
    '''make checksum file for volume
    Returns True on success, False on error
    '''

    if OPT_NO_CHKSUM:
        # skip checksumming because cmd-line option --no-chksum
        return True

    stdout('checksumming volume #%d' % volume_number(volume))
    return create_chksum(volume)


def remote_copy_store_files(volume):
    '''store created volume + idx, checksum on server
    Returns True on success, False on error
    '''

    if REMOTE is None:
        # running locally on server
        # it's OK; do not do remote copy
        return True

    filelist = []
    if os.path.isfile(volume):
        filelist.append(volume)

    if os.path.isfile(volume + '.idx'):
        filelist.append(volume + '.idx')

    if os.path.isfile(volume + '.chksum'):
        filelist.append(volume + '.chksum')

    if not filelist:
        debug('remote_copy_store: filelist is empty')
        return True

    destdir, _ = os.path.split(volume)

    # remote mkdir -p
    # because the destination dir has to exist
    if not remote_mkdir(destdir):
        # error message already printed
        return False

    # run remote copy
    if OPT_QUIET:
        opt_q = '-q'
    else:
        opt_q = ''

    cmd_arr = CMD_RCP.replace('$QUIET', opt_q).split()
    cmd_arr.extend(filelist)
    cmd_arr.append(REMOTE + ':' + destdir)
    debug('running ' + ' '.join(cmd_arr))
    sys.stdout.flush()
    ret = subprocess.call(cmd_arr, shell=False)
    if ret != 0:
        # scp will have printed a message about this
        return False

    # (remote) dmput will be issued later

    # on success, cleanup local cache
    cleanup_cache(volume)

    return True


def remote_copy_stage_bynumber(volnum):
    '''stage remote volume + idx, checksum files
    Filenames are constructed from volume number
    Returns True on success, False on error
    '''

    if REMOTE is None:
        # running locally on server
        # it's OK; do not do remote copy
        return True

    if volnum <= 0:
        # main program is still getting head start by dmgetting files
        return True

    volume = volume_bynumber(volnum)

    if TAR_SUBCOMMAND == '-t':
        # list command only stages the index file
        filelist = [volume + '.idx',]
    else:
        filelist = [volume, volume + '.idx']
        if not OPT_NO_CHKSUM:
            filelist.append(volume + '.chksum')

    # stage files into dstdir directory
    dstdir = os.path.dirname(volume)
    if not os.path.exists(dstdir):
        try:
            os.makedirs(dstdir, 0750)
        except OSError as err:
            error('failed to create dir %s: %s' % (dstdir, err.strerror))
            return False

    # run remote copy
    if OPT_QUIET:
        opt_q = '-q'
    else:
        opt_q = ''

    cmd_arr = CMD_RCP.replace('$QUIET', opt_q).split()
    for filename in filelist:
        cmd_arr.append(REMOTE + ':' + filename)
    cmd_arr.append(dstdir)      # copy files to dstdir
    debug('running ' + ' '.join(cmd_arr))
    sys.stdout.flush()
    ret = subprocess.call(cmd_arr, shell=False)
    if ret != 0:
        # scp will have printed a message about this
        debug('remote-copy error code: %d' % ret)
        return False

    return True


def verify_chksum(volume):
    '''verify checksum of volume'''

    if OPT_NO_CHKSUM:
        # skip checksumming because cmd-line option --no-chksum
        return True

    chksum1 = load_chksum(volume)
    if not chksum1:
        warning('%s: unable to verify checksum' % volume)
        return True

    stdout('verifying checksum for volume #%d' % volume_number(volume))

    chksum2 = calc_chksum(volume)
    if not chksum2:
        # error message already printed
        return False

    if chksum1 != chksum2:
        error('%s: checksum failure' % volume)
        return False

    return True


def create_chksum(volume):
    '''create checksum file for volume
    Returns True on success, False on error
    '''

    chksum = calc_chksum(volume)
    if chksum is None:
        # error message already printed
        return False

    checksum_file = volume + '.chksum'
    try:
        f = open(checksum_file, 'w+b')
    except IOError as err:
        error('failed to create %s: %s' % (checksum_file, err.strerror))
        return False

    with f:
        f.write('adler32 ' + chksum + ' ' + volume + '\n')

    return True


def load_chksum(volume):
    '''Returns checksum as string or None on error'''

    filename = volume + '.chksum'
    try:
        f = open(filename, 'rb')
    except IOError as err:
        error('failed to open %s: %s' % (filename, err.strerror))
        return None

    with f:
        line = f.readline()
        if not line:
            return None

        line = line.strip()
        if not line:
            return None

        # line should be "adler32 abcd volume"
        arr = line.split(' ', 2)
        if len(arr) != 3:
            return None

        if arr[2] != volume:
            return None

        if arr[0] != 'adler32':
            # can not handle other types of encryption (yet)
            return None

        chksum = arr[1]

    return chksum


def calc_chksum(filename):
    '''Returns checksum as string for filename,
    or None on error

    Currently implemented with adler32 checksum
    '''

    try:
        f = open(filename, 'rb')
    except IOError as err:
        error('failed to open %s: %s' % (filename, err.strerror))
        return None

    val = 1
    with f:
        while True:
            data = f.read(IOSIZE)
            if not data:
                break

            val = zlib.adler32(data, val) & 0xffffffff

    return '%08x' % val


def cleanup_cache(filename):
    '''delete local cache of file'''

    if REMOTE is None:
        # do not delete volumes!!
        return

    if TAR_SUBCOMMAND == '-d':
        # download files; keep cache
        return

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


def volume_number(volume):
    '''Return number of volume'''

    m = re.search(REGEX_VOLUME, volume)
    if not m:
        error('invalid volume name: %s' % volume)
        sys.exit(-1)

    num_str = m.groups()[1]
    if num_str is None:
        return 1

    try:
        volnum = int(num_str)
    except ValueError:
        # shouldn't happen, regex has pattern \d+
        error('invalid volume number: %s' % volume)
        sys.exit(-1)

    return volnum


def volume_bynumber(volnum):
    '''Return volume name with seq number #volnum'''

    arr = TAR_ARCHIVE.split(os.sep)
    if len(arr) < 3:
        error('invalid volume path: %s' % TAR_ARCHIVE)
        sys.exit(-1)

    name = arr.pop()

    # we don't need to have the numbered dir
    # but do check that it's there
    numbered_dir = arr.pop()
    try:
        _ = int(numbered_dir)
    except ValueError:
        # it's not a number
        error("TAR_ARCHIVE has invalid name '%s' (no numbered dir found)" %
              TAR_ARCHIVE)
        sys.exit(-1)

    arr.append('%04d' % (volnum / 1000))

    # note: volume must end with .tar or .tar-#
    try:
        archive, _ = name.rsplit('.tar')
    except ValueError:
        error('invalid volume name: %s' % TAR_ARCHIVE)
        sys.exit(-1)

    if volnum <= 1:
        arr.append(archive + '.tar')
    else:
        arr.append(archive + '.tar-%d' % volnum)

    return os.sep.join(arr)


def make_cmd_arr(cmd, symbols):
    '''make array with command + arguments for subprocess calls
    Symbols is a dict like: symbols[var] => value
    Substitutes value in place of variable
    Returns the array
    '''

    # subst symbol in command line
    # it's done this way to prevent probs with spaces in filenames
    cmd_arr = []
    for part in cmd.split():
        for symbol in symbols:
            if symbol in part:
                part = part.replace(symbol, symbols[symbol])

        if not part:
            continue

        cmd_arr.append(part)

    return cmd_arr


def remote_mkdir(dirname):
    '''make directory on remote server
    Return True on success, False on failure
    '''

    _, ret = remote_cmd('mkdir ' + dirname)
    return ret


def remote_cmd(cmd):
    '''issue a remote command
    The command is handled by dmftar-server

    Returns pair: output, ok_boolean
    '''

    if REMOTE is None:
        # there is no remote involved;
        # it's OK
        return '', True

    cmd_arr = CMD_RSH.split()
    cmd_arr.append(REMOTE)
    cmd_arr.append(CMD_REMOTE_SERVER)
    if OPT_DEBUG:
        cmd_arr.append('--debug')

    debug('running ' + ' '.join(cmd_arr))
    sys.stdout.flush()
    try:
        proc = subprocess.Popen(cmd_arr, shell=False, stdin=subprocess.PIPE,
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

    debug('remote cmd = ' + input_str)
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
        error('invalid server response')
        return None, False

    if proc.returncode != 0:
        # error message will have been printed
        return output, False

    return output, True



if __name__ == '__main__':
    if not get_vars():
        sys.exit(-1)

    # make dirname, volume name from vars
    make_names()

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
            sys.exit(-1)

    elif TAR_SUBCOMMAND in ('-t', '-x', '-d'):
        # already dmget the next volume
        # it's running ahead of tar
        vol = arch.volume_bynumber(TAR_VOLUME + 1)
        if not vol is None:
            vol.dmget()

        # get volume
        vol = arch.volume_bynumber(TAR_VOLUME)
        if vol is not None:
            if not vol.stage():
                sys.exit(-1)

        # on success, cleanup local cache
        vol = arch.volume_bynumber(TAR_VOLUME - 1)
        if not vol is None:
            vol.cleanup_cache()

    # tell 'tar' name of next volume
    vol = arch.volume_bynumber(TAR_VOLUME)
    if not tell_tar(vol):
        sys.exit(-1)

    # exit code 0

# EOB
