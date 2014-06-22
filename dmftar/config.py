#
#   dmftar config.py  WJ114
#   Copyright 2014 SURFsara
#

'''implements class Config, that holds config parameters and options'''

import os
import sys
import subprocess
import hashlib

from dmftar import stdio, lib, bytesize
from dmftar.stdio import error, fatal, debug
from dmftar.checksum import Checksum


class Config(object):
    '''represents config parameters and options'''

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

    def load(self, filename=None):
        '''load config file'''

        # TODO implement Config.load()
        return True

    def set(self, var, val):
        '''set parameter or option
        Returns True on success, or False on error
        '''

        # some settings are mirrored elsewhere
        # btw, this is both clumsy and practical; it keeps the
        # other code simple and not dependent on config
        if var == 'verbose':
            self.verbose = val

        elif var == 'quiet':
            stdio.QUIET = self.quiet = val

        elif var == 'debug':
            stdio.DEBUG = self.debug = val

        elif var == 'tar_binary':
            self.tar_binary = lib.search_path(val)
            if self.tar_binary is None:
                error('invalid tar binary: %s' % val)
                return False

        elif var == 'tar_options':
            self.tar_options = val

        elif var == 'volume_size':
            self.volume_size = val
            if val <= 0:
                error('invalid volume size')
                return False

            if val < Config.MINIMUM_SIZE:
                error('volume size is too small; minimum is %s' %
                      bytesize.sprint(Config.MINIMUM_SIZE))
                return False

            if val > Config.MAXIMUM_SIZE:
                error('volume size is too large; maximum is %s' %
                      bytesize.sprint(Config.MAXIMUM_SIZE))
                return False

        elif var == 'volume_changer':
            self.volume_changer = val

        elif var == 'checksumming':
            self.checksumming = val

        elif var == 'algorithm':
            try:
                _ = hashlib.new(val)
            except ValueError:
                error('unsupported checksumming algorithm: %s' % val)
                return False
            else:
                self.algorithm = val

        else:
            error('unknown config parameter: %s' % var)
            return False

        return True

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

        try:
            self.tar_binary = os.environ['DMFTAR_BINARY']
        except KeyError:
            pass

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
