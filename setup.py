#!/usr/bin/env python
#
#   dmftar    WJ116
#   setup.py
#
#   Copyright 2016 SURFsara

'''setup and install dmftar'''

import os
import sys

from distutils.core import setup
from distutils.command.build_scripts import build_scripts
from distutils.command.install_scripts import install_scripts
from distutils.command.install import install as Install


def get_version_number(filename='dmftar_main.py'):
    '''Returns version number as string'''

    f = open(filename)
    with f:
        while True:
            line = f.readline()
            if not line:
                break

            line = line.strip()
            if not line:
                continue

            arr = line.split()
            if arr[0] == 'VERSION' and arr[1] == '=':
                version = arr[2]
                if version[0] == "'" or version[0] == '"':
                    version = version[1:]
                if version[-1] == "'" or version[-1] == '"':
                    version = version[:-1]
                return version

    raise RuntimeError('VERSION not found in %s' % filename)


VERSION = get_version_number()

if sys.prefix == '/usr':
    CONFDIR = '/etc'
else:
    CONFDIR = os.path.join(sys.prefix, 'etc')

INSTALL_PREFIX = None


class MyInstall(Install):
    '''install class'''

    def run(self):
        '''run the install'''

        global INSTALL_PREFIX

        INSTALL_PREFIX = self.prefix
        print 'TD INSTALL_PREFIX ==', INSTALL_PREFIX

        # distutils has old-style classes; no super()
        Install.run(self)



class MyInstallScripts(install_scripts):
    '''install scripts'''

    def run(self):
        '''run the install'''

        # distutils has old-style classes; no super()
        install_scripts.run(self)

        # patch all installed scripts
        for script in self.get_outputs():
            self.patch_script(script)

    def patch_script(self, filename):
        '''shell scripts contain fullpaths, that have to be patched'''

        prefix = INSTALL_PREFIX
        if not prefix:
            prefix = '/usr'

        f = open(filename)
        with f:
            data = f.read()

        print 'TD patching %s: prefix ==' % filename, prefix
        data = data.replace('PREFIX=/usr/local', 'PREFIX=' + prefix)

        try:
            f = open(filename, 'w+')
            with f:
                f.write(data)
        except IOError as err:
            print 'error: failed to write %s: %s' % (filename, err.strerror)
            sys.exit(-1)



setup(name='dmftar',
      cmdclass={'install': MyInstall, 'install_scripts': MyInstallScripts},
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
      data_files=[('sbin', ['dmftar_main.py', 'dmftar-server.py',
                            'dmftar-volume-changer.py']),
                  (CONFDIR, ['dmftar.conf',])])

# EOB
