#! /usr/bin/env python
#
#   dmftar.py   WJ114
#   Copyright 2014 SURFsara
#
#   create:
#   - create batches of filelists per volume in temp files
#   - invoke tar --multivolume -F volume-changer-script
#   - volume-changer issues dmget filelist (for next volume)
#   - volume-changer creates index file, checksum file
#   - volume-changer issues dmput previously created volume
#
#   list|extract:
#   - invoke tar --multivolume -F volume-changer-script
#   - volume-changer issues dmget next volume
#
#
#   * Some code is duplicated between dmftar and dmftar-volume-changer
#     This could be improved upon, but would result in having to
#     break the code up into many modules
#

'''tar directories on DMF dmapi filesystem
It uses GNU tar and its multiple-volumes feature
'''

import os
import sys
import getopt
import subprocess
import urllib
import glob
import re

# constants
EXTENSION = '.archived'
EXTENSION_LEN = len(EXTENSION)
TEMPFILE = '_dmftar_.tmp.'
CMD_FIND = '/usr/bin/find $SRCDIR -print0'
CMD_DMGET_BATCH = '/usr/bin/xargs -0 /usr/bin/dmget -n -q'
CMD_DMGET = '/usr/bin/dmget -n -q'
CMD_TAR_CREATE = ('$TAR_BINARY -c $VERBOSE -f $ARCHIVE '
                  '-M -L $TAPELEN -F $VOLUME_CHANGER '
                  '$TAR_OPTIONS $SRCDIR')
CMD_TAR_LIST = ('$TAR_BINARY -t $VERBOSE -f $ARCHIVE '
                '-M -F $VOLUME_CHANGER $TAR_OPTIONS')
CMD_TAR_EXTRACT = ('$TAR_BINARY -x $VERBOSE -f $ARCHIVE '
                   '-M -F $VOLUME_CHANGER $TAR_OPTIONS')

REMOTE = None
CMD_RSH = ('/usr/bin/ssh -c arcfour -o ConnectTimeout=10 '
           '-o BatchMode=yes -q --')
CMD_REMOTE_SERVER = 'src/python/dmftar/dmftar-server.py'
SERVER_IDENT = 'dmftar-server'
RSH_TEST_MSG = 'remote shell test'
CMD_RSH_TEST = 'echo ' + RSH_TEST_MSG

# recognize a volume file
REGEX_VOLUME = r'\.tar(-(\d+))?$'

# Note: This must be a GNU tar command
DEFAULT_TAR_BINARY = 'tar'
TAR_BINARY = DEFAULT_TAR_BINARY
VOLUME_CHANGER = 'dmftar-volume-changer.py'

# constants for bytesize functions
SUFFIX_SI = 1
SUFFIX_BINARY = 2

SUFFIX_TABLE = {
    # Note: keys are all uppercase (or parse_bytesize() won't find them)
    # SI suffix
    'B': 1,
    'K': 1000,
    'M': 1000**2,
    'G': 1000**3,
    'T': 1000**4,
    'P': 1000**5,
    'E': 1000**6,
    'Z': 1000**7,
    'Y': 1000**8,

    # binairy
    'KI': 1024,
    'MI': 1024**2,
    'GI': 1024**3,
    'TI': 1024**4,
    'PI': 1024**5,
    'EI': 1024**6,
    'ZI': 1024**7,
    'YI': 1024**8
}

# this list is needed because dict.keys() has no correct order
SUFFIX_LIST = ('B', 'k', 'M', 'G', 'T', 'P', 'E', 'Z', 'Y')

KB = 1000
MB = 1000 * KB
GB = 1000 * MB
# default volume size
DEFAULT_VOLUME_SIZE = 10 * GB
VOLUME_SIZE = DEFAULT_VOLUME_SIZE

# command-line options
TAR_SUBCOMMAND = None
OPT_VERBOSE = False
OPT_QUIET = False
OPT_DEBUG = False
TAR_OPTIONS = ''

SRCDIR = None
DSTDIR = None
TMPDIR = None


def stdout(msg):
    '''print message, if not quiet'''

    if not OPT_QUIET:
        print msg


def error(msg):
    '''print error message'''

    sys.stdout.flush()
    sys.stderr.write('error: ' + msg + '\n')
    sys.stderr.flush()


def debug(msg):
    '''print debug message'''

    if OPT_DEBUG:
        print 'TD', msg


class Batch(object):
    '''represents a list of files for a volume,
    that are to be read from tape with dmget'''

    TAR_HEADER_SIZE = 512

    def __init__(self):
        self.volnum = 0
        self.size = Batch.TAR_HEADER_SIZE
        self.filelist = []

    def add(self, filename):
        '''add filename to filelist, splitting the volume as appropriate
        Returns True on success, False on error
        '''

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
        while self.size > VOLUME_SIZE:
            if not self.sync():
                return False

            # remaining size
            size = self.size - VOLUME_SIZE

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
            self.filelist = []

            if os.path.isfile(filename):
                self.filelist.append(filename)

        return True

    def sync(self):
        '''write filelist to (temp) file
        Returns True on success, False on error
        '''

        debug('batch: volume #%d' % self.volnum)

        filename = os.path.join(TMPDIR, TEMPFILE + '%d' % self.volnum)
        try:
            f = open(filename, 'w+b')
        except OSError as err:
            error('failed to write %s: %s' % (filename, err.strerror))
            return False

        with f:
            for line in self.filelist:
                # write nul-terminated filenames to file
                f.write(line + '\x00')

        return True


def tarred_size(filename):
    '''returns the size of file + tar header'''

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


def read_nul_strings(f):
    '''yields nul terminated strings, read from input file f'''

    buf = ''
    while True:
        data = f.read(4096)
        if not data:
            break

        buf += data
        lines = buf.split('\x00')

        # take off last part, and keep it around
        buf = lines.pop()

        for line in lines:
            yield line

    yield buf


def make_dirs():
    '''make destination and temp dirs
    Returns True on success, False on error
    '''

    if REMOTE is None and not os.path.isdir(SRCDIR):
        error('%s: no such directory' % SRCDIR)
        return False

    if TAR_SUBCOMMAND == '-c':
        if os.path.exists(DSTDIR):
            error('%s: already exists' % DSTDIR)
            return False

    # make dest dir
    if TAR_SUBCOMMAND != '-t' and not os.path.exists(DSTDIR):
        try:
            os.mkdir(DSTDIR, 0750)
        except OSError as err:
            error('failed to create dir %s: %s' % (TMPDIR, err.strerror))
            return False

    # make temp dir
    if not os.path.exists(TMPDIR):
        try:
            os.makedirs(TMPDIR, 0750)
        except OSError as err:
            error('failed to create dir %s: %s' % (TMPDIR, err.strerror))
            return False

    return True


def prepare_work():
    '''make file lists; these are needed for dmget to work
    in a reasonably efficient way
    Returns True on success, False on error
    '''

    stdout('analyzing fileset')
    # exec find -print0
    cmd_arr = make_cmd_arr(CMD_FIND, {'$SRCDIR': SRCDIR})
    debug('running ' + ' '.join(cmd_arr))
    sys.stdout.flush()
    try:
        # FIXME can't catch errors from `find` like this
        f = subprocess.Popen(cmd_arr, shell=False, bufsize=4096,
                             stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT).stdout
    except OSError as err:
        error('failed to run command: %s: %s' % (cmd_arr[0], err.strerror))
        return False

    with f:
        batch = Batch()

        # read nul-terminated filenames
        # add them to this batch
        # sync the batch to disk (temp file)

        for filename in read_nul_strings(f):
            if not filename:
                continue

            if not batch.add(filename):
                return False

        if not batch.sync():
            return False

    return True


def run_tar_create():
    '''invoke tar to create an archive
    Returns exit code
    '''

    if REMOTE is None:
        stdout('tarring %s to %s' % (SRCDIR, DSTDIR))
    else:
        stdout('tarring %s to %s:%s' % (SRCDIR, REMOTE, DSTDIR))

    # make dest dir for first volume
    dstdir = os.path.join(DSTDIR, '0000')
    try:
        os.mkdir(dstdir, 0750)
    except OSError as err:
        error('failed to create directory %s: %s' % (dstdir, err.strerror))
        return -1

    # make remote dir for first volume
    if not remote_mkdir(dstdir):
        # error message should have been printed by now ...
        return -1

    # make name of the archive
    archive = os.path.join(dstdir, SRCDIR + '.tar')

    write_statusfile(archive)

    verbose = ''
    if OPT_VERBOSE:
        verbose = '-v'

    # tar expects tape-length in KiB
    tape_length = VOLUME_SIZE / 1024
    if tape_length <= 0:
        tape_length = 1

    cmd_arr = make_cmd_arr(CMD_TAR_CREATE,
                           {'$TAR_BINARY': TAR_BINARY,
                            '$VERBOSE': verbose,
                            '$ARCHIVE': archive,
                            '$TAR_OPTIONS': TAR_OPTIONS,
                            '$TAPELEN': '%d' % tape_length,
                            '$VOLUME_CHANGER': VOLUME_CHANGER,
                            '$SRCDIR': SRCDIR})
    debug('running ' + ' '.join(cmd_arr))
    sys.stdout.flush()
    return subprocess.call(cmd_arr, shell=False)


def run_tar_list():
    '''invoke tar to list an archive
    Returns exit code
    '''

    stdout('listing ' + SRCDIR)

    # make name of first volume
    archive = os.path.join(SRCDIR, '0000', DSTDIR + '.tar')

    write_statusfile(archive)

    verbose = ''
    if OPT_VERBOSE:
        verbose = '-v'

    cmd_arr = make_cmd_arr(CMD_TAR_LIST,
                           {'$TAR_BINARY': TAR_BINARY,
                            '$VERBOSE': verbose,
                            '$ARCHIVE': archive,
                            '$TAR_OPTIONS': TAR_OPTIONS,
                            '$VOLUME_CHANGER': VOLUME_CHANGER})
    debug('running ' + ' '.join(cmd_arr))
    sys.stdout.flush()
    return subprocess.call(cmd_arr, shell=False)


def run_tar_extract():
    '''invoke tar to extract an archive
    Returns exit code
    '''

    # this function is almost the same as run_tar_list()

    stdout('extracting ' + SRCDIR)

    # make name of first volume
    archive = os.path.join(SRCDIR, '0000', DSTDIR + '.tar')

    write_statusfile(archive)

    verbose = ''
    if OPT_VERBOSE:
        verbose = '-v'

    cmd_arr = make_cmd_arr(CMD_TAR_EXTRACT,
                           {'$TAR_BINARY': TAR_BINARY,
                            '$VERBOSE': verbose,
                            '$ARCHIVE': archive,
                            '$TAR_OPTIONS': TAR_OPTIONS,
                            '$VOLUME_CHANGER': VOLUME_CHANGER})
    debug('running ' + ' '.join(cmd_arr))
    sys.stdout.flush()
    return subprocess.call(cmd_arr, shell=False)


def write_statusfile(archive):
    '''write TAR_xxx variables to status file
    This file is later used at the end of the run
    to find out what the final volume is

    Returns True on success, False on error
    '''

    status_file = os.path.join(TMPDIR, 'status')
    try:
        f = open(status_file, 'w+b')
    except IOError as err:
        error('failed to write %s: %s' % (status_file, err.sterror))
        return False

    with f:
        f.write('TAR_SUBCOMMAND %s\x00'
                'TAR_ARCHIVE %s\x00'
                'TAR_VOLUME 0\x00' % (TAR_SUBCOMMAND, archive))

    return True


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


def count_volumes():
    '''get number of volumes
    Returns number of volumes, or -1 on error
    '''

    if REMOTE is None:
        num_volumes = local_count(SRCDIR)
        if num_volumes == -1:
            return -1

    else:
        # find out how many volumes there are
        output, ret = remote_cmd('count ' + SRCDIR)
        if not ret:
            # error message should already have been printed
            return -1

        try:
            num_volumes = int(output)
        except ValueError:
            error("got invalid value from server: '%s'" % output.strip())
            return -1

        debug('num_volumes = %d' % num_volumes)

        if num_volumes <= 0:
            error('invalid number of volumes: %d' % num_volumes)
            return -1

    # put into environment for volume-changer
    os.environ['DMFTAR_NUMVOLS'] = '%d' % num_volumes

    return num_volumes


def local_count(archive):
    '''duplicated from server code'''

    if not os.path.isdir(archive):
        error('%s: no such directory' % archive)
        return -1

    if not os.path.isdir(os.path.join(archive, '0000')):
        error('%s: not an archive directory' % archive)
        return -1

    # we don't use 'find | wc -l' because it's slow for large archives
    # try find the highest numbered subdir in archive
    try:
        subdirs = os.listdir(archive)
    except OSError as err:
        error('failed to list %s: %s' % (archive, err.strerror))
        return -1

    sub = 0
    for dirname in subdirs:
        try:
            num = int(dirname)
        except ValueError:
            continue

        if num > sub:
            sub = num

    # sub is highest numbered subdir under archive/
    archive_subdir = os.path.join(archive, '%04d' % sub)
    try:
        files = os.listdir(archive_subdir)
    except OSError as err:
        error('failed to list %s: %s' % (archive_subdir, err.strerror))
        return -1

    prog = re.compile(REGEX_VOLUME)

    highest = 0
    for filename in files:
        m = prog.search(filename)
        if m is None:
            continue

        _, num = m.groups()
        if num is None:
            num = 1
        else:
            try:
                num = int(num)
            except ValueError:
                # shouldn't happen because regex has pattern \d+
                continue

        if num > highest:
            highest = num

    if highest < 1:
        error('%s: no volumes found' % archive)
        return -1

    # volume count equals the highest volume number
    return highest


def run_dmget_batch(volnum):
    '''invoke dmget for volume number to get a batch of files online
    Returns exit code
    '''

    arr = CMD_DMGET.split()
    if not os.access(arr[0], os.X_OK):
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


def run_dmget_volume(volume):
    '''invoke dmget to get a volume file online
    Returns exit code
    '''

    if REMOTE is None:
        cmd_arr = CMD_DMGET.split()
        cmd_arr.append(volume)

        if not os.access(cmd_arr[0], os.X_OK):
            # dmget/dmput command not found
            # pretend it's OK
            debug('%s: command not found' % cmd_arr[0])
            return 0

        # the index file too
        volume_idx = volume + '.idx'
        if os.path.isfile(volume_idx):
            cmd_arr.append(volume_idx)

        debug('running %s' % ' '.join(cmd_arr))
        try:
            # return code of dmget/dmput is ignored
            ret = subprocess.call(cmd_arr, shell=False)
        except OSError as err:
            error('failed to run %s: %s' % (cmd_arr[0], err.strerror))
            return -1

    else:
        # else issue remote command
        _, ret = remote_cmd('dmget ' + volume)

    return ret


def volume_number(filename):
    '''Returns volume number tagged on filename
    filename is expected to have format 'path/filename.tar-num'
    '''

    # this function is mostly used for pretty printing messages

    idx = filename.rfind('.tar-')
    if idx == -1:
        return 1

    try:
        num = int(filename[idx+5:])
    except ValueError:
        error('%s: invalid filename format' % filename)
        error('volume-changer is confused about volume number')
        sys.exit(-1)

    if num < 2:
        error('%s: invalid seq number on volume filename' % filename)
        sys.exit(-1)

    return num


def volume_bynumber(volnum):
    '''Return volume filename, when given only a number'''

    if volnum <= 1:
        filename = os.path.join(SRCDIR, '0000', DSTDIR + '.tar')
    else:
        filename = os.path.join(SRCDIR, '%04d' % (volnum / 1000),
                                DSTDIR + '.tar-%d' % volnum)
    return filename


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


def do_create():
    '''create tar from SRCDIR'''

    if not prepare_work():
        sys.exit(-1)

    # dmget the first batch
    run_dmget_batch(0)
    # run dmget for second batch, too (DMF gets a head start)
    run_dmget_batch(1)

    ret = run_tar_create()

    # volume-changer was not called automatically for final volume
    # so call it now
    if ret == 0:
        create_final_volume()

    cleanup()
    sys.exit(ret)


def do_list():
    '''list archive contents'''

    # first find out how many volumes or index files there are
    num_volumes = count_volumes()
    if num_volumes == -1:
        # error message already printed
        sys.exit(-1)

    # get a head start by bringing 2 volumes online
    if REMOTE is None:
        # FIXME this brings the entire archive online;
        # FIXME only need to cat index files
        volume = volume_bynumber(1)
        run_dmget_volume(volume)
        volume = volume_bynumber(2)
        run_dmget_volume(volume)
        ret = run_tar_list()
        cleanup_final_volume()
        cleanup()
        sys.exit(ret)

    # remote run: stage index files, and show those

    # cat remote index files
    volnum = 1
    while volnum <= num_volumes:
        # cat the index
        stdout('volume #%d' % volnum)
        volume = volume_bynumber(volnum)
        output, ret = remote_cmd('index ' + volume)
        if not ret:
            # error message already printed
            sys.exit(-1)

        sys.stdout.write(output)
        sys.stdout.flush()

        volnum += 1

    cleanup()
    sys.exit(ret)


def do_extract():
    '''extract archive'''

    # first find out how many volumes there are
    num_volumes = count_volumes()
    if num_volumes == -1:
        # error message already printed
        sys.exit(-1)

    # get a head start by bringing 2 volumes online
    volume = volume_bynumber(1)
    run_dmget_volume(volume)

    if num_volumes >= 2:
        volume = volume_bynumber(2)
        run_dmget_volume(volume)

    ret = run_tar_extract()
    cleanup_final_volume()
    cleanup()
    sys.exit(ret)


def do_download():
    '''download archive to local disk'''

    if REMOTE is None:
        error('no remote address given')
        sys.exit(1)

    # first find out how many volumes there are
    num_volumes = count_volumes()
    if num_volumes == -1:
        # error message already printed
        sys.exit(-1)

    stdout('downloading %d volumes to %s' % (num_volumes, DSTDIR))

    # stage the first volumes
    if not stage_first_volumes():
        sys.exit(-1)

    ret = 0
    volnum = 1
    while volnum <= num_volumes:
        volume = volume_bynumber(volnum)

        os.environ['TAR_ARCHIVE'] = volume
        os.environ['TAR_VOLUME'] = '%d' % volnum
        os.environ['TAR_SUBCOMMAND'] = TAR_SUBCOMMAND
        os.environ['TAR_FD'] = '-1'

        # run volume-changer to stage index file
        debug('running volume-changer to stage #%d' % volnum)
        sys.stdout.flush()
        ret = subprocess.call([VOLUME_CHANGER,], shell=False)
        if ret != 0:
            break

        volnum += 1

    cleanup()
    sys.exit(ret)


    '''DEAD CODE This is neat code that demonstrates how to communicate
    with the volume-changer. It is not used however, because it causes
    the volume-changer to always exit with an error as it 'overruns' the
    final volume (No such file or directory) ; it doesn't know in advance
    how many volumes there are

    ret = 0

    regex = re.compile(REGEX_VOLUME)

    volnum = 1
    volume = os.path.join(SRCDIR, '0000', DSTDIR + '.tar')

    while True:
        # make a pipe
        # so that we can communicate with volume-changer
        # volume-changer will feed us the name of the next volume
        try:
            rfd, wfd = os.pipe()
        except OSError as err:
            error('failed to create pipe: %s' % err.strerror)
            sys.exit(-1)

        os.environ['TAR_ARCHIVE'] = volume
        os.environ['TAR_VOLUME'] = '%d' % (volnum + 1)
        os.environ['TAR_SUBCOMMAND'] = TAR_SUBCOMMAND
        os.environ['TAR_FD'] = '%d' % wfd

        try:
            f = os.fdopen(rfd, 'rb')
        except IOError as err:
            error('failed to open pipe: %s' % err.strerror)
            sys.exit(-1)

        with f:
            # run the volume-changer
            debug('running volume-changer to download #%d' % volnum)
            sys.stdout.flush()
            ret = subprocess.call([VOLUME_CHANGER,], shell=False)
            if ret != 0:
                break

            # close write-end of the pipe
            # otherwise the f.read() will hang, waiting for more input
            try:
                os.close(wfd)
            except OSError as err:
                error('error closing pipe: %s' % err.strerror)
                ret = -1
                break

            # read next volume filename, as given by volume-changer
            debug('reading next volume name from TAR_FD')
            volume = f.read()
            if not volume:
                break

        debug('volume-changer suggests: %s' % volume)

        volnum += 1

        debug('TAR_ARCHIVE = %s' % volume)
        debug('TAR_VOLUME = %d' % (volnum + 1))

        # put into environment vars for next run
        os.environ['TAR_ARCHIVE'] = volume
        os.environ['TAR_VOLUME'] = '%d' % (volnum + 1)

    # close the pipe
    try:
        os.close(wfd)
    except OSError:
        pass

    try:
        os.close(rfd)
    except OSError:
        pass

    cleanup()
    sys.exit(ret)
'''


def create_final_volume():
    '''call volume-changer for final volume'''

    status_file = os.path.join(TMPDIR, 'status')
    if not os.path.exists(status_file):
        # there is no status file
        # probably because there is only a single volume
        os.environ['TAR_SUBCOMMAND'] = TAR_SUBCOMMAND
        os.environ['TAR_ARCHIVE'] = os.path.join(DSTDIR, SRCDIR + '.tar')
        os.environ['TAR_VOLUME'] = '0'
    else:
        if not read_status_file():
            return False

    # put TAR_FD = -1 for volume-changer
    os.environ['TAR_FD'] = '-1'

    debug('running final volume-changer')
    sys.stdout.flush()
    subprocess.call([VOLUME_CHANGER,], shell=False)

    cleanup_environment()

    return True


def stage_first_volumes():
    '''call volume-changer-script to stage first 2 volumes
    Returns True on success, False on error
    '''

    # FIXME remove this function;
    # FIXME volume-changer should be intelligent enough
    # FIXME to stage first few files at start

    os.environ['TAR_SUBCOMMAND'] = TAR_SUBCOMMAND
    os.environ['TAR_ARCHIVE'] = os.path.join(SRCDIR, '0000', DSTDIR + '.tar')
    os.environ['TAR_VOLUME'] = '0'
    os.environ['TAR_FD'] = '-1'

    debug('running volume-changer to dmget first files')
    sys.stdout.flush()
    ret = subprocess.call([VOLUME_CHANGER,], shell=False)
    if ret == -1:
        return False

    os.environ['TAR_VOLUME'] = '1'
    debug('running volume-changer to stage files')
    sys.stdout.flush()
    ret = subprocess.call([VOLUME_CHANGER,], shell=False)
    if ret == -1:
        return False

    # cleanup environment so that tar doesn't get confused about this
    cleanup_environment()

    return True


def cleanup_final_volume():
    '''delete final volume from local cache'''

    debug('cleanup cache of final volume')

    if read_status_file():
        try:
            volnum = int(os.environ['TAR_VOLUME'])
        except KeyError:
            volnum = 0
        except ValueError:
            error("invalid value for TAR_VOLUME: '%s'" %
                  os.environ['TAR_VOLUME'])
            return False

    if volnum <= 1:
        volume = os.path.join(SRCDIR, '0000', DSTDIR + '.tar')
    else:
        volume = os.path.join(SRCDIR, '%04d' % (volnum / 1000),
                              DSTDIR + '.tar-%d' % volnum)

    # clean it up
    cleanup_cache(volume)
    return True


def cleanup():
    '''cleanup any left behind temp files'''

    for filename in glob.glob(os.path.join(TMPDIR, TEMPFILE + '*')):
        try:
            os.unlink(filename)
        except OSError:
            # silently ignore this error
            pass

    # remove status file
    try:
        os.unlink(os.path.join(TMPDIR, 'status'))
    except OSError:
        # silently ignore this error
        pass

    # try to remove temp dir
    try:
        os.rmdir(TMPDIR)
    except OSError:
        pass
    else:
        # try to remove empty destdir
        try:
            os.rmdir(DSTDIR)
        except OSError:
            pass


def cleanup_cache(filename):
    '''delete local cache of file'''

    # TODO there should be an option to keep the cache

    if REMOTE is None:
        # do not delete volumes!!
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


def read_status_file():
    '''read TAR_xxx variables from status file
    and put them in the environment
    Returns True on success, and False on error
    '''

    status_file = os.path.join(TMPDIR, 'status')
    try:
        f = open(status_file, 'rb')
    except IOError:
        error('failed to open status file')
        return False

    with f:
        for line in read_nul_strings(f):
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

            if var in ('TAR_SUBCOMMAND', 'TAR_ARCHIVE', 'TAR_VOLUME'):
                # put it in the environment
                os.environ[var] = val
            else:
                error('invalid variable in status file')
                return False

    return True


def cleanup_environment():
    '''unset TAR_xxx environment variables'''

    for var in ('TAR_SUBCOMMAND', 'TAR_ARCHIVE', 'TAR_VOLUME', 'TAR_FD'):
        try:
            del os.environ[var]
        except KeyError:
            pass


def parse_bytesize(size):
    '''parse 'size' string like '128MB'
    Return integer value
    raises ValueError on invalid value
    '''

    # remove all whitespace
    size = size.replace(' ', '', -1)

    m = re.match(r'(\d+)\s*(\S+)', size)
    if not m:
        # maybe it's just a number, no suffix
        m = re.match(r'(\d+)', size)
        if not m:
            raise ValueError

        str_size = m.groups()[0]
        suffix = 'B'
    else:
        str_size, suffix = m.groups()

    try:
        i_size = int(str_size)
    except ValueError:
        raise

    suffix = suffix.upper()

    # if like 'MB', strip the 'B'
    if suffix[-1] == 'B':
        suffix = suffix[:-1]
    if not suffix:
        return i_size

    try:
        i_size *= SUFFIX_TABLE[suffix]
    except KeyError:
        raise ValueError

    return i_size


def sprint_bytesize(num, metric=SUFFIX_SI, precision=0):
    '''format a number as '1.26 MiB'
    Returns string value
    '''

    # dumb corner cases
    if num == 0:
        return '0 bytes'

    if num == 1:
        return '1 byte'

    num = float(num)    # ensure floating point number

    if metric == SUFFIX_SI:
        divide = 1000.0
    elif metric == SUFFIX_BINARY:
        divide = 1024.0
    else:
        raise RuntimeError("bug: invalid suffix value")

    suffix = 'B'
    for suffix in SUFFIX_LIST:
        if num < divide:
            break

        num /= divide

    if suffix == 'B':
        suffix = 'bytes'
    else:
        if metric == SUFFIX_SI:
            suffix += 'B'
        elif metric == SUFFIX_BINARY:
            suffix += 'iB'
        else:
            raise RuntimeError("bug: invalid suffix value (again)")

    if precision <= 0:
        return '%d %s' % (num, suffix)

    return '%.*f %s' % (precision, num, suffix)


def search_path(cmd):
    '''search the PATH for the location of cmd
    Returns fullpath, or None when not found
    '''

    # maybe a full path was given
    path, _ = os.path.split(cmd)
    if path and os.path.isfile(cmd) and os.access(cmd, os.X_OK):
        return cmd

    # search the PATH environment variable
    if not 'PATH' in os.environ:
        return None

    env_path = os.environ['PATH']
    if not env_path:
        return None

    for path in env_path.split(os.pathsep):
        fullpath = os.path.join(path, cmd)
        # check that the command is an executable file
        if os.path.isfile(fullpath) and os.access(fullpath, os.X_OK):
            return fullpath

    return None


def require_gnu_tar():
    '''verify that we have GNU tar
    Exit on error
    '''

    debug('running %s --version' % TAR_BINARY)
    sys.stdout.flush()
    try:
        f = subprocess.Popen([TAR_BINARY, '--version'], shell=False,
                              bufsize=4096, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT).stdout
    except OSError as err:
        error('%s: %s' % (TAR_BINARY, err.strerror))
        sys.exit(-1)

    with f:
        for line in f:
            if 'GNU ' in line:
                return

    error('%s requires GNU tar' % os.path.basename(sys.argv[0]))
    sys.exit(-1)


def test_rsh():
    '''test if the remote shell is clean'''

    if REMOTE is None:
        # we are not going remote
        return

    cmd = CMD_RSH + ' ' + REMOTE + ' ' + CMD_RSH_TEST
    cmd_arr = cmd.split()
    debug('running %s' % ' '.join(cmd_arr))
    sys.stdout.flush()
    try:
        proc = subprocess.Popen(cmd_arr, shell=False, bufsize=4096,
                                stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
    except OSError as err:
        error('%s: %s' % (cmd_arr[0], err.strerror))
        sys.exit(-1)

    output, errput = proc.communicate()

    output = output.rstrip()
    errput = errput.rstrip()

    debug('test_rsh output: ' + output)
    debug('test_rsh errput: ' + errput)

    proc.wait()

    if proc.returncode != 0:
        error('remote shell exited with error code %d' % proc.returncode)
        sys.exit(-1)

    if output != RSH_TEST_MSG:
        error('remote shell is not clean')
        sys.exit(-1)


def set_remote(addr):
    '''sets the REMOTE global var
    and sets the DMFTAR_REMOTE environment var
    '''

    global REMOTE

    # get remote address
    if not addr:
        error('invalid remote address given')
        sys.exit(1)

    REMOTE = addr

    # strip ending colon(s)
    REMOTE = REMOTE.rstrip(':')
    if not REMOTE:
        error('invalid remote address given')
        sys.exit(1)

    # REMOTE can be USER@REMOTE, but no need to break that up
    # any further
    debug('REMOTE = ' + REMOTE)

    # put REMOTE into environment
    os.environ['DMFTAR_REMOTE'] = REMOTE


def usage():
    '''display usage information'''

    print ('''usage: %s -c [options] DIR/ [[USER@]REMOTE:]
or:    %s -t|-x|-d [options] [[USER@]REMOTE:]DIR%s/
  -h, --help              Display this information
  -c, --create            Create a new archive
  -t, --list              List archive contents
  -x, --extract           Extract archive
  -d, --download          Download archive
  -L, --tape-length=SIZE  Set volume size (default is '%s')
  -o, --options=OPTIONS   Pass extra options to 'tar'
      --tar=BINARY        Set path to GNU tar binary (default is '%s')
  -v, --verbose           Show verbose output
  -q, --quiet             Suppress informational messages
      --debug             Show debug output''' %
           (os.path.basename(sys.argv[0]),
            os.path.basename(sys.argv[0]),
            EXTENSION,
            sprint_bytesize(DEFAULT_VOLUME_SIZE),
            DEFAULT_TAR_BINARY))


def get_options():
    '''parse command-line options'''

    global TAR_SUBCOMMAND, OPT_VERBOSE, OPT_QUIET, OPT_DEBUG
    global TAR_OPTIONS, VOLUME_SIZE
    global SRCDIR, DSTDIR, TMPDIR, VOLUME_CHANGER, TAR_BINARY

    if len(sys.argv) <= 1:
        usage()
        sys.exit(1)

    try:
        opts, args = getopt.getopt(sys.argv[1:], 'hctxdo:L:vq',
                                   ['help', 'create', 'list', 'extract',
                                    'download', 'options=', 'tape-length=',
                                    'tar=', 'verbose', 'quiet', 'debug'])
    except getopt.GetoptError as reason:
        print '%s: %s' % (os.path.basename(sys.argv[0]), reason)
        sys.exit(1)

    for opt, optarg in opts:
        if opt in ('-h', '--help'):
            usage()
            sys.exit(1)

        if opt in ('-c', '--create'):
            if TAR_SUBCOMMAND is None:
                TAR_SUBCOMMAND = '-c'
            elif TAR_SUBCOMMAND != '-c':
                print ("%s: options '%s' and '%s' can not be combined" %
                       os.path.basename(sys.argv[0]), opt, TAR_SUBCOMMAND)
                sys.exit(1)

            continue

        if opt in ('-t', '--list'):
            if TAR_SUBCOMMAND is None:
                TAR_SUBCOMMAND = '-t'
            elif TAR_SUBCOMMAND != '-t':
                print ("%s: options '%s' and '%s' can not be combined" %
                       os.path.basename(sys.argv[0]), opt, TAR_SUBCOMMAND)
                sys.exit(1)

            continue

        if opt in ('-x', '--extract'):
            if TAR_SUBCOMMAND is None:
                TAR_SUBCOMMAND = '-x'
            elif TAR_SUBCOMMAND != '-x':
                print ("%s: options '%s' and '%s' can not be combined" %
                       os.path.basename(sys.argv[0]), opt, TAR_SUBCOMMAND)
                sys.exit(1)

            continue

        if opt in ('-d', '--download'):
            if TAR_SUBCOMMAND is None:
                TAR_SUBCOMMAND = '-d'
            elif TAR_SUBCOMMAND != '-d':
                print ("%s: options '%s' and '%s' can not be combined" %
                       os.path.basename(sys.argv[0]), opt, TAR_SUBCOMMAND)
                sys.exit(1)

            continue

        if opt in ('-o', '--options'):
            TAR_OPTIONS = optarg
            continue

        if opt in ('-L', '--tape-length'):
            try:
                VOLUME_SIZE = parse_bytesize(optarg)
            except ValueError:
                error("invalid value '%s' for tape length" % optarg)
                sys.exit(1)

            continue

        if opt == '--tar':
            TAR_BINARY = search_path(optarg)
            if TAR_BINARY is None:
                error('invalid tar binary: %s' % optarg)
                sys.exit(1)

            # pass it on to volume-changer via environment variable
            os.environ['DMFTAR_BINARY'] = TAR_BINARY
            continue

        if opt in ('-v', '--verbose'):
            OPT_VERBOSE = True
            continue

        if opt in ('-q', '--quiet'):
            OPT_QUIET = True
            # pass it on to volume-changer via environment variable
            os.environ['DMFTAR_QUIET'] = '1'
            continue

        if opt == '--debug':
            OPT_DEBUG = True
            # pass it on to volume-changer via environment variable
            os.environ['DMFTAR_DEBUG'] = '1'
            continue

    # check that an action was given
    if TAR_SUBCOMMAND is None:
        print ('%s: you must select --create, --list, or --extract' %
               os.path.basename(sys.argv[0]))
        sys.exit(1)

    if not args:
        print ('''usage: %s -c [options] DIR/ [[USER@]REMOTE:]
or:    %s -t|-x [options]   [[USER@]REMOTE:]DIR%s/
''' % (os.path.basename(sys.argv[0]),
       os.path.basename(sys.argv[0]), EXTENSION))
        sys.exit(1)

    if TAR_SUBCOMMAND == '-c':
        if len(args) > 2:
            error('too many command-line arguments given')
            sys.exit(1)

        # when creating, second argument is remote address
        # and it can not have a remote path (sorry)
        if len(args) == 2:
            if ':' in args[1]:
                remote_addr, remote_path = args[1].split(':', 1)
                if remote_path != '':
                    error('remote address should be given as '
                          '[USER@]REMOTE[:]')
                    sys.exit(1)
            else:
                remote_addr = args[1]
            set_remote(remote_addr)

    elif len(args) > 1:
        error('too many command-line arguments given')
        sys.exit(1)

    # check out the given DIR argument
    arg = args[0]
    if not arg:
        error('invalid directory argument given')
        sys.exit(1)

    # remove trailing slashes
    arg = arg.rstrip(os.sep)

    if arg == '.' or '..' in arg or not arg:
        error('invalid directory argument given')
        sys.exit(1)

    # starting the archive filename with '-' is evil and thus illegal
    # as it's bound to give problems when passing to external commands
    if arg[0] == '-':
        error("path can not start with a hyphen '-' character")
        sys.exit(1)

    if ':' in arg and TAR_SUBCOMMAND in ('-t', '-x', '-d'):
        # remote path given
        remote_addr, path = arg.split(':', 1)
        set_remote(remote_addr)
        arg = path

        # check it _again_
        if not arg:
            error('no remote directory given')
            sys.exit(1)

        # remove trailing slashes
        arg = arg.rstrip(os.sep)

        if arg == '.' or '..' in arg or not arg:
            error('invalid remote directory given')
            sys.exit(1)

        # starting the archive filename with '-' is evil and thus illegal
        # as it's bound to give problems when passing to external commands
        if arg[0] == '-':
            error("path can not start with a hyphen '-' character")
            sys.exit(1)

    if ':' in arg:
        # consider ":" illegal
        # because GNU tar interprets it as remote archive
        # BSD tar treats it as a drive letter (?!)
        # ie. it gives problems
        error('invalid colon character ":" in path')
        sys.exit(1)

    # make source and destination paths, tmpdir path
    if TAR_SUBCOMMAND == '-c':
        SRCDIR = arg
        DSTDIR = SRCDIR + EXTENSION
        TMPDIR = os.path.join(DSTDIR, 'tmp')
    elif TAR_SUBCOMMAND in ('-t', '-x', '-d'):
        # for --list and --extract, src and dst are reverse
        SRCDIR = arg
        if arg[-EXTENSION_LEN:] != EXTENSION:
            error("directory argument should end with '%s'" % EXTENSION)
            sys.exit(1)

        DSTDIR = arg[:-EXTENSION_LEN]
        if not DSTDIR:
            error('invalid directory argument given')
            sys.exit(1)

        TMPDIR = os.path.join(SRCDIR, 'tmp')
    else:
        raise RuntimeError("unknown TAR_SUBCOMMAND: '%s'" % TAR_SUBCOMMAND)

    if REMOTE is None:
        if TAR_SUBCOMMAND == '-d':
            error('no remote address given')
            sys.exit(1)

        # check locally that directory exists
        if not os.path.exists(SRCDIR):
            error('%s: no such directory' % SRCDIR)
            sys.exit(1)

        if not os.path.isdir(SRCDIR):
            error('%s: not a directory' % SRCDIR)
            sys.exit(1)

    # volume-changer should be found in same dir as dmftar.py
    VOLUME_CHANGER = os.path.join(os.path.dirname(sys.argv[0]),
                                  VOLUME_CHANGER)
    if not os.path.exists(VOLUME_CHANGER):
        error('volume-changer script %s not found' % VOLUME_CHANGER)
        sys.exit(-1)

    debug('SRCDIR = %s' % SRCDIR)
    debug('DSTDIR = %s' % DSTDIR)
    debug('TMPDIR = %s' % TMPDIR)



if __name__ == '__main__':
    get_options()
    require_gnu_tar()

    try:
        if not make_dirs():
            sys.exit(-1)

        test_rsh()

        if TAR_SUBCOMMAND == '-c':
            do_create()
        elif TAR_SUBCOMMAND == '-t':
            do_list()
        elif TAR_SUBCOMMAND == '-x':
            do_extract()
        elif TAR_SUBCOMMAND == '-d':
            do_download()
    except KeyboardInterrupt:   # user hit Ctrl-C
        cleanup()
        print
        sys.exit(127)

# EOB
