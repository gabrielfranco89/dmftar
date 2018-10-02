#
#   dmftar env.py  WJ114
#   Copyright 2014 SURFsara
#

'''generic functions that didn't fit elsewhere'''

import os
import sys
import re

try:
    from typing import Iterator, Dict, List, Optional   # pylint: disable=I0011,W0611
except ImportError:
    pass

from dmftar.stdio import error

# matches "${cmd}" syntax
REGEX_EXPAND_CMD = re.compile(r'\$\{([a-zA-Z0-9_+-]+)\}')


def read_nul_strings(f):
    # type: (file) -> Iterator[str]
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
        # FIXME I think this should be recoded: if part in symbols and symbols[part] ?
        for symbol in symbols:
            if symbol in part:
                assert symbols[symbol] is not None
                part = part.replace(symbol, symbols[symbol])

        if not part:
            continue

        cmd_arr.append(part)

    return cmd_arr


def mkdir_p(dirname, mode=0750):
    # type: (str, int) -> bool
    '''make directory, like mkdir -p
    Returns True on success, False on error
    '''

    if os.path.isdir(dirname):
        # already exists
        # it's OK
        return True

    # path already exists as file?
    if os.path.exists(dirname):
        error('%s: not a directory' % dirname)
        return False

    # make dir + leading dirs
    try:
        os.makedirs(dirname, mode)
    except OSError as err:
        error('failed to make directory %s: %s' % (dirname, err.strerror))
        return False

    return True


def search_path(cmd):
    # type: (str) -> Optional[str]
    '''search the PATH for the location of cmd
    Returns fullpath, or None when not found
    '''

    # maybe a full path was given
    path, _ = os.path.split(cmd)
    if path and os.path.isfile(cmd) and os.access(cmd, os.X_OK):
        return cmd

    # search the PATH environment variable
    if 'PATH' not in os.environ:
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
        if fullpath is None:
            raise ValueError('%s: command not found in PATH' % cmd)

        cmd_var = '${%s}' % cmd
        cmd_str = cmd_str.replace(cmd_var, fullpath)

    return cmd_str


def cat_file(filename):
    # type: (str) -> bool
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
            try:
                data = f.read(64 * 1024)
            except IOError as err:
                sys.stdout.flush()
                error('read error: %s: %s' % (filename, err.strerror))
                return False

            if not data:
                break

            sys.stdout.write(data)

    sys.stdout.flush()
    return True

# EOB
