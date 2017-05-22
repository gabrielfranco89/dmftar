#
#   dmftar interactive.py    WJ116
#   Copyright SURFsara 2016
#

'''interactive shell-like command-line interface for browsing
dmftar archives. Can also interactively select and extract
a subset of files
'''

import os
import sys
import getopt
import shlex
import struct
import fcntl
import termios
import fnmatch
import readline
import tempfile
import subprocess
import errno
import time

from dmftar.stdio import warning, error, debug
from dmftar.index import IndexEntry
from dmftar.lrucache import LRUCache
from dmftar.volbatch import VolBatch

# DirEntry objects
ROOT = None
CWD = None

# cached directory DirEntry entries
MAX_DCACHE = 10000
DCACHE = None

# cached file DirEntry entries
MAX_FCACHE = 100000
FCACHE = None

# use to format columns for 'ls'
# term width is detected
TERM_WIDTH = 80

# output buffer
# particularly used for piping output through an external command
OUTPUT = []
REDIRECTED = False

# dict {path:[filenames, ..],} of files to extract
EXTRACT = {}

# option flags for command 'ls'
OPT_LS_SINGLE = 1
OPT_LS_ALL = 2
OPT_LS_LONG = 4
OPT_LS_DIRECTORY = 8


class DirEntry(IndexEntry):
    '''represents a single entry in a dmftar index'''

    def __init__(self, index_number, offset):
        '''initialize'''

        super(DirEntry, self).__init__()

        self.index = index_number
        self.offset = offset

        # reference to .. DirEntry
        self.parent = None
        # FIXME remove .dcache and .complete
        # list of cached directory contents
        self.dcache = None
        # fully cached or only partially
        self.complete = False

        # directory contents; list of fnames
        self.dirlist = None

        # fullpath is just an alias for path
        # because all the interactive code uses "fullpath"
        self.fullpath = self.path

    def parse(self, line, init_unescape=False, init_mode=False):
        '''fill in stat info from dmftar index line
        Raises ValueError on error
        '''

        super(DirEntry, self).parse(line, init_unescape, init_mode)

        # make all paths start with a slash
        # The path resolving code relies on it
        assert self.path
        if self.path[0] != '/':
            self.path = '/' + self.path
        # fullpath is just an alias for path
        self.fullpath = self.path

    def copy(self):
        '''Returns copy of self'''

        d = DirEntry(self.index, self.offset)
        d.mode = self.mode
        d.owner = self.owner
        d.group = self.group
        d.size = self.size
        d.mtime = self.mtime
        d.path = self.path
        d.name = self.name
        d.parent = self.parent
        d.dcache = self.dcache
        d.complete = self.complete
        d.dirlist = self.dirlist
        d.fullpath = d.path
        d.linkdest = self.linkdest
        return d

    def __repr__(self):
        '''returns string representation'''

        name = self.name

        if self.isdir():
            isdir = 'DIR'
            name += '/'
        else:
            isdir = '-'

        return '<DirEntry>(%s,%u,%u,%s)' % (name, self.index, self.offset,
                                            isdir)


# FIXME remove class DirEntryCache
class DirEntryCache(LRUCache):
    '''LRU cache of DirEntry objects'''

    def __init__(self, maxsize=1000):
        '''initialize instance'''

        super(DirEntryCache, self).__init__(maxsize)

        self.size = 0

    def __setitem__(self, key, item):
        '''add item to the cache'''

        assert isinstance(item, DirEntry)

        try:
            old_item = self.contents[key]
        except KeyError:
            pass
        else:
            if old_item.dcache is not None:
                self.size -= len(old_item.dcache)
                if self.size < 0:
                    self.size = 0

        if item.dcache is not None:
            self.size += len(item.dcache)
            if self.size >= self.maxsize:
                self.expire()

        self.contents[key] = item

    def expire(self):
        '''expire cached entries'''

        while self.size > self.maxsize:
            key, item = self.contents.popitem(0)
            debug('expire: %s' % key)
            if item.dcache is not None:
                self.size -= len(item.dcache)
                if self.size < 0:
                    self.size = 0
                    break

    def __delitem__(self, key):
        '''delete item from the cache'''

        # this may raise KeyError (which is fine)
        item = self.contents[key]
        if item.dcache is not None:
            self.size -= len(item.dcache)
            if self.size < 0:
                self.size = 0
        del self.contents[key]



class Completer(object):
    '''GNU readline tab-completion'''

    def __init__(self, archive):
        '''initialize instance'''

        self.archive = archive
        self.filelist = []
        self.matches = []

    def complete(self, text, state):
        '''complete given text'''

        debug('text: [%s]  state:%d' % (text, state))

        if state == 0:
            # first time
            path = dirname = os.path.dirname(text)
            if not path:
                path = '.'
            name = os.path.basename(text)
            debug('text:[%s]  path:[%s]  name:[%s]' % (text, path, name))

            d = resolv_path(self.archive, path)
            dirlist = listdir_archive(self.archive, d)
            self.filelist = [x.name for x in dirlist]

            self.matches = []
            for entry in dirlist:
                if entry.name == '.' or entry.name == '..':
                    continue

                match = None
                if name:
                    if entry.name.startswith(name):
                        if dirname:
                            match = os.path.join(dirname, entry.name)
                        else:
                            match = entry.name

                else:
                    if dirname:
                        match = os.path.join(dirname, entry.name)
                    else:
                        match = entry.name

                if match is not None:
                    if entry.isdir():
                        match += '/'
                    self.matches.append(match)

            debug('matches == [')
            for x in self.matches:
                debug('  %s' % x)
            debug(']')

        # other state code
        try:
            return self.matches[state]
        except IndexError:
            return None



def terminal_size():
    '''Returns pair: width, height of terminal window'''

    if not os.isatty(0):
        return 80, 25

    params = struct.pack('HHHH', 0, 0, 0, 0)
    size_struct = fcntl.ioctl(0, termios.TIOCGWINSZ, params)
    h, w, _, _ = struct.unpack('HHHH', size_struct)
    debug('terminal_size(): width == %d  height == %d' % (w, h))
    return w, h


def out(line):
    '''output a line of text'''

    OUTPUT.append(line)


def flush():
    '''flush pending output'''

    global OUTPUT

    for line in OUTPUT:
        print line
    OUTPUT = []


def open_archive(archive):
    '''Returns True on success
    Initializes ROOT and CWD
    '''

    global ROOT, CWD, DCACHE, FCACHE

    # issue dmget for all index files
    idx_volbatch = VolBatch(archive)
    while idx_volbatch.config.volbatch_start < archive.num_volumes:
        idx_volbatch.make_list(idx_volbatch.config.volbatch_start)
        idx_volbatch.dmget(index_only=True)

    # the root dir must be present in the first volume
    vol = archive.volume_bynumber(1)
    index_filename = '%s.idx' % vol
    debug('index_filename == ' + index_filename)
    offset = 0
    try:
        f = open(index_filename)
        with f:
            # root dir is the first entry, really
            line = f.readline()
            offset = f.tell()
    except IOError as err:
        error('%s: %s' % (index_filename, err.strerror))
        return False

    entry = DirEntry(1, offset)
    try:
        entry.parse(line)
    except ValueError as err:
        error('%s: %s' % (index_filename, err))
        return False

    # circular reference; parent of root dir is the root
    entry.parent = entry

    if entry.isdir():
        ROOT = CWD = entry
    else:
        # first entry is not a directory
        # make a new root DirEntry
        ROOT = CWD = make_root(entry)

    debug('ROOT == [%s]' % ROOT.fullpath)

    DCACHE = LRUCache(MAX_DCACHE)
    FCACHE = LRUCache(MAX_FCACHE)
    return True


def make_root(entry):
    '''make directory DirEntry object from entry
    Returns new DirEntry object
    '''

    root = entry.copy()
    root.index = 1
    root.offset = 0
    root.mode = 'd' + root.mode[1:]
    root.size = 0
    root.fullpath = os.path.dirname(root.fullpath)
    root.name = ''
    return root


def make_dot(entry):
    '''make . directory DirEntry object from entry
    Returns new DirEntry object
    '''

    debug('dot directory points at: %s' % entry.fullpath)
    d = entry.copy()
    d.name = '.'
    return d


def make_dotdot(entry):
    '''make .. directory DirEntry object for entry
    Returns new DirEntry object
    '''

    debug('dotdot directory points at: %s' % entry.parent.fullpath)
    parent = entry.parent.copy()
    parent.name = '..'
    return parent


def listdir_archive(archive, entry):
    '''list directory at entry
    Returns list of DirEntry objects
    '''

    assert entry.isdir()
    assert entry.index <= archive.num_volumes

    dirlist = [make_dot(entry), make_dotdot(entry),]

    if entry.dirlist is not None:
        # we already have the list of names
        complete = True
        for fname in entry.dirlist:
            fullpath = os.path.join(entry.fullpath, fname)
            try:
                d = FCACHE[fullpath]
                dirlist.append(d)
            except KeyError:
                try:
                    d = DCACHE[fullpath]
                    dirlist.append(d)
                except KeyError:
                    complete = False
                    break

        if complete:
            debug('cache hit: contents of %s' % entry.fullpath)
            return dirlist

# FIXME remove this
#    if entry.dcache is not None and entry.complete:
#        # contents are already in cache
#        debug('cache hit: contents of %s' % entry.fullpath)
#        return entry.dcache
#
#    if entry.fullpath in DCACHE:
#        # incomplete entry must be removed
#        # otherwise we get a wrong count in DCACHE
#        del DCACHE[entry.fullpath]
#
#    dirlist = [make_dot(entry), make_dotdot(entry),]

    # cache miss; go load directory from disk
    fnames = []

    # keep only the dot and dotdot dirs
    dirlist = dirlist[:2]

    path = entry.fullpath + '/'
    level = path.count('/')
    path_len = len(path)
    debug('%d %d [%s]' % (level, path_len, path))

    offset = entry.offset

    volume_number = entry.index
    while volume_number <= archive.num_volumes:
        vol = archive.volume_bynumber(volume_number)
        index_filename = '%s.idx' % vol
        debug('index_filename == ' + index_filename)
        try:
            f = open(index_filename)
            with f:
                if offset:
                    # only for first volume encountered
                    f.seek(offset, os.SEEK_SET)
                    offset = 0

                while True:
                    line = f.readline()
                    if not line:
                        break

                    if line[0] == 'M':
                        # multivolume header line
                        # skip it
                        continue

                    _, _, _, _, _, fname, _ = IndexEntry.split_line(line)

                    # count slashes + 1 because root has a leading slash
                    dirlevel = fname.count('/') + 1
                    if dirlevel > level:
                        # deeper dir; not the same dir
                        continue

                    if dirlevel < level:
                        # d is not under directory;
                        # finished scanning
# FIXME delete this code
#                        entry.dcache = dirlist
#                        entry.complete = True
#                        DCACHE[entry.fullpath] = entry
                        entry.dirlist = fnames
                        # return list of DirEntry objects
                        return dirlist

                    d = DirEntry(volume_number, f.tell())
                    try:
                        d.parse(line)
                    except ValueError as err:
                        error('%s: %s' % (index_filename, err))
                        continue

                    d.parent = entry

                    fnames.append(os.path.basename(d.fullpath))

#                    debug('append %s' % str(d))
                    dirlist.append(d)

                    # add DirEntry to cache
                    if d.isdir():
                        DCACHE[d.fullpath] = d
                    else:
                        FCACHE[d.fullpath] = d

        except IOError as err:
            error('%s: %s' % (index_filename, err.strerror))
            return []

        # directory may continue in next volume
        volume_number += 1

    # reached end of index
# FIXME delete this code
#    entry.dcache = dirlist
#    entry.complete = True
#    DCACHE[entry.fullpath] = entry
    entry.dirlist = fnames
    # return list of DirEntry objects
    return dirlist


def find_dentry(archive, parent, name):
    '''Returns DirEntry instance of name under parent dir
    or None if not found
    '''

    assert parent.isdir()
    assert parent.index <= archive.num_volumes

    if name == '.':
        return parent

    # this case should be handled at a higher level
    assert name != '..'

    assert name[0] != '/'
    search_fname = os.path.join(parent.fullpath, name)

    if search_fname in DCACHE:
        debug('cache hit: %s' % search_fname)
        return DCACHE[search_fname]

    if search_fname in FCACHE:
        debug('cache hit: %s' % search_fname)
        return FCACHE[search_fname]

    if parent.dirlist is not None and name not in parent.dirlist:
        # quick exit: no such file or directory
        return None

# FIXME delete this code
#    if parent.dcache is not None:
#        # search the cache
#        try:
#            d = next(x for x in parent.dcache if x.name == name)
#        except StopIteration:
#            # no such file or directory
#            return None
#        else:
#            # found it in cache
#            debug('cache hit: %s' % d.fullpath)
#            DCACHE[d.fullpath] = d
#            return d

    # entry is not cached; go find it in the index file(s)
    # strip leading slash because index paths don't have those
    if search_fname[0] == '/':
        search_fname = search_fname[1:]

    level = search_fname.count('/')

    offset = parent.offset

    volume_number = parent.index
    while volume_number <= archive.num_volumes:
        vol = archive.volume_bynumber(volume_number)
        index_filename = '%s.idx' % vol
        debug('index_filename == ' + index_filename)
        try:
            f = open(index_filename)
            with f:
                if offset:
                    # only for first volume encountered
                    f.seek(offset, os.SEEK_SET)
                    offset = 0

                while True:
                    line = f.readline()
                    if not line:
                        break

                    if line[0] == 'M':
                        # multivolume header line
                        # skip it
                        continue

                    _, _, _, _, _, fname, _ = IndexEntry.split_line(line)

                    dirlevel = fname.count('/')
                    if dirlevel > level:
                        # deeper dir; not the same dir
                        continue

                    if dirlevel < level:
                        # not in this directory
                        return None

                    if fname == search_fname:
                        # found it
                        d = DirEntry(volume_number, f.tell())
                        try:
                            d.parse(line)
                        except ValueError as err:
                            error('%s: %s' % (index_filename, err))
                            return None

                        d.parent = parent

                        # cache the found entry
                        if parent.dcache is None:
                            parent.dcache = [d,]
                        else:
                            parent.dcache.append(d)

                        debug('found dentry: %s' % d)
                        # add DirEntry to cache
                        if d.isdir():
                            DCACHE[d.fullpath] = d
                        else:
                            FCACHE[d.fullpath] = d
                        return d

        except IOError as err:
            error('%s: %s' % (index_filename, err.strerror))
            return None

        # directory may continue in next volume
        volume_number += 1

    # no such file or directory
    return None


def resolv_path(archive, path):
    '''Returns DirEntry to path
    or None on error
    path may be an absolute or a relative path
    This function does not do globbing
    '''

    debug('path: [%s]' % path)
    debug(' CWD: [%s]' % CWD.fullpath)
    debug('ROOT: [%s]' % ROOT.fullpath)

    # "if not path" really depends on what it is you want to do;
    # and should be handled by the calling code, not here
    assert path is not None
    assert len(path) > 0

    # collapse double slashes
    while '//' in path:
        path = path.replace('//', '/')

    # strip trailing slash
    if path[-1] == '/':
        path = path[:-1]

    if not path:
        return ROOT

    if path in DCACHE:
        debug('cache hit: %s' % path)
        return DCACHE[path]

    if path in FCACHE:
        debug('cache hit: %s' % path)
        return FCACHE[path]

    elems = path.split('/')
    if not elems[0]:
        # absolute path; start at root
        d = ROOT
        elems.pop(0)
        debug('absolute path; d == ROOT == [%s]' % d.fullpath)
    else:
        # relative path; start at CWD
        d = CWD
        debug('relative path; d == [%s]' % d.fullpath)

    for elem in elems:
        debug('path elem == [%s]' % elem)
        if not d.isdir():
            error('%s: not a directory' % d.fullpath)
            return None

        if elem == '.':
            continue

        if elem == '..':
            d = d.parent
            continue

        d = find_dentry(archive, d, elem)
        if d is None:
            error('%s: no such file or directory' % path)
            return None

    return d


def get_dirlist(archive, path, no_contents=False):
    '''returns dirlist for path'''

    if not path:
        entry = CWD
    else:
        entry = resolv_path(archive, path)
        if entry is None:
            return []

    if entry.isdir() and not no_contents:
        return listdir_archive(archive, entry)
    else:
        return [entry,]


def get_cwd():
    '''returns current fullpath'''

    assert CWD is not None
    assert CWD.isdir()
    return CWD.fullpath


def cmd_help():
    '''show help information'''

    out('''
You are running dmftar in interactive mode. This provides a
shell-like environment which allows for interactively browsing
dmftar archives. Available commands are:

  help          Show this information
  ls            Show directory listing
  cd            Change directory
  pwd           Show current directory
  add           Add entries to extraction list
  remove        Remove entries from extraction list
  show          Display the extraction list
  extract       Extract selected files and directories
  exit, quit    Exit the dmftar shell


dmftar shell can pipe command output, for example:

  ls -l |more
''')


def usage_cd():
    '''show usage for the 'cd' command'''

    out('''usage: cd [DIRECTORY]

Changes the current directory.
''')


def cmd_cd(archive, argv):
    '''change directory command
    Returns True on success
    '''

    global CWD

    if not argv:
        arg = None
    else:
        try:
            opts, args = getopt.getopt(argv, 'h', ['help'])
        except getopt.GetoptError as err:
            error('cd: %s' % err)
            return False

        for opt, _optarg in opts:
            if opt in ('-h', '--help'):
                usage_cd()
                return True

        if not args:
            arg = None
        else:
            # for the 'cd' command, only the first argument matters
            # any other arguments are bluntly ignored
            arg = args[0]

    if not arg:
        # go to the root dir
        entry = ROOT
    else:
        entry = resolv_path(archive, arg)
        if entry is None:
            # error message already printed
            return False

    if not entry.isdir():
        error('%s: not a directory' % arg)
        return False

    CWD = entry
    return True


def cmd_pwd():
    '''print current working directory'''

    out(get_cwd())
    return True


def usage_ls():
    '''show usage for the 'ls' command'''

    out('''usage: ls [options] [pattern ...]
options:
  -h, --help        Show this information
  -1, --single      Output a single column
  -a, --all         Also show hidden files
  -l, --long        Use a long listing format
  -d, --directory   list directory entries instead of contents

Files shown with an asterisk ('*') are marked for extraction.
''')


def cmd_ls(archive, argv):
    '''show the listing'''

    options = 0
    args = []
    if argv:
        try:
            opts, args = getopt.getopt(argv, 'h1ald',
                                       ['help', 'single', 'all', 'long',
                                        'directory'])
        except getopt.GetoptError as err:
            error('ls: %s' % err)
            return

        for opt, _optarg in opts:
            if opt in ('-h', '--help'):
                usage_ls()
                return

            elif opt in ('-1', '--single'):
                options |= OPT_LS_SINGLE

            elif opt in ('-a', '--all'):
                options |= OPT_LS_ALL

            elif opt in ('-l', '--long'):
                options |= OPT_LS_LONG

            elif opt in ('-d', '--directory'):
                options |= OPT_LS_DIRECTORY

    if not args:
        args = ['.',]

    # the following code is adapted from cdi-dmf-utils/dmls.py
    # which is an excellent 'ls' implementation in Python

    # used for printing newlines
    first = True

    errs = 0
    files = []
    dirs = []
    for arg in args:
        entry = resolv_path(archive, arg)
        if entry is None:
            errs += 1
            continue

        if entry.isdir():
            if options & OPT_LS_DIRECTORY:
                # do not load directory contents
                files.append(entry)
            else:
                dirs.append(entry)
        else:
            files.append(entry)

    if len(files) > 0:
        first = False
        listdir_files(files, options)

    if len(dirs) > 0:
        if not first:
            out('')
        else:
            first = False

        num_dirs = len(dirs)
        n = 0
        for entry in dirs:
            if len(args) > 1:
                out('%s:' % entry.fullpath)

            if not listdir_content(archive, entry, options):
                errs += 1

            n += 1
            if n < num_dirs:
                out('')

    return errs == 0


def listdir_content(archive, entry, options):
    '''Show directory listing'''

    debug('entry == %s' % str(entry))
    debug('entry.fullpath == %s' % entry.fullpath)

    # get directory listing
    dirlist = listdir_archive(archive, entry)

    if not options & OPT_LS_ALL:
        # filter hidden files
        dirlist = [x for x in dirlist if x.name[0] != '.']

    # show listing
    listdir_files(dirlist, options)


def listdir_files(files, options):
    '''Show listing for individual files'''

    if not files:
        return

    # sort by name
    files = sorted(files, key=lambda x: x.name)

    if options & OPT_LS_LONG:
        listdir_files_long(files, options)
    else:
        listdir_files_short(files, options)


def listdir_files_long(files, _options):
    '''Show long listing for individual files'''

    # max width of owner/group
    w_owner = max([(len(x.owner) + len(x.group)) for x in files]) + 2

    # max width of size
    w_size = max([len('%d' % x.size) for x in files]) + 2
    if w_size < 7:
        w_size = 7

    for entry in files:
        name = display_name(entry)

        # display owner and group together
        owner = '%s/%s' % (entry.owner, entry.group)

        s_date = time.strftime('%Y-%m-%d', entry.mtime)
        s_time = time.strftime('%H:%M', entry.mtime)

        if entry.linkdest is not None:
            out('%s %*s %*s %s %s %s -> %s' % (entry.mode, -w_owner, owner,
                                               w_size, '%d' % entry.size,
                                               s_date, s_time, name,
                                               entry.linkdest))
        else:
            out('%s %*s %*s %s %s %s' % (entry.mode, -w_owner, owner,
                                         w_size, '%d' % entry.size,
                                         s_date, s_time, name))


def display_name(entry):
    '''Returns name as displayed by 'ls'
    Names in the extraction list are marked with an asterisk
    Directories get a trailing slash
    '''

    # mark files on extraction list with asterisk
    path = os.path.dirname(entry.fullpath)
    name = os.path.basename(entry.fullpath)
    try:
        if name in EXTRACT[path]:
            name = '*' + entry.name
        else:
            name = ' ' + entry.name
    except KeyError:
        name = ' ' + entry.name

    if entry.isdir():
        name += '/'

    return name


def listdir_files_short(files, options):
    '''Show short listing for individual files'''

    if (options & OPT_LS_SINGLE) or REDIRECTED:
        for entry in files:
            name = display_name(entry)
            out(name)
        return

    # list with variable width columns
    num_cols, column_widths = calculate_columns(files)
    num_rows = len(files) / num_cols
    if len(files) % num_cols > 0:
        num_rows += 1

    debug('num_cols == %d  num_rows == %d' % (num_cols, num_rows))

    out_line = ''

    # list vertically sorted columns
    for row in xrange(num_rows):
        idx = row
        col = 0
        while col < num_cols:
            name = display_name(files[idx])

            width = min(column_widths[col], TERM_WIDTH - 1)
            out_line += '%-*s' % (width, name)

            idx += num_rows
            if idx >= len(files):
                break
            col += 1

        out(out_line)
        out_line = ''


def calculate_columns(files):
    '''calculate optimal number of columns
    Returns number of columns, list of column widths
    '''

    # Note: this is nearly the same as in dmls.py
    # in cdi-rdmf-utils

    max_cols = min(TERM_WIDTH / 3, len(files))
    debug('calculate_columns(): max_cols == %d' % max_cols)

    line_len = [0 for _ in xrange(max_cols)]
    col_arr = [[0 for _z in xrange(max_cols)] \
               for _ in xrange(max_cols)]
    valid_len = [True for _ in xrange(max_cols)]

    fn = 0
    for entry in files:
        # length + 1 because file may be marked with '*'
        name_len = len(entry.name) + 1
        if entry.isdir():
            # append slash (virtually)
            name_len += 1

        for col in xrange(max_cols):
            if valid_len[col]:
                # idx is placement, in which column
                # the file appears on screen
                idx = fn / ((len(files) + col) / (col + 1))

                display_len = name_len
                if idx != col:
                    display_len += 2

                if col_arr[col][idx] < display_len:
                    line_len[col] += (display_len - col_arr[col][idx])
                    col_arr[col][idx] = display_len
                    valid_len[col] = line_len[col] < TERM_WIDTH
        fn += 1

    # for xrange() exits too soon; use a while loop
    col = max_cols - 1
    while col >= 0:
        if valid_len[col]:
            debug('calculate_columns(): return %d, %s' % (col + 1,
                                                          str(col_arr[col])))
            return col + 1, col_arr[col]
        col -= 1

    # this line is never reached
    debug('calculate_columns(): never reached! return 1, %s' %
          str(col_arr[0]))
    return 1, col_arr[0]


def usage_add():
    '''show usage for the 'add' command'''

    out('''usage: add [pattern ...]

Adds file(s) or dir(s) to an internal list of entries to extract
from the dmftar archive. A file globbing pattern (with wildcards
such as '*' and '?') may be given.

Added files are shown with an asterisk ('*') by the 'ls' command.

Related commands:
  remove        Remove entries from extraction list
  show          Display the extraction list
  extract       Extract selected files and directories
''')


def cmd_add(archive, argv):
    '''add file(s) or dir(s) to list of files to extract'''

    args = []
    if argv:
        try:
            opts, args = getopt.getopt(argv, 'h', ['help'])
        except getopt.GetoptError as err:
            error('add: %s' % err)
            return

        for opt, _optarg in opts:
            if opt in ('-h', '--help'):
                usage_add()
                return

    if not args:
        out('usage: add [-h] [pattern ...]')
        return

    # add files to extraction list
    for arg in args:
        entry = resolv_path(archive, arg)
        if entry is None:
            continue

        path = os.path.dirname(entry.fullpath)
        # extraction list is a dict by directory (path)
        # each dict member is a list of dir entries (only names)
        try:
            arr = EXTRACT[path]
        except KeyError:
            arr = []
            EXTRACT[path] = arr

        if entry.name not in arr:
            arr.append(entry.name)


def usage_remove():
    '''show usage for the 'remove' command'''

    out('''usage: remove [pattern ...]

Removes entries from the list of files to extract.

Related commands:
  add           Add entries to extraction list
  show          Display the extraction list
  extract       Extract selected files and directories
''')


def cmd_remove(archive, argv):
    '''remove entries from extraction list'''

    args = []
    if argv:
        try:
            opts, args = getopt.getopt(argv, 'h', ['help'])
        except getopt.GetoptError as err:
            error('remove: %s' % err)
            return

        for opt, _optarg in opts:
            if opt in ('-h', '--help'):
                usage_remove()
                return

    if not args:
        out('usage: remove [-h] [pattern ...]')
        return

    for arg in args:
        entry = resolv_path(archive, arg)
        if entry is None:
            continue

        path = os.path.dirname(entry.fullpath)
        try:
            arr = EXTRACT[path]
        except KeyError:
            continue

        if entry.name in arr:
            arr.remove(entry.name)

            # remove empty lists
            if not arr:
                del EXTRACT[path]


def usage_show():
    '''show usage for the 'show' command'''

    out('''usage: show

Shows list of files currently marked for extraction.

Related commands:
  add           Add entries to extraction list
  remove        Remove entries from extraction list
  extract       Extract selected files and directories
''')


def cmd_show(argv):
    '''show extraction list'''

    args = []
    if argv:
        try:
            opts, args = getopt.getopt(argv, 'h', ['help'])
        except getopt.GetoptError as err:
            error('show: %s' % err)
            return

        for opt, _optarg in opts:
            if opt in ('-h', '--help'):
                usage_show()
                return

    if args:
        out('usage: show [-h]')
        return True

    dirlist = EXTRACT.keys()
    if not dirlist:
        out('no files selected for extraction yet')
        return

    dirlist = sorted(dirlist)
    for path in dirlist:
        arr = EXTRACT[path]

        # print fullpath if it fits in the terminal
        # else print a shorter version
        fullpaths = [os.path.join(path, x) for x in arr]
        if not fullpaths:
            # empty list
            continue

        max_width = max([len(x) for x in fullpaths])
        if max_width < TERM_WIDTH:
            for fullpath in sorted(fullpaths):
                out(fullpath)
        else:
            out(path)
            for name in sorted(arr):
                out('  %s' % name)


def usage_extract():
    '''show usage for the 'show' command'''

    out('''usage: extract

Extract previously selected files from dmftar archive.

Related commands:
  add           Add entries to extraction list
  remove        Remove entries from extraction list
  show          Display the extraction list
''')


def cmd_extract(arch, argv):
    '''extract extraction list
    Returns True on success
    '''

    global EXTRACT

    args = []
    if argv:
        try:
            opts, args = getopt.getopt(argv, 'h', ['help'])
        except getopt.GetoptError as err:
            error('extract: %s' % err)
            return True

        for opt, _optarg in opts:
            if opt in ('-h', '--help'):
                usage_extract()
                return True

    if args:
        out('usage: extract [-h]')
        return True

    if not len(EXTRACT):
        out('no files selected for extraction yet')
        return True

    # write filenames to extract to a tempfile
    # the filenames end with a null byte
    f = tempfile.NamedTemporaryFile(prefix='dmftar_', suffix='.tmp')
    with f:
        for dirname in EXTRACT:
            for name in EXTRACT[dirname]:
                fullpath = os.path.join(dirname, name)
                if fullpath[0] == '/':
                    # strip leading slash
                    fullpath = fullpath[1:]
                debug('extract fullpath [%s]' % fullpath)
                f.write(fullpath + '\0')
        f.flush()

        # execute dmftar itself to extract the filelist

        # Note: I suppose we could also call dmftar.extract.extract()
        # at this point, but do mind that in the environment the
        # tar_subcommand must then be set to '-x' for the volume-changer
        # Currently it is set to '--interactive' because of interactive
        # mode, and this setting is meaningless to GNU tar

        cmd_arr = [sys.argv[0], '-x', '--files-from0=%s' % f.name, '-v',
                   '-f', arch.path]
        debug('running %s' % ' '.join(cmd_arr))
        try:
            ret = subprocess.call(cmd_arr, shell=False)
        except OSError as err:
            error('failed to run %s: %s' % (cmd_arr[0], err.strerror))
            return False

        if ret == 0:
            # reset extraction list
            EXTRACT = {}
        else:
            warning('extract: return code %d' % ret)
            return False

        debug('auto-removing tempfile %s' % f.name)

    return True


def split_pipe(line):
    '''splits line into command, pipe command
    May raise ValueError on invalid syntax
    '''

    if '|' not in line:
        return line, None

    pos = 0
    escape = False
    in_quote = False
    in_double_quote = False
    for c in line:
        if escape:
            # accept any character
            escape = False
        elif c == '\\':
            escape = True
            pos += 1
            continue

        elif c == "'" and not in_double_quote:
            in_quote = not in_quote
        elif c == '"' and not in_quote:
            in_double_quote = not in_double_quote
        elif c == '|' and not in_quote and not in_double_quote:
            cmd = line[:pos]
            cmd = cmd.strip()
            if not cmd:
                raise ValueError('no command given')

            pipe_cmd = line[pos + 1:]
            pipe_cmd = pipe_cmd.strip()
            if not pipe_cmd:
                raise ValueError('no pipe command given')

            return cmd, pipe_cmd

        elif c == '<':
            raise ValueError('input redirection is not supported')
        elif c == '>':
            # well ... maybe not too difficult to actually support this
            raise ValueError('output redirection is not supported')
        pos += 1
        escape = False

    if in_quote or in_double_quote:
        # like shlex, raise ValueError
        raise ValueError('No closing quotation')

    return line, None


def glob_path_exists(archive, path):
    '''returns True if path exists'''

    root_path = ROOT.fullpath + '/'
    root_len = len(ROOT.fullpath)

    if path.startswith(root_path):
        path = path[root_len:]

    entry = resolv_path(archive, path)
    return entry is not None


def glob_path_isdir(archive, path):
    '''return True if path is a directory'''

    root_path = ROOT.fullpath + '/'
    root_len = len(ROOT.fullpath)

    if path.startswith(root_path):
        path = path[root_len:]

    entry = resolv_path(archive, path)
    if entry is None:
        return False
    return entry.isdir()


def glob_path_listdir(archive, path):
    '''returns list of names in path'''

    root_path = ROOT.fullpath + '/'
    root_len = len(ROOT.fullpath)

    if path.startswith(root_path):
        path = path[root_len:]

    entry = resolv_path(archive, path)
    if entry is None:
        debug('%s: no such file or directory' % path)
        return []

    if not entry.isdir():
        debug('%s: not a directory' % path)
        return []

    entries = listdir_archive(archive, entry)
    names = [x.name for x in entries]
    debug('return %s' % str(names))
    return names


# the globbing code was adapted from Python's own module glob
# but made to work for dmftar index

def glob(archive, pattern):
    '''return list of paths matching pattern
    Pattern may contain shell-style wildcards
    '''

    debug('pattern == %s' % pattern)
    return list(_iglob(archive, pattern))


def _iglob(archive, pathname):
    '''return iterator which yields matching paths'''

    dirname, filename = os.path.split(pathname)
    debug('dirname: [%s]  filename: [%s]' % (dirname, filename))
    if not is_pattern(pathname):
        if filename:
            if glob_path_exists(archive, pathname):
                yield pathname
        else:
            # no filename; must be a directory
            if glob_path_isdir(archive, dirname):
                yield pathname
        return

    # pylint: disable=I0011,R0204
    if dirname != pathname and is_pattern(dirname):
        dirs = _iglob(archive, dirname)
    else:
        # Redefinition of dirs type from generator to list
        # which is entirely OK in this context
        dirs = [dirname,]

    if is_pattern(filename):
        glob_in_dir_func = _glob1
    else:
        glob_in_dir_func = _glob0

    for dirname in dirs:
        for name in glob_in_dir_func(archive, dirname, filename):
            yield os.path.join(dirname, name)


def _glob1(archive, dirname, pattern):
    '''returns list of matching filenames in directory'''

    if not dirname:
        dirname = get_cwd()

    names = glob_path_listdir(archive, dirname)

    if pattern[0] != '.':
        # filter hidden entries
        names = [x for x in names if x[0] != '.']

    return fnmatch.filter(names, pattern)


def _glob0(archive, dirname, filename):
    '''return filename as list if it exists'''

    if not filename:
        if glob_path_isdir(archive, dirname):
            return ['',]
    else:
        if glob_path_exists(archive, os.path.join(dirname, filename)):
            return [filename,]
    return []


def is_pattern(pattern):
    '''returns True if argument looks like a file matching pattern'''

    if '*' in pattern or '?' in pattern:
        return True

    idx1 = pattern.find('[')
    if idx1 >= 0:
        idx2 = pattern.rfind(']')
        if idx2 > idx1:
            return True
    return False


def do_globbing(archive, args):
    '''expand wildcards in args list'''

    expanded = []
    for arg in args:
        debug('arg == %s' % arg)
        if is_pattern(arg):
            expanded.extend(glob(archive, arg))
        else:
            expanded.append(arg)

    debug('return %s' % str(expanded))
    return expanded


def do_pipe(pipe_cmd):
    '''execute pipe command with our output as input'''

    global OUTPUT

    try:
        proc = subprocess.Popen(pipe_cmd, shell=True, stdin=subprocess.PIPE)
    except OSError as err:
        error('%s' % err)
        return

    try:
        proc.communicate(input='\n'.join(OUTPUT) + '\n')
        proc.wait()
    except IOError as err:
        if err.errno == errno.EPIPE:
            # Broken pipe
            # this is not an interesting error; ignore
            pass
        else:
            error('dmftar pipe error: %s' % err.strerror)

    OUTPUT = []


def prompt_path():
    '''Returns cwd as displayed in the prompt'''

    # strip off the root path
    root_path = ROOT.fullpath + '/'
    root_len = len(root_path)
    path = CWD.fullpath + '/'
    if path[:root_len] == root_path:
        path = path[root_len:]
    return path


def shell(archive):
    '''do interactive shell
    Returns True on success
    '''

    global TERM_WIDTH, REDIRECTED

    # first find out how many volumes or index files there are
    if not archive.count_volumes():
        # error message already printed
        return False

    if archive.remote is not None:
        error('can not work with remote volumes, sorry')
        return False

    if not open_archive(archive):
        return False

    readline.set_completer(Completer(archive).complete)
    readline.set_completer_delims(' ')
    readline.parse_and_bind('tab: complete')

    TERM_WIDTH, _height = terminal_size()

    ret = True

    while True:
        REDIRECTED = False

        prompt = '\ndmftar %s:%s\n> ' % (archive.name, prompt_path())
        try:
            line = raw_input(prompt)
        except EOFError:
            # user hit Ctrl-D
            line = None

        if line is None:
            print
            break

        line = line.strip()
        if not line:
            continue

        # support for piping output through external command
        pipe_cmd = None
        try:
            if '|' in line:
                line, pipe_cmd = split_pipe(line)
                debug('line:[%s]  pipe_cmd:[%s]' % (line, pipe_cmd))
                REDIRECTED = True

            argv = shlex.split(line)
        except ValueError as err:
            error('%s' % err)
            continue

        cmd = argv[0]
        # expand wildcard arguments
        args = do_globbing(archive, argv[1:])
        debug('args == %s' % str(args))

        if cmd == 'exit' or cmd == 'quit':
            break

        elif cmd in ('?', 'help'):
            cmd_help()

        elif cmd == 'ls':
            TERM_WIDTH, _height = terminal_size()
            cmd_ls(archive, args)

        elif cmd == 'cd':
            if cmd_cd(archive, args):
                pass
#                dirlist = get_dirlist(archive, None)
#                filenames = [x.name for x in dirlist]
#                readline.set_completer(Completer(filenames).complete)
#                readline.parse_and_bind('tab: complete')

        elif cmd == '..':
            if cmd_cd(archive, ['..',]):
                pass
#                dirlist = get_dirlist(archive, None)
#                filenames = [x.name for x in dirlist]
#                readline.set_completer(Completer(filenames).complete)
#                readline.parse_and_bind('tab: complete')

        elif cmd == 'pwd':
            cmd_pwd()

        elif cmd == 'add':
            cmd_add(archive, args)

        elif cmd == 'remove':
            cmd_remove(archive, args)

        elif cmd == 'show':
            TERM_WIDTH, _height = terminal_size()
            cmd_show(args)

        elif cmd == 'extract':
            ret = cmd_extract(archive, args)
            # Note: if extract fails, ultimately return False
            # when quitting interactive mode

        else:
            error('%s: unknown command' % cmd)
            pipe_cmd = None

        if pipe_cmd is not None:
            do_pipe(pipe_cmd)
        else:
            flush()

    return ret

# EOB
