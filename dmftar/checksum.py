#
#   dmftar checksum.py  WJ114
#   Copyright 2014 SURFsara
#

'''adler32 checksums'''

import zlib

from dmftar.stdio import error, debug


class Checksum(object):
    '''represents a checksum of a file
    Current implementation is adler32
    '''

    IOSIZE = 4 * 1024 * 1024

    def __init__(self, filename):
        '''initialise object'''

        self.type = 'adler32'
        self.sum = None
        self.filename = filename

    def __str__(self):
        '''Returns string object'''

        return '%s %s %s' % (self.type, self.sum, self.filename)

    def __eq__(self, other):
        '''Returns True if checksums match'''

        if type(self) is type(other):
            if self.sum == other.sum and self.type == other.type:
                debug('checksums match')
                return True

        debug('checksums do not match')
        return False

    def __ne__(self, other):
        '''Returns True if checksums do not match'''

        return not self.__eq__(other)

    def calc(self):
        '''Calculate checksum of file data
        Returns True on success, or False on error
        '''

        debug('checksumming %s' % self.filename)
        self.sum = None
        try:
            f = open(self.filename, 'rb')
        except IOError as err:
            error('failed to open %s: %s' % (self.filename, err.strerror))
            return False

        val = 1
        with f:
            while True:
                data = f.read(Checksum.IOSIZE)
                if not data:
                    break

                val = zlib.adler32(data, val) & 0xffffffff

        self.sum = '%08x' % val
        return True

    def load(self):
        '''load checksum file
        Returns True on success, or False on error
        '''

        checksum_file = self.filename + '.chksum'
        debug('loading checksum from %s' % checksum_file)

        try:
            f = open(checksum_file, 'rb')
        except IOError as err:
            error('failed to open %s: %s' % (checksum_file, err.strerror))
            return False

        with f:
            line = f.readline()
            if not line:
                error('no data in checksum file: %s' % checksum_file)
                return False

            line = line.strip()
            if not line:
                error('invalid checksum file format: %s' % checksum_file)
                return False

            # line should be "adler32 abcd volume"
            arr = line.split(' ', 2)
            if len(arr) != 3:
                error('invalid checksum file format: %s' % checksum_file)
                return False

            if arr[2] != self.filename:
                error('wrong filename in checksum file: %s' % checksum_file)
                return False

            if arr[0] != 'adler32':
                # can not handle other types of encryption (yet)
                error('unsupported checksum type: %s' % arr[0])
                return False

            self.type = arr[0]
            self.sum = arr[1]

        return True

    def save(self):
        '''save checksum file
        Returns True on success, or False on error
        '''

        checksum_file = self.filename + '.chksum'
        debug('saving checksum as %s' % checksum_file)

        if self.sum is None:
            error('checksum is None, not saving it')
            return False

        try:
            f = open(checksum_file, 'w+b')
        except IOError as err:
            error('failed to create %s: %s' % (checksum_file, err.strerror))
            return False

        with f:
            f.write('%s\n' % self)

        return True

# EOB
