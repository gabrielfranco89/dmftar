#
#   dmftar stdio.py  WJ114
#   Copyright 2014 SURFsara
#

'''stdio functions for printing messages to console'''

import os
import sys
import inspect
import tty
import termios

# set program name
PROG = os.path.splitext(os.path.basename(sys.argv[0]))[0]

QUIET = False
DEBUG = False
DEBUG_COLORS = True


def stdout(msg):
    # type: (str) -> None
    '''print message, if not quiet'''

    if not QUIET:
        print msg


def stderr(msg):
    # type: (str) -> None
    '''print message to stderr'''

    sys.stdout.flush()
    sys.stderr.write(msg + '\n')
    sys.stderr.flush()


def warning(msg):
    # type: (str) -> None
    '''print warning message'''

    if not QUIET:
        stderr(PROG + ': warning: ' + msg)


def error(msg):
    # type: (str) -> None
    '''print error message'''

    stderr(PROG + ': error: ' + msg)


def fatal(msg):
    # type: (str) -> None
    '''print fatal error message and exit'''

    stderr('\n\n' + PROG + ': fatal: ' + msg + '\n')
    sys.exit(-1)


def debug(msg):
    # type: (str) -> None
    '''print debug message'''

    if DEBUG:
        frames = inspect.stack()
        context = frames[1][0]
        try:
            if DEBUG_COLORS:
                sys.stdout.write('\x1b[32m')
            sys.stdout.write('%% %s %s(): ' % (PROG, frames[1][3]))
            if DEBUG_COLORS:
                sys.stdout.write('\x1b[0m')
            print msg

            # dump local vars
#            for local_var in context.f_locals:
#                if DEBUG_COLORS:
#                    sys.stdout.write('\x1b[32m')
#                print '%% %16s = ' % local_var,
#                if DEBUG_COLORS:
#                    sys.stdout.write('\x1b[0m')
#                print context.f_locals[local_var]
        finally:
            # break reference cycles in Python interpreter
            del context
            del frames


def getch():
    # type: () -> str
    '''Returns character read from stdin
    This implementation leaves ECHO enabled
    '''

    # Note: you should only use this when on a TTY;
    # use isatty() to find out

    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    try:
        tty.setraw(sys.stdin.fileno())
        ch = sys.stdin.read(1)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
    return ch

# EOB
