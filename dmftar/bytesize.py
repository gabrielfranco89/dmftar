#
#   dmftar bytesize.py  WJ114
#   Copyright 2014 SURFsara
#

'''parse and pretty-print kB, kiB, MB, MiB, GB, GiB, etc, etc.'''

import re

# constants for bytesize functions
SUFFIX_SI = 1
SUFFIX_BINARY = 2

SUFFIX_TABLE = {
    # Note: keys are all uppercase (or parse_bytesize() won't find them)
    # SI suffix
    'B': 1,
    'K': 1000,
    'M': 1000**2,
    'G': 1000**3,
    'T': 1000**4,
    'P': 1000**5,
    'E': 1000**6,
    'Z': 1000**7,
    'Y': 1000**8,

    # binary
    'KI': 1024,
    'MI': 1024**2,
    'GI': 1024**3,
    'TI': 1024**4,
    'PI': 1024**5,
    'EI': 1024**6,
    'ZI': 1024**7,
    'YI': 1024**8
}

# this list is needed because dict.keys() has no correct order
SUFFIX_LIST = ('B', 'k', 'M', 'G', 'T', 'P', 'E', 'Z', 'Y')


def parse(size):
    # type: (str) -> int
    '''parse 'size' string like '128MB'
    Return integer value
    raises ValueError on invalid value
    '''

    size = size.strip()

    m = re.match(r'(\d+)$', size)
    if m is None:
        m = re.match(r'(\d+)\s*(\S+)$', size)
        if m is None:
            raise ValueError

        str_size, suffix = m.groups()
    else:
        # only digits
        str_size = size
        suffix = 'B'

    try:
        i_size = int(str_size)
    except ValueError:
        raise

    suffix = suffix.upper()

    # if like 'MB', strip the 'B'
    if len(suffix) > 1 and suffix[-1] == 'B':
        suffix = suffix[:-1]
    if not suffix:
        return i_size

    try:
        i_size *= SUFFIX_TABLE[suffix]
    except KeyError:
        raise ValueError

    return i_size


def sprint(num, metric=SUFFIX_SI, precision=0):
    # type: (float, int, int) -> str
    '''format a number as '1.26 MiB'
    Returns string value
    '''

    # dumb corner cases
    if num == 0:
        return '0 bytes'

    if num == 1:
        return '1 byte'

    num = float(num)    # ensure floating point number

    if metric == SUFFIX_SI:
        divide = 1000.0
    elif metric == SUFFIX_BINARY:
        divide = 1024.0
    else:
        raise RuntimeError("bug: invalid suffix value")

    suffix = 'B'
    for suffix in SUFFIX_LIST:
        if num < divide:
            break

        num /= divide

    if suffix == 'B':
        suffix = 'bytes'
    else:
        if metric == SUFFIX_SI:
            suffix += 'B'
        elif metric == SUFFIX_BINARY:
            suffix += 'iB'
        else:
            raise RuntimeError("bug: invalid suffix value (again)")

    if precision <= 0:
        return '%d %s' % (num, suffix)

    return '%.*f %s' % (precision, num, suffix)

# EOB
