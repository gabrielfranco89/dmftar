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

from dmftar.stdio import error, debug
from dmftar.archive import Archive
from dmftar.config import Config
from dmftar import bytesize, env, lib, remote

# constants
PROG = 'dmftar'
VERSION = '0.5-beta'

EXTENSION = '.archived'
EXTENSION_LEN = len(EXTENSION)

REMOTE = None

# command-line options
TAR_SUBCOMMAND = None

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
      --version           Display version number and exit''' %
           (bytesize.sprint(Config.DEFAULT_VOLUME_SIZE),
            Config.DEFAULT_TAR_BINARY))


def get_options(conf):
    '''parse command-line options'''

    global TAR_SUBCOMMAND

    if len(sys.argv) <= 1:
        usage()
        sys.exit(1)

    try:
        opts, args = getopt.getopt(sys.argv[1:], 'hctxdo:L:vq',
                                   ['help', 'create', 'list', 'extract',
                                    'download', 'options=', 'tape-length=',
                                    'tar=', 'no-chksum',
                                    'verbose', 'quiet', 'debug', 'version'])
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
                return False

            continue

        if opt in ('-t', '--list'):
            if TAR_SUBCOMMAND is None:
                TAR_SUBCOMMAND = '-t'
                env.TAR_SUBCOMMAND = '-t'
            elif TAR_SUBCOMMAND != '-t':
                print ("%s: options '%s' and '%s' can not be combined" %
                       PROG, opt, TAR_SUBCOMMAND)
                return False

            continue

        if opt in ('-x', '--extract'):
            if TAR_SUBCOMMAND is None:
                TAR_SUBCOMMAND = '-x'
                env.TAR_SUBCOMMAND = '-x'
            elif TAR_SUBCOMMAND != '-x':
                print ("%s: options '%s' and '%s' can not be combined" %
                       PROG, opt, TAR_SUBCOMMAND)
                return False

            continue

        if opt in ('-d', '--download'):
            if TAR_SUBCOMMAND is None:
                TAR_SUBCOMMAND = '-d'
                env.TAR_SUBCOMMAND = '-d'
            elif TAR_SUBCOMMAND != '-d':
                print ("%s: options '%s' and '%s' can not be combined" %
                       PROG, opt, TAR_SUBCOMMAND)
                return False

            continue

        if opt in ('-o', '--options'):
            if not conf.set('tar_options', optarg):
                return False

            continue

        if opt in ('-L', '--tape-length'):
            try:
                volume_size = bytesize.parse(optarg)
            except ValueError:
                error("invalid value '%s' for volume size" % optarg)
                return False

            if not conf.set('volume_size', volume_size):
                return False

            continue

        if opt == '--tar':
            if not conf.set('tar_binary', optarg):
                return False

            continue

        if opt == '--no-chksum':
            if not conf.set('checksumming', False):
                return False

            continue

        if opt in ('-v', '--verbose'):
            if not conf.set('verbose', True):
                return False

            continue

        if opt in ('-q', '--quiet'):
            if not conf.set('quiet', True):
                return False

            continue

        if opt == '--debug':
            if not conf.set('debug', True):
                return False

            continue

        if opt == '--version':
            print '%s version %s' % (PROG, VERSION)
            print 'Copyright 2014 SURFsara'
            sys.exit(0)

    # check that an action was given
    if TAR_SUBCOMMAND is None:
        print ('%s: you must select --create, --list, or --extract' %
               PROG)
        return False

    if not check_args(args):
        return False

    return True


def check_args(args):
    '''check command-line arguments
    Returns True on success, False on error
    '''

    global SRCDIR, DSTDIR, TMPDIR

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
    env.VOLUME_CHANGER = os.path.join(os.path.dirname(sys.argv[0]),
                                      env.VOLUME_CHANGER)
    if not os.path.exists(env.VOLUME_CHANGER):
        error('volume-changer script %s not found' % env.VOLUME_CHANGER)
        return False

    debug('SRCDIR = %s' % SRCDIR)
    debug('DSTDIR = %s' % DSTDIR)
    debug('TMPDIR = %s' % TMPDIR)

    return True


def main():
    '''main program'''

    conf = Config()
    if not get_options(conf):
        debug('get_options error return, exiting')
        sys.exit(1)

    # check that we have GNU tar
    conf.require_gnu_tar()

    # put certain settings in environment for volume-changer
    conf.putenv()

    # FIXME change parameters, when get_options() changes
    arch = Archive(conf, DSTDIR[:-EXTENSION_LEN], SRCDIR, REMOTE)

    try:
        if not make_dirs():
            sys.exit(-1)

        if not remote.test_rsh(REMOTE):
            sys.exit(-1)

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


if __name__ == '__main__':
    # note: I don't like this coding style of using main(), but
    # it does scope local vars nicely
    main()

# EOB
