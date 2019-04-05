#
#   dmftar index.py  WJ114
#   Copyright 2014 SURFsara
#

'''functions for listing an archive'''

# this code is really an extension of class Archive,
# rewritten as simple functions

import os
import sys
import subprocess
import stat
import time

try:
    from typing import Dict, Tuple, Optional    # pylint: disable=I0011,W0611
except ImportError:
    pass

from dmftar.stdio import stdout, warning, error, debug
from dmftar import lib, remote

# only used for typing:
import dmftar.archive   # pylint: disable=I0011,W0611


# constant lookup maps for parsing permission bit strings
MODE_MAP_TYPE = {'-': stat.S_IFREG, 'l': stat.S_IFLNK, 'd': stat.S_IFDIR,
                 'c': stat.S_IFCHR, 'b': stat.S_IFBLK, 'p': stat.S_IFIFO,
                 's': stat.S_IFSOCK,
                 # don't know what type it links to ... force IFREG
                 'h': stat.S_IFREG}

MODE_MAP_OWNER = {'-': 0, 'r': 0400, 'w': 0200, 'x': 0100,
                  's': 0100 | stat.S_ISUID, 'S': stat.S_ISUID}

MODE_MAP_GROUP = {'-': 0, 'r': 040, 'w': 020, 'x': 010,
                  's': 010 | stat.S_ISGID, 'S': stat.S_ISGID}

MODE_MAP_OTHER = {'-': 0, 'r': 4, 'w': 2, 'x': 1,
                  't': 1 | stat.S_ISVTX, 'T': stat.S_ISVTX}

# cache maps permission bits string -> mode
MODE_CACHE = {} # type: Dict[str, int]


class IndexEntry(object):
    '''represents a single index entry'''

    def __init__(self):
        # type: () -> None
        '''initialize instance'''

        # fields with defaults just for clarity
        # note that mode, owner, group are string values
        self.mode = '-rw-r--r--'
        self.owner = 'root'
        self.group = 'wheel'
        self.size = 0
        # mtime is a struct_time tuple
        self.mtime = time.gmtime(0)

        # all paths and names appear escaped in the index files
        # call parse(init_unescape=True) to unescape them
        self.path = 'path/name'
        # linkdest is set only for symlinks, hardlinks
        self.linkdest = None    # type: Optional[str]
        # redundant info, but nice to have
        self.name = 'name'

        # numeric mode and filetype
        # these are only valid after parse(init_mode=True)
        self.imode = self.ifmt = 0

    def isdir(self):
        # type: () -> bool
        '''Returns True if this entry is a directory'''

        return self.mode[0] == 'd'

    def isfile(self):
        # type: () -> bool
        '''Returns True if this entry is a file'''

        return self.mode[0] == '-'

    def islink(self):
        # type: () -> bool
        '''Returns True if this entry is a symbolic link'''

        return self.mode[0] == 'l'

    def ishardlink(self):
        # type: () -> bool
        '''Returns True if this entry is a hard link'''

        return self.mode[0] == 'h'

    def __repr__(self):
        # type: () -> str
        '''returns string representation
        (used only for debugging)
        '''

        if self.isdir():
            isdir = 'DIR'
        else:
            isdir = '-'

        return '<IndexEntry>(%s,%s)' % (self.name, isdir)

    def parse(self, line, init_unescape=False, init_mode=False):
        # type: (str, bool, bool) -> None
        '''fill in stat info from dmftar index line
        Raises ValueError on error
        '''

        (self.mode, self.owner, self.group, size, mtime, self.path,
         self.linkdest) = self.split_line(line)

        try:
            self.size = int(size)
        except ValueError:
            raise ValueError('invalid size: %s %s' % (size, self.path))

        try:
            self.mtime = time.strptime(mtime, '%Y-%m-%d %H:%M')
        except ValueError:
            raise ValueError('invalid time format: %s %s' %
                             (mtime, self.path))

        if init_unescape and self.linkdest is not None:
            self.linkdest = unescape(self.linkdest)

        assert self.path
        if init_unescape:
            self.path = unescape(self.path)
        self.name = os.path.basename(self.path)

        if init_mode:
            try:
                mode = self.parse_mode(self.mode)
            except IndexError:
                raise ValueError("%s: invalid mode '%s' in index" %
                                 (self.path, self.mode))

            self.imode = stat.S_IMODE(mode)
            self.ifmt = stat.S_IFMT(mode)

    @staticmethod
    def split_line(line):
        # type: (str) -> Tuple[str, str, str, str, str, str, Optional[str]]
        '''splits an index line into fields (all string values)
        Returns tuple: mode, owner, group, size, mtime, path, linkdest
        Raises ValueError on error
        '''

        # strip trailing newline, but _not_ spaces
        line = line.rstrip('\r\n')

        try:
            mode, owner, size, date, mtime, path = line.split(None, 5)
        except ValueError:
            raise ValueError('invalid line format')

        try:
            owner, group = owner.split('/', 1)
        except ValueError:
            raise ValueError('parse error for owner: %s %s' % (owner, path))

        mtime = date + ' ' + mtime

        linkdest = None

        if mode[0] == 'l':
            # it's a symbolic link
            try:
                path, linkdest = path.split(' -> ', 1)
            except ValueError:
                raise ValueError('parse error for symbolic link: %s' % path)

            if ' -> ' in linkdest:
                warning('unable to reliably parse symbolic link: %s -> %s' %
                        (path, linkdest))

        elif mode[0] == 'h':
            # it's a hard link
            try:
                path, linkdest = path.split(' link to ', 1)
            except ValueError:
                raise ValueError('parse error for hard link: %s' % path)

            if ' link to ' in linkdest:
                warning('unable to reliably parse hard link: %s link to %s' %
                        (path, linkdest))

        # Note: self.linkdest may (or may not) have a trailing slash

        if path[-1] == '/':
            # strip trailing slash
            path = path[:-1]

        return mode, owner, group, size, mtime, path, linkdest

    @staticmethod
    def parse_mode(mode_bits):
        # type: (str) -> int
        '''Parse the mode_bits string
        Returns the numeric mode
        May raise IndexError on invalid mode bits string
        '''

        if mode_bits in MODE_CACHE:
            return MODE_CACHE[mode_bits]

        mode = 0

        try:
            mode = MODE_MAP_TYPE[mode_bits[0]]
        except KeyError:
            # GNU tar put a weird bit in there;
            # treat as regular file
            mode = stat.S_IFREG

        try:
            mode |= MODE_MAP_OWNER[mode_bits[1]]
            mode |= MODE_MAP_OWNER[mode_bits[2]]
            mode |= MODE_MAP_OWNER[mode_bits[3]]
        except KeyError:
            # GNU tar put a weird bit in there;
            # ignore
            pass

        try:
            mode |= MODE_MAP_GROUP[mode_bits[4]]
            mode |= MODE_MAP_GROUP[mode_bits[5]]
            mode |= MODE_MAP_GROUP[mode_bits[6]]
        except KeyError:
            # GNU tar put a weird bit in there;
            # ignore
            pass

        try:
            mode |= MODE_MAP_OTHER[mode_bits[7]]
            mode |= MODE_MAP_OTHER[mode_bits[8]]
            mode |= MODE_MAP_OTHER[mode_bits[9]]
        except KeyError:
            # GNU tar put a weird bit in there;
            # ignore
            pass

        MODE_CACHE[mode_bits] = mode
        return mode



def create(arch, volnum):
    # type: (dmftar.archive.Archive, int) -> bool
    '''create index for volume
    Returns True on success, False on error

    May raise RuntimeError
    '''

    vol = arch.volume_bynumber(volnum)
    if vol is None:
        raise RuntimeError('unexpected error: volume is None')

    # FIXME so much for OOP
    if arch.remote is None:
        volume_filename = str(vol)
    else:
        volume_filename = vol.cache_filename()

    index_file = '%s.idx' % volume_filename
    debug('create index: %s' % index_file)
    try:
        f = open(index_file, 'w+b')
    except IOError as err:
        error('failed to write %s: %s' % (index_file, err.strerror))
        return False

    try:
        with f:
            stdout('indexing volume #%d' % volnum)

            f_devnull = open(os.devnull, 'w')
            with f_devnull:
                cmd_arr = [arch.config.tar_binary, '-t', '-v', '-f',
                           volume_filename]

                if arch.config.force_local:
                    cmd_arr.append('--force-local')

                debug('running ' + ' '.join(cmd_arr))
                sys.stdout.flush()
                try:
                    # redirect output of tar tvf into the index file
                    # redirect stderr to /dev/null; we ignore errors
                    # because tar always prints errors for multi-volumes
                    subprocess.call(cmd_arr, shell=False, stdout=f,
                                    stderr=f_devnull)
                except OSError as err:
                    error('failed to run %s tvf: %s' %
                          (arch.config.tar_binary, err.strerror))
                    return False

    except IOError as err:
        error('write error: %s: %s' % (index_file, err.strerror))
        return False

    return True


def do_list(arch):
    # type: (dmftar.archive.Archive) -> bool
    '''display archive contents
    This displays all index files
    '''

    # first find out how many volumes or index files there are
    if not arch.count_volumes():
        return False

    # cat index files

    if arch.remote is None:
        # dmget first volume.idx
        vol = arch.volume_bynumber(1)
        assert vol is not None
        if not vol.dmget_idx():
            return False

    volnum = 1
    while volnum <= arch.num_volumes:
        # cat the index
        stdout('volume #%d' % volnum)
        vol = arch.volume_bynumber(volnum)

        if arch.remote is None:
            if volnum + 1 <= arch.num_volumes:
                # dmget the next volume.idx
                next_vol = arch.volume_bynumber(volnum + 1)
                if next_vol is not None:
                    if not next_vol.dmget_idx():
                        return False

            if not lib.cat_file('%s.idx' % vol):
                return False

        else:
            # list remote index
            try:
                output = remote.command(arch.remote, 'index %s' % vol.remote_filename())
            except remote.RemoteError:
                return False

            if output is not None:
                sys.stdout.write(output)
                sys.stdout.flush()

        volnum += 1

    return True


def escape(filename):
    # type: (str) -> str
    '''escape means using backslash notation to represent weird
    characters in filenames
    Returns the escaped filename
    '''

    return filename.encode('string_escape')


def unescape(filename):
    # type: (str) -> str
    '''Filenames in the index are escaped with backslash notation.
    Returns the unescaped filename
    '''

    if '\\' in filename:
        return filename.decode('string_escape') # type: ignore

    return filename


# EOB
