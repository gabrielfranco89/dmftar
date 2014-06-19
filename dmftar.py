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

'''tar directories on DMF dmapi filesystem
It uses GNU tar and its multiple-volumes feature
'''

import os
import sys
import getopt
import subprocess

from dmftar import stdio
from dmftar.stdio import error, debug
from dmftar.archive import Archive
from dmftar import bytesize, env, lib

# constants
PROG = 'dmftar'
EXTENSION = '.archived'
EXTENSION_LEN = len(EXTENSION)
TEMPFILE = '_dmftar_.tmp.'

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

KB = 1000
MB = 1000 * KB
GB = 1000 * MB
# default volume size
DEFAULT_VOLUME_SIZE = 10 * GB
VOLUME_SIZE = DEFAULT_VOLUME_SIZE

# command-line options
TAR_SUBCOMMAND = None
OPT_VERBOSE = False
OPT_NO_CHKSUM = False
TAR_OPTIONS = ''

SRCDIR = None
DSTDIR = None
TMPDIR = None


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
        if not lib.mkdir_p(DSTDIR):
            return False

    # make temp dir
    if not lib.mkdir_p(TMPDIR):
        return False

    return True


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

    error('%s requires GNU tar' % PROG)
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


def short_usage():
    '''display short usage information'''

    print ('''usage: %s -c [options] DIR/ [[USER@]REMOTE:]
or:    %s -t|-x|-d [options] [[USER@]REMOTE:]DIR%s/''' %
           (PROG,
            PROG,
            EXTENSION))


def usage():
    '''display usage information'''

    short_usage()

    print ('''  -h, --help              Display this information
  -c, --create            Create a new archive
  -t, --list              List archive contents
  -x, --extract           Extract archive
  -d, --download          Download archive
  -L, --tape-length=SIZE  Set volume size (default is '%s')
  -o, --options=OPTIONS   Pass extra options to 'tar'
      --tar=BINARY        Set path to GNU tar binary (default is '%s')
      --no-chksum         Skip all checksumming
  -v, --verbose           Show verbose output
  -q, --quiet             Suppress informational messages
      --debug             Show debug output

Copyright 2014 SURFsara''' %
           (bytesize.sprint(DEFAULT_VOLUME_SIZE), DEFAULT_TAR_BINARY))


def get_options():
    '''parse command-line options'''

    global TAR_SUBCOMMAND, OPT_NO_CHKSUM, OPT_VERBOSE
    global TAR_OPTIONS, VOLUME_SIZE, TAR_BINARY

    if len(sys.argv) <= 1:
        usage()
        sys.exit(1)

    try:
        opts, args = getopt.getopt(sys.argv[1:], 'hctxdo:L:vq',
                                   ['help', 'create', 'list', 'extract',
                                    'download', 'options=', 'tape-length=',
                                    'tar=', 'no-chksum',
                                    'verbose', 'quiet', 'debug'])
    except getopt.GetoptError as reason:
        print '%s: %s' % (PROG, reason)
        sys.exit(1)

    for opt, optarg in opts:
        if opt in ('-h', '--help'):
            usage()
            sys.exit(1)

        if opt in ('-c', '--create'):
            if TAR_SUBCOMMAND is None:
                TAR_SUBCOMMAND = '-c'
                env.TAR_SUBCOMMAND = '-c'
            elif TAR_SUBCOMMAND != '-c':
                print ("%s: options '%s' and '%s' can not be combined" %
                       PROG, opt, TAR_SUBCOMMAND)
                sys.exit(1)

            continue

        if opt in ('-t', '--list'):
            if TAR_SUBCOMMAND is None:
                TAR_SUBCOMMAND = '-t'
                env.TAR_SUBCOMMAND = '-t'
            elif TAR_SUBCOMMAND != '-t':
                print ("%s: options '%s' and '%s' can not be combined" %
                       PROG, opt, TAR_SUBCOMMAND)
                sys.exit(1)

            continue

        if opt in ('-x', '--extract'):
            if TAR_SUBCOMMAND is None:
                TAR_SUBCOMMAND = '-x'
                env.TAR_SUBCOMMAND = '-x'
            elif TAR_SUBCOMMAND != '-x':
                print ("%s: options '%s' and '%s' can not be combined" %
                       PROG, opt, TAR_SUBCOMMAND)
                sys.exit(1)

            continue

        if opt in ('-d', '--download'):
            if TAR_SUBCOMMAND is None:
                TAR_SUBCOMMAND = '-d'
                env.TAR_SUBCOMMAND = '-d'
            elif TAR_SUBCOMMAND != '-d':
                print ("%s: options '%s' and '%s' can not be combined" %
                       PROG, opt, TAR_SUBCOMMAND)
                sys.exit(1)

            continue

        if opt in ('-o', '--options'):
            TAR_OPTIONS = optarg
            env.TAR_OPTIONS = TAR_OPTIONS
            continue

        if opt in ('-L', '--tape-length'):
            try:
                VOLUME_SIZE = bytesize.parse(optarg)
            except ValueError:
                error("invalid value '%s' for tape length" % optarg)
                sys.exit(1)

            continue

        if opt == '--tar':
            TAR_BINARY = lib.search_path(optarg)
            if TAR_BINARY is None:
                error('invalid tar binary: %s' % optarg)
                sys.exit(1)

            # pass it on to volume-changer via environment variable
            os.environ['DMFTAR_BINARY'] = TAR_BINARY
            env.TAR_BINARY = TAR_BINARY
            continue

        if opt == '--no-chksum':
            OPT_NO_CHKSUM = True
            # pass it on to volume-changer via environment variable
            os.environ['DMFTAR_NO_CHKSUM'] = '1'
            continue

        if opt in ('-v', '--verbose'):
            OPT_VERBOSE = True
            env.OPT_VERBOSE = True
            continue

        if opt in ('-q', '--quiet'):
            stdio.QUIET = True
            # pass it on to volume-changer via environment variable
            os.environ['DMFTAR_QUIET'] = '1'
            continue

        if opt == '--debug':
            stdio.DEBUG = True
            # pass it on to volume-changer via environment variable
            os.environ['DMFTAR_DEBUG'] = '1'
            continue

    # check that an action was given
    if TAR_SUBCOMMAND is None:
        print ('%s: you must select --create, --list, or --extract' %
               PROG)
        sys.exit(1)

    if not check_args(args):
        sys.exit(1)


def check_args(args):
    '''check command-line arguments
    Returns True on success, False on error
    '''

    global SRCDIR, DSTDIR, TMPDIR, VOLUME_CHANGER

    if not args:
        short_usage()
        return False

    if TAR_SUBCOMMAND == '-c':
        if len(args) > 2:
            error('too many command-line arguments given')
            return False

        # when creating, second argument is remote address
        # and it can not have a remote path (sorry)
        if len(args) == 2:
            if ':' in args[1]:
                remote_addr, remote_path = args[1].split(':', 1)
                if remote_path != '':
                    error('remote address should be given as '
                          '[USER@]REMOTE[:]')
                    return False
            else:
                remote_addr = args[1]
            set_remote(remote_addr)

    elif len(args) > 1:
        error('too many command-line arguments given')
        return False

    # check out the given DIR argument
    arg = args[0]
    if not arg:
        error('invalid directory argument given')
        return False

    # remove trailing slashes
    arg = arg.rstrip(os.sep)

    if arg == '.' or '..' in arg or not arg:
        error('invalid directory argument given')
        return False

    # starting the archive filename with '-' is evil and thus illegal
    # as it's bound to give problems when passing to external commands
    if arg[0] == '-':
        error("path can not start with a hyphen '-' character")
        return False

    if ':' in arg and TAR_SUBCOMMAND in ('-t', '-x', '-d'):
        # remote path given
        remote_addr, path = arg.split(':', 1)
        set_remote(remote_addr)
        arg = path

        # check it _again_
        if not arg:
            error('no remote directory given')
            return False

        # remove trailing slashes
        arg = arg.rstrip(os.sep)

        if arg == '.' or '..' in arg or not arg:
            error('invalid remote directory given')
            return False

        # starting the archive filename with '-' is evil and thus illegal
        # as it's bound to give problems when passing to external commands
        if arg[0] == '-':
            error("path can not start with a hyphen '-' character")
            return False

    if ':' in arg:
        # consider ":" illegal
        # because GNU tar interprets it as remote archive
        # BSD tar treats it as a drive letter (?!)
        # ie. it gives problems
        error('invalid colon character ":" in path')
        return False

    # make source and destination paths, tmpdir path
    if TAR_SUBCOMMAND == '-c':
        SRCDIR = arg
        DSTDIR = SRCDIR + EXTENSION
        TMPDIR = DSTDIR
    elif TAR_SUBCOMMAND in ('-t', '-x', '-d'):
        DSTDIR = arg
        if arg[-EXTENSION_LEN:] != EXTENSION:
            error("directory argument should end with '%s'" % EXTENSION)
            return False
        SRCDIR = arg[:-EXTENSION_LEN]
        TMPDIR = DSTDIR

#    elif TAR_SUBCOMMAND in ('-t', '-d'):
#        # for --list, src and dst are reverse
#        SRCDIR = arg
#        if arg[-EXTENSION_LEN:] != EXTENSION:
#            error("directory argument should end with '%s'" % EXTENSION)
#            return False
#
#        DSTDIR = arg[:-EXTENSION_LEN]
#        if not DSTDIR:
#            error('invalid directory argument given')
#            return False
#
#        TMPDIR = SRCDIR
    else:
        raise RuntimeError("unknown TAR_SUBCOMMAND: '%s'" % TAR_SUBCOMMAND)

    if REMOTE is None:
        if TAR_SUBCOMMAND == '-d':
            error('no remote address given')
            return False

        # check locally that directory exists
        if not os.path.exists(SRCDIR):
            error('%s: no such directory' % SRCDIR)
            return False

        if not os.path.isdir(SRCDIR):
            error('%s: not a directory' % SRCDIR)
            return False

    # volume-changer should be found in same dir as dmftar.py
    VOLUME_CHANGER = os.path.join(os.path.dirname(sys.argv[0]),
                                  VOLUME_CHANGER)
    if not os.path.exists(VOLUME_CHANGER):
        error('volume-changer script %s not found' % VOLUME_CHANGER)
        return False

    debug('SRCDIR = %s' % SRCDIR)
    debug('DSTDIR = %s' % DSTDIR)
    debug('TMPDIR = %s' % TMPDIR)

    return True



if __name__ == '__main__':
    get_options()
    require_gnu_tar()

    # FIXME change parameters, when get_options() changes
    arch = Archive(DSTDIR[:-EXTENSION_LEN], SRCDIR, REMOTE, VOLUME_SIZE)

    try:
        if not make_dirs():
            sys.exit(-1)

        test_rsh()

        if TAR_SUBCOMMAND == '-c':
            arch.create()
        elif TAR_SUBCOMMAND == '-t':
            arch.do_list()
        elif TAR_SUBCOMMAND == '-x':
            arch.extract()
        elif TAR_SUBCOMMAND == '-d':
            arch.download()
    except KeyboardInterrupt:   # user hit Ctrl-C
        print
        sys.exit(127)

# EOB
