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
import re
import subprocess
import urllib
import zlib

# constants
PROG = 'volume-changer'
EXTENSION = '.archived'
EXTENSION_LEN = len(EXTENSION)
TEMPFILE = '_dmftar_.tmp.'
DMGET_BINARY = '/usr/bin/dmget'
CMD_DMGET_BATCH = '/usr/bin/xargs -0 %s -n -q' % DMGET_BINARY
CMD_DMGET_VOLUME = '%s -n -q $VOLUME' % DMGET_BINARY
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
CMD_REMOTE_DMPUT = '%s $REMOTE dmput -n' % CMD_RSH
CMD_REMOTE_DMGET = '%s $REMOTE dmget -n' % CMD_RSH

# Note: This must be a GNU tar command
TAR_BINARY = 'tar'

# const list of relevant TAR_xxx environment vars
VARS = ('TAR_SUBCOMMAND', 'TAR_ARCHIVE', 'TAR_VOLUME', 'TAR_FD')

# for checksumming
IOSIZE = 4 * 1024 * 1024

OPT_DEBUG = False
OPT_QUIET = False

# passed as environment vars by GNU 'tar'
TAR_SUBCOMMAND = None
TAR_ARCHIVE = None
TAR_VOLUME = -1
TAR_FD = -1

# VOLNAME becomes the filename part of TAR_ARCHIVE
VOLNAME = None
SRCDIR = None
DSTDIR = None
TMPDIR = None
# status file contains name of "last" processed volume
STATUS_FILE = None


def stdout(msg):
    '''print message, if not quiet'''

    if not OPT_QUIET:
        print msg


def stderr(msg):
    '''print message to stderr'''

    sys.stdout.flush()
    sys.stderr.write(msg + '\n')
    sys.stderr.flush()


def error(msg):
    '''print error message'''

    stderr(PROG + ': error: ' + msg)


def debug(msg):
    '''print debug message'''

    if OPT_DEBUG:
        stderr('TD ' + PROG + ': ' + msg)


def get_vars():
    '''get relevant TAR_xxx environment variables
    Returns True on success, False on error
    '''

    global TAR_SUBCOMMAND, TAR_ARCHIVE, TAR_VOLUME, TAR_FD
    global TAR_BINARY, OPT_DEBUG, OPT_QUIET, REMOTE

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

    # set address of remote server
    if 'DMFTAR_REMOTE' in os.environ:
        REMOTE = os.environ['DMFTAR_REMOTE']
    else:
        REMOTE = None

    return True


def next_volume():
    '''switch to next volume
    Returns True on success, False on error
    '''

    if TAR_FD < 0:
        # no running tar, probably dmftar is about to finish
        # so it's OK
        return True

    name = next_volume_name()
    if not name:
        return False

    stdout('switching to volume #%d' % volume_number(name))

    # write name to TAR_FD
    # I do it like this because os.write() may return a short write count
    # (which never goes wrong really, but hey)
    try:
        f = os.fdopen(TAR_FD, 'wb')
    except OSError as err:
        error('failed to open TAR_FD %d: %s' % (TAR_FD, err.strerror))
        return False

    with f:
        f.write(name)

    return True


def next_volume_name():
    '''Returns the name of the next volume
    Prereq: make_names() must have been called first
    '''

    # get the base filename and extension
    name, ext = os.path.splitext(VOLNAME)

    # strip off sequence number (if any), taking the bare file extension
    # note that we throw away the sequence number;
    # TAR_VOLUME holds the next volume number
    if '-' in ext:
        m = re.match(r'(.+)-\d+$', ext)
        if m != None:
            ext = m.groups()[0]

    # TAR_VOLUME holds the number for the next volume
    # make numbered subdirectory where the volume will be stored
    dirnum = TAR_VOLUME / 1000

    # only actually _create_ the subdir if we are creating new .tar files
    # the 'list' and 'extract' options do not create new subdirs here
    if TAR_SUBCOMMAND == '-c':
        dirname = os.path.join(DSTDIR, '%04d' % dirnum)
        if not os.path.exists(dirname):
            debug('mkdir ' + dirname)
            try:
                os.makedirs(dirname, 0750)
            except OSError as err:
                error("failed to create dir %s: %s" % (dirname, err.strerror))
                sys.exit(-1)

        elif not os.path.isdir(dirname):
            error('not a directory: %s' % dirname)
            sys.exit(-1)
    else:
        # TAR_SUBCOMMAND in ('-t', '-x', '-d')
        dirname = os.path.join(SRCDIR, '%04d' % dirnum)

    # make complete path with volume number
    newname = os.path.join(dirname, '%s%s-%d' % (name, ext, TAR_VOLUME))

    # write newname to status file
    update_status(newname)

    return newname


def make_names():
    '''make dir and volume names from vars'''

    global VOLNAME, SRCDIR, DSTDIR, TMPDIR, STATUS_FILE

    # TAR_ARCHIVE should be something like:
    # DSTDIR/number/VOLNAME
    # <leading path>/<numbered dir>/<archive name>.tar-<seq>

    splitted = TAR_ARCHIVE.split(os.sep)
    if not splitted:
        error("TAR_ARCHIVE has invalid name '%s'" % TAR_ARCHIVE)
        sys.exit(-1)

    VOLNAME = splitted.pop()

    # we don't need to have the numbered dir
    # but do check that it's there
    numbered_dir = splitted.pop()
    try:
        _ = int(numbered_dir)
    except ValueError:
        # it's not a number
        error("TAR_ARCHIVE has invalid name '%s' (no numbered dir found)" %
              TAR_ARCHIVE)
        sys.exit(-1)

    DSTDIR = os.sep.join(splitted)
    TMPDIR = os.path.join(DSTDIR, 'tmp')
    STATUS_FILE = os.path.join(TMPDIR, 'status')

    if TAR_SUBCOMMAND in ('-t', '-x', '-d'):
        SRCDIR = DSTDIR
#        debug('SRCDIR ' + SRCDIR)
        if SRCDIR[-EXTENSION_LEN:] != EXTENSION:
            error("TAR_ARCHIVE directory does not end with '%s'" % EXTENSION)
            error('volume-changer is confused')
            sys.exit(-1)

        DSTDIR = SRCDIR[:-EXTENSION_LEN]
    # else SRCDIR is None

#    debug('DSTDIR ' + DSTDIR)
#    debug('VOLNAME ' + VOLNAME)
#    debug('STATUS_FILE ' + STATUS_FILE)


def update_status(filename):
    '''write TAR_xxx variables to status file'''

    try:
        f = open(STATUS_FILE, 'w+b')
    except IOError as err:
        error('failed to write %s: %s' % (STATUS_FILE, err.sterror))
        sys.exit(-1)

    with f:
        f.write('TAR_SUBCOMMAND %s\x00'
                'TAR_ARCHIVE %s\x00'
                'TAR_VOLUME %d\x00' % (TAR_SUBCOMMAND, filename,
                                       TAR_VOLUME))


def run_dmget_batch(volnum):
    '''invoke dmget for volume number to get a batch of files online
    Returns exit code
    '''

    if not os.access(DMGET_BINARY, os.X_OK):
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

    filename = volume_bynumber(volnum)
    return run_dmget_volume(filename)


def run_dmget_volume(filename):
    '''invoke dmget to get a volume file online
    Returns exit code
    '''

    if not os.access(DMGET_BINARY, os.X_OK):
        # dmget: command not found
        return 1

    if not os.path.isfile(filename):
        # no such file
        # pretend it's OK
        return 0

    stdout('dmgetting volume #%d' % volume_number(filename))

    cmd = CMD_DMGET_VOLUME.replace('$VOLUME', filename)
    debug(cmd)
    sys.stdout.flush()
    return subprocess.call(cmd, shell=True)


def run_dmput_volume(volume):
    '''invoke dmput to copy volume to tape
    Returns True on success, False on error
    '''

    if REMOTE is None:
        if not os.path.isfile(volume):
            # no such file
            # pretend it's OK
            return True

        stdout('dmputting volume #%d' % volume_number(volume))

        if not os.path.isfile(volume):
            error('%s: no such file' % volume)
            return False

        cmd_arr = CMD_DMPUT.split()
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

        ret = True
    else:
        # issue remote dmput
        _, ret = remote_cmd('dmput ' + volume)

    return ret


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


def create_checksum():
    '''create checksum file for TAR_ARCHIVE
    Returns True on success, False on error
    '''

    checksum_file = TAR_ARCHIVE + '.chksum'
    try:
        f = open(checksum_file, 'w+b')
    except IOError as err:
        error('failed to create %s: %s' % (checksum_file, err.strerror))
        return False

    with f:
        chksum = checksum(TAR_ARCHIVE)
        if not chksum:
            # error message already printed
            # try to delete empty checksum file
            try:
                os.unlink(checksum_file)
            except OSError:
                pass

            return False

        f.write('adler32 ' + chksum + ' ' + TAR_ARCHIVE + '\n')

    return True


def checksum(filename):
    '''Returns string: checksum or digest for filename
    or None on error

    Currently implemented with adler32 checksum
    '''

    try:
        f = open(filename)
    except IOError as err:
        error('failed to open %s: %s' % (filename, err.strerror))
        return None

    val = 1
    with f:
        stdout('checksumming volume #%d' % volume_number(filename))

        while True:
            data = f.read(IOSIZE)
            if not data:
                break

            val = zlib.adler32(data, val) & 0xffffffff

    return '%08x' % val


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

    # run remote dmput
    cmd_arr = make_cmd_arr(CMD_REMOTE_DMPUT, {'$REMOTE': REMOTE})
    cmd_arr.extend(filelist)
    debug('running ' + ' '.join(cmd_arr))
    sys.stdout.flush()
    # ignore return value of dmput
    subprocess.call(cmd_arr, shell=False)

    # on success, cleanup local cache
    cleanup_cache(volume)

    return True


def remote_dmget_volume_bynumber(volnum):
    '''issue remote dmget for volume + idx, chksum file
    Filenames are constructed from volume number
    Returns True, any error code is ignored
    '''

    if REMOTE is None:
        # running locally on server
        # it's OK; do not do remote copy
        return True

    volume = volume_bynumber(volnum)

    if TAR_SUBCOMMAND == '-t':
        # list command only stages the index file
        filelist = [volume + '.idx',]
    else:
        filelist = [volume, volume + '.idx', volume + '.chksum']

    # dmget filelist
    # should have already been dmget for later volumes ...
    # but issue it anyway
    # run remote dmput
    cmd_arr = make_cmd_arr(CMD_REMOTE_DMGET, {'$REMOTE': REMOTE})
    cmd_arr.extend(filelist)
    debug('running ' + ' '.join(cmd_arr))
    sys.stdout.flush()
    # ignore return value of dmget
    subprocess.call(cmd_arr, shell=False)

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
        filelist = [volume, volume + '.idx', volume + '.chksum']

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

    # TODO verify checksum

    return True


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
        raise RuntimeError('invalid seq number %d encountered' % num)
        error('%s: invalid seq number on volume filename' % filename)
        sys.exit(-1)

    return num


def volume_bynumber(volnum):
    '''Return volume filename, when given only a number'''

    if volnum < 2:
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

    # if creating an archive ...
    if TAR_SUBCOMMAND == '-c':
        # create index file
        create_index()

        # create checksum file
        create_checksum()

        # dmget the next batch of files
        run_dmget_batch(TAR_VOLUME)

        # dmput previous volume
        run_dmput_volume(TAR_ARCHIVE)

        # store files on remote server
        if not remote_copy_store_files(TAR_ARCHIVE):
            sys.exit(-1)

    elif TAR_SUBCOMMAND in ('-t', '-x', '-d'):
        # dmget the next volume
        # it's running ahead of tar
        run_dmget_volume_bynumber(TAR_VOLUME + 1)

        # pull in remote files
        remote_dmget_volume_bynumber(TAR_VOLUME + 1)
        if not remote_copy_stage_bynumber(TAR_VOLUME):
            sys.exit(-1)

        # on success, cleanup local cache
        if TAR_VOLUME >= 2:
            cleanup_cache(volume_bynumber(TAR_VOLUME - 1))

    # tell 'tar' name of next volume
    if not next_volume():
        sys.exit(-1)

    # exit code 0

# EOB
