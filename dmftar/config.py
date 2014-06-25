#
#   dmftar config.py  WJ114
#   Copyright 2014 SURFsara
#

'''implements class Config, that holds config parameters and options'''

import os
import sys
import subprocess
import hashlib

from dmftar import bytesize, lib, remote, stdio
from dmftar.stdio import error, fatal, debug
from dmftar.checksum import Checksum


class Config(object):
    '''represents config parameters and options'''

    DEFAULT_CONFIG = '/etc/dmftar.conf'
    DEFAULT_RC = '.dmftar.conf'

    KB = 1000
    MB = 1000 * KB
    GB = 1000 * MB
    TB = 1000 * GB
    # default volume size
    DEFAULT_VOLUME_SIZE = 10 * GB
    MINIMUM_SIZE = 200 * MB
    MAXIMUM_SIZE = 50 * TB

    # Note: This must be a GNU tar command
    DEFAULT_TAR_BINARY = 'tar'
    DEFAULT_VOLUME_CHANGER = 'dmftar-volume-changer.py'

    def __init__(self):
        '''initialise instance'''

        self.verbose = False
        self.quiet = False
        self.debug = False
        self.tar_binary = Config.DEFAULT_TAR_BINARY
        self.tar_options = ''
        self.volume_size = Config.DEFAULT_VOLUME_SIZE
        # volume-changer should be found in same dir as main program
        self.volume_changer = os.path.join(os.path.dirname(sys.argv[0]),
                                           Config.DEFAULT_VOLUME_CHANGER)
        self.checksumming = True
        self.algorithm = Checksum.DEFAULT_ALGORITHM

        self.cmd_rsh = remote.CMD_RSH
        self.cmd_rcp = remote.CMD_RCP
        self.force_local = False

    def load(self, filename=None, hard_fail=False):
        '''load config file'''

        if filename is None:
            # load system-wide config
            if not self.load(Config.DEFAULT_CONFIG):
                return False

            try:
                home = os.environ['HOME']
            except KeyError:
                return True

            # load ~/.configrc
            if not self.load(os.path.join(home, Config.DEFAULT_RC)):
                return False

            return True

        debug('reading config %s' % filename)
        try:
            f = open(filename)
        except IOError as err:
            if hard_fail:
                error('failed to open %s: %s' % (filename, err.strerror))
                return False

            # it is not a hard error
            debug('failed to open %s: %s' % (filename, err.strerror))
            return True

        errors = 0
        with f:
            lineno = 0
            for line in f:
                lineno += 1
                line = line.strip()
                if not line:
                    continue

                if line[0] == '#':
                    # skip comments
                    continue

                try:
                    key, value = line.split('=', 1)
                except ValueError:
                    error('%s:%d: syntax error' % (filename, lineno))
                    errors += 1
                    continue

                key = key.strip()
                if not key:
                    error('%s:%d: syntax error' % (filename, lineno))
                    errors += 1
                    continue

                value = value.strip()
                if not value:
                    error('%s:%d: syntax error' % (filename, lineno))
                    errors += 1
                    continue

                if not self.set(key, value, filename, lineno):
                    errors += 1

        return errors == 0

    def set(self, var, val, filename=None, lineno=-1):
        '''set parameter or option
        Returns True on success, or False on error
        '''

        # some settings are mirrored elsewhere
        # btw, this is both clumsy and practical; it keeps the
        # other code simple and not everything dependent on config
        if var == 'verbose':
            self.verbose, ok = Config.set_boolean(var, val, filename, lineno)
            if not ok:
                return False

            debug('config.verbose = %s' % self.verbose)

        elif var == 'quiet':
            self.quiet, ok = Config.set_boolean(var, val, filename, lineno)
            if not ok:
                return False

            stdio.QUIET = self.quiet
            debug('config.quiet = %s' % self.quiet)

        elif var == 'debug':
            self.debug, ok = Config.set_boolean(var, val, filename, lineno)
            if not ok:
                return False

            stdio.DEBUG = self.debug
            debug('config.debug = %s' % self.debug)

        elif var == 'tar_binary':
            self.tar_binary = lib.search_path(val)
            if self.tar_binary is None:
                Config.error(filename, lineno, 'invalid tar binary: %s' % val)
                return False

            debug('config.tar_binary = %s' % self.tar_binary)

        elif var == 'tar_options':
            self.tar_options = val
            debug('config.tar_options = %s' % self.tar_options)

        elif var == 'volume_size':
            try:
                size = bytesize.parse(val)
            except ValueError:
                Config.error(filename, lineno,
                             "invalid volume size: '%s'" % val)
                return False

            if size <= 0:
                Config.error(filename, lineno, 'invalid volume size')
                return False

            if size < Config.MINIMUM_SIZE:
                Config.error(filename, lineno,
                             'volume size is too small; minimum is %s' %
                             bytesize.sprint(Config.MINIMUM_SIZE))
                return False

            if size > Config.MAXIMUM_SIZE:
                Config.error(filename, lineno,
                             'volume size is too large; maximum is %s' %
                             bytesize.sprint(Config.MAXIMUM_SIZE))
                return False

            self.volume_size = size
            debug('config.volume_size = %d' % self.volume_size)

        elif var == 'volume_changer':
            self.volume_changer = val
            debug('config.volume_changer = %s' % self.volume_changer)

        elif var == 'checksumming':
            self.checksumming, ok = Config.set_boolean(var, val, filename,
                                                       lineno)
            if not ok:
                return False

            debug('config.checksumming = %s' % self.checksumming)

        elif var == 'algorithm':
            try:
                _ = hashlib.new(val)
            except ValueError:
                Config.error(filename, lineno,
                             'unsupported checksumming algorithm: %s' % val)
                return False
            else:
                self.algorithm = val
                debug('config.algorithm = %s' % self.algorithm)

        elif var == 'cmd_rsh':
            if not val:
                Config.error(filename, lineno, 'invalid remote-shell command')
                return False

            remote.CMD_RSH = self.cmd_rsh = val
            debug('config.cmd_rsh = %s' % self.cmd_rsh)

        elif var == 'cmd_rcp':
            if not val:
                Config.error(filename, lineno, 'invalid remote-copy command')
                return False

            remote.CMD_RCP = self.cmd_rcp = val
            debug('config.cmd_rcp = %s' % self.cmd_rcp)

        elif var == 'force_local':
            self.force_local, ok = Config.set_boolean(var, val, filename,
                                                      lineno)
            if not ok:
                return False

            debug('config.force_local = %s' % self.force_local)

        else:
            Config.error(filename, lineno,
                         'unknown config parameter: %s' % var)
            return False

        return True

    @staticmethod
    def set_boolean(var, value, filename=None, lineno=-1):
        '''Interpret string value as boolean parameter
        Returns pair: bool, ok
        '''

        if type(value) == type(True):
            # value already is a boolean
            return value, True

        value = value.lower()
        if value in ('1', 'yes', 'on', 'true'):
            return True, True

        if value in ('0', 'no', 'off', 'false'):
            return False, True

        if filename is None:
            stdio.error('invalid boolean value: %s = %s' % (var, value))
        else:
            Config.error(filename, lineno,
                         'invalid boolean value: %s = %s' % (var, value))
        return False, False

    @staticmethod
    def error(filename, lineno, msg):
        '''print error message with filename + line number'''

        if filename is None:
            stdio.error(msg)
        else:
            stdio.error('%s:%d: %s' % (filename, lineno, msg))

    def getenv(self):
        '''get certain config settings from environment vars
        Exits on errors
        '''

        # this is a local function, just for scoping
        def boolean_getenv(var, default_value):
            '''get boolean value from environment variable'''

            if not var in os.environ:
                return default_value

            val = os.environ[var]
            val = val.lower()
            if val in ('1', 'yes', 'on', 'true'):
                return True

            if val in ('0', 'no', 'off', 'false'):
                return False

            debug('%s = %s' % (var, val))
            fatal('invalid value in environment variable %s' % var)

        stdio.QUIET = self.quiet = boolean_getenv('DMFTAR_QUIET', self.quiet)
        stdio.DEBUG = self.debug = boolean_getenv('DMFTAR_DEBUG', self.debug)
        self.checksumming = boolean_getenv('DMFTAR_CHKSUM', self.checksumming)
        self.force_local = boolean_getenv('DMFTAR_FORCE_LOCAL',
                                          self.force_local)
        try:
            self.tar_binary = os.environ['DMFTAR_BINARY']
        except KeyError:
            pass

        # FIXME what about tar_options? verbose? etc.
        # FIXME maybe better to write to temp file?

        try:
            self.algorithm = os.environ['DMFTAR_ALGO']
        except KeyError:
            self.algorithm = Checksum.DEFAULT_ALGORITHM

    def putenv(self):
        '''put certain config settings in the environment'''

        # this is a local function, just for scoping
        def boolean_setenv(var, val):
            '''put boolean variable in the environment'''

            if val:
                env_val = '1'
            else:
                env_val = '0'

            os.environ[var] = env_val

        boolean_setenv('DMFTAR_QUIET', self.quiet)
        boolean_setenv('DMFTAR_DEBUG', self.debug)
        boolean_setenv('DMFTAR_CHKSUM', self.checksumming)
        boolean_setenv('DMFTAR_FORCE_LOCAL', self.force_local)

        os.environ['DMFTAR_BINARY'] = self.tar_binary
        os.environ['DMFTAR_ALGO'] = self.algorithm

    def require_gnu_tar(self):
        '''verify that we have GNU tar
        Exit on error
        '''

        debug('running %s --version' % self.tar_binary)
        sys.stdout.flush()
        try:
            f = subprocess.Popen([self.tar_binary, '--version'], shell=False,
                                  bufsize=4096, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT).stdout
        except OSError as err:
            error('%s: %s' % (self.tar_binary, err.strerror))
            sys.exit(-1)

        with f:
            for line in f:
                if 'GNU ' in line:
                    return

        fatal('%s requires GNU tar' % stdio.PROG)

# EOB
