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
from distutils.command.install_scripts import install_scripts
from distutils.command.install import install as Install
from distutils.util import change_root, convert_path
from distutils.dist import Distribution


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

INSTALL_PREFIX = None
INSTALL_LIB = None


class MyInstall(Install):
    '''install class'''

    # distutils has old-style classes; no super()

    def finalize_options(self):
        '''set all options'''

        global INSTALL_PREFIX, INSTALL_LIB

        # distutils has old-style classes; no super()
        Install.finalize_options(self)

        INSTALL_PREFIX = self.prefix
        INSTALL_LIB = self.install_libbase

        # debug stuff
        '''
        print
        print 'TD self.prefix ==', self.prefix
        print 'TD INSTALL_PREFIX ==', INSTALL_PREFIX
        print 'TD self.prefix ==', self.prefix
        print 'TD self.exec_prefix ==', self.exec_prefix
        print 'TD home ==', self.home
        print 'TD root ==', self.root
        print 'TD install_libbase ==', self.install_libbase
        print 'TD install_lib ==', self.install_lib
        print 'TD INSTALL_LIB ==', INSTALL_LIB
        print 'TD build_base ==', self.build_base
        print 'TD build_lib ==', self.build_lib
        print 'TD self.record ==', self.record
        print 'TD self.record_rpm ==', self.record_rpm
        print
        '''

    def run(self):
        '''run the install'''

        # distutils has old-style classes; no super()
        Install.run(self)

        if self.prefix == '/usr':
            self.config_dir = '/etc'
        else:
            self.config_dir = os.path.join(self.prefix, 'etc')
        self.config_dir = convert_path(self.config_dir)
        if self.root is not None:
            self.config_dir = change_root(self.root, self.config_dir)

        # distutils has no normal way of installing config files
        # so we do it like this
        self.install_config(['dmftar.conf',])

    def install_config(self, config_files):
        '''install config files'''

        # distutils is not good when it comes to config files
        # So we install those like this

        # self.config_dir may be under a buildroot
        self.mkpath(self.config_dir)

        # config_dir is the system installation path config dir
        config_dir = os.path.join(self.prefix, 'etc')

        for filename in config_files:
            dest_filename = os.path.join(self.config_dir, filename)
            self.copy_file(filename, dest_filename)

            installed_filename = os.path.join(config_dir, filename)
            self.append_record(installed_filename)

    def append_record(self, filename):
        '''register installed file
        This is needed for packaging: eg. the %files section for rpmbuild
        '''

        if self.record is None or not self.record:
            return

        #print 'TD appending record to %s: %s' % (self.record, filename)

        f = open(self.record, 'a+')
        with f:
            f.write(filename + '\n')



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

#        print 'TD patching %s: prefix ==' % filename, prefix
        data = data.replace('PREFIX=/usr/local', 'PREFIX=' + prefix)

        if INSTALL_LIB is not None:
            data = data.replace('PYTHONPATH=$PREFIX/lib/python',
                                'PYTHONPATH=' + INSTALL_LIB)
        try:
            f = open(filename, 'w+')
            with f:
                f.write(data)
        except IOError as err:
            print 'error: failed to write %s: %s' % (filename, err.strerror)
            sys.exit(-1)



dist = Distribution()
dist.parse_config_files()
dist.parse_command_line()
prefix = dist.get_option_dict('install')['prefix'][1]
if prefix == '/usr':
    mandir = '/usr/share/man/man1'
else:
    mandir = os.path.join(prefix, 'man/man1')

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
                  (mandir, ['dmftar.1',])])

    # 'dmftar.conf' is copied by class MyInstall

# EOB
