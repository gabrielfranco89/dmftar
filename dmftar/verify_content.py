#
#   dmftar verify_content.py  WJ117
#   Copyright 2017 SURFsara
#

'''check archive content against filesystem directory content'''

import os
import re
import stat
import time
import pwd
import grp

from dmftar.stdio import error, warning, stdout, debug

# regex for parsing tar index line
REGEX_TAR_IDX = re.compile(r'(?P<mode>[a-zA-Z-]+)\s+'
                           r'(?P<owner>\w+)\/(?P<group>\w+)\s+'
                           r'(?P<size>\d+)\s+(?P<date>[0-9-]+)\s+'
                           r'(?P<mtime>\d+\:\d+)\s+(?P<path>.+)$')

# cache maps file mode -> permission bits string
MODE_CACHE = {}
# caches for uid/gid -> owner/group
UID_CACHE = {}
GID_CACHE = {}


class IndexEntry(object):
    '''represents an index entry'''

    def __init__(self):
        '''initialize instance'''

        # fields with defaults just for clarity
        self.mode = '-rw-r--r--'
        self.owner = 'root'
        self.group = 'wheel'
        self.size = 0
        self.mtime = None
        self.path = 'path/name'

        # redundant info, but nice to have
        self.name = 'name'

    def isdir(self):
        '''Returns True if this entry is a directory'''

        return self.mode[0] == 'd'

    def parse(self, line):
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
        if self.mode[0] == 'd' and self.path[-1] == '/':
            # strip trailing slash
            self.path = self.path[:-1]

        if self.mode[0] == 'h':
            # GNU tar may set a 'h' bit for hardlinks
            # treat as regular file
            self.mode = '-' + self.mode[1:]

        assert self.path

        self.name = os.path.basename(self.path)

    def __repr__(self):
        '''returns string representation'''

        name = self.name

        if self.isdir():
            isdir = 'DIR'
        else:
            isdir = '-'

        return '<IndexEntry>(%s,%s)' % (name, isdir)



def verify_content(arch):
    '''checks the content of the archive against the filesystem
    directory content
    Returns True on success
    '''

    # first find out how many volumes or index files there are
    if not arch.count_volumes():
        # error message already printed
        return False

    if arch.remote is not None:
        error('can not work with remote volumes, sorry')
        return False

    verbose = arch.config.verbose

    errs = 0

    curr_set = set([])
    dirstack = [curr_set,]
    dirlevel = 1
    first = True

    volnum = 1
    while volnum <= arch.num_volumes:
        vol = arch.volume_bynumber(volnum)
        index_filename = '%s.idx' % vol
        debug('index_filename == ' + index_filename)
        try:
            f = open(index_filename)
            with f:
                lineno = 0
                for line in f:
                    lineno += 1

                    if not line:
                        continue

                    if line[0] == 'M':
                        # multi-volume header line
                        continue

                    entry = IndexEntry()
                    try:
                        entry.parse(line)
                    except ValueError as err:
                        error('%s:%d: %s' % (index_filename, lineno, err))
                        errs += 1
                        continue

                    if first and entry.isdir():
                        first = False
                        # the toplevel is a special case;
                        # stop altogether if it doesn't exist
                        # in the filesystem
                        if not compare_entry(entry):
                            return False

                        continue

                    entry_level = len(entry.path.split(os.sep))
                    if entry_level == dirlevel:
                        pass

                    elif entry_level > dirlevel:
                        # "recurse" into directory
                        while entry_level > dirlevel:
                            dirstack.append(set([]),)
                            dirlevel += 1
                        curr_set = dirstack[-1]

                    elif entry_level < dirlevel:
                        # leave directory
                        while entry_level < dirlevel:
                            curr_set = dirstack.pop()
                            errs += compare_directory(curr_set, verbose)
                            dirlevel -= 1
                        curr_set = dirstack[-1]

#                    debug('<%d> %s  %s' % (dirlevel, str(entry), entry.path))

                    curr_set.add(entry)

        except IOError as err:
            error('failed to read index #%u : %s' % (volnum, err.strerror))
            errs += 1

        volnum += 1

    # it is possible there are still dirs on the stack
    # process them, too
    while dirstack:
        curr_set = dirstack.pop()
        errs += compare_directory(curr_set, verbose)

    if not errs:
        stdout('Ok')

    # return True on success
    return errs == 0


def compare_directory(idx_set, verbose=False):
    '''compare directory content with set of IndexEntry instances
    Returns 0 if no issues found
    '''

    if not idx_set:
        return 0

    errs = 0
    idx_names = set([x.name for x in idx_set])

    # get (any) first entry
    entry = None
    for entry in idx_set:
        break

    assert entry is not None

    path = os.path.dirname(entry.path)
    if not path:
        return errs

    if verbose:
        stdout('verifying %s/' % path)

    try:
        files = os.listdir(path)
    except OSError as err:
        error('%s: %s' % (path, err.strerror))
        errs += 1
    else:
        for name in files:
            if name not in idx_names:
                error('%s: not present in archive' % os.path.join(path, name))
                errs += 1

    for entry in idx_set:
        if not compare_entry(entry):
            errs += 1

    return errs


def compare_entry(entry):
    '''check an IndexEntry instance against filesystem
    Returns True if OK (but mind that it may report a warning)
    '''

    try:
        statbuf = os.lstat(entry.path)
    except OSError as err:
        error('%s: %s' % (entry.path, err.strerror))
        return False

    # check statbuf
    if not entry.isdir():
        if entry.size != statbuf.st_size:
            if statbuf.st_size > entry.size:
                error('%s: size mismatch: file is larger' % entry.path)
            else:
                error('%s: size mismatch: file is smaller' % entry.path)
            return False

        # look at mtime difference
        # tar index does not display seconds ...
        # so, one minute resolution
        mtime = int(time.mktime(entry.mtime))
        delta = statbuf.st_mtime - mtime
        if delta >= 60:
            warning('%s: file is newer' % entry.path)

    mode = print_mode(statbuf.st_mode)
#    debug('%s  vs.  %s  %s' % (mode, entry.mode, entry.path))
    if mode != entry.mode:
        warning('%s: mode has changed from %s to %s' %
                (entry.path, entry.mode, mode))

    owner = owner_for_uid(statbuf.st_uid)
    if owner != entry.owner:
        warning('%s: owner has changed from %s to %s' %
                (entry.path, entry.owner, owner))

    group = group_for_gid(statbuf.st_gid)
    if group != entry.group:
        warning('%s: group has changed from %s to %s' %
                (entry.path, entry.group, group))

    return True


def print_mode(st_mode):
    '''Returns st_mode as a string of mode bits'''

    if stat.S_ISREG(st_mode):
        typebit = '-'
    elif stat.S_ISDIR(st_mode):
        typebit = 'd'
    elif stat.S_ISLNK(st_mode):
        typebit = 'l'
    elif stat.S_ISCHR(st_mode):
        typebit = 'c'
    elif stat.S_ISBLK(st_mode):
        typebit = 'b'
    elif stat.S_ISFIFO(st_mode):
        typebit = 'p'
    elif stat.S_ISSOCK(st_mode):
        typebit = 's'
    else:
        typebit = '-'

    mode = stat.S_IMODE(st_mode)
    if mode in MODE_CACHE:
        return typebit + MODE_CACHE[mode]

    # spell out all the bits
    bits = ''

    # owner
    if mode & 0400 == 0400:
        bits += 'r'
    else:
        bits += '-'

    if mode & 0200 == 0200:
        bits += 'w'
    else:
        bits += '-'

    if mode & stat.S_ISUID == stat.S_ISUID:
        if mode & stat.S_IXUSR == stat.S_IXUSR:
            bits += 's'
        else:
            bits += 'S'
    elif mode & stat.S_IXUSR == stat.S_IXUSR:
        bits += 'x'
    else:
        bits += '-'

    # group
    if mode & 040 == 040:
        bits += 'r'
    else:
        bits += '-'

    if mode & 020 == 020:
        bits += 'w'
    else:
        bits += '-'

    if mode & stat.S_ISGID == stat.S_ISGID:
        if mode & stat.S_IXGRP == stat.S_IXGRP:
            bits += 's'
        else:
            bits += 'S'
    elif mode & stat.S_IXGRP == stat.S_IXGRP:
        bits += 'x'
    else:
        bits += '-'

    # other
    if mode & 4 == 4:
        bits += 'r'
    else:
        bits += '-'

    if mode & 2 == 2:
        bits += 'w'
    else:
        bits += '-'

    if mode & stat.S_ISVTX == stat.S_ISVTX:
        if mode & stat.S_IXOTH == stat.S_IXOTH:
            bits += 't'
        else:
            bits += 'T'
    elif mode & stat.S_IXOTH == stat.S_IXOTH:
        bits += 'x'
    else:
        bits += '-'

    MODE_CACHE[mode] = bits
    return typebit + bits


def owner_for_uid(uid):
    '''Returns owner (string) for numeric uid'''

    if uid in UID_CACHE:
        return UID_CACHE[uid]

    try:
        entry = pwd.getpwuid(uid)
        owner = entry.pw_name
    except KeyError:
        owner = '%u' % uid

    UID_CACHE[uid] = owner
    return owner


def group_for_gid(gid):
    '''Returns group (string) for numeric gid'''

    if gid in GID_CACHE:
        return GID_CACHE[gid]

    try:
        entry = grp.getgrgid(gid)
        group = entry.gr_name
    except KeyError:
        group = '%u' % gid

    GID_CACHE[gid] = group
    return group


# EOB
