#
#   dmftar checksum.py  WJ114
#   Copyright 2014 SURFsara
#

'''file checksums'''

import os
import hashlib

try:
    from typing import Tuple, Optional  # pylint: disable=I0011,W0611
except ImportError:
    pass

from dmftar.stdio import warning, debug


class ChecksumError(Exception):
    '''represents a checksum mismatch'''
    pass



class Checksum(object):
    '''represents a checksum of a file
    Supports many algorithms, like md5, sha1, sha256
    (all the ones that Python's hashlib supports)
    '''

    IOSIZE = 32 * 1024 * 1024

    def __init__(self, filename, algorithm=None):
        # type: (str, Optional[str]) -> None
        '''initialise object'''

        self.filename = filename
        # Note that algorithm can be None
        self.algorithm = algorithm
        # 'sum' is the hex digest string
        self.sum = None # type: Optional[str]

    def __str__(self):
        # type: () -> str
        '''Returns string object'''

        return '%s %s %s' % (self.algorithm, self.sum,
                             os.path.basename(self.filename))

    def __eq__(self, other):    # type: ignore # incompatible with supertype "object"
        # type: (Checksum) -> bool
        '''Returns True if checksums match'''

        assert isinstance(other, Checksum)

        if self.algorithm is None or other.algorithm is None:
            debug('checksums do not match (algorithm is None)')
            return False

        if self.sum == other.sum and self.algorithm == other.algorithm:
            debug('checksums match')
            return True

        debug('checksums do not match')
        return False

    def __ne__(self, other):    # type: ignore # incompatible with supertype "object"
        # type: (Checksum) -> bool
        '''Returns True if checksums do not match'''

        assert isinstance(other, Checksum)
        return not self.__eq__(other)

    @staticmethod
    def algorithms():
        # type: () -> Tuple[str, ...]
        '''Returns tuple of supported algorithms'''

        # Note: this function isn't even used here ...
        # because hashlib.new(algo) will raise ValueError for unknown algo's
        # Anyway, this function is used to print usage: list of algorithms

        if hasattr(hashlib, 'algorithms'):
            # Python >= 2.7
            return hashlib.algorithms

        # older Python version
        # try several commonly supported algorithms
        arr = []
        for algo in ('md5', 'sha1', 'sha224', 'sha256', 'sha384', 'sha512'):
            if hasattr(hashlib, algo):
                arr.append(algo)

        return tuple(arr)

    def calc(self):
        # type: () -> None
        '''Calculate checksum of file data
        May raise IOError, ValueError
        '''

        debug('checksumming %s' % self.filename)

        # make hashlib checksum object
        assert self.algorithm is not None
        try:
            chksum = hashlib.new(self.algorithm)
        except ValueError:
            raise ValueError('unsupported checksum algorithm: %s' % self.algorithm)

        self.sum = None # type: Optional[str]

        # open file
        f = open(self.filename, 'rb')
        with f:
            # read file data
            while True:
                data = f.read(Checksum.IOSIZE)
                if not data:
                    break

                # compute checksum
                chksum.update(data)

        # get the hex digest
        self.sum = chksum.hexdigest()

    def load(self):
        # type: () -> None
        '''load checksum file
        May raise IOError, ValueError
        '''

        checksum_file = self.filename + '.chksum'
        debug('loading checksum from %s' % checksum_file)

        f = open(checksum_file, 'rb')
        with f:
            line = f.readline()
            if not line:
                raise ValueError('no data in checksum file: %s' % checksum_file)

            # strip only the last newline
            # filename field might end with whitespace
            if line[-1] == '\n':
                line = line[:-1]

            if not line:
                raise ValueError('invalid checksum file format: %s' % checksum_file)

            # line should be like "md5 abcdef00 volume"
            arr = line.split(' ', 2)
            if len(arr) != 3:
                raise ValueError('invalid checksum file format: %s' % checksum_file)

            logged_filename = os.path.basename(arr[2])
            if logged_filename != os.path.basename(self.filename):
                warning('filename mismatch in checksum file: %s' %
                        checksum_file)

            algorithm = arr[0]
            # check if the algorithm is known
            try:
                _ = hashlib.new(algorithm)
            except ValueError:
                raise ValueError('unsupported checksum algorithm: %s' % algorithm)
            else:
                self.algorithm = algorithm

            self.sum = arr[1]

    def save(self):
        # type: () -> None
        '''save checksum file
        May raise IOError, ValueError
        '''

        checksum_file = self.filename + '.chksum'
        debug('saving checksum as %s' % checksum_file)

        if self.sum is None:
            raise ValueError('checksum is None, not saving it')

        f = open(checksum_file, 'w+b')
        with f:
            f.write('%s\n' % self)

# EOB
