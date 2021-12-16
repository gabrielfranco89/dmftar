#! /usr/bin/env python3
#
#   dmftar-volume-changer.py    WJ119
#   Copyright 2019 SURFsara B.V.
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

'''volume changer script for 'dmftar' and 'tar --multi-volume' '''

import sys
if sys.version_info < (3, 6):
    raise SystemExit('Sorry, dmftar-volume-changer needs Python 3.6 or higher')



if __name__ == '__main__':
    from dmftar import volume_changer
    volume_changer.run()


# EOB
