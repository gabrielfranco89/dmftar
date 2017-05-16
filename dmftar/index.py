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

from dmftar.stdio import stdout, error, fatal, debug
from dmftar import lib, remote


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


def unescape(filename):
    '''Filenames in the index are escaped with backslash notation.
    Returns the unescaped filename
    '''

    if '\\' in filename:
        return filename.decode('string_escape')

    return filename


# EOB
