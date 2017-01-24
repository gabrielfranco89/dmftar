#
#   dmftar volbatch.py  WJ117
#   Copyright 2017 SURFsara
#

'''implements class VolBatch, which is a list of volumes that is to be
staged online with dmget
'''

class VolBatch(object):
    '''represents a batch of volumes'''

    def __init__(self, volnum, arch, conf):
        '''initialize instance'''

        self.start_number = volnum
        self.archive = arch
        self.config = conf
        self.size = 0
        self.volume_list = []

    def make(self):
        '''make filelist'''

        self.volume_list = []

        idx = self.start_number
        while idx <= self.archive.num_volumes:
            vol = self.archive.volume_bynumber(idx)
            if vol is None:
                break

            size = vol.getsize()
            if self.size > 0 and self.size + size > self.config.volbatch_size:
                break

            self.size += size
            self.volume_list.append(vol)

            idx += 1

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

    def dmget_idx(self):
        '''issue asynchronous call to dmget to bring
        the indexes of list of volumes online
        '''

        for vol in self.volume_list:
            vol.dmget_idx()

# EOB
