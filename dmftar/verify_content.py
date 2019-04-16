#
#   dmftar verify_content.py  WJ117
#   Copyright 2017 SURFsara
#

'''check archive content against filesystem directory content'''

import os
import stat
import time
import datetime
import pwd
import grp

try:
    from typing import Dict, Set    # pylint: disable=I0011,W0611
except ImportError:
    pass

from dmftar.stdio import error, warning, stdout, debug
from dmftar.index import IndexEntry

# only used for typing:
import dmftar.archive   # pylint: disable=I0011,W0611

# caches for uid/gid -> owner/group
UID_CACHE = {}  # type: Dict[int, str]
GID_CACHE = {}  # type: Dict[int, str]


def is_gnu_fileparts(filename):
    # type: (str) -> bool
    '''Returns True if filename looks like a continued multi-volume file
    with special subdir 'GNUFileParts.<pid number>'
    '''

    # FIXME remove this test? because it is superfluous
    # the filename should not truly exist
    try:
        if os.path.exists(filename):
            return False
    except OSError as err:
        debug('weird, caught OSError on %s: %s' % (filename, err.strerror))
        return False

    # get the subdir where the file is in
    # note that the path + filename without the final subdir should exist,
    # but we don't check that (because it's not important now)
    path, _ = os.path.split(filename)
    if not path:
        return False

    subdir = os.path.basename(path)
    try:
        part, s_num = subdir.split('.')
        if part != 'GNUFileParts':
            return False

        num = int(s_num)
        if num <= 0:
            return False
    except ValueError:
        return False

    # we saw 'GNUFileParts' and we saw dot number, so yes
    return True


def verify_content(arch):
    # type: (dmftar.archive.Archive) -> bool
    '''checks the content of the archive against the filesystem
    directory content
    Returns True on success

    May raise ValueError, IOError when the index is broken
    However when the filesystem does not match (a good) index, return False
    '''

    # first find out how many volumes or index files there are
    arch.count_volumes()

    if arch.remote is not None:
        raise RuntimeError('can not work with remote volumes, sorry')

    verbose = arch.config.verbose

    errs = 0

    curr_set = set([])  # type: Set[IndexEntry]
    dirstack = [curr_set,]
    dirlevel = 1
    first_volume = True

    volnum = 1
    while volnum <= arch.num_volumes:
        stdout('verifying content for index #%d' % volnum)
        vol = arch.volume_bynumber(volnum)
        assert vol is not None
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

                    if not first_volume and lineno == 1 and line[0] == 'M':
                        # continued multi-volume header line
                        # the 'M------' volume header bits is now considered
                        # to be old-style GNU tar header
                        debug('continued old-style multi-volume header')
                        continue

                    entry = IndexEntry()
                    try:
                        entry.parse(line, init_unescape=True, init_mode=True)
                    except ValueError as err:
                        raise ValueError('%s:%d: %s' % (index_filename, lineno, err))

                    if first_volume and lineno == 1 and entry.isdir():
                        first_volume = False
                        # the toplevel is a special case;
                        # stop altogether if it doesn't exist
                        # in the filesystem
                        if not compare_entry(entry):
                            return False

                        continue

                    if (not first_volume and lineno == 1 and
                            entry.isfile() and is_gnu_fileparts(entry.path)):
                        # continued multi-volume (new style GNU tar header)
                        # may have a continued file with a "virtual" subdir
                        # named 'GNUFileParts.<pid>'
                        debug('continued new-style multi-volume header')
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
            raise IOError(err.errno, err.strerror, index_filename)

        volnum += 1

    # it is possible there are still dirs on the stack
    # process them, too
    while dirstack:
        curr_set = dirstack.pop()
        errs += compare_directory(curr_set, verbose)

    if not errs:
        stdout('OK')

    # return True on success
    return errs == 0


def compare_directory(idx_set, verbose=False):
    # type: (Set[IndexEntry], bool) -> int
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
    # type: (IndexEntry) -> bool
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
    # skip this check for hard links because we don't know the type
    s_ifmt = stat.S_IFMT(statbuf.st_mode)
    if entry.ifmt != s_ifmt and not entry.ishardlink():
        error('%s: file type has changed' % entry.path)
        return False

    # if !dir and do not follow symlinks
    if stat.S_ISLNK(entry.ifmt) or not stat.S_ISDIR(entry.ifmt):
        # check size, but do not check for links because
        # GNU tar index will always report size == 0 for symlinks
        # and hard links
        if (entry.size != statbuf.st_size and
                not stat.S_ISLNK(entry.ifmt) and not entry.ishardlink()):
            if statbuf.st_size > entry.size:
                error('%s: size mismatch: file is larger' % entry.path)
            else:
                error('%s: size mismatch: file is smaller' % entry.path)
            return False

        # look at mtime difference
        # tar index does not display seconds ...
        # so, one minute resolution
        entry_dt = datetime.datetime.fromtimestamp(time.mktime(entry.mtime))
        statbuf_dt = datetime.datetime.fromtimestamp(statbuf.st_mtime)
        delta = statbuf_dt - entry_dt
#        delta_seconds = delta.total_seconds()      # doesn't work in Python 2.6
        delta_seconds = delta.days * 86400 + delta.seconds
        if delta_seconds >= 60:
            warning('%s: file is newer' % entry.path)

    s_imode = stat.S_IMODE(statbuf.st_mode)
    if entry.imode != s_imode:
        warning('%s: mode has changed from %04o to %04o' %
                (entry.path, entry.imode, s_imode))

    owner = owner_for_uid(statbuf.st_uid)
    num_owner = '%d' % statbuf.st_uid
    if entry.owner != owner and entry.owner != num_owner:
        warning('%s: owner has changed from %s to %s' %
                (entry.path, entry.owner, owner))

    group = group_for_gid(statbuf.st_gid)
    num_group = '%d' % statbuf.st_gid
    if entry.group != group and entry.group != num_group:
        warning('%s: group has changed from %s to %s' %
                (entry.path, entry.group, group))

    # compare linkdest if symlink
    if entry.islink() and entry.linkdest is not None:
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

    if entry.ishardlink() and entry.linkdest is not None:
        # check that hardlink destination exists
        try:
            _ = os.lstat(entry.linkdest)
        except OSError as err:
            error('%s: hard link destination %s: %s' %
                  (entry.path, entry.linkdest, err.strerror))
            return False

    return True


def owner_for_uid(uid):
    # type: (int) -> str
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
    # type: (int) -> str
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
