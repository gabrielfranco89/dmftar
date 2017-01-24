#
#   dmftar volbatch.py  WJ117
#   Copyright 2017 SURFsara
#

'''implements class VolBatch, which is a list of volumes that is to be
staged online with dmget
'''

from dmftar.stdio import debug
from dmftar import bytesize


class VolBatch(object):
    '''represents a batch of volumes'''

    def __init__(self, arch):
        '''initialize instance'''

        self.archive = arch
        self.config = arch.config
        self.volume_list = []

    def make_list(self, start_number):
        '''make list of volumes to get'''

        self.volume_list = []

        # only get volumes for which no dmget has been issued yet
        if start_number < self.config.volbatch_start:
            debug('dmget already issued for volume #%d' % start_number)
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

        if idx + 1 > self.config.volbatch_start:
            # save the volume number where we left off
            # the next batch starts at the next volume index
            debug('next volbatch_start := %d' % (idx + 1))
            self.config.volbatch_start = idx + 1
            self.config.putenv()

    def dmget(self):
        '''issue asynchronous call to dmget to bring
        list of volumes online
        '''

        # Note: we only do dmget here; no checksum verification
        # at this moment

        for vol in self.volume_list:
            # this executes a dmget command per volume
            # which is not super efficient, but coded most easily
            vol.dmget()

            # any errors are ignored

    def dmget_idx(self):
        '''issue asynchronous call to dmget to bring
        the indexes of list of volumes online
        '''

        for vol in self.volume_list:
            vol.dmget_idx()

# EOB
