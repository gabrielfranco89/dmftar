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
import re

from dmftar.stdio import warning, error, debug

DIRSTACK = []

# DirEntry objects
ROOT = None
CWD = None

# use to format columns for 'ls'
# term width is detected
TERM_WIDTH = 80

# output buffer
# particularly used for piping output through an external command
OUTPUT = []
REDIRECTED = False

# dict {path:[filenames, ..],} of files to extract
EXTRACT = {}

# regex for parsing tar index line
REGEX_TAR_IDX = re.compile(r'(?P<mode>[a-zA-Z-]+)\s+'
                           r'(?P<owner>\w+)\/(?P<group>\w+)\s+'
                           r'(?P<size>\d+)\s+(?P<date>[0-9-]+)\s+'
                           r'(?P<mtime>\d+\:\d+)\s+(?P<fullpath>.+)$')

# option flags for command 'ls'
OPT_LS_SINGLE = 1
OPT_LS_ALL = 2
OPT_LS_LONG = 4
OPT_LS_DIRECTORY = 8


class DirEntry(object):
    '''represents an entry in a dmftar index'''

    def __init__(self, index_number, offset):
        '''initialize'''

        self.index = index_number
        self.offset = offset

        # fields with defaults just for clarity
        self.mode = '-rw-r--r--'
        self.owner = 'root'
        self.group = 'wheel'
        self.size = '1235678'
        self.date = '1970-01-01'
        self.mtime = '00:00'
        self.fullpath = '/path/name'

        # redundant info, but easy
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
            self.size = d['size']
            self.date = d['date']
            self.mtime = d['mtime']
            self.fullpath = d['fullpath']
        except KeyError:
            raise ValueError('bug: unknown key for regex match')

        if self.mode[0] == 'd' and self.fullpath[-1] == '/':
            # strip trailing slash
            self.fullpath = self.fullpath[:-1]
        self.name = os.path.basename(self.fullpath)

    def copy(self):
        '''Returns copy of self'''

        d = DirEntry(self.index, self.offset)
        d.mode = self.mode
        d.owner = self.owner
        d.group = self.group
        d.size = self.size
        d.date = self.date
        d.mtime = self.mtime
        d.fullpath = self.fullpath
        d.name = self.name
        return d

    def __eq__(self, other):
        '''Returns True if objects are equal'''

        # FIXME what is using this func? (and is it still needed?)
        debug('__eq__ is still in use')
        return (self.name == other.name and self.index == other.index and
                self.offset == other.offset)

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



class Completer(object):
    '''GNU readline tab-completion'''

    def __init__(self, filelist):
        '''initialize instance'''

        self.filelist = filelist
        self.matches = []

    def complete(self, text, state):
        '''complete given text'''

        if state == 0:
            # first time
            if text:
                self.matches = [x for x in self.filelist
                                if x.startswith(text)]
            else:
                # copy the entire list
                self.matches = self.filelist[:]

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
    '''Returns root directory DirEntry object
    or None on error
    '''

    global ROOT, CWD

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
        error('%s: %s' % (index_filename, err))
        return None

    entry = DirEntry(1, offset)
    try:
        entry.parse(line)
    except ValueError as err:
        error('%s: %s' % (index_filename, err))
        return None

    if entry.isdir():
        ROOT = CWD = entry
    else:
        # first entry is not a directory
        # make a new root DirEntry
        ROOT = CWD = make_root(entry)
    return ROOT


def make_root(entry):
    '''make directory DirEntry object from entry
    Returns new DirEntry object
    '''

    root = entry.copy()
    root.index = 1
    root.offset = 0
    root.mode = 'd' + root.mode[1:]
    root.size = '0'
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
    '''make .. directory DirEntry object from entry
    Returns new DirEntry object
    '''

    debug('dotdot directory points at: %s' % entry.fullpath)
    parent = entry.copy()
    parent.name = '..'
    return parent


def listdir_archive(archive, parent, entry):
    '''list directory at entry
    Returns list of DirEntry objects
    '''

    assert entry.isdir()
    assert entry.index <= archive.num_volumes

    dirlist = [make_dot(entry),]

    if parent is not None:
        dirlist.append(make_dotdot(parent))

    path = entry.fullpath + '/'
    level = path.count('/')
    path_len = len(path)
    debug('%d %d [%s]' % (level, path_len, path))

    offset = entry.offset

    volume_number = entry.index
    while volume_number <= archive.num_volumes:
        vol = archive.volume_bynumber(entry.index)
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

                    isdir = line[0] == 'd'  # mode 'd' bit
                    dirlevel = line.count('/') - 1
                    if isdir:
                        # has an extra slash; don't count
                        dirlevel -= 1

                    if ((dirlevel == level and not isdir) or
                            (dirlevel == level and isdir)):
                        d = DirEntry(volume_number, f.tell())
                        try:
                            d.parse(line)
                        except ValueError as err:
                            error('%s: %s' % (index_filename, err))
                            continue

                        if d.fullpath[:path_len] != path:
                            # d is not under directory;
                            # finished scanning
                            return dirlist

#                        debug('append %s' % str(d))
                        dirlist.append(d)
        except IOError as err:
            error('%s: %s' % (index_filename, err))
            return []

        # directory may continue in next volume
        volume_number += 1

    # reached end of index
    debug('dirlist == [')
    for x in dirlist:
        debug('  %s' % str(x))
    debug(']')
    return dirlist


def resolv_path(archive, path):
    '''Returns pair: DirEntry to path, dirstack to DirEntry
    or None on error
    path may be an absolute or a relative path
    This function does not do globbing
    '''

    # "if not path" really depends on what it is you want to do;
    # and should be handled by the command code, not here
    assert path is not None
    assert len(path) > 0

    # collapse double slashes
    while '//' in path:
        path = path.replace('//', '/')

    # strip trailing slash
    if path and path[-1] == '/':
        path = path[:-1]

    elems = path.split('/')
    if not elems[0]:
        # absolute path; start at root
        d = ROOT
        elems.pop(0)
        dirstack = [ROOT,]
        debug('absolute path; d == ROOT == [%s]' % d.fullpath)
    else:
        # relative path; start at CWD
        d = CWD
        dirstack = DIRSTACK[:]  # copy
        debug('relative path; d == [%s]' % d.fullpath)

    for elem in elems:
        debug('path elem == [%s]' % elem)
        if not d.isdir():
            error('%s: not a directory' % d.fullpath)
            return None, None

        if elem == '.':
            continue

        if elem == '..':
            if len(dirstack) > 1:
                dirstack.pop()
            d = dirstack[-1]
            continue

        try:
            parent = dirstack[-2]
        except IndexError:
            parent = None

        dirlist = listdir_archive(archive, parent, d)
        if not dirlist:
            error('%s: no such file or directory' % path)
            return None, None

        try:
            d = next(x for x in dirlist if x.name == elem)
        except StopIteration:
            error('%s: no such file or directory' % path)
            return None, None

        if d.isdir():
            dirstack.append(d)

    return d, dirstack


def get_dirlist(archive, path, no_contents=False):
    '''returns dirlist for path'''

    if not path:
        entry = CWD
        try:
            parent = DIRSTACK[-2]
        except IndexError:
            parent = None

    else:
        entry, dirstack = resolv_path(archive, path)
        if entry is None:
            return []

        try:
            parent = dirstack[-2]
        except IndexError:
            parent = None

    if entry.isdir() and not no_contents:
        return listdir_archive(archive, parent, entry)
    else:
        return [entry,]


def get_cwd():
    '''returns current fullpath'''

    # construct cwd from DIRSTACK
    path = '/'.join([x.name for x in DIRSTACK]) + '/'
    if path[0] == '/':
        path = path[1:]
    return path


def glob(dirlist, patterns):
    '''filter dirlist by pattern
    pattern may be a list of patterns or a single string
    Returns filtered list
    '''

    if not patterns:
        return dirlist

    filtered = set([])
    if isinstance(patterns, list):
        for pattern in patterns:
            for entry in dirlist:
                if fnmatch.fnmatch(entry.name, pattern):
                    filtered.add(entry)

    elif isinstance(patterns, str):
        for entry in dirlist:
            if fnmatch.fnmatch(entry.name, patterns):
                filtered.add(entry)
    else:
        raise RuntimeError('pattern is of an invalid type')

    return list(filtered)


def glob_stringlist(stringlist, patterns):
    '''filter stringlist by pattern
    pattern may be a list of patterns or a single string
    Returns filtered list
    '''

    if not patterns:
        return stringlist

    filtered = set([])
    if isinstance(patterns, list):
        for pattern in patterns:
            for entry in stringlist:
                if fnmatch.fnmatch(entry, pattern):
                    filtered.add(entry)

    elif isinstance(patterns, str):
        for entry in stringlist:
            if fnmatch.fnmatch(entry, patterns):
                filtered.add(entry)
    else:
        raise RuntimeError('pattern is of an invalid type')

    return list(filtered)


def cmd_help():
    '''show help information'''

    out('''
You are running dmftar in interactive mode. This provides a
shell-like environment which allows for interactively browsing
dmftar archives. Available commands are:

  help          Show this information
  ls            Show directory listing
  cd            Change directory
  add           Add entries to extraction list
  remove        Remove entries from extraction list
  show          Display the extraction list
  extract       Extract selected files and directories
  quit          Exit the dmftar shell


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

    global CWD, DIRSTACK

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
        CWD = ROOT
        return True

    entry, dirstack = resolv_path(archive, arg)
    if entry is None:
        # error message already printed
        return False

    if not entry.isdir():
        error('%s: not a directory' % arg)
        return False

    CWD = entry
    DIRSTACK = dirstack
    return True


def change_dir(dirlist, name):
    '''enter the directory given by name'''

    global DIRSTACK

    if name is None:
        name = '/'
    else:
        # strip trailing slash if any
        name = name.rstrip('/')

    if name == '/':
        DIRSTACK = []

    elif name == '..':
        try:
            entry = DIRSTACK.pop()
        except IndexError:
            # pop from empty stack
            return True

    else:
        # directory by name
        entry = next(x for x in dirlist if x.name == name)
        if entry is None:
            error('%s: no such directory' % name)
            return False

        if not entry.isdir():
            error('%s: not a directory' % name)
            return False

        DIRSTACK.append(entry)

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

    for arg in args:
        dirlist = get_dirlist(archive, arg, options & OPT_LS_DIRECTORY)

        if not options & OPT_LS_ALL:
            # filter hidden files
            filtered = []
            for d in dirlist:
                if d.name[0] == '.' and d.name != arg:
                    continue

                if d.name == '.' and not options & OPT_LS_DIRECTORY:
                    continue

                filtered.append(d)

            dirlist = filtered

        if not dirlist:
            continue

        # sort by name
        dirlist = sorted(dirlist, key=lambda x: x.name)

        if options & OPT_LS_LONG:
            do_ls_long(dirlist, options)
        else:
            do_ls(dirlist, options)

    return True


def do_ls(dirlist, options):
    '''show directory listing'''

    debug('dirlist == [')
    for x in dirlist:
        debug('  %s' % str(x))
    debug(']')

    if (options & OPT_LS_SINGLE) or REDIRECTED:
        for entry in dirlist:
            name = entry.name

            # mark files on extraction list with asterisk
            path = os.path.dirname(entry.fullpath)
            try:
                if name in EXTRACT[path]:
                    name = '*' + name
                else:
                    name = ' ' + name
            except KeyError:
                name = ' ' + name

            if entry.isdir():
                name += '/'

            out(name)
        return

    # Note: this is nearly the same as listdir_files_short() in dmls.py
    # in cdi-rdmf-utils

    # list with variable width columns
    num_cols, column_widths = calculate_columns(dirlist)
    num_rows = len(dirlist) / num_cols
    if len(dirlist) % num_cols > 0:
        num_rows += 1

    debug('num_cols == %d  num_rows == %d' % (num_cols, num_rows))

    out_line = ''

    # list vertically sorted columns
    for row in xrange(num_rows):
        idx = row
        col = 0
        while col < num_cols:
            name = dirlist[idx].name

            # mark files on extraction list with asterisk
            path = os.path.dirname(dirlist[idx].fullpath)
            try:
                if name in EXTRACT[path]:
                    name = '*' + name
                else:
                    name = ' ' + name
            except KeyError:
                name = ' ' + name

            if dirlist[idx].isdir():
                name += '/'

            width = min(column_widths[col], TERM_WIDTH - 1)
            out_line += '%-*s' % (width, name)

            idx += num_rows
            if idx >= len(dirlist):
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


def do_ls_long(dirlist, _options):
    '''show a 'long' directory listing for 'ls -l' '''

    # dirlist is a filtered list of all entries that we want to see

    w_size = max([len(x.size) for x in dirlist]) + 2
    if w_size < 7:
        w_size = 7

    for entry in dirlist:
        name = entry.name

        # mark files on extraction list with asterisk
        path = os.path.dirname(entry.fullpath)
        try:
            if name in EXTRACT[path]:
                name = '*' + name
            else:
                name = ' ' + name
        except KeyError:
            name = ' ' + name

        if entry.isdir():
            name += '/'

        # display owner and group together
        owner = '%s/%s' % (entry.owner, entry.group)

        out('%s %s %*s %s %s %s' % (entry.mode, owner, w_size, entry.size,
                                    entry.date, entry.mtime, name))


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


def cmd_add(dirlist, argv):
    '''add file(s) or dir(s) to list of files to extract'''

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

    else:
        args = []

    if not args:
        out('usage: add [-h] [pattern ...]')
        return

    # FIXME remove this; file globbing belongs elsewhere
    # do file globbing; filter names
    dirlist = glob(dirlist, args)

    # important: remove the '..' dir
    dirlist = [x for x in dirlist if x.name != '.' and x.name != '..']

    if not dirlist:
        for pattern in args:
            out('add: %s: no such file or directory' % pattern)
        return

    # add files to extraction list
    # Note: at this point we do know what volume the files are in,
    # but the extraction list doesn't care about that; it only wants
    # a list of filenames

    path = get_cwd()

    # extraction list is a dict by directory (path)
    # each dict member is a list of dir entries (only names)
    try:
        arr = EXTRACT[path]
    except KeyError:
        arr = []
        EXTRACT[path] = arr
    arr.extend([x.name for x in dirlist])
    no_duplicates = set(arr)
    EXTRACT[path] = list(no_duplicates)
    if not EXTRACT[path]:
        # remove empty dirs
        del EXTRACT[path]


def usage_remove():
    '''show usage for the 'remove' command'''

    out('''usage: remove [pattern ...]

Removes entries from the list of files to extract.

Related commands:
  add           Add entries to extraction list
  show          Display the extraction list
  extract       Extract selected files and directories
''')


def cmd_remove(dirlist, argv):
    '''remove entries from extraction list'''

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

    else:
        args = []

    if not args:
        out('usage: remove [-h] [pattern ...]')
        return

    # make a full extraction list
    extract_list = []
    for path in EXTRACT:
        extract_list.extend([os.path.join(path, x) for x in EXTRACT[path]])

    cwd = get_cwd()

    for arg in args:
        if '/' in arg:
            # user gave a fullpath
            remove_list = glob_stringlist(extract_list, arg)
            if not remove_list:
                out('remove: %s: no such file or directory in extraction '
                    'list' % arg)
                continue

            for fullpath in remove_list:
                path, name = os.path.split(fullpath)
                path += '/'
                try:
                    arr = EXTRACT[path]
                except KeyError:
                    out('remove: %s%s: no such directory in extraction '
                        'list' % (path, name))
                    continue
                try:
                    arr.remove(name)
                except ValueError:
                    out('remove: %s: no such file in extraction list' % name)
        else:
            # user gave a name, presumably for current dir
            # FIXME remove this; file globbing belongs elsewhere
            # do file globbing; filter names
            direntries = glob(dirlist, arg)
            if not direntries:
                out('remove: %s: no such file or directory' % arg)
                continue

            try:
                arr = EXTRACT[cwd]
            except KeyError:
                out('remove: %s: no such directory in extraction list' % cwd)
                continue

            for entry in direntries:
                try:
                    arr.remove(entry.name)
                except ValueError:
                    if entry.name != '..':
                        out('remove: %s: no such file in extraction list' %
                            entry.name)

    # cleanup any empty dirs
    paths = EXTRACT.keys()[:]
    for path in paths:
        if not EXTRACT[path]:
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

    dirlist = EXTRACT.keys()
    if not dirlist:
        out('no files selected for extraction yet')
        return True

    # write filenames to extract to a tempfile
    # the filenames end with a null byte
    f = tempfile.NamedTemporaryFile(prefix='dmftar_', suffix='.tmp')
    with f:
        for path in dirlist:
            for name in EXTRACT[path]:
                fullpath = os.path.join(path, name)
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


def do_pipe(pipe_cmd):
    '''execute pipe command with our output as input'''

    global OUTPUT

    try:
        proc = subprocess.Popen(pipe_cmd, shell=True, stdin=subprocess.PIPE)
    except OSError as err:
        error('%s' % err)
        return

    proc.communicate(input='\n'.join(OUTPUT) + '\n')
    OUTPUT = []

    proc.wait()


def shell(archive):
    '''do interactive shell
    Returns True on success
    '''

    global DIRSTACK, TERM_WIDTH, REDIRECTED

    # first find out how many volumes or index files there are
    if not archive.count_volumes():
        # error message already printed
        return False

    if archive.remote is not None:
        error('can not work with remote volumes, sorry')
        return False

    # TODO dmget all volume index files?

    root = open_archive(archive)
    if root is None:
        return False

    # start in the toplevel dir
    DIRSTACK = [root,]

    dirlist = listdir_archive(archive, None, root)
    filenames = [x.name for x in dirlist]
    readline.set_completer(Completer(filenames).complete)
    readline.parse_and_bind('tab: complete')

    TERM_WIDTH, _height = terminal_size()

    ret = True

    while True:
        REDIRECTED = False

        prompt = '\ndmftar %s:%s\n> ' % (archive.name, CWD.fullpath + '/')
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

        # FIXME do file globbing for remaining argv arguments

        if cmd == 'quit':
            break

        elif cmd in ('?', 'help'):
            cmd_help()

        elif cmd == 'ls':
            TERM_WIDTH, _height = terminal_size()
            cmd_ls(archive, argv[1:])

        elif cmd == 'cd':
            if cmd_cd(archive, argv[1:]):
                dirlist = get_dirlist(archive, None)
                filenames = [x.name for x in dirlist]
                readline.set_completer(Completer(filenames).complete)
                readline.parse_and_bind('tab: complete')

        elif cmd == '..':
            if cmd_cd(archive, ['..',]):
                dirlist = get_dirlist(archive, None)
                filenames = [x.name for x in dirlist]
                readline.set_completer(Completer(filenames).complete)
                readline.parse_and_bind('tab: complete')

        elif cmd == 'add':
            cmd_add(dirlist, argv[1:])

        elif cmd == 'remove':
            cmd_remove(dirlist, argv[1:])

        elif cmd == 'show':
            TERM_WIDTH, _height = terminal_size()
            cmd_show(argv[1:])

        elif cmd == 'extract':
            ret = cmd_extract(archive, argv[1:])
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
