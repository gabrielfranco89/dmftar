#
#   dmftar checksum.py  WJ114
#   Copyright 2014 SURFsara
#   Copyright 2021 SURF bv
#
#   Licensed under the Apache License, Version 2.0 (the "License");
#   you may not use this file except in compliance with the License.
#   You may obtain a copy of the License at
#
#       http://www.apache.org/licenses/LICENSE-2.0
#
#   Unless required by applicable law or agreed to in writing, software
#   distributed under the License is distributed on an "AS IS" BASIS,
#   WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#   See the License for the specific language governing permissions and
#   limitations under the License.
#

'''file checksums'''

import os
import hashlib

from typing import Set, Optional

from dmftar.stdio import warning, debug


class ChecksumError(Exception):
    '''represents a checksum mismatch'''



class Checksum:
    '''represents a checksum of a file
    Supports many algorithms, like md5, sha1, sha256
    (all the ones that Python's hashlib supports)
    '''

    IOSIZE = 32 * 1024 * 1024

    def __init__(self, filename: str, algorithm: Optional[str] = None) -> None:
        '''initialise object'''

        self.filename = filename
        # Note that algorithm can be None
        self.algorithm = algorithm
        # 'sum' is the hex digest string
        self.sum = None                 # type: Optional[str]

    def __str__(self) -> str:
        '''Returns string object'''

        return f'{self.algorithm} {self.sum} {os.path.basename(self.filename)}'

    def __eq__(self, other: object) -> bool:
        '''Returns True if checksums match'''

        if not isinstance(other, Checksum):
            # return, not raise (!)
            return NotImplemented

        if self.algorithm is None or other.algorithm is None:
            debug('checksums do not match (algorithm is None)')
            return False

        if self.sum == other.sum and self.algorithm == other.algorithm:
            debug('checksums match')
            return True

        debug('checksums do not match')
        return False

    def __ne__(self, other: object) -> bool:
        '''Returns True if checksums do not match'''

        if not isinstance(other, Checksum):
            # return, not raise (!)
            return NotImplemented

        return not self.__eq__(other)

    @staticmethod
    def algorithms() -> Set[str]:
        '''Returns set of supported algorithms'''

        # hashlib offers .algorithms_guaranteed
        # however it includes variable length digests
        # which is an additional issue because the digest requires a length
        # so for simplicity we don't support variable length checksums;
        # they are filtered out

        supported = set([])
        for algo in hashlib.algorithms_guaranteed:
            try:
                _ = hashlib.new(algo).hexdigest()
                supported.add(algo)
            except (TypeError, ValueError):
                pass
        return supported

    def calc(self) -> None:
        '''Calculate checksum of file data
        May raise OSError, ValueError
        '''

        debug(f'checksumming {self.filename}')

        # make hashlib checksum object
        assert self.algorithm is not None
        try:
            chksum = hashlib.new(self.algorithm)
        except ValueError as err:
            raise ValueError(f'unsupported checksum algorithm: {self.algorithm}') from err

        self.sum = None

        # open file
        with open(self.filename, 'rb') as f:
            # read file data
            while True:
                data = f.read(Checksum.IOSIZE)
                if not data:
                    break

                # compute checksum
                chksum.update(data)

        # get the hex digest
        self.sum = chksum.hexdigest()

    def load(self) -> None:
        '''load checksum file
        May raise OSError, ValueError
        '''

        checksum_file = self.filename + '.chksum'
        debug(f'loading checksum from {checksum_file}')

        with open(checksum_file, encoding='utf-8') as f:
            line = f.readline()
            if not line:
                raise ValueError(f'no data in checksum file: {checksum_file}')

            # strip only the last newline
            # filename field might end with whitespace
            if line[-1] == '\n':
                line = line[:-1]

            if not line:
                raise ValueError(f'invalid checksum file format: {checksum_file}')

            # line should be like "md5 abcdef00 volume"
            arr = line.split(' ', 2)
            if len(arr) != 3:
                raise ValueError(f'invalid checksum file format: {checksum_file}')

            logged_filename = os.path.basename(arr[2])
            if logged_filename != os.path.basename(self.filename):
                warning(f'filename mismatch in checksum file: {checksum_file}')

            algorithm = arr[0]
            # check if the algorithm is known
            try:
                _ = hashlib.new(algorithm)
            except ValueError as err:
                raise ValueError(f'unsupported checksum algorithm: {algorithm}') from err
            else:
                self.algorithm = algorithm

            self.sum = arr[1]

    def save(self) -> None:
        '''save checksum file
        May raise OSError, ValueError
        '''

        checksum_filename = self.filename + '.chksum'
        debug(f'saving checksum as {checksum_filename}')

        if self.sum is None:
            raise ValueError('checksum is None, not saving it')

        with open(checksum_filename, 'w', encoding='utf-8') as f:
            f.write(f'{self}\n')

# EOB
