#
#   dmftar config.py  WJ114
#   Copyright 2014 SURFsara
#

'''implements class Config, that holds config parameters and options'''

import os
import sys
import subprocess
import errno
import tempfile
import hashlib

try:
    from typing import Tuple, Union, Optional   # pylint: disable=I0011,W0611
except ImportError:
    pass

from dmftar import bytesize, lib, remote, stdio
from dmftar.stdio import error, debug


class Config(object):
    '''represents config parameters and options'''

    DEFAULT_CONFIG = '$PREFIX/etc/dmftar.conf'
    DEFAULT_RC = '.dmftar.conf'

    KB = 1000
    MB = 1000 * KB
    GB = 1000 * MB
    TB = 1000 * GB
    # default volume size
    DEFAULT_VOLUME_SIZE = 10 * GB
    MINIMUM_SIZE = 200 * MB
    MAXIMUM_SIZE = 50 * TB
    DEFAULT_VOLBATCH_SIZE = 1 * TB

    # Note: This must be a GNU tar command
    DEFAULT_TAR_BINARY = '${tar}'
    DEFAULT_VOLUME_CHANGER = '${dmftar-volume-changer}'
    DEFAULT_ALGORITHM = 'md5'
    DEFAULT_CMD_RSH = ('${ssh} -o ConnectTimeout=10 '
                       '-o BatchMode=yes -q --')
    DEFAULT_CMD_RCP = ('${scp} -o ConnectTimeout=10 '
                       '-o BatchMode=yes -p $QUIET --')
    DEFAULT_CMD_DMGET = '${dmget} -n -q'
    DEFAULT_CMD_DMPUT = '${dmput} -n'
    DEFAULT_PIPE_CMD_DMGET_BATCH = '${dmget} -0 -n -q'
    DEFAULT_CMD_FIND_BATCH = '${find} $SRCDIR -print0'

    @staticmethod
    def find_config():
        # type: () -> None
        '''set the default config file'''

        # load system-wide config
        # DEFAULT_CONFIG contains $PREFIX
        # find out what the prefix is and substitute it
        filename = Config.DEFAULT_CONFIG
        prefix = os.path.abspath(os.path.dirname(sys.argv[0]))
        arr = prefix.split(os.sep)
        try:
            # remove last path element (the 'sbin' directory)
            arr.pop()
        except IndexError:
            prefix = ''
        else:
            prefix = os.sep.join(arr)
            if prefix == '/usr':
                prefix = ''

        # it's a little ugly changing a default setting just like that
        # but Python is a dynamic language, so we can
        Config.DEFAULT_CONFIG = filename.replace('$PREFIX', prefix)

    def __init__(self):
        # type: () -> None
        '''initialise instance
        May raise ValueError
        '''

        self.verbose = False
        self.quiet = False
        self.debug = False

        self.tar_options = ''
        self.volume_size = Config.DEFAULT_VOLUME_SIZE
        self.volbatch_size = Config.DEFAULT_VOLBATCH_SIZE
        self.checksumming = True
        self.algorithm = Config.DEFAULT_ALGORITHM

        # these command must be present on PATH
        # May raise ValueError
        self.tar_binary = lib.expand_cmd(Config.DEFAULT_TAR_BINARY)
        self.volume_changer = lib.expand_cmd(Config.DEFAULT_VOLUME_CHANGER)
        self.cmd_find_batch = lib.expand_cmd(Config.DEFAULT_CMD_FIND_BATCH)

        # these are not fatal
        try:
            # cmd_rsh may be missing if not using remote functionality
            self.cmd_rsh = lib.expand_cmd(Config.DEFAULT_CMD_RSH)   # type: Optional[str]
        except ValueError:
            self.cmd_rsh = None

        try:
            # cmd_rcp may be missing if not using remote functionality
            self.cmd_rcp = lib.expand_cmd(Config.DEFAULT_CMD_RCP)   # type: Optional[str]
        except ValueError:
            self.cmd_rcp = None

        try:
            # cmd_dmget may be missing (eg, local workstation)
            self.cmd_dmget = lib.expand_cmd(Config.DEFAULT_CMD_DMGET)   # type: Optional[str]
        except ValueError:
            self.cmd_dmget = None

        try:
            # cmd_dmput may be missing (eg, local workstation)
            self.cmd_dmput = lib.expand_cmd(Config.DEFAULT_CMD_DMPUT)   # type: Optional[str]
        except ValueError:
            self.cmd_dmput = None

        try:
            # may be missing if we don't have dmget
            self.pipe_cmd_dmget_batch = lib.expand_cmd( \
                Config.DEFAULT_PIPE_CMD_DMGET_BATCH)    # type: Optional[str]
        except ValueError as err:
            # only fatal if we do have dmget
            if self.cmd_dmget is not None:
                # re-raise ValueError
                raise err
            else:
                self.pipe_cmd_dmget_batch = None

        # well ... these are not a truly config variables;
        # just command-line options and temp vars passed via Config object
        # I call them 'parameters';
        # they are not loaded in 'pure' mode, but they are
        # present in the temp file for passing them from the
        # main program to the volume-changer
        self.force_local = False
        self.keep_cache = False
        self.from_file = None   # type: Optional[str]
        self.opt_null = False
        self.regen_index = False
        self.regen_checksum = False
        self.volbatch_start = 1
        self.remote = None      # type: Optional[str]
        self.archive_dir = None # type: Optional[str]
        self.tmpfile = None     # type: Optional[str]

        if '$PREFIX' in Config.DEFAULT_CONFIG:
            Config.find_config()

    def load(self, filename=None, hard_fail=False, pure=True):
        # type: (str, bool, bool) -> bool
        '''load config file
        if hard_fail returns False on error
        if pure then only 'true' configurables are loaded,
        else it also loads parameters passed between main program
        and the volume-changer
        '''

        if filename is None:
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
        try:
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
                    if not self.set_value(key, value, filename, lineno, pure):
                        errors += 1
        except IOError as err:
            error('read error: %s: %s' % (filename, err.strerror))
            return False

        return errors == 0

    def load_params(self, filename):
        # type: (str) -> bool
        '''load parameters'''

        return self.load(filename, hard_fail=True, pure=False)

    def set_value(self, var, val, filename=None, lineno=-1, pure=True):
        # type: (str, Union[str, bool], str, int, bool) -> bool
        '''set value
        Returns True on success, or False on error
        '''

        # just a wrapper around set(), but note
        # the different default in argument 'pure'
        return self.set(var, val, filename, lineno, pure)

    def set(self, var, val, filename=None, lineno=-1, pure=False):
        # type: (str, Union[str, bool], str, int, bool) -> bool
        '''set config setting or parameter
        Returns True on success, or False on error
        '''

        # note the default pure=False, meaning that
        # we can set parameters that do not belong in config files
        # This is notably used by dmftar_main.get_options()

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
            assert isinstance(val, str)
            if not val:
                try:
                    val = lib.expand_cmd(Config.DEFAULT_TAR_BINARY)
                except ValueError as err:
                    Config.error(filename, lineno,
                                 'invalid tar binary: %s; %s' % (val, err))
                    return False

            self.tar_binary = lib.search_path(val)  # type: ignore  # Optional[str]
            if self.tar_binary is None:
                Config.error(filename, lineno,
                             'invalid tar binary: %s' % val)
                return False

            debug('config.tar_binary = %s' % self.tar_binary)

        elif var == 'tar_options':
            assert isinstance(val, str)
            if not val:
                self.tar_options = ''
            else:
                self.tar_options = val

            debug('config.tar_options = %s' % self.tar_options)

        elif var == 'volume_size':
            assert isinstance(val, str)
            size = 0
            if not val:
                size = Config.DEFAULT_VOLUME_SIZE
            else:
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

        elif var == 'volbatch_size':
            assert isinstance(val, str)
            size = 0
            if not val:
                size = Config.DEFAULT_VOLBATCH_SIZE
            else:
                try:
                    size = bytesize.parse(val)
                except ValueError:
                    Config.error(filename, lineno,
                                 "invalid volbatch size: '%s'" % val)
                    return False

            if size <= 0:
                Config.error(filename, lineno, 'invalid volbatch size')
                return False

            if size < Config.MINIMUM_SIZE:
                Config.error(filename, lineno,
                             'volbatch size is too small; minimum is %s' %
                             bytesize.sprint(Config.MINIMUM_SIZE))
                return False

            if size > Config.MAXIMUM_SIZE:
                Config.error(filename, lineno,
                             'volbatch size is too large; maximum is %s' %
                             bytesize.sprint(Config.MAXIMUM_SIZE))
                return False

            self.volbatch_size = size
            debug('config.volbatch_size = %d' % self.volbatch_size)

        elif var == 'volume_changer':
            assert isinstance(val, str)
            if not val:
                try:
                    val = lib.expand_cmd(Config.DEFAULT_VOLUME_CHANGER)
                except ValueError as err:
                    Config.error(filename, lineno,
                                 'invalid volume changer: %s; %s' % (val,
                                                                     err))
                    return False

            self.volume_changer = lib.search_path(val)  # type: ignore  # Optional[str]
            if self.volume_changer is None:
                Config.error(filename, lineno,
                             'invalid volume changer: %s' % val)
                return False

            debug('config.volume_changer = %s' % self.volume_changer)

        elif var == 'checksumming':
            self.checksumming, ok = Config.set_boolean(var, val, filename,
                                                       lineno)
            if not ok:
                return False

            debug('config.checksumming = %s' % self.checksumming)

        elif var == 'algorithm':
            assert isinstance(val, str)
            if not val:
                val = Config.DEFAULT_ALGORITHM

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
            assert isinstance(val, str)
            if not val:
                try:
                    val = lib.expand_cmd(Config.DEFAULT_CMD_RSH)
                except ValueError as err:
                    Config.error(filename, lineno,
                                 'invalid rsh command: %s; %s' % (val, err))
                    return False

            self.cmd_rsh = val
            debug('config.cmd_rsh = %s' % self.cmd_rsh)
            remote.init_cmd_rsh(self.cmd_rsh)

        elif var == 'cmd_rcp':
            assert isinstance(val, str)
            if not val:
                try:
                    val = lib.expand_cmd(Config.DEFAULT_CMD_RCP)
                except ValueError as err:
                    Config.error(filename, lineno,
                                 'invalid rcp command: %s; %s' % (val, err))
                    return False

            remote.CMD_RCP = self.cmd_rcp = val
            debug('config.cmd_rcp = %s' % self.cmd_rcp)
            remote.init_cmd_rcp(self.cmd_rcp)

        elif var == 'cmd_dmget':
            assert isinstance(val, str)
            if not val:
                try:
                    val = lib.expand_cmd(Config.DEFAULT_CMD_DMGET)
                except ValueError as err:
                    Config.error(filename, lineno,
                                 'invalid dmget command: %s; %s' % (val, err))
                    return False

            self.cmd_dmget = val
            debug('config.cmd_dmget = %s' % self.cmd_dmget)

        elif var == 'cmd_dmput':
            assert isinstance(val, str)
            if not val:
                try:
                    val = lib.expand_cmd(Config.DEFAULT_CMD_DMPUT)
                except ValueError as err:
                    Config.error(filename, lineno,
                                 'invalid dmput command: %s; %s' % (val, err))
                    return False

            self.cmd_dmput = val
            debug('config.cmd_dmput = %s' % self.cmd_dmput)

        elif var == 'pipe_cmd_dmget_batch':
            assert isinstance(val, str)
            if not val:
                try:
                    val = lib.expand_cmd(Config.DEFAULT_PIPE_CMD_DMGET_BATCH)
                except ValueError as err:
                    Config.error(filename, lineno,
                                 'invalid pipe command: %s; %s' % (val, err))
                    return False

            self.pipe_cmd_dmget_batch = val
            debug('config.pipe_cmd_dmget_batch = %s' %
                  self.pipe_cmd_dmget_batch)

        elif var == 'cmd_find_batch':
            assert isinstance(val, str)
            if not val:
                try:
                    val = lib.expand_cmd(Config.DEFAULT_CMD_FIND_BATCH)
                except ValueError as err:
                    Config.error(filename, lineno,
                                 'invalid find command: %s; %s' % (val, err))
                    return False

            assert self.cmd_find_batch is not None  # this helps mypy
            self.cmd_find_batch = val
            debug('config.cmd_find_batch = %s' % self.cmd_find_batch)

        elif var == 'force_local' and not pure:
            self.force_local, ok = Config.set_boolean(var, val, filename,
                                                      lineno)
            if not ok:
                return False

            debug('config.force_local = %s' % self.force_local)

        elif var == 'keep_cache' and not pure:
            self.keep_cache, ok = Config.set_boolean(var, val, filename,
                                                     lineno)
            if not ok:
                return False

            debug('config.keep_cache = %s' % self.keep_cache)

        # Note: from_file is never passed between main and volume-changer
        # Note: opt_null is never passed between main and volume-changer

        elif var == 'regen_index' and not pure:
            self.regen_index, ok = Config.set_boolean(var, val, filename,
                                                      lineno)
            if not ok:
                return False

            debug('config.regen_index = %s' % self.regen_index)

        elif var == 'regen_checksum' and not pure:
            self.regen_checksum, ok = Config.set_boolean(var, val, filename,
                                                         lineno)
            if not ok:
                return False

            debug('config.regen_checksum = %s' % self.regen_checksum)

        elif var == 'volbatch_start' and not pure:
            assert isinstance(val, str)
            try:
                self.volbatch_start = int(val)
            except ValueError:
                Config.error(filename, lineno,
                             "invalid volbatch_start: '%s'" % val)
                return False

            debug('config.volbatch_start = %d' % self.volbatch_start)

        elif var == 'remote' and not pure:
            assert isinstance(val, str)
            if not val:
                self.remote = None
            else:
                self.remote = val
            debug('config.remote = %s' % self.remote)

        elif var == 'archive_dir' and not pure:
            assert isinstance(val, str)
            if not val:
                self.archive_dir = None
            else:
                self.archive_dir = val
            debug('config.archive_dir = %s' % self.archive_dir)

        else:
            Config.error(filename, lineno,
                         'unknown config parameter: %s' % var)
            return False

        return True

    @staticmethod
    def set_boolean(var, value, filename=None, lineno=-1):
        # type: (str, Union[str, bool], Optional[str], int) -> Tuple[bool, bool]
        '''Interpret string value as boolean parameter
        Returns pair: bool, ok
        '''

        if value is None:
            stdio.error('parameter %s is not set' % var)
            return False, False

        # pylint: disable=I0011,C0123
        if isinstance(value, bool):
            # value already is a boolean
            return value, True  # type: ignore

        assert isinstance(value, str)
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
        # type: (Optional[str], int, str) -> None
        '''print error message with filename + line number'''

        if filename is None:
            stdio.error(msg)
        else:
            stdio.error('%s:%d: %s' % (filename, lineno, msg))

    def getenv(self):
        # type: () -> None
        '''get config + parameters via tempfile
        temp filename is in environment variable DMFTAR_TMPFILE
        May raise EnvironmentError
        '''

        try:
            filename = os.environ['DMFTAR_TMPFILE']
        except KeyError:
            raise EnvironmentError(errno.EINVAL, 'environment variable DMFTAR_TMPFILE is not set')

        if not filename:
            raise EnvironmentError(errno.EINVAL, 'environment variable DMFTAR_TMPFILE is not set')

        if not self.load_params(filename):
            sys.exit(-1)

        self.tmpfile = filename

    def putenv(self):
        # type: () -> bool
        '''put config settings + params in a temp file
        The temp filename is published in
        environment variable DMFTAR_TMPFILE
        '''

        if self.tmpfile is None:
            # make temp file
            fd, filename = tempfile.mkstemp(suffix='.tmp', prefix='dmftar-')
            if fd < 0 or filename is None:
                error('failed to create temp file')
                return False

            # make file object
            try:
                f = os.fdopen(fd, 'w+b')
            except OSError as err:
                error('failed to make temp file: %s' % err.strerror)

                try:
                    os.close(fd)
                except OSError:
                    pass

                try:
                    os.unlink(filename)
                except OSError:
                    pass
                return False

        else:
            # we already have a temp file; rewrite it
            filename = self.tmpfile
            try:
                f = open(filename, 'w+b')
            except IOError as err:
                error('failed to write tempfile %s: %s' % (filename,
                                                           err.strerror))
                return False

        remote_addr = self.remote
        if remote_addr is None:
            remote_addr = ''

        archive_dir = self.archive_dir
        if archive_dir is None:
            archive_dir = ''

        debug('writing temp file %s' % filename)
        with f:
            f.write('''# generated temp file
verbose = %s
quiet = %s
debug = %s
tar_binary = %s
tar_options = %s
volume_size = %d
volbatch_size = %d
volume_changer = %s
checksumming = %s
algorithm = %s
cmd_rsh = %s
cmd_rcp = %s
force_local = %s
keep_cache = %s
regen_index = %s
regen_checksum = %s
volbatch_start = %d
remote = %s
archive_dir = %s
''' % (self.verbose, self.quiet, self.debug, self.tar_binary,
       self.tar_options, self.volume_size, self.volbatch_size,
       self.volume_changer, self.checksumming, self.algorithm,
       self.cmd_rsh, self.cmd_rcp,
       self.force_local, self.keep_cache, self.regen_index,
       self.regen_checksum, self.volbatch_start,
       remote_addr, archive_dir))

        os.environ['DMFTAR_TMPFILE'] = filename
        self.tmpfile = filename
        return True

    def cleanup(self):
        # type: () -> None
        '''delete temp file'''

        if self.tmpfile is None:
            return

        debug('deleting temp file %s' % self.tmpfile)
        try:
            os.unlink(self.tmpfile)
        except OSError:
            pass

        self.tmpfile = None

        # remove environment variable
        try:
            del os.environ['DMFTAR_TMPFILE']
        except KeyError:
            pass

    def require_gnu_tar(self):
        # type: () -> None
        '''verify that we have GNU tar
        May raise OSError, RuntimeError
        '''

        debug('running %s --version' % self.tar_binary)
        sys.stdout.flush()
        # this may raise OSError (no such file)
        f = subprocess.Popen([self.tar_binary, '--version'],    # type: ignore
                             bufsize=-1, shell=False,
                             stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT).stdout

        with f:             # type: ignore
            for line in f:  # type: ignore
                if 'GNU ' in line:
                    return

        raise RuntimeError('%s requires GNU tar' % stdio.PROG)

# EOB
