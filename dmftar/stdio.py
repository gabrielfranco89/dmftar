#
#   dmftar stdio.py  WJ114
#   Copyright 2014 SURFsara
#
#   Licensed under the Apache License, Version 2.0 (the "License");
#   you may not use this file except in compliance with the License.
#   You may obtain a copy of the License at
#
#       http://www.apache.org/licenses/LICENSE-2.0
#
#   Unless required by applicable law or agreed to in writing, software
#   distributed under the License is distributed on an "AS IS" BASIS,
#   WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#   See the License for the specific language governing permissions and
#   limitations under the License.
#

'''stdio functions for printing messages to console'''

import os
import sys
import inspect

# set program name
PROG = os.path.splitext(os.path.basename(sys.argv[0]))[0]

QUIET = False
DEBUG = False
DEBUG_COLORS = True


def stdout(msg: str) -> None:
    '''print message, if not quiet'''

    if not QUIET:
        print(msg)


def stderr(msg: str) -> None:
    '''print message to stderr'''

    sys.stdout.flush()
    sys.stderr.write(msg + '\n')
    sys.stderr.flush()


def warning(msg: str) -> None:
    '''print warning message'''

    if not QUIET:
        stderr(PROG + ': warning: ' + msg)


def error(msg: str) -> None:
    '''print error message'''

    stderr(PROG + ': error: ' + msg)


def debug(msg: str) -> None:
    '''print debug message'''

    if DEBUG:
        frames = inspect.stack()
#        context = frames[1][0]
        try:
            if DEBUG_COLORS:
                sys.stdout.write('\x1b[32m')
            sys.stdout.write(f'% {PROG} {frames[1][3]}(): ')
            if DEBUG_COLORS:
                sys.stdout.write('\x1b[0m')
            print(msg)

            # dump local vars
#            for local_var in context.f_locals:
#                if DEBUG_COLORS:
#                    sys.stdout.write('\x1b[32m')
#                print(f'% {local_var:16} = ', end='')
#                if DEBUG_COLORS:
#                    sys.stdout.write('\x1b[0m')
#                print(context.f_locals[local_var])
        finally:
            # break reference cycles in Python interpreter
#            del context
            del frames


# EOB
