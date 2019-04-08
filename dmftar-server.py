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
import signal
import stat
import re

try:
    from typing import Dict, Tuple, Optional, Callable, Any # pylint: disable=I0011,W0611
except ImportError:
    pass

from dmftar import stdio, lib
from dmftar.stdio import stdout, error, debug
from dmftar.archive import Archive
from dmftar.config import Config
from dmftar.volume import Volume
from dmftar import delete

stdio.PROG = 'dmftar-server'

PROG = 'dmftar-server'
VERSION = '1.4.2'
SERVER_HELLO = '%s %s' % (PROG, VERSION)
MAX_LINE = 32 * 1024

# recognize a volume file
REGEX_VOLUME = r'\.tar(-(\d+))?$'

CMD_TABLE = {}  # type: Dict[str, ServerCommand]
CMD_LIST = ()   # type: Tuple[str, ...]


class ServerCommand(object):
    '''defines server command'''

    def __init__(self, cmd, func, help_text):
        # type: (str, Callable[[Any], bool], str) -> None
        '''initialize instance'''

        self.cmd = cmd      # .cmd is unused, actually
        self.func = func
        self.help_text = help_text

    def __str__(self):
        # type: () -> str
        '''return string object'''

        return self.help_text

    def invoke(self, *args):
        # type: (*str) -> bool
        '''execute command
        The command function should return True on success
        '''

        return self.func(*args)



def init_cmd_table():
    # type: () -> None
    '''initialize CMD_TABLE'''

    global CMD_TABLE, CMD_LIST

    # PEP-8 is not nice for this kind of tables
    t = {'help':
         ServerCommand('help', cmd_help,
                       'help               Display this information'),
         'list':
         ServerCommand('list', cmd_list,
                       'list archive       List volumes in archive'),
         'list0':
         ServerCommand('list0', cmd_list0,
                       ('list0 archive      '
                        'List volumes in machine-readable format')),
         'exists':
         ServerCommand('exists', cmd_exists,
                       ('exists archive     '
                        'Check if archive directory exists')),
         'count':
         ServerCommand('count', cmd_count,
                       'count archive      Get volume count of archive'),
         'index':
         ServerCommand('index', cmd_index,
                       'index volume       Display volume index file'),
         'chksum':
         ServerCommand('chksum', cmd_chksum,
                       'chksum volume      Display volume checksum file'),
         'size':
         ServerCommand('size', cmd_size,
                       'size volume        Query volume file size'),
         'mkdir':
         ServerCommand('mkdir', cmd_mkdir,
                       'mkdir archive      Make archive directory'),
         'prefetch':
         ServerCommand('prefetch', cmd_prefetch,
                       'prefetch start+num+archive   Pre-stage volumes'),
         'dmget':
         ServerCommand('dmget', cmd_dmget,
                       'dmget volume.tar   Request get volume from tape'),
         'dmput':
         ServerCommand('dmput', cmd_dmput,
                       'dmput volume.tar   Request put volume on tape'),
         'lock':
         ServerCommand('lock', cmd_lock,
                       'lock directory     Set volume directory as read-only'),
         'unlock':
         ServerCommand('unlock', cmd_unlock,
                       ('unlock directory   Set volume directory '
                        'write permission')),
         'delete-archive':
         ServerCommand('delete-archive', cmd_delete_archive,
                       ('delete archive     Delete archive '
                        '(no questions asked)')),
         'version':
         ServerCommand('version', cmd_version,
                       'version            Display version number'),
         'quit':
         ServerCommand('quit', cmd_quit,
                       'quit               Exit program')}
    CMD_TABLE = t

    # only used to pretty-print help text
    CMD_LIST = ('help', 'list', 'list0', 'exists', 'count', 'index',
                'chksum', 'size', 'mkdir', 'prefetch', 'dmget', 'dmput',
                'lock', 'unlock', 'delete-archive', 'version', 'quit')

    # if this assert fails, there probably is a command missing
    assert len(CMD_TABLE) == len(CMD_LIST)


def _sigalarm_handler(_signum, _frame):
    # type: (int, Any) -> None
    '''raises IOError on timeout'''

    raise IOError('timed out')


def server():
    # type: () -> bool
    '''read command and execute it
    Returns True on success
    '''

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
            line = ''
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
            arg = ''

        # if command is known, invoke it
        if cmd in CMD_TABLE:
            err_status = CMD_TABLE[cmd].invoke(arg)
        else:
            error('unknown command')
            err_status = False

    sys.stdout.flush()

    return err_status


### command functions

def cmd_help(_arg):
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


def cmd_exists(archive):
    '''check whether archive directory exists'''

    if not sane_path(archive):
        return False

    try:
        if os.path.exists(archive):
            if not os.path.isdir(archive):
                error('%s: not a directory' % archive)
                return False

            if not os.path.isdir(os.path.join(archive, '0000')):
                error('%s: not an archive directory' % archive)
                return False

            # it exists and looks like a valid archive directory
            stdout('OK')
            return True
    except OSError as err:
        error('stat failed %s: %s' % (archive, err.strerror))
        return False

    # a negative ack means that the archive dir does not exist
    # This is not an error; it just doesn't exist
    stdout('NACK')
    return True


def cmd_lock(volume_dir):
    '''Locks given directory'''

    archive_dir = archive_path_for_volume_dir(volume_dir)
    if archive_dir is None:
        # error message already printed
        return False

    if not sane_path(archive_dir):
        # error message already printed
        return False

    try:
        statbuf = os.lstat(volume_dir)
    except OSError as err:
        error('%s: %s' % (volume_dir, err.strerror))
        return False

    mode = stat.S_IMODE(statbuf.st_mode)
    if mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH) != 0:
        # clear write access bits
        mode &= ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
        try:
            debug('chmod %04o %s' % (mode, volume_dir))
            os.chmod(volume_dir, mode)
        except OSError as err:
            error('failed to lock directory %s: %s' % (volume_dir,
                                                       err.strerror))
            return False

    stdout('OK')
    return True


def cmd_unlock(volume_dir):
    '''Unlocks given directory'''

    archive_dir = archive_path_for_volume_dir(volume_dir)
    if archive_dir is None:
        # error message already printed
        return False

    if not sane_path(archive_dir):
        # error message already printed
        return False

    try:
        statbuf = os.lstat(volume_dir)
    except OSError as err:
        error('%s: %s' % (volume_dir, err.strerror))
        return False

    mode = stat.S_IMODE(statbuf.st_mode)
    if mode & stat.S_IWUSR == 0:
        # set user write access bit
        mode |= stat.S_IWUSR
        try:
            debug('chmod %04o %s' % (mode, volume_dir))
            os.chmod(volume_dir, mode)
        except OSError as err:
            error('failed to unlock directory %s: %s' % (volume_dir,
                                                         err.strerror))
            return False

    stdout('OK')
    return True


def cmd_version(_arg):
    '''print version number'''

    stdout(VERSION)
    return True


def cmd_quit(_arg):
    '''exit program'''

    sys.exit(0)


def cmd_prefetch(num_plus_archive):
    '''pre-stage volumes, starting at volume number
    Argument is encoded as:

      start_number "+" num_volumes "+" archive_directory
    '''

    try:
        s_start, s_num, archive = num_plus_archive.split('+', 2)
        start_number = int(s_start)
        if start_number < 1:
            raise ValueError
        num = int(s_num)
        if num <= 0:
            raise ValueError
    except ValueError:
        error('%s: invalid argument' % num_plus_archive)
        return False

    if not sane_path(archive):
        return False

    if not os.path.isdir(archive):
        error('%s: no such directory' % archive)
        return False

    if not os.path.isdir(os.path.join(archive, '0000')):
        error('%s: not an archive directory' % archive)
        return False

    # make archive object
    conf = Config()
    arch = Archive(conf, archive)
    if not arch.count_volumes(True):
        return False

    if start_number > arch.num_volumes:
        return True

    if start_number + num >= arch.num_volumes:
        num = arch.num_volumes - start_number
        if num <= 0:
            return True

    volume_batch = [arch.volume_bynumber(x, local=True)
                    for x in range(start_number, start_number + num + 1)]
    arch.dmget_volume_batch(volume_batch)
    return True


def cmd_dmget(volume):
    '''issue dmget request to get file from tape'''

    if not sane_path(volume):
        return False

    if not os.path.isfile(volume):
        error('%s: no such file' % volume)
        return False

    if not os.access(volume, os.R_OK):
        error('%s: permission denied' % volume)
        return False

    path = archive_path_for_volume(volume)
    if path is None:
        return False

    # make archive object
    conf = Config()
    arch = Archive(conf, path)
    # make volume object
    vol = Volume(arch)
    vol.number = volume_number(volume)

    # dmget the volume
    if not vol.dmget():
        return False

    return True


def cmd_dmput(volume):
    '''issue dmput request to put file on tape'''

    if not sane_path(volume):
        return False

    if not os.path.isfile(volume):
        error('%s: no such file' % volume)
        return False

    if not os.access(volume, os.R_OK):
        error('%s: permission denied' % volume)
        return False

    path = archive_path_for_volume(volume)
    if path is None:
        return False

    # make archive object
    conf = Config()
    arch = Archive(conf, path)
    # make volume object
    vol = Volume(arch)
    vol.number = volume_number(volume)

    # dmput the volume
    if not vol.dmput():
        return False

    return True


def do_dmget_idx(volume):
    # type: (str) -> bool
    '''run dmget index for a given volume filename
    This is used by the 'index' command to prefetch next index file
    '''

    if not sane_path(volume):
        return False

    if not os.path.isfile(volume):
        error('%s: no such file' % volume)
        return False

    path = archive_path_for_volume(volume)
    if path is None:
        return False

    # make archive object, and count the number of volumes
    conf = Config()
    arch = Archive(conf, path)
    # make volume object
    vol = Volume(arch)
    vol.number = volume_number(volume)

    idx_filename = str(volume) + '.idx'
    if not os.path.isfile(idx_filename):
        error('%s: no such file' % idx_filename)
        return False

    if not os.access(idx_filename, os.R_OK):
        error('%s: permission denied' % idx_filename)
        return False

    # dmget the volume index
    if not vol.dmget_idx():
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

    lib.cat_file(volume + '.idx')
    return True


def cmd_chksum(volume):
    '''display chksum file'''

    if not sane_path(volume):
        return False

    lib.cat_file(volume + '.chksum')
    return True


def cmd_size(volume):
    '''display size of file'''

    if not sane_path(volume):
        return False

    try:
        size = os.path.getsize(volume)
    except OSError as err:
        error('%s: %s' % (volume, err.strerror))
        return False

    stdout('%d' % size)
    return True


def cmd_count(archive_dir):
    '''display volume count for archive'''

    if not sane_path(archive_dir):
        return False

    if not os.path.isdir(archive_dir):
        error('%s: no such directory' % archive_dir)
        return False

    if not os.path.isdir(os.path.join(archive_dir, '0000')):
        error('%s: not an archive directory' % archive_dir)
        return False

    # make archive object, and count the number of volumes
    conf = Config()
    arch = Archive(conf, archive_dir)
    if not arch.count_volumes(count_local=True):
        return False

    stdout('%d' % arch.num_volumes)
    return True


def cmd_mkdir(archive):
    '''make archive directory'''

    if not sane_path(archive):
        return False

    if not lib.mkdir_p(archive):
        return False

    return True


def cmd_delete_archive(archive):
    '''delete archive (no questions asked)
    Returns True on success
    '''

    if not sane_path(archive):
        return False

    if not os.path.isdir(archive):
        error('%s: no such directory' % archive)
        return False

    if not os.path.isdir(os.path.join(archive, '0000')):
        error('%s: not an archive directory' % archive)
        return False

    # make archive object
    conf = Config()
    arch = Archive(conf, archive)
    # delete local archive
    return delete.delete_local(arch)


def sane_path(path):
    # type: (str) -> bool
    '''check path for illegal constructs
    Returns True if path is OK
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


def archive_path_for_volume(volume):
    # type: (str) -> Optional[str]
    '''Returns archive path for a full volume filename
    or None on error
    '''

    arr = volume.split(os.sep)
    if len(arr) < 3:
        error('invalid volume path: %s' % volume)
        return None

    arr.pop()

    # we don't need the numbered dir path component,
    # but check that it's there
    numbered_dir = arr.pop()
    try:
        _ = int(numbered_dir)
    except ValueError:
        # it's not a number
        error("invalid volume '%s' (no numbered dir found)" % volume)
        return None

    path = os.sep.join(arr)
    debug('archive path = %s' % path)
    return path


def archive_path_for_volume_dir(volume_dir):
    # type: (str) -> Optional[str]
    '''Returns archive path for a volume directory
    or None on error
    '''

    arr = volume_dir.split(os.sep)
    if len(arr) < 2:
        error('invalid volume directory: %s' % volume_dir)
        return None

    # we don't need the numbered dir path component,
    # but check that it's there
    numbered_dir = arr.pop()
    try:
        _ = int(numbered_dir)
    except ValueError:
        # it's not a number
        error("invalid volume directory '%s' (no numbered dir found)" %
              volume_dir)
        return None

    path = os.sep.join(arr)
    debug('archive path = %s' % path)
    return path


def volume_bynumber(volume, volnum):
    # type: (str, int) -> str
    '''Return volume name with seq number #volnum
    Note that the file may not actually exist
    May raise ValueError
    '''

    arr = volume.split(os.sep)
    if len(arr) < 3:
        raise ValueError('invalid volume path: %s' % volume)

    filename = arr.pop()

    # we don't need to have the numbered dir
    # but do check that it's there
    numbered_dir = arr.pop()
    try:
        _ = int(numbered_dir)
    except ValueError:
        # it's not a number
        raise ValueError("invalid volume '%s' (no numbered dir found)" % volume)

    arr.append('%04d' % (volnum / 1000))

    # note: volume must end with .tar or .tar-#
    try:
        archive, _ = filename.rsplit('.tar')
    except ValueError:
        raise ValueError('invalid volume name: %s' % volume)

    if volnum <= 1:
        arr.append(archive + '.tar')
    else:
        arr.append(archive + '.tar-%d' % volnum)

    return os.sep.join(arr)


def volume_number(volume):
    # type: (str) -> int
    '''Return seq number of volume
    May raise ValueError
    '''

    m = re.search(REGEX_VOLUME, volume)
    if not m:
        raise ValueError('invalid volume name: %s' % volume)
    assert m is not None    # this helps mypy

    num_str = m.groups()[1]
    if num_str is None:
        return 1

    try:
        volnum = int(num_str)
    except ValueError:
        # shouldn't happen, regex has pattern \d+
        raise ValueError('invalid volume number: %s' % volume)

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

        elif opt == '--debug':
            stdio.DEBUG = True

    if not sys.stdout.isatty():
        # turn off debug color codes
        stdio.DEBUG_COLORS = False



if __name__ == '__main__':
    try:
        _ = Config()        # only to initialize the Config class
        get_options()
        init_cmd_table()
        if not server():
            # error return
            # note that exit code -1 means ssh could not connect to server
            sys.exit(20)

    except (RuntimeError, ValueError) as _err:
        error(str(_err))
        sys.exit(-1)
    except (IOError, OSError) as _err:
        if hasattr(_err, 'filename') and _err.filename is not None:
            error('%s: %s' % (_err.filename, _err.strerror))
        else:
            error(_err.strerror)
        sys.exit(-1)
    except EnvironmentError as _err:
        error(_err.strerror)
        sys.exit(-1)
    except KeyboardInterrupt:   # user hit Ctrl-C
        print
        sys.exit(127)

#   sys.exit(0)

# EOB
