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
REGEX_TAR_IDX = re.compile(r'(?P<mode>[a-zA-Z-]+)\s+(?P<owner>\w+\/\w+)\s+'
                           r'(?P<size>\d+)\s+(?P<date>[0-9-]+)\s+'
                           r'(?P<mtime>\d+\:\d+)\s+(?P<fullpath>.+)$')


class DirEntry(object):
    '''represents an entry in a dmftar index'''

    def __init__(self, name, index_number, offset, isdir=False):
        '''initialize'''

        self.name = name
        self.index = index_number
        self.offset = offset
        self.isdir = isdir

    def __eq__(self, other):
        '''Returns True if objects are equal'''

        return (self.name == other.name and self.index == other.index and
                self.offset == other.offset and self.isdir == other.isdir)

    def __repr__(self):
        '''returns string representation'''

        name = self.name

        if self.isdir:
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


def archive_listdir(archive):
    '''list directory
    Returns list of DirEntry objects
    '''

    dirlist = []

    try:
        cwd = DIRSTACK[-1]
    except IndexError:
        cwd = DirEntry('', 1, 0, True)
        DIRSTACK.append(cwd)
    else:
        # add '..' directory (if any)
        try:
            dotdot = DIRSTACK[-2]
        except IndexError:
            pass
        else:
            # add new entry with index+offset of that dotdot dir
            dirlist.append(DirEntry('..', dotdot.index, dotdot.offset, True))

    assert cwd.index > 0
    assert cwd.index <= archive.num_volumes

    path = get_cwd()
    if path == '/':
        path = ''

    # dmget first volume.idx
    vol = archive.volume_bynumber(cwd.index)

# commented because dmget feels exceptionally slow for no good reason
#    if not vol.dmget_idx():
#        # error message already printed
#        sys.exit(-1)

    offset = cwd.offset
    volnum = cwd.index
    while volnum <= archive.num_volumes:
        # get the index

#        stdout('volume #%d' % volnum)
        vol = archive.volume_bynumber(volnum)

#        if volnum + 1 <= archive.num_volumes:
#            # dmget the next volume.idx
#            next_vol = archive.volume_bynumber(volnum + 1)
#            if next_vol is not None:
#                if not next_vol.dmget_idx():
#                    # error message already printed
#                    sys.exit(-1)

        index_filename = '%s.idx' % vol
        debug('index_filename == ' + index_filename)

        arr = scan_index(volnum, index_filename, path, offset)
        dirlist.extend(arr)

        volnum += 1
        offset = 0

    return dirlist


def scan_index(volnum, filename, path, offset):
    '''scan a single index file for path
    Returns pair: list of DirEntry objects
    '''

    dirlist = []

    level = path.count('/') + 1
    path_len = len(path)

    try:
        f = open(filename)
        with f:
            if offset:
                f.seek(offset, os.SEEK_SET)

            pos = 0
            while True:
                # we need to know the file pointer position at each line
                # so use f.readline() rather than f.readlines() or f.read()
                line = f.readline()
                if not line:
                    break

                if line[0] == 'M':
                    # multivolume header line
                    # skip it
                    continue

                # strip line, but do not eat whitespace
                line = line.strip('\r\n')
                if not line:
                    continue

                isdir = line[0] == 'd'  # mode 'd' bit
                dirlevel = line.count('/')
                if isdir:
                    # has an extra slash; don't count
                    dirlevel -= 1

                if ((dirlevel == level and not isdir) or
                        (dirlevel == level and isdir)):
                    # we use a regex because a filename may contain spaces
                    # and a regular .split() would not work
                    m = REGEX_TAR_IDX.match(line)
                    if m is None:
                        error('%s: invalid file format' % filename)
                        continue

                    member = m.group('fullpath')
                    if member[:path_len] != path:
                        break

                    if isdir and member[-1] == '/':
                        # strip trailing slash
                        member = member[:-1]

                    name = os.path.basename(member)
                    entry = DirEntry(name, volnum, pos, isdir)
                    dirlist.append(entry)

                pos = f.tell()

    except IOError as err:
        error('failed to read index %s: %s' % (filename, err))
        # well, this is rather fatal
        sys.exit(-1)

    return dirlist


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


def path_args(cmd, args):
    '''examine args; strip trailing slashes
    Raises ValueError on absolute or relative paths
    '''

    arr = []

    # strip trailing slashes
    for arg in args:
        if not arg:
            continue

        if arg[0] == '/':
            raise ValueError("the '%s' command does not support "
                             "absolute path arguments" % cmd)

        if arg[-1] == '/':
            # strip trailing slash
            arg = arg[:-1]

        if '/' in arg:
            raise ValueError("the '%s' command does not support "
                             "relative path arguments" % cmd)

        # special cases for . and .. dirs
        if cmd != 'cd':
            if arg == '.':
                # convert to globbing wildcard pattern
                arg = '*'

            elif arg == '..':
                raise ValueError("the '%s' command does not support "
                                 "relative path arguments" % cmd)

        arr.append(arg)

    return arr


def usage_cd():
    '''show usage for the 'cd' command'''

    out('''usage: cd [DIRECTORY]

Changes the current directory.
''')


def cmd_cd(archive, dirlist, argv):
    '''change directory command
    Returns the new and updated directory listing
    '''

    if not argv:
        arg = None
    else:
        try:
            opts, args = getopt.getopt(argv, 'h', ['help'])
        except getopt.GetoptError as err:
            error('cd: %s' % err)
            return dirlist

        for opt, _optarg in opts:
            if opt in ('-h', '--help'):
                usage_cd()
                return dirlist

        if args:
            try:
                args = path_args('cd', args)
            except ValueError as err:
                error('cd: %s' % err)
                return

        if not args:
            arg = None
        else:
            # for the 'cd' command, only the first argument matters
            # any other arguments are bluntly ignored
            arg = args[0]

            # do file globbing; filter names
            filtered = glob(dirlist, arg)
            if not filtered:
                if arg == '.':
                    # the dot dir is a special case;
                    # not an error
                    return dirlist

                error('cd: %s: no such file or directory' % arg)
                return dirlist

            arg = filtered[0].name

    if change_dir(dirlist, arg):
        dirlist = archive_listdir(archive)

    return dirlist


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

        if not entry.isdir:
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

Files shown with an asterisk ('*') are marked for extraction.
''')


def cmd_ls(archive, dirlist, argv):
    '''show the listing'''

    opt_long = False
    opt_all = False
    opt_single = False

    if argv:
        try:
            opts, args = getopt.getopt(argv, 'h1al', ['help', 'single',
                                                      'long', 'all'])
        except getopt.GetoptError as err:
            error('ls: %s' % err)
            return

        for opt, _optarg in opts:
            if opt in ('-h', '--help'):
                usage_ls()
                return

            elif opt in ('-1', '--single'):
                opt_single = True

            elif opt in ('-a', '--all'):
                opt_all = True

            elif opt in ('-l', '--long'):
                opt_long = True
    else:
        args = []

    if not opt_all:
        # filter hidden files
        dirlist = [x for x in dirlist if x.name[0] != '.']

    if args:
        try:
            args = path_args('ls', args)
        except ValueError as err:
            error('ls: %s' % err)
            return

    # replace dot dir argument with '*' wildcard pattern
    args = ['*' if x == '.' else x for x in args]

    if args:
        # do file globbing; filter names
        dirlist = glob(dirlist, args)
        if not dirlist:
            for pattern in args:
                out('ls: %s: no such file or directory' % pattern)
            return

    if not dirlist:
        debug('#1 returning')
        return

    # sort by name
    dirlist = sorted(dirlist, key=lambda x: x.name)

    if opt_long:
        debug('calling cmd_ls_long()')
        cmd_ls_long(archive, dirlist)
        return

    # files marked for extraction in this dir
    cwd = get_cwd()
    try:
        extract = set(EXTRACT[cwd])
    except KeyError:
        extract = set([])

    if opt_single or REDIRECTED:
        for entry in dirlist:
            name = entry.name
            if name in extract:
                name = '*' + name
            else:
                name = ' ' + name
            if entry.isdir:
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
            if name in extract:
                name = '*' + name
            else:
                name = ' ' + name
            if dirlist[idx].isdir:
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
        if entry.isdir:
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


def cmd_ls_long(archive, dirlist):
    '''show a 'long' directory listing for 'ls -l' '''

    # list the current dir; read long info from the index
    # dirlist is a filtered list of all entries that we want to see

    if not dirlist:
        debug('#2 returning')
        return

    try:
        cwd = DIRSTACK[-1]
    except IndexError:
        cwd = DirEntry('', 1, 0, True)

    volnum = cwd.index
    vol = archive.volume_bynumber(volnum)
    filename = '%s.idx' % vol
    offset = cwd.offset

    path = get_cwd()
    level = path.count('/') + 1
    path_len = len(path)

    # files marked for extraction in this dir
    try:
        extract = set(EXTRACT[path])
    except KeyError:
        extract = set([])

    outbuf = []

    def display_output(outbuf):
        '''local function; display output'''

        # sort by name
        outbuf = sorted(outbuf, key=lambda x: x[6])

        w_size = max([len(x[2]) for x in outbuf]) + 2
        if w_size < 7:
            w_size = 7
        for mode, owner, size, date, mtime, marked, name in outbuf:
            out('%s %s %*s %s %s %s%s' % (mode, owner, w_size, size,
                                          date, mtime, marked, name))

    # Note: the next part of code is much the same as
    # the scan_index() function (see above)
    try:
        f = open(filename)
        with f:
            if offset:
                f.seek(offset, os.SEEK_SET)

            pos = 0
            while True:
                # we need to know the file pointer position at each line
                # so use f.readline() rather than f.readlines() or f.read()
                line = f.readline()
                if not line:
                    break

                if line[0] == 'M':
                    # multivolume header line
                    # skip it
                    continue

                # strip line, but do not eat whitespace
                line = line.strip('\r\n')
                if not line:
                    continue

                isdir = line[0] == 'd'  # mode 'd' bit
                dirlevel = line.count('/')
                if isdir:
                    # has an extra slash; don't count
                    dirlevel -= 1

                if ((dirlevel == level and not isdir) or
                        (dirlevel == level and isdir)):
                    # we use a regex because a filename may contain spaces
                    # and a regular .split() would not work
                    m = REGEX_TAR_IDX.match(line)
                    if m is None:
                        error('%s: invalid file format' % filename)
                        continue

                    member = m.group('fullpath')
                    if member[:path_len] != path:
                        break

                    if isdir and member[-1] == '/':
                        # strip trailing slash
                        member = member[:-1]

                    name = os.path.basename(member)
                    entry = DirEntry(name, volnum, pos, isdir)
                    if not dirlist or entry in dirlist:
                        # we want to see this entry listed
                        m = m.groupdict()
                        try:
                            mode = m['mode']
                            owner = m['owner']
                            size = m['size']    # as string
                            date = m['date']
                            mtime = m['mtime']
                        except KeyError:
                            error('%s: invalid file format' % filename)
                            continue

                        if name in extract:
                            marked = '*'
                        else:
                            marked = ' '

                        if isdir:
                            name += '/'
                        tup = (mode, owner, size, date, mtime, marked, name)
                        outbuf.append(tup)

                pos = f.tell()

    except IOError as err:
        # awww, we have an error
        # show what we have so far
        display_output(outbuf)
        print

        error('failed to read index %s: %s' % (filename, err))
        # well, this is rather fatal
        sys.exit(-1)

    # add a '..' dir
    # too bad we don't know the correct metadata of that dir
    # so display some question marks and stuff
    if dirlist and dirlist[0].name == '..':
        if outbuf:
            owner = '%*s' % (len(outbuf[0][1]), '?/?')
        else:
            owner = '?/?'
        tup = ('d---------', owner, '0', '1970-01-01', '00:00', ' ', '../')
        outbuf.insert(0, tup)

    display_output(outbuf)
    return dirlist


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

    if args:
        try:
            args = path_args('add', args)
        except ValueError as err:
            error('add: %s' % err)
            return

    if not args:
        out('usage: add [-h] [pattern ...]')
        return

    # replace dot dir argument with '*' wildcard pattern
    args = ['*' if x == '.' else x for x in args]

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

    if args:
        try:
            args = path_args('remove', args)
        except ValueError as err:
            error('remove: %s' % err)
            return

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
            if arg == '.':
                # dot dir: convert to globbing '*' wildcard pattern
                arg = '*'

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

    # start in the toplevel dir: 'root'
    DIRSTACK = [DirEntry('', 1, 0, True),]

    TERM_WIDTH, _height = terminal_size()

    dirlist = archive_listdir(archive)
    filenames = [x.name for x in dirlist]
    readline.set_completer(Completer(filenames).complete)
    readline.parse_and_bind('tab: complete')

    ret = True

    while True:
        REDIRECTED = False

        prompt = '\ndmftar %s:%s\n> ' % (archive.name, get_cwd())
        try:
            line = raw_input(prompt)
        except EOFError:
            # user hit Ctrl-D
            line = None

        if line is None:
            out('')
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
        if cmd == 'quit':
            break

        elif cmd in ('?', 'help'):
            cmd_help()

        elif cmd == 'ls':
            TERM_WIDTH, _height = terminal_size()
            cmd_ls(archive, dirlist, argv[1:])

        elif cmd == 'cd':
            dirlist = cmd_cd(archive, dirlist, argv[1:])
            filenames = [x.name for x in dirlist]
            readline.set_completer(Completer(filenames).complete)
            readline.parse_and_bind('tab: complete')

        elif cmd == '..':
            dirlist = cmd_cd(archive, dirlist, ['..',])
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
