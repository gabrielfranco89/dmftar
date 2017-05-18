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
import re

from dmftar.stdio import stdout, error, fatal, debug
from dmftar import lib, remote

# regex for parsing tar index line
REGEX_TAR_IDX = re.compile(r'(?P<mode>[a-zA-Z-]+)\s+'
                           r'(?P<owner>\w+)\/(?P<group>\w+)\s+'
                           r'(?P<size>\d+)\s+(?P<date>[0-9-]+)\s+'
                           r'(?P<mtime>\d+\:\d+)\s+(?P<path>.+)$')

# constant lookup maps for parsing permission bit strings
MODE_MAP_TYPE = {'-': stat.S_IFREG, 'l': stat.S_IFLNK, 'd': stat.S_IFDIR,
                 'c': stat.S_IFCHR, 'b': stat.S_IFBLK, 'p': stat.S_IFIFO,
                 's': stat.S_IFSOCK, 'h': 0}

MODE_MAP_OWNER = {'-': 0, 'r': 0400, 'w': 0200, 'x': 0100,
                  's': 0100 | stat.S_ISUID, 'S': stat.S_ISUID}

MODE_MAP_GROUP = {'-': 0, 'r': 040, 'w': 020, 'x': 010,
                  's': 010 | stat.S_ISGID, 'S': stat.S_ISGID}

MODE_MAP_OTHER = {'-': 0, 'r': 4, 'w': 2, 'x': 1,
                  't': 1 | stat.S_ISVTX, 'T': stat.S_ISVTX}

# cache maps file mode -> permission bits string
MODE_CACHE = {}


class IndexEntry(object):
    '''represents a single index entry'''

    def __init__(self):
        '''initialize instance'''

        # fields with defaults just for clarity
        # note that mode, owner, group are string values
        self.mode = '-rw-r--r--'
        self.owner = 'root'
        self.group = 'wheel'
        self.size = 0
        # mtime is a time_struct tuple
        self.mtime = None

        # all paths and names are unescaped
        # (they appear escaped in the index files)
        self.path = 'path/name'
        self.linkdest = None    # only for symlinks
        self.hardlink = None    # only for hardlinks
        # redundant info, but nice to have
        self.name = 'name'

        # numeric mode and filetype
        # these are only defined after parse_mode() was called
        # with parameter init_mode=True
        self.imode = self.ifmt = None

    def isdir(self):
        '''Returns True if this entry is a directory'''

        return self.mode[0] == 'd'

    def __repr__(self):
        '''returns string representation
        (used only for debugging)
        '''

        if self.isdir():
            isdir = 'DIR'
        else:
            isdir = '-'

        return '<IndexEntry>(%s,%s)' % (self.name, isdir)

    def parse(self, line, init_mode=False):
        '''fill in stat info from dmftar index line
        Raises ValueError on error
        '''

        # strip trailing newline, but _not_ spaces
        line = line.rstrip('\r\n')

        m = REGEX_TAR_IDX.match(line)
        if m is None:
            raise ValueError('invalid line format')

        d = m.groupdict()
        try:
            self.mode = d['mode']
            self.owner = d['owner']
            self.group = d['group']
            self.size = int(d['size'])
            datetime_str = '%s %s' % (d['date'], d['mtime'])
            self.mtime = time.strptime(datetime_str, '%Y-%m-%d %H:%M')
            self.path = d['path']
        except KeyError:
            raise ValueError('bug: unknown key for regex match')

        assert self.path
        if self.mode[0] == 'l':
            # symbolic link
            # Note that symlinks are treated as regular file entries;
            # symlinks to directories do not have S_IFDIR set
            # and thus are treated as 'do not follow symlinks'
            # Also note that reported size will always be 0
            try:
                self.path, self.linkdest = self.path.split(' -> ')
            except ValueError:
                # problem ... no arrow in path or
                # name or linkdest itself contains " -> "
                raise ValueError('parse error for symbolic link: %s' %
                                 self.path)
            else:
                self.linkdest = unescape(self.linkdest)

            # Note: self.linkdest may (or may not) have a trailing slash

        elif self.mode[0] == 'h':
            # hard link
            # Note that reported size will be 0
            try:
                self.path, self.hardlink = self.path.split(' link to ')
            except ValueError:
                raise ValueError('parse error for hard link: %s' % self.path)
            else:
                self.hardlink = unescape(self.hardlink)

            # Note that we don't know the file type where it links
            # so I will force IFREG in there
            self.mode = '-' + self.mode[1:]

        assert self.path
        if self.path[-1] == '/':
            # directory or symbolic link to directory
            # strip trailing slash
            self.path = self.path[:-1]

        assert self.path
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

        # Note: self.uid and self.gid do not exist
        # because we don't need them

    @staticmethod
    def parse_mode(mode_bits):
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
    '''create index for volume
    Returns True on success, False on error
    '''

    vol = arch.volume_bynumber(volnum)
    if vol is None:
        fatal('unexpected error: volume is None')

    index_file = '%s.idx' % vol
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
                           '%s' % vol]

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
        if not vol.dmget_idx():
            return False

    volnum = 1
    ret = 0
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
            output, ret = remote.command(arch.remote, 'index %s' % vol)
            if not ret:
                return False

            sys.stdout.write(output)
            sys.stdout.flush()

        volnum += 1

    return True


def escape(filename):
    '''escape means using backslash notation to represent weird
    characters in filenames
    Returns the escaped filename
    '''

    return filename.encode('string_escape')


def unescape(filename):
    '''Filenames in the index are escaped with backslash notation.
    Returns the unescaped filename
    '''

    if '\\' in filename:
        return filename.decode('string_escape')

    return filename


# EOB
