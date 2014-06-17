#
#   dmftar stdio.py  WJ114
#   Copyright 2014 SURFsara
#

'''stdio functions for printing messages to console'''

import os
import sys

# set program name
PROG = os.path.splitext(os.path.basename(sys.argv[0]))[0]

QUIET = False
DEBUG = False


def stdout(msg):
    '''print message, if not quiet'''

    if not QUIET:
        print msg


def stderr(msg):
    '''print message to stderr'''

    sys.stdout.flush()
    sys.stderr.write(msg + '\n')
    sys.stderr.flush()


def warning(msg):
    '''print warning message'''

    if not QUIET:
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

    if DEBUG:
        stderr('TD ' + PROG + ': ' + msg)

# EOB
