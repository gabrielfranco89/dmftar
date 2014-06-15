#! /usr/bin/env python
#
#   dmftar-server.py   WJ114
#   Copyright 2014 SURFsara
#

'''server handles serverside issues, like:

 list archive
 list0 archive
 mkdir archive
 count archive
 dmget volume
 dmput volume
 index volume
 chksum volume
 version
 help

Command arguments are URI encoded
'''

import os
import sys
import getopt
import urllib
import subprocess
import signal
import re

PROG = 'dmftar-server'
VERSION = '0.1'
SERVER_HELLO = '%s %s' % (PROG, VERSION)
MAX_LINE = 32 * 1024

CMD_DMGET = '/usr/bin/dmget -n -q'
CMD_DMPUT = '/usr/bin/dmput -n'

# recognize a volume file
REGEX_VOLUME = r'\.tar(-(\d+))?$'

CMD_TABLE = None
CMD_LIST = None

OPT_DEBUG = False


class ServerCommand(object):
    '''defines server command'''

    def __init__(self, cmd, func, help_text):
        '''initialize instance'''

        self.cmd = cmd      # .cmd is unused, actually
        self.func = func
        self.help_text = help_text

    def __str__(self):
        '''return string object'''

        return self.help_text

    def invoke(self, *args):
        '''execute command'''

        return self.func(*args)


def stdout(msg):
    '''print message to stdout'''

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


def init_cmd_table():
    '''initialize CMD_TABLE'''

    global CMD_TABLE, CMD_LIST

    CMD_TABLE = {}
    CMD_TABLE['help'] = ServerCommand('help', cmd_help,
        'help               Display this information')
    CMD_TABLE['list'] = ServerCommand('list', cmd_list,
        'list archive       List volumes in archive')
    CMD_TABLE['list0'] = ServerCommand('list0', cmd_list0,
        'list0 archive      List volumes in machine-readable format')
    CMD_TABLE['count'] = ServerCommand('count', cmd_count,
        'count archive      Get volume count of archive')
    CMD_TABLE['index'] = ServerCommand('index', cmd_index,
        'index volume       Display volume index file')
    CMD_TABLE['chksum'] = ServerCommand('chksum', cmd_chksum,
        'chksum volume      Display volume checksum file')
    CMD_TABLE['mkdir'] = ServerCommand('mkdir', cmd_mkdir,
        'mkdir archive      Make archive directory')
    CMD_TABLE['dmget'] = ServerCommand('dmget', cmd_dmget,
        'dmget volume.tar   Request get volume from tape')
    CMD_TABLE['dmput'] = ServerCommand('dmput', cmd_dmput,
        'dmput volume.tar   Request put volume on tape')
    CMD_TABLE['version'] = ServerCommand('version', cmd_version,
        'version            Display version number')
    CMD_TABLE['quit'] = ServerCommand('quit', cmd_quit,
        'quit               Exit program')

    # only used to pretty-print help text
    CMD_LIST = ('help', 'list', 'list0', 'count', 'index', 'chksum',
                'mkdir', 'dmget', 'dmput', 'version', 'quit')

    if len(CMD_TABLE) != len(CMD_LIST):
        raise RuntimeError('bug: command missing somewhere')


def _sigalarm_handler(signum, frame):
    '''raises IOError on timeout'''

    raise IOError('timed out')


def server():
    '''read command and execute it'''

    stdout(SERVER_HELLO)

    err_status = True

    while True:
        sys.stdout.flush()

        # set a timeout for input
        signal.signal(signal.SIGALRM, _sigalarm_handler)
        signal.alarm(60)

        # read command from stdin
        try:
            line = sys.stdin.readline(MAX_LINE)
        except IOError:
            error('timed out')
            line = None
            err_status = False
        else:
            # turn off timeout
            signal.alarm(0)

        if not line:
            break

        if len(line) >= MAX_LINE:
            error('line too long')
            err_status = False
            # break the connection
            break

        line = line.strip()
        if not line:
            continue

        debug('line == ' + line)

        arr = line.split()
        if len(arr) > 2:
            error('too many arguments')
            err_status = False
            continue

        cmd = arr[0]
        if len(arr) > 1:
            # argument (if any) is URI quoted
            arg = urllib.unquote(arr[1])
        else:
            arg = None

        # if command is known, invoke it
        if cmd in CMD_TABLE:
            err_status = CMD_TABLE[cmd].invoke(arg)
        else:
            error('unknown command')
            err_status = False

    sys.stdout.flush()

    return err_status


### command functions

def cmd_help(arg):
    '''display all commands'''

    for cmd in CMD_LIST:
        stdout(CMD_TABLE[cmd])

    return True


def cmd_list(archive):
    '''list volumes in archive'''

    return do_list(archive, human_readable=True)


def cmd_list0(archive):
    '''list volumes in archive
    output in machine-readable format: nul terminated strings
    '''

    return do_list(archive, human_readable=False)


def do_list(archive, human_readable=True):
    '''list volumes in archive
    in either human_readable format or not;
    machine-readable format is: ascii_size<space>url_quoted_filename<nul>
    '''

    if not sane_path(archive):
        return False

    if not os.path.isdir(archive):
        error('%s: no such directory' % archive)
        return False

    if not os.path.isdir(os.path.join(archive, '0000')):
        error('%s: not an archive directory' % archive)
        return False

    sub = 0
    while True:
        archive_subdir = os.path.join(archive, '%04d' % sub)
        if not os.path.isdir(archive_subdir):
            break

        # list every numbered subdir
        try:
            files = os.listdir(archive_subdir)
        except OSError as err:
            error('failed to list %s: %s' % (archive_subdir, err.strerror))
            return False

        for filename in files:
            fullpath = os.path.join(archive_subdir, filename)
            try:
                statbuf = os.stat(fullpath)
            except OSError as err:
                error('stat() failed on %s: %s' % (fullpath, err.strerror))
                return False

            # print size + filename
            if human_readable:
                stdout('%16d  %s' % (statbuf.st_size, fullpath))
            else:
                sys.stdout.write('%d %s\x00' % (statbuf.st_size,
                                                urllib.quote(fullpath)))

        sub += 1

    return True


def cmd_version(arg):
    '''print version number'''

    stdout(VERSION)
    return True


def cmd_quit(arg):
    '''exit program'''

    sys.exit(0)


def cmd_dmget(volume):
    '''issue dmget request to get file from tape'''

    return do_dmgetput(CMD_DMGET, volume)


def cmd_dmput(volume):
    '''issue dmput request to put file on tape'''

    return do_dmgetput(CMD_DMPUT, volume)


def do_dmgetput(cmd_getput, volume):
    '''run either dmget or dmput for volume'''

    if not sane_path(volume):
        return False

    if not os.path.isfile(volume):
        error('%s: no such file' % volume)
        return False

    cmd_arr = cmd_getput.split()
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


def do_dmget_idx(volume):
    '''run either dmget for volume index
    This is used by the 'index' command to prefetch next index file
    '''

    if not sane_path(volume):
        return False

    volume_idx = volume + '.idx'

    if not os.path.isfile(volume_idx):
        # fail silently
        debug('no such file: %s' % volume_idx)
        return True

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


def cmd_index(volume):
    '''display index file'''

    if not sane_path(volume):
        return False

    # issue dmget for next volume.idx file
    volnum = volume_number(volume)
    next_volume = volume_bynumber(volume, volnum + 1)
    if os.path.isfile(next_volume):
        debug('dmget next volume index: %s.idx' % next_volume)
        do_dmget_idx(next_volume)

    return cat_file(volume + '.idx')


def cmd_chksum(volume):
    '''display chksum file'''

    if not sane_path(volume):
        return False

    return cat_file(volume + '.chksum')


def cmd_count(archive):
    '''display volume count for archive'''

    if not sane_path(archive):
        return False

    if not os.path.isdir(archive):
        error('%s: no such directory' % archive)
        return False

    if not os.path.isdir(os.path.join(archive, '0000')):
        error('%s: not an archive directory' % archive)
        return False

    # we don't use 'find | wc -l' because it's slow for large archives
    # try find the highest numbered subdir in archive
    try:
        subdirs = os.listdir(archive)
    except OSError as err:
        error('failed to list %s: %s' % (archive, err.strerror))
        return False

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
        return False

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
        return False

    # volume count equals the highest volume number
    stdout('%d' % highest)

    return True


def cmd_mkdir(archive):
    '''make archive directory'''

    if not sane_path(archive):
        return False

    if os.path.exists(archive):
        # already exists
        if not os.path.isdir(archive):
            error('%s: not a directory' % archive)
            return False

        return True

    debug('making directory %s' % archive)
    try:
        os.makedirs(archive, 0750)
    except OSError as err:
        error('failed to create directory %s: %s' % (archive, err.strerror))
        return False

    return True


def cat_file(filename):
    '''display file contents
    Returns True on success, False on error
    '''

    if not os.path.isfile(filename):
        error('%s: no such file' % filename)
        return False

    try:
        f = open(filename, 'rb')
    except IOError as err:
        error('failed to open %s: %s' % (filename, err.strerror))
        return False

    with f:
        while True:
            data = f.read(4096)
            if not data:
                break

            sys.stdout.write(data)

    sys.stdout.flush()
    return True


def sane_path(path):
    '''check path for illegal constructs
    Returns True is OK, False on error
    '''

    if not path:
        error('no valid path given')
        return False

    if path[0] == os.sep:
        error('absolute paths are not allowed')
        return False

    arr = os.path.split(path)
    if os.pardir in arr:
        error("illegal path component '..'")
        return False

    if path[0] == '~':
        error("invalid character '~' in path")
        return False

    return True


def volume_bynumber(volume, volnum):
    '''Return volume name with seq number #volnum'''

    arr = volume.split(os.sep)
    if len(arr) < 3:
        error('invalid volume path: %s' % volume)
        sys.exit(-1)

    name = arr.pop()

    # we don't need to have the numbered dir
    # but do check that it's there
    numbered_dir = arr.pop()
    try:
        _ = int(numbered_dir)
    except ValueError:
        # it's not a number
        error("invalid volume '%s' (no numbered dir found)" % volume)
        sys.exit(-1)

    arr.append('%04d' % (volnum / 1000))

    # note: volume must end with .tar or .tar-#
    try:
        archive, _ = name.rsplit('.tar')
    except ValueError:
        error('invalid volume name: %s' % volume)
        sys.exit(-1)

    if volnum <= 1:
        arr.append(archive + '.tar')
    else:
        arr.append(archive + '.tar-%d' % volnum)

    return os.sep.join(arr)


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


def usage():
    '''print usage information'''

    print '''usage: %s [options]
  -h, --help           Display this information
      --debug          Show debug messages
''' % os.path.basename(sys.argv[0])
    sys.exit(1)


def get_options():
    '''parse command-line options'''

    global OPT_DEBUG

    if len(sys.argv) <= 1:
        return

    try:
        opts, _ = getopt.getopt(sys.argv[1:], 'h', ['help', 'debug'])
    except getopt.GetoptError as reason:
        print '%s: %s' % (os.path.basename(sys.argv[0]), reason)
        sys.exit(1)

    for opt, _ in opts:
        if opt in ('-h', '--help'):
            usage()
            sys.exit(1)

        if opt == '--debug':
            OPT_DEBUG = True



if __name__ == '__main__':
    get_options()
    init_cmd_table()
    if not server():
        # error return
        # note that exit code -1 means ssh could not connect to server
        sys.exit(20)

#   sys.exit(0)

# EOB
