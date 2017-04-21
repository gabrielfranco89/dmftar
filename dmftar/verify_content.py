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
        self.linkdest = None    # only for symlinks
        self.hardlink = None    # only for hardlinks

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
            try:
                self.linkdest = self.linkdest.decode('ascii')
            except UnicodeDecodeError:
                raise ValueError('invalid ASCII-endcoded string: %s' %
                                 self.linkdest)

        elif self.mode[0] == 'h':
            # hard link
            # Note that reported size will be 0
            try:
                self.path, self.hardlink = self.path.split(' link to ')
            except ValueError:
                raise ValueError('parse error for hard link: %s' % self.path)
            try:
                self.hardlink = self.hardlink.decode('ascii')
            except UnicodeDecodeError:
                raise ValueError('invalid ASCII-endcoded string: %s' %
                                 self.hardlink)

            # Note that we don't know the file type where it links
            # so I will force IFREG in there
            self.mode = '-' + self.mode[1:]

        assert self.path
        if self.path[-1] == '/':
            # directory or symbolic link to directory
            # strip trailing slash
            self.path = self.path[:-1]

        # Note: self.linkdest may (or may not?) have a trailing slash

        assert self.path
        try:
            self.path = self.path.decode('ascii')
        except UnicodeDecodeError:
            raise ValueError('invalid ASCII-endcoded string: %s' % self.path)

        self.name = os.path.basename(self.path)

    def __repr__(self):
        '''returns string representation
        (used only for debugging)
        '''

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

    # check statbuf differences
    # first check file type
    try:
        mode = parse_mode(entry.mode)
    except IndexError:
        error("%s: invalid mode '%s' in index" % (entry.path, entry.mode))
        return False

    # ifmt is the file type
    # skip this check for hard links because we don't know the type
    ifmt = stat.S_IFMT(mode)
    s_ifmt = stat.S_IFMT(statbuf.st_mode)
    if ifmt != s_ifmt and entry.hardlink is None:
        error('%s: file type has changed' % entry.path)
        return False

    # if !dir and do not follow symlinks
    if stat.S_ISLNK(mode) or not stat.S_ISDIR(mode):
        # check size, but do not check for links because
        # GNU tar index will always report size == 0 for symlinks
        # and hard links
        if (entry.size != statbuf.st_size and not stat.S_ISLNK(mode) and
                entry.hardlink is None):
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

    imode = stat.S_IMODE(mode)
    s_imode = stat.S_IMODE(statbuf.st_mode)
    if imode != s_imode:
        warning('%s: mode has changed from %04o to %04o' %
                (entry.path, imode, s_imode))

    owner = owner_for_uid(statbuf.st_uid)
    if owner != entry.owner:
        warning('%s: owner has changed from %s to %s' %
                (entry.path, entry.owner, owner))

    group = group_for_gid(statbuf.st_gid)
    if group != entry.group:
        warning('%s: group has changed from %s to %s' %
                (entry.path, entry.group, group))

    # compare linkdest if symlink
    if entry.linkdest is not None:
        try:
            linkdest = os.readlink(entry.path)
        except OSError as err:
            error('failed to read symbolic link %s: %s' %
                  (entry.path, err.strerror))
            return False

        # be lenient about any trailing slashes
        linkdest_slash = linkdest + '/'
        if linkdest != entry.linkdest and linkdest_slash != entry.linkdest:
            error('%s: symbolic link destination has changed from %s to %s' %
                  (entry.path, entry.linkdest, linkdest))
            return False

    if entry.hardlink is not None:
        # check that hardlink destination exists
        try:
            _ = os.lstat(entry.hardlink)
        except OSError as err:
            error('%s: hard link destination %s: %s' %
                  (entry.path, entry.hardlink, err.strerror))
            return False

    return True


def parse_mode(mode_bits):
    '''Parse the mode_bits string
    Returns the numeric mode as integer value
    May raise IndexError on invalid mode_bits string
    '''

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

    return mode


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
