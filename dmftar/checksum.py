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
import subprocess

try:
    import xxhash                                                       # type: ignore # mypy doesn't like this
    HAVE_XXHASH_LIB = True
except ImportError:
    HAVE_XXHASH_LIB = False

from typing import Set, Optional, Any

from dmftar.stdio import warning, debug
from dmftar import lib


# map xxhash algorithms to external commands
# this map is used when the xxhash module is not available
# the xxh3_64 algorithm has no proper CLI interface
# that we can easily support across many versions of xxhash
XXHASH_CMD_MAP = {'xxh32': 'xxh32sum',
                  'xxh64': 'xxh64sum',
                  'xxh3_64': '',
                  'xxh128': 'xxh128sum'}

CACHED_ALGORITHMS = set([])             # type: Set[str]


def algorithms() -> Set[str]:
    '''Returns set of available algorithms
    We support hashlib and xxhash (if available)
    '''

    global CACHED_ALGORITHMS

    if CACHED_ALGORITHMS:
        return CACHED_ALGORITHMS

    available = set([])

    # hashlib offers .algorithms_guaranteed
    # however it includes variable length digests
    # which is an additional issue because the digest requires a length
    # so for simplicity we don't support variable length checksums;
    # they are filtered out
    for algo in hashlib.algorithms_guaranteed:
        if ' ' in algo:
            # our .chksum save-file format does not support spaces in algorithm names
            continue
        try:
            _ = hashlib.new(algo).hexdigest()
            available.add(algo)
        except (TypeError, ValueError):
            pass

    if HAVE_XXHASH_LIB:
        # xxhash support via module
        for algo in XXHASH_CMD_MAP:
            if hasattr(xxhash, algo):
                available.add(algo)
    else:
        # module xxhash is not available;
        # xxhash support via external commands
        for algo, cmd in XXHASH_CMD_MAP.items():
            try:
                if cmd:
                    _ = lib.search_path(cmd)
                    available.add(algo)
            except ValueError:
                pass

    CACHED_ALGORITHMS = available
    return available


def xxhash_new(algo: str) -> Any:
    '''create hashing/checksumming instance
    Returns a hashlib-like instance
    May raise ValueError

    This method works only if module xxhash is available
    '''

    # module xxhash has no .new() method
    # so we implement our own

    assert HAVE_XXHASH_LIB

    try:
        classname = getattr(xxhash, algo)
        return classname()
    except AttributeError as err:
        raise ValueError(f'unavailable checksum algorithm: {algo}') from err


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

    def calc(self) -> None:
        '''Calculate checksum of file data
        May raise OSError, ValueError
        '''

        debug(f'checksumming {self.filename}')

        assert self.algorithm is not None
        try:
            if self.algorithm in XXHASH_CMD_MAP:
                if HAVE_XXHASH_LIB:
                    chksum = xxhash_new(self.algorithm)
                else:
                    self.sum = self.calc_xxhash_external()
                    debug(f'{self.algorithm} {self.sum} {self.filename}')
                    return
            else:
                # make hashlib checksum object
                chksum = hashlib.new(self.algorithm)

        except ValueError as err:
            raise ValueError(f'unsupported checksum algorithm: {self.algorithm}') from err

        self.sum = self.calc_internal(chksum)
        debug(f'{self.algorithm} {self.sum} {self.filename}')

    def calc_internal(self, chksum_instance: Any) -> str:
        '''calculate checksum of self.filename
        using the supplied checksumming engine instance
        The chksum_instance is a hashlib-compatible hashing/checksumming object
        Returns hexdigest string
        May raise OSError
        '''

        # open file
        with open(self.filename, 'rb') as f:
            # read file data
            while True:
                data = f.read(Checksum.IOSIZE)
                if not data:
                    break

                # compute checksum
                chksum_instance.update(data)

        return chksum_instance.hexdigest()

    def calc_xxhash_external(self) -> str:
        '''compute xxhash checksum value using an external command
        Returns the hexdigest string
        May raise ValueError, OSError
        '''

        assert self.algorithm                                               # this helps mypy
        try:
            cmd = XXHASH_CMD_MAP[self.algorithm]
            if not cmd:
                raise ValueError(f'unavailable checksum algorithm: {self.algorithm}')

        except KeyError as err:
            raise ValueError(f'no such checksum algorithm: {self.algorithm}') from err

        cmdpath = lib.search_path(cmd)
        try:
            debug(f'running {cmdpath} {self.filename}')
            result = subprocess.run([cmdpath, self.filename], shell=False,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    universal_newlines=True, check=True)
            debug('output == {!r}'.format(result.stdout.strip()))
            lines = result.stdout.split('\n')
            hexdigest, _ = lines[0].split(maxsplit=1)
            # check that it's indeed a hex string
            _ = int(hexdigest, 16)
            return hexdigest

        except (subprocess.CalledProcessError, IndexError, ValueError) as err:
            raise ValueError(f'invalid output from {cmdpath}') from err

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
            arr = line.split(' ', maxsplit=2)
            if len(arr) != 3:
                raise ValueError(f'invalid checksum file format: {checksum_file}')

            algorithm = arr[0]
            # check if the algorithm is known
            if algorithm not in algorithms():
                raise ValueError(f'unsupported checksum algorithm: {algorithm}')

            try:
                chksum = arr[1]
                _ = int(chksum, 16)
            except ValueError as err:
                raise ValueError(f'invalid hexdigest in checksum file: {checksum_file}') from err

            logged_filename = os.path.basename(arr[2])
            if logged_filename != os.path.basename(self.filename):
                warning(f'filename mismatch in checksum file: {checksum_file}')

            self.algorithm = algorithm
            self.sum = chksum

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
