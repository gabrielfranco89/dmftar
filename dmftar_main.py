#! /usr/bin/env python
#
#   dmftar_main.py   WJ114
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

try:
    from typing import List, Optional   # pylint: disable=I0011,W0611
except ImportError:
    pass

from dmftar import bytesize, remote, verify_content, interactive
from dmftar.stdio import warning, error, debug
from dmftar.archive import Archive
from dmftar.checksum import Checksum
from dmftar.config import Config

import dmftar.stdio
dmftar.stdio.PROG = 'dmftar'

# set program name
PROG = dmftar.stdio.PROG

VERSION = '1.4.2'


class Args(object):
    '''represents program arguments'''

    def __init__(self):
        # type: () -> None
        '''initialise instance'''

        self.tar_subcommand = None  # type: Optional[str]
        self.remote = None          # type: Optional[str]
        self.archive_dir = None     # type: Optional[str]
        self.patterns = []          # type: List[str]
        self.force_local = False
        self.opt_null = False
        self.regen_index = False
        self.regen_checksum = False

    def short_usage(self):
        # type: () -> None
        '''display short usage information'''

        print ('''usage: %s -c       [options] -f [[USER@]REMOTE:]DEST/ '''
               '''[FILE|DIR ..]
or:    %s -x       [options] -f [[USER@]REMOTE:]DIR/ [PATTERN ..]
or:    %s -t|-d|-V [options] -f [[USER@]REMOTE:]DIR/
or:    %s -i                 -f DIR/''' % (PROG, PROG, PROG, PROG))

    def usage(self, conf):
        # type: (Config) -> None
        '''display usage information'''

        self.short_usage()
        print ('''  -h, --help               Display this information
  -c, --create             Create a new archive
  -t, --list               List archive contents
  -x, --extract            Extract archive
  -d, --download           Download remote archive
  -V, --verify             Verify volume checksums
      --verify-content     Compare archive index with directory entries
  -i, --interactive        Interactively browse and extract local archive
      --regen-index        Re-create the index files
      --regen-checksum     Re-create volume checksums
      --delete-archive     Delete archive (no questions asked)
  -f, --archive=DIR        Set local or remote archive directory

options:
      --force-local        Archive dir is local even if it has a colon
  -L, --tape-length=SIZE   Set volume size (default is '%s')
  -o, --options=OPTIONS    Pass extra options to 'tar'
      --tar=BINARY         Set path to GNU tar binary (default is '%s')
      --checksum=CHECKSUM  Set checksum algorithm (default is '%s')
      --no-checksum        Skip all checksumming
      --keep-cache         Do not delete any downloaded volumes
      --conf=CONFIGFILE    Change config file (default is '%s')
      --files-from=FILE    Extract members listed in file
      --files-from0=FILE   Extract null-terminated members listed in file
  -v, --verbose            Show verbose output
  -q, --quiet              Suppress informational messages
      --debug              Show debug output
      --version            Display version number and exit

Supported checksum algorithms are:''' %
               (bytesize.sprint(conf.volume_size), conf.tar_binary,
                conf.algorithm, Config.DEFAULT_CONFIG))

        # print list of supported checksumming algorithms
        print ' ',
        for algo in Checksum.algorithms():
            print algo,
        print

    def get_options(self, conf):
        # type: (Config) -> bool
        '''parse command-line arguments
        Returns True on success, False on error
        '''

        if len(sys.argv) <= 1:
            self.usage(conf)
            sys.exit(1)

        try:
            opts, args = getopt.getopt(sys.argv[1:], 'hctxdVif:L:o:vq',
                                       ['help', 'create', 'list', 'extract',
                                        'download', 'verify',
                                        'verify-content', 'interactive',
                                        'regen-index', 'regen-checksum',
                                        'delete-archive',
                                        'archive=', 'force-local',
                                        'tape-length=', 'options=', 'tar=',
                                        'checksum=', 'no-checksum',
                                        'keep-cache', 'conf=',
                                        'files-from=', 'files-from0=',
                                        'verbose', 'quiet', 'debug',
                                        'version'])
        except getopt.GetoptError as reason:
            print '%s: %s' % (PROG, reason)
            sys.exit(1)

        cfg_filename = None

        # pre-parse options that exit the program or change output settings
        # or change the config file
        for opt, optarg in opts:
            if opt in ('-h', '--help'):
                self.usage(conf)
                sys.exit(1)

            elif opt == '--conf':
                cfg_filename = optarg

            elif opt in ('-v', '--verbose'):
                if not conf.set('verbose', True):
                    return False

            elif opt in ('-q', '--quiet'):
                if not conf.set('quiet', True):
                    return False

            elif opt == '--debug':
                if not conf.set('debug', True):
                    return False

            elif opt == '--version':
                print '%s version %s' % (PROG, VERSION)
                print 'Copyright 2014-2017 SURFsara'
                sys.exit(0)

        # load the config file
        conf.load(cfg_filename, hard_fail=cfg_filename is not None)

        # parse all other options
        for opt, optarg in opts:
            if opt in ('-h', '--help', '--conf', '--version'):
                # already handled by pre-parse phase
                pass

            elif opt in ('-c', '--create'):
                if self.tar_subcommand is None:
                    self.tar_subcommand = '-c'
                elif self.tar_subcommand != '-c':
                    print ("%s: options '%s' and '%s' can not be combined" %
                           (PROG, opt, self.tar_subcommand))
                    return False

            elif opt in ('-t', '--list'):
                if self.tar_subcommand is None:
                    self.tar_subcommand = '-t'
                elif self.tar_subcommand != '-t':
                    print ("%s: options '%s' and '%s' can not be combined" %
                           (PROG, opt, self.tar_subcommand))
                    return False

            elif opt in ('-x', '--extract'):
                if self.tar_subcommand is None:
                    self.tar_subcommand = '-x'
                elif self.tar_subcommand != '-x':
                    print ("%s: options '%s' and '%s' can not be combined" %
                           (PROG, opt, self.tar_subcommand))
                    return False

            elif opt in ('-d', '--download'):
                if self.tar_subcommand is None:
                    self.tar_subcommand = '--download'
                elif self.tar_subcommand != '--download':
                    print ("%s: options '%s' and '%s' can not be combined" %
                           (PROG, opt, self.tar_subcommand))
                    return False

            elif opt in ('-V', '--verify'):
                if self.tar_subcommand is None:
                    self.tar_subcommand = '--verify'
                elif self.tar_subcommand != '--verify':
                    print ("%s: options '%s' and '%s' can not be combined" %
                           (PROG, opt, self.tar_subcommand))
                    return False

            elif opt == '--verify-content':
                if self.tar_subcommand is None:
                    self.tar_subcommand = '--verify-content'
                elif self.tar_subcommand != '--verify-content':
                    print ("%s: options '%s' and '%s' can not be combined" %
                           (PROG, opt, self.tar_subcommand))
                    return False

            elif opt in ('-i', '--interactive'):
                if self.tar_subcommand is None:
                    self.tar_subcommand = '--interactive'
                elif self.tar_subcommand != '--interactive':
                    print ("%s: options '%s' and '%s' can not be combined" %
                           (PROG, opt, self.tar_subcommand))
                    return False

            elif opt == '--regen-index':
                # we need to pass this to the volume-changer
                # so also use conf.set()
                if not conf.set('regen_index', True):
                    return False

                self.regen_index = True
                if self.tar_subcommand is None:
                    self.tar_subcommand = '--regen'
                elif self.tar_subcommand != '--regen':
                    print ("%s: options '%s' and '%s' can not be combined" %
                           (PROG, opt, self.tar_subcommand))
                    return False

            elif opt == '--regen-checksum':
                # we need to pass this to the volume-changer
                # so also use conf.set()
                if not conf.set('regen_checksum', True):
                    return False

                self.regen_checksum = True
                if self.tar_subcommand is None:
                    self.tar_subcommand = '--regen'
                elif self.tar_subcommand != '--regen':
                    print ("%s: options '%s' and '%s' can not be combined" %
                           (PROG, opt, self.tar_subcommand))
                    return False

            elif opt == '--delete-archive':
                if '--delete-archive' not in sys.argv:
                    print ("%s: You must type '--delete-archive' out full "
                           "if you wish to delete an archive" % PROG)
                    return False

                if self.tar_subcommand is None:
                    self.tar_subcommand = '--delete-archive'
                elif self.tar_subcommand != '--delete-archive':
                    print ("%s: options '%s' and '%s' can not be combined" %
                           (PROG, opt, self.tar_subcommand))
                    return False

            elif opt in ('-f', '--archive'):
                self.archive_dir = optarg

            elif opt == '--force-local':
                if not conf.set('force_local', True):
                    return False

                self.force_local = True

            elif opt in ('-o', '--options'):
                if not conf.set('tar_options', optarg):
                    return False

            elif opt in ('-L', '--tape-length'):
                if not conf.set('volume_size', optarg):
                    return False

            elif opt == '--tar':
                if not conf.set('tar_binary', optarg):
                    return False

            elif opt == '--checksum':
                if not conf.set('algorithm', optarg):
                    return False

            elif opt == '--no-checksum':
                if not conf.set('checksumming', False):
                    return False

            elif opt == '--keep-cache':
                if not conf.set('keep_cache', True):
                    return False

            elif opt == '--files-from':
                conf.from_file = optarg

            elif opt == '--files-from0':
                conf.from_file = optarg
                conf.opt_null = True

            elif opt in ('-v', '--verbose'):
                if not conf.set('verbose', True):
                    return False

            elif opt in ('-q', '--quiet'):
                if not conf.set('quiet', True):
                    return False

            elif opt == '--debug':
                if not conf.set('debug', True):
                    return False

        # check that an action was given
        if self.tar_subcommand is None:
            print ('%s: you must select an action, such as '
                   '--create, --list, --extract' % PROG)
            return False

        if self.archive_dir is None:
            print ("%s: no archive directory given (use option '-f')" %
                   PROG)
            return False

        if not self.check_args(args):
            debug('check_args() error')
            return False

        if self.tar_subcommand == '--verify' and not conf.checksumming:
            warning('checksumming was disabled, auto-enabling it')
            conf.checksumming = True

        if self.regen_checksum and conf.checksumming:
            # disable checksumming during staging
            conf.checksumming = False

        if conf.from_file and self.tar_subcommand != '-x':
            warning('option --from-file only works for --extract')

        if self.remote is not None:
            # require cmd_rsh and cmd_rcp
            if conf.cmd_rsh is None:
                error('the configured rsh command was not found on PATH')
                return False
            else:
                remote.init_cmd_rsh(conf.cmd_rsh)

            if conf.cmd_rcp is None:
                error('the configured rcp command was not found on PATH')
                return False
            else:
                remote.init_cmd_rcp(conf.cmd_rcp)

            # check that rsh to remote address is working
            if not remote.test_rsh(self.remote):
                return False

        # 'propagate' variables
        conf.remote = self.remote
        conf.archive_dir = self.archive_dir

        if self.tar_subcommand == '-c':
            # FIXME move this check elsewhere
            # option: create archive
            # do not overwrite existing archives
            if not self.check_archive_already_exists():
                debug('archive already exists')
                return False

        return True

    def check_args(self, args):
        # type: (List[str]) -> bool
        '''check command-line arguments
        Returns True on success
        '''

        # args is only meaningful for --create and --extract (for now)
        if args and self.tar_subcommand in ('-t', '--download',
                                            '--verify',
                                            '--verify-content',
                                            '--interactive',
                                            '--regen',
                                            '--delete-archive'):
            error('too many command-line arguments given')
            return False

        if self.tar_subcommand == '-c':
            if not args:
                self.short_usage()
                return False

            self.patterns = args
            debug('args.patterns = %s' % ' '.join(self.patterns))

        elif self.tar_subcommand == '-x':
            # TODO spellcheck patterns?
            self.patterns = args
            debug('args.patterns = %s' % ' '.join(self.patterns))

        # check given patterns
        for pattern in self.patterns:
            if pattern[0] == '-':
                error("pattern can not start with a hyphen '-' character")
                return False

        # get remote address from self.archive_dir
        # if force-local, then do not assume that ':' is a remote archive
        assert self.archive_dir is not None # this helps mypy
        if not self.force_local and ':' in self.archive_dir:
            remote_addr, remote_path = self.archive_dir.split(':', 1)
            if not remote_addr:
                error('invalid remote address')
                return False

            if not remote_path:
                error('remote path is missing')
                return False

            # It can be "USER@REMOTE", but no need to break that up
            # any further
            self.remote = remote_addr
            debug('args.remote = ' + self.remote)

            self.archive_dir = remote_path
        debug('args.archive_dir = %s' % self.archive_dir)

        # check out the given arguments
        if self.archive_dir[0] == '-':
            error("path can not start with a hyphen '-' character")
            return False

        return True

    def check_archive_already_exists(self):
        # type: () -> bool
        '''check whether archive dir already exists
        We want it to not exist, because we don't want to overwrite
        existing archives on create
        Because of that, (and because of coding style), this function
        returns False when it already exists, and True if it doesn't
        '''

        # FIXME this function should be a method of Archive?

        assert self.archive_dir is not None # this helps mypy

        if self.remote is None:
            try:
                if os.path.exists(self.archive_dir):
                    error('%s already exists' % self.archive_dir)
                    return False
            except OSError as err:
                error('stat failed %s: %s' % (self.archive_dir, err.strerror))
                return False

        else:
            # check whether remote archive already exists
            output, ok = remote.command(self.remote, ('exists ' +
                                                      self.archive_dir))
            if not ok:
                # remote error encountered
                debug('remote error encountered')
                return False

            assert output is not None # this helps mypy
            output = output.strip()
            if output == 'OK':
                # do not overwrite remote archive
                error('%s:%s already exists' % (self.remote,
                                                self.archive_dir))
                return False

            if output != 'NACK':
                debug('server output = %s' % output)
                raise ValueError('unexpected message from server')

        # it does not yet exist
        return True



def main():
    # type: () -> None
    '''main program'''

    conf = Config()
    args = Args()
    if not args.get_options(conf):
        debug('get_options error return, exiting')
        sys.exit(1)

    try:
        # check that we have GNU tar
        conf.require_gnu_tar()

        # put certain settings in environment for volume-changer
        if not conf.putenv():
            sys.exit(-1)

        # make archive object
        arch = Archive(conf)

        # do action
        if args.tar_subcommand == '-c':
            success = arch.create(args.patterns)
        elif args.tar_subcommand == '-t':
            success = arch.do_list()
        elif args.tar_subcommand == '-x':
            success = arch.extract(args.patterns)
        elif args.tar_subcommand == '--download':
            success = arch.download()
        elif args.tar_subcommand == '--verify':
            success = arch.verify()
            if success:
                print 'OK'
            #else: error message already printed
        elif args.tar_subcommand == '--verify-content':
            success = verify_content.verify_content(arch)
        elif args.tar_subcommand == '--interactive':
            success = interactive.shell(arch)
        elif args.tar_subcommand == '--regen':
            success = arch.regenerate()
        elif args.tar_subcommand == '--delete-archive':
            success = arch.delete()

    except KeyboardInterrupt:   # user hit Ctrl-C
        print
        sys.exit(127)
    finally:
        # delete temp file (if any)
        conf.cleanup()

    if not success:
        sys.exit(-1)
    #else: sys.exit(0)



if __name__ == '__main__':
    if not sys.stdout.isatty():
        # turn off debug color codes
        dmftar.stdio.DEBUG_COLORS = False

    try:
        # note: I don't like this coding style of using main(), but
        # it does scope local vars nicely
        main()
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

# EOB
