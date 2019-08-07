#! /usr/bin/env python3
#
#   dmftar-volume-changer.py    WJ119
#   Copyright 2019 SURFsara
#

'''volume changer script for 'dmftar' and 'tar --multi-volume' '''

import sys
if sys.version_info < (3, 6):
    raise SystemExit('Sorry, dmftar-volume-changer needs Python 3.6 or higher')



if __name__ == '__main__':
    from dmftar import volume_changer
    volume_changer.run()


# EOB
