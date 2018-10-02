#
#   dmftar volbatch.py  WJ117
#   Copyright 2017 SURFsara
#

'''implements class VolBatch, which is a list of volumes that is to be
staged online with dmget
'''

import sys
import subprocess

try:
    from typing import List, Union  # pylint: disable=I0011,W0611
except ImportError:
    pass

from dmftar.stdio import debug, error
from dmftar.filesystem import dmf_capable
from dmftar import bytesize

# mypy will work when you uncomment this,
# but it's a circular dependency that breaks the main program
##import dmftar.archive
##import dmftar.volume
##import dmftar.remotevolume


class VolBatch(object):
    '''represents a batch of volumes'''

    def __init__(self, arch):
        # type: ('dmftar.archive.Archive') -> None
        '''initialize instance'''

        self.archive = arch
        self.config = arch.config
        self.volume_list = []   # type: List[Union['dmftar.volume.Volume', 'dmftar.remotevolume.RemoteVolume']]

    def make_list(self, start_number):
        # type: (int) -> None
        '''make list of volumes to get'''

        self.volume_list = []   # type: List[Union['dmftar.volume.Volume', 'dmftar.remotevolume.RemoteVolume']]

        # only get volumes for which no dmget has been issued yet
        if start_number < self.config.volbatch_start:
            debug('volbatch: dmget already issued for volume #%d' %
                  start_number)
            return

        batch_size = 0

        idx = start_number
        while idx <= self.archive.num_volumes:
            vol = self.archive.volume_bynumber(idx)
            if vol is None:
                break

            size = vol.getsize()
            if (batch_size > 0 and
                    batch_size + size > self.config.volbatch_size):
                break

            batch_size += size
            self.volume_list.append(vol)
            idx += 1

        debug('volbatch size == %s' % bytesize.sprint(batch_size))

        if idx > self.config.volbatch_start:
            # save the volume number where we left off
            # the next batch starts at the next volume index
            debug('next volbatch_start := %d' % idx)
            self.config.volbatch_start = idx
            self.config.putenv()

    def dmget(self, index_only=False):
        # type: (bool) -> None
        '''issue dmget to bring list of volumes online'''

        # Note: we only do dmget here
        # checksum verification is handled elsewhere

        if not self.volume_list:
            debug('volbatch: volume list is empty')
            return

        if self.config.pipe_cmd_dmget_batch is None:
            debug('volbatch: config.pipe_cmd_dmget_batch is None')
            return

        filename = str(self.volume_list[0])
        if not dmf_capable(filename):
            debug('volbatch: not a (r)DMF capable filesystem')
            return

        # make list of null-terminated filenames
        # bring online both volume + index files
        # checksum files are too small to be migrated
        arr = []    # type: List[str]
        for vol in self.volume_list:
            arr.append(str(vol) + '.idx')
            if not index_only:
                arr.append(str(vol))
        input_str = '\0'.join(arr) + '\0'

        cmd_xargs = self.config.pipe_cmd_dmget_batch.split()
        debug('volbatch: running ' + ' '.join(cmd_xargs))
        sys.stdout.flush()
        try:
            proc = subprocess.Popen(cmd_xargs, bufsize=-1, shell=False,
                                    stdin=subprocess.PIPE)
        except OSError as err:
            error('failed to start %s: %s' % (cmd_xargs[0], err.strerror))
            return

        # any output from dmget will appear on stdout/stderr
        # because we didn't redirect those
        proc.communicate(input_str)
        proc.wait()

# EOB
