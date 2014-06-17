#
#   dmftar env.py  WJ114
#   Copyright 2014 SURFsara
#

'''generic functions that didn't fit elsewhere'''

def read_nul_strings(f):
    '''yields nul terminated strings, read from input file f'''

    buf = ''
    while True:
        data = f.read(4096)
        if not data:
            break

        buf += data
        lines = buf.split('\x00')

        # take off last part, and keep it around
        buf = lines.pop()

        for line in lines:
            yield line

    yield buf

# EOB
