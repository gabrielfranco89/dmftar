#
#   dmftar env.py  WJ114
#   Copyright 2014 SURFsara
#

'''generic functions that didn't fit elsewhere'''

import os
import sys
import errno
import re

try:
    from typing import Iterator, Dict, List, Optional   # pylint: disable=I0011,W0611
except ImportError:
    pass

# matches "${cmd}" syntax
REGEX_EXPAND_CMD = re.compile(r'\$\{([a-zA-Z0-9_+-]+)\}')


class SilentError(Exception):
    '''used when there was an error, but no message needs to be printed
    because messages were already printed
    '''
    pass



class ExecError(Exception):
    '''used for: failed to run command:'''
    pass



def read_nul_strings(f):
    # type: (file) -> Iterator[str]
    '''yields nul terminated strings, read from input file f
    May raise IOError
    '''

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


def make_cmd_arr(cmd, symbols):
    # type: (str, Dict[str, str]) -> List[str]
    '''make array with command + arguments for subprocess calls
    Symbols is a dict like: symbols[var] => value
    Substitutes value in place of variable
    Returns the array
    '''

    # subst symbols in command line
    cmd_arr = []
    for part in cmd.split():
        for symbol in symbols:
            if symbol in part:
                assert symbols[symbol] is not None
                part = part.replace(symbol, symbols[symbol])

        if not part:
            continue

        cmd_arr.append(part)

    return cmd_arr


def mkdir_p(dirname, mode=0750):
    # type: (str, int) -> None
    '''make directory, like mkdir -p
    May raise OSError, RuntimeError
    '''

    if os.path.isdir(dirname):
        # already exists
        # it's OK
        return

    # path already exists as file?
    if os.path.exists(dirname):
        raise OSError(errno.ENOTDIR, 'Not a directory', dirname)

    # make dir + leading dirs
    try:
        os.makedirs(dirname, mode)
    except OSError as err:
        raise RuntimeError('failed to make directory %s: %s' % (dirname, err.strerror))


def search_path(cmd):
    # type: (str) -> str
    '''search the PATH for the location of cmd
    Returns fullpath
    Raises ValueError if cmd not found
    '''

    try:
        # maybe a full path was given
        path, _ = os.path.split(cmd)
        if path and os.path.isfile(cmd) and os.access(cmd, os.X_OK):
            return cmd

        # search the PATH environment variable
        # (this may raise KeyError)
        env_path = os.environ['PATH']
        for path in env_path.split(os.pathsep):
            fullpath = os.path.join(path, cmd)
            # check that the command is an executable file
            if os.path.isfile(fullpath) and os.access(fullpath, os.X_OK):
                return fullpath

    except (OSError, KeyError):
        # fallthrough to raise ValueError
        pass
    raise ValueError('%s: command not found on PATH' % cmd)


def expand_cmd(cmd_str):
    # type: (str) -> str
    '''expand command variable(s) in command string to fullpath
    by searching the PATH for the command
    Returns substituted string
    Raises ValueError on error or not found
    '''

    while True:
        m = REGEX_EXPAND_CMD.search(cmd_str)
        if m is None:
            break

        cmd = m.groups()[0]
        fullpath = search_path(cmd)
        cmd_var = '${%s}' % cmd
        cmd_str = cmd_str.replace(cmd_var, fullpath)

    return cmd_str


def cat_file(filename):
    # type: (str) -> None
    '''display file contents
    May raise OSError, IOError
    '''

    if not os.path.isfile(filename):
        raise OSError(errno.ENOENT, 'No such file', filename)

    f = open(filename, 'rb')
    with f:
        while True:
            data = f.read(64 * 1024)
            if not data:
                break

            sys.stdout.write(data)

    sys.stdout.flush()

# EOB
