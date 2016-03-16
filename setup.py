#!/usr/bin/env python
#
#   dmftar    WJ116
#   setup.py
#
#   Copyright 2016 SURFsara

'''setup and install dmftar'''

from distutils.core import setup

from dmftar_main import VERSION


setup(name='dmftar',
      version=VERSION,
      description='dmftar DMF aware tar utility',
      long_description='''dmftar creates and extracts data archives.
A dmftar archive may consists of multiple tar volumes.
Each volume is checksummed to validate its integrity.
dmftar is DMF aware, meaning that it takes into account the tape subsystem,
and will invoke the dmget/dmput utilities if found on the system.
The scp file transfer command is used when working with remote archives.
dmftar relies on GNU tar for its multi-volume feature.
''',
      author='SURFsara Data Services',
      author_email='helpdesk@surfsara.nl',
      url='http://www.surfsara.nl',
      license='SURFsara',
      classifiers=['Development Status :: 4 - Beta',
                   'Environment :: Console',
                   'License :: Other/Proprietary License',
                   'Natural Language :: English',
                   'Operating System :: Unix',
                   'Programming Language :: Python',
                   'Topic :: System :: Archiving'
                  ],
      package_dir={'dmftar': 'dmftar'},
      packages=['dmftar'],
      scripts=['scripts/dmftar', 'scripts/dmftar-server',
               'scripts/dmftar-volume-changer'],
      data_files=[])

# EOB
