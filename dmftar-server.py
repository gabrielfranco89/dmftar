#! /usr/bin/env python
#
#   dmftar-server.py   WJ114
#   Copyright 2014 SURFsara
#

'''server handles serverside issues, like:

list filemask|dir
mkdir dir
dmget volume
index volume.idx
chksum volume.chksum
version
help

Command arguments are URI encoded
'''

import os
import sys
import getopt
import urllib
import subprocess

PROG = 'dmftar-server'
VERSION = '0.1'
SERVER_HELLO = '%s %s hello' % (PROG, VERSION)
MAX_LINE = 32 * 1024

DMGET_BINARY = '/usr/bin/dmget'
CMD_DMGET_VOLUME = '%s -n -q' % DMGET_BINARY

CMD_TABLE = None


class ServerCommand(object):
    '''defines server command'''

    def __init__(self, cmd, func, help):
        '''initialize instance'''

        self.cmd = cmd
        self.func = func
        self.help = help

    def __str__(self):
        '''return string object'''

        return self.help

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

    stderr('TD ' + msg)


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

    global CMD_TABLE

    CMD_TABLE = {}
    CMD_TABLE['version'] = ServerCommand('version', cmd_version,
        'version                Display version number')
    CMD_TABLE['help'] = ServerCommand('help', cmd_help,
        'help                   Display this information')
    CMD_TABLE['dmget'] = ServerCommand('dmget', cmd_dmget,
        'dmget volume.tar       Request volume from tape')
#    CMD_INDEX['index'] = ServerCommand('index', cmd_index,
#        'index volume.idx       Display volume index')
#    CMD_CHKSUM['chksum'] = ServerCommand('chksum', cmd_chksum,
#        'chksum volume.chksum   Display volume checksum')

    # TODO add more commands


def server():
    '''read command and execute it'''

    stdout(SERVER_HELLO)

# TODO add timeout (use alarm())

    err_status = True

    while True:
        line = sys.stdin.readline(MAX_LINE)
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

        arr = line.split()
        if len(arr) > 2:
            error('too many arguments')
            err_status = False
            continue

        cmd = arr[0]
        if len(arr) > 1:
            arg = urllib.unquote(arr[1])
        else:
            arg = None

        # if command is known, invoke it
        if cmd in CMD_TABLE:
            err_status = CMD_TABLE[cmd].invoke(arg)
        else:
            error('unknown command')
            err_status = False

    return err_status


### command functions

def cmd_version(arg):
    '''print version number'''

    print VERSION
    return True


def cmd_help(arg):
    '''display all commands'''

    for cmd in CMD_TABLE:
        print CMD_TABLE[cmd].help

    return True


def cmd_dmget(volume):
    '''issue dmget request to get file from tape'''

    if not sane_path(volume):
        return False

    if not os.path.isfile(volume):
        error('%s: no such file' % volume)
        return False

    cmd_arr = CMD_DMGET_VOLUME.split()
    cmd_arr.append(volume)

    # get the index file too
    volume_idx = volume + '.idx'
    if os.path.isfile(volume_idx):
        cmd_arr.append(volume_idx)

    debug('running %s' % ' '.join(cmd_arr))
    try:
        subprocess.call(cmd_arr, shell=False)
    except OSError as err:
        error('failed to run %s: %s' % (cmd_arr[0], err.strerror))
        return False

    # return code of dmget is ignored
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


def usage():
    '''print usage information'''

    print '''usage: %s [options]
  -h, --help           Display this information
      --debug          Show debug messages
'''
    sys.exit(1)


def get_options():
    '''parse command-line options'''

    pass


if __name__ == '__main__':
    get_options()
    init_cmd_table()
    if not server():
        # error return
        # note that exit code -1 means ssh could not connect to server
        sys.exit(20)

#   sys.exit(0)

# EOB
