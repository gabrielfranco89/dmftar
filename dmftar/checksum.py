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

from dmftar.stdio import error, warning, debug


class Checksum(object):
    '''represents a checksum of a file
    Supports many algorithms, like md5, sha1, sha256
    (all the ones that Python's hashlib supports)
    '''

    IOSIZE = 32 * 1024 * 1024

    def __init__(self, filename, algorithm=None):
        # type: (str, Optional[str]) -> None
        '''initialise object'''

        # Note that algorithm can be None
        self.algorithm = algorithm

        # 'sum' is the hex digest string
        self.sum = None # type: Optional[str]
        self.filename = filename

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
        # type: () -> bool
        '''Calculate checksum of file data
        Returns True on success, or False on error
        '''

        debug('checksumming %s' % self.filename)

        # make hashlib checksum object
        assert self.algorithm is not None
        try:
            chksum = hashlib.new(self.algorithm)
        except ValueError:
            error('unsupported checksum algorithm: %s' % self.algorithm)
            return False

        self.sum = None # type: Optional[str]

        # open file
        try:
            f = open(self.filename, 'rb')
        except IOError as err:
            error('failed to open %s: %s' % (self.filename, err.strerror))
            return False

        with f:
            # read file data
            while True:
                try:
                    data = f.read(Checksum.IOSIZE)
                except IOError as err:
                    error('error reading %s: %s' % (self.filename,
                                                    err.strerror))
                    return False

                if not data:
                    break

                # compute checksum
                chksum.update(data)

        # get the hex digest
        self.sum = chksum.hexdigest()
        return True

    def load(self):
        # type: () -> bool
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

        try:
            with f:
                line = f.readline()
                if not line:
                    error('no data in checksum file: %s' % checksum_file)
                    return False

                # strip only the last newline
                # filename field might end with whitespace
                if line[-1] == '\n':
                    line = line[:-1]

                if not line:
                    error('invalid checksum file format: %s' % checksum_file)
                    return False

                # line should be like "md5 abcdef00 volume"
                arr = line.split(' ', 2)
                if len(arr) != 3:
                    error('invalid checksum file format: %s' % checksum_file)
                    return False

                logged_filename = os.path.basename(arr[2])
                if logged_filename != os.path.basename(self.filename):
                    warning('filename mismatch in checksum file: %s' %
                            checksum_file)

                algorithm = arr[0]
                # check if the algorithm is known
                try:
                    _ = hashlib.new(algorithm)
                except ValueError:
                    error('unsupported checksum algorithm: %s' % algorithm)
                    return False
                else:
                    self.algorithm = algorithm

                self.sum = arr[1]
        except IOError as err:
            error('read error: %s: %s' % (self.filename, err.strerror))
            return False

        return True

    def save(self):
        # type: () -> bool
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

        try:
            with f:
                f.write('%s\n' % self)
        except IOError as err:
            error('write error: %s: %s' % (checksum_file, err.strerror))
            return False

        return True

# EOB
