#!/usr/bin/env python3
#
#   dmftar    WJ116
#   setup.py
#
#   Copyright 2016 SURFsara B.V.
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

'''setup and install dmftar'''

import os
import sys
import subprocess
import platform

from distutils.core import setup
from distutils.command.install_scripts import install_scripts
from distutils.command.install import install as Install
from distutils.util import change_root, convert_path


def get_version_number(filename='dmftar/main.py'):
    '''Returns version number as string'''

    with open(filename, encoding='utf-8') as f:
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
INSTALL_PYTHONPATH = None


class MyInstall(Install):
    '''install class'''

    # distutils has old-style classes; no super()

    def finalize_options(self):
        '''set all options'''

        global INSTALL_PREFIX, INSTALL_PYTHONPATH

        # distutils has old-style classes; no super()
        Install.finalize_options(self)

        # debug stuff
        # pylint: disable=pointless-string-statement
        '''
        print
        print 'TD self.prefix ==', self.prefix
        print 'TD self.prefix ==', self.prefix
        print 'TD self.exec_prefix ==', self.exec_prefix
        print 'TD home ==', self.home
        print 'TD root ==', self.root
        print 'TD install_libbase ==', self.install_libbase
        print 'TD install_lib ==', self.install_lib
        print 'TD build_base ==', self.build_base
        print 'TD build_lib ==', self.build_lib
        print 'TD self.record ==', self.record
        if hasattr(self, 'record_rpm'):
            print 'TD self.record_rpm ==', self.record_rpm
        if hasattr(self, 'record_deb'):
            print 'TD self.record_deb ==', self.record_deb
        '''

        INSTALL_PREFIX = self.prefix
        if self.root is not None:
            INSTALL_PYTHONPATH = self.install_libbase[len(self.root):]
        else:
            INSTALL_PYTHONPATH = self.install_libbase

        # debug stuff
        # pylint: disable=pointless-string-statement
        '''
        print
        print 'TD INSTALL_PREFIX ==', INSTALL_PREFIX
        print 'TD INSTALL_PYTHONPATH ==', INSTALL_PYTHONPATH
        print
        '''

    def run(self):
        '''run the install'''

        # distutils has old-style classes; no super()
        Install.run(self)

        # pylint: disable=I0011,W0201
        # pylint says: attributes defined outside __init__()

        if self.prefix == '/usr':
            self.config_dir = '/etc'
            self.man_dir = '/usr/share/man/man1'
            self.doc_dir = '/usr/share/doc/dmftar'
        else:
            self.config_dir = os.path.join(self.prefix, 'etc')
            self.man_dir = os.path.join(self.prefix, 'man/man1')
            self.doc_dir = os.path.join(self.prefix, 'share/doc/dmftar')

        self.config_dir = convert_path(self.config_dir)
        self.man_dir = convert_path(self.man_dir)
        self.doc_dir = convert_path(self.doc_dir)

        if self.root is not None:
            self.config_dir = change_root(self.root, self.config_dir)
            self.man_dir = change_root(self.root, self.man_dir)
            self.doc_dir = change_root(self.root, self.doc_dir)

        # distutils has no normal way of installing config files
        # so we do it like this
        self.install_config(['dmftar.conf', ])

        # distutils has no normal way of installing man pages
        # so we do it ourselves
        self.install_man(['dmftar.1', ])

        # install the license under doc_dir
        self.install_doc(['LICENSE.txt', ])

    def install_config(self, config_files):
        '''install config files'''

        # distutils is not good when it comes to config files
        # So we install those like this

        # self.config_dir may be under a buildroot
        self.mkpath(self.config_dir)

        # config_dir is the system installation path config dir
        if self.prefix == '/usr':
            config_dir = '/etc'
        else:
            config_dir = os.path.join(self.prefix, 'etc')

        for filename in config_files:
            dest_filename = os.path.join(self.config_dir, filename)
            self.copy_file(filename, dest_filename)

            installed_filename = os.path.join(config_dir, filename)
            self.append_record(installed_filename)

    def install_man(self, man_files):
        '''install man files'''

        # distutils is not good when it comes to man pages
        # So we install those like this
        # This method is basically the same as .install_config()

        # self.man_dir may be under a buildroot
        self.mkpath(self.man_dir)

        if self.prefix == '/usr':
            system_man_dir = '/usr/share/man/man1'
        else:
            system_man_dir = os.path.join(self.prefix, 'man/man1')

        for filename in man_files:
            dest_filename = os.path.join(self.man_dir, filename)
            self.copy_file(filename, dest_filename)

            # really bad hack here ... Linux uses compressed man pages
            # which creates issues with commands like
            # './setup.py bdist_rpm' because it can't find the file, etc.
            # so again, we do things by ourselves as ugly workaround
            if platform.system() == 'Linux':
                try:
                    MyInstall.compress_man_page(dest_filename)
                except OSError as err:
                    print('error: failed to gzip compress %s: %s' % (filename, err.strerror))
                else:
                    dest_filename += '.gz'
                    filename += '.gz'

            installed_filename = os.path.join(system_man_dir, filename)
            self.append_record(installed_filename)

    def install_doc(self, doc_files):
        '''install doc files'''

        # distutils is not good when it comes to doc files
        # So we install those like this

        # self.doc_dir may be under a buildroot
        self.mkpath(self.doc_dir)

        if self.prefix == '/usr':
            system_doc_dir = '/usr/share/doc/dmftar'
        else:
            system_doc_dir = os.path.join(self.prefix, 'share/doc/dmftar')

        for filename in doc_files:
            dest_filename = os.path.join(self.doc_dir, filename)
            self.copy_file(filename, dest_filename)

            installed_filename = os.path.join(system_doc_dir, filename)
            self.append_record(installed_filename)

    def append_record(self, filename):
        '''register installed file
        This is needed for packaging: eg. the %files section for rpmbuild
        '''

        if self.record is None or not self.record:
            return

        # print 'TD appending record to %s: %s' % (self.record, filename)
        with open(self.record, 'a+', encoding='utf-8') as f:
            f.write(filename + '\n')

    @staticmethod
    def compress_man_page(filename):
        '''compress man page
        May raise OSError
        '''

        cmd_gzip = MyInstall.locate('gzip')
        subprocess.call([cmd_gzip, '-f', filename], shell=False)

    @staticmethod
    def locate(command):
        '''Returns fullpath to binary'''

        try:
            env_path = os.environ['PATH']
        except KeyError:
            # PATH is not set
            return command

        for path in env_path.split(os.pathsep):
            fullpath = os.path.join(path, command)
            if os.access(fullpath, os.X_OK):
                return fullpath
        # not found
        return command



class MyInstallScripts(install_scripts):
    '''install scripts'''

    def run(self):
        '''run the install'''

        # distutils has old-style classes; no super()
        install_scripts.run(self)

        # patch all installed scripts
        for script in self.get_outputs():
            self.patch_script(script)

    @staticmethod
    def patch_script(filename):
        '''shell scripts contain fullpaths, that have to be patched'''

        prefix = INSTALL_PREFIX
        if not prefix:
            prefix = '/usr'

        with open(filename, encoding='utf-8') as f:
            data = f.read()

#        print 'TD patching %s: prefix ==' % filename, prefix
        data = data.replace('PREFIX=/usr/local', 'PREFIX=' + prefix)

        if INSTALL_PYTHONPATH is not None:
            data = data.replace('PYTHONPATH=$PREFIX/lib/python',
                                'PYTHONPATH=' + INSTALL_PYTHONPATH)
        try:
            with open(filename, 'w+', encoding='utf-8') as f:
                f.write(data)
        except OSError as err:
            print('error: failed to write %s: %s' % (filename, err.strerror))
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
      license='LICENSE.txt',
      classifiers=['Development Status :: 4 - Beta',
                   'Environment :: Console',
                   'License :: Other/Proprietary License',
                   'Natural Language :: English',
                   'Operating System :: Unix',
                   'Programming Language :: Python',
                   'Topic :: System :: Archiving'],
      package_dir={'dmftar': 'dmftar'},
      packages=['dmftar'],
      scripts=['scripts/dmftar', 'scripts/dmftar-server',
               'scripts/dmftar-volume-changer'],
      data_files=[('sbin', ['dmftar_main.py', 'dmftar-server.py',
                            'dmftar-volume-changer.py']), ])
# 'dmftar.conf' is copied by class MyInstall
# 'dmftar.1'    is copied by class MyInstall
# 'LICENSE.txt' is copied by class MyInstall

if sys.version_info < (3, 6):
    print('\nwarning: dmftar needs Python 3.6 or higher\n')

# EOB
