#! /usr/bin/env python3
#
#   dmftar-server.py   WJ119
#   Copyright 2019 SURFsara
#

'''dmftar server-side program handles remote archives'''

import sys
if sys.version_info < (3, 6):
    raise SystemExit('Sorry, dmftar-server needs Python 3.6 or higher')



if __name__ == '__main__':
    from dmftar import server
    server.run()

# EOB
