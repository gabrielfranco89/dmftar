#! /usr/bin/env python3
#
#   dmftar_main.py   WJ119
#   Copyright 2019 SURFsara
#

'''dmftar (client) main program

tar directories on DMF dmapi filesystem
It uses GNU tar and its multiple-volumes feature
'''

import sys
if sys.version_info < (3, 6):
    raise SystemExit('Sorry, dmftar needs Python 3.6 or higher')



if __name__ == '__main__':
    from dmftar import main
    main.run()

# EOB
