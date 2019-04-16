#
#   dmftar tar_env.py  WJ114
#   Copyright 2014 SURFsara
#

'''implements class TarEnv, for TAR_xxx environment vars'''

import os
import errno

from dmftar.stdio import error, debug


class TarEnv(object):
    '''represents TAR_xxx environment variables'''

    VARS = ('TAR_SUBCOMMAND', 'TAR_ARCHIVE', 'TAR_VOLUME', 'TAR_FD')

    def __init__(self, subcommand=None, archive=None, volume=1, fd=-1):
        # type: (str, str, int, int) -> None
        '''initialise instance'''

        self.tar_subcommand = subcommand
        self.tar_archive = archive
        self.tar_volume = volume
        self.tar_fd = fd

    def check(self):
        # type: () -> None
        '''only checks if the environment vars are present at all
        May raise EnvironmentError
        '''

        err_msgs = []
        for var in TarEnv.VARS:
            try:
                if not os.environ[var]:
                    err_msgs.append('environment variable %s is empty' % var)

            except KeyError:
                err_msgs.append('environment variable %s not set' % var)

        if err_msgs:
            last_msg = err_msgs.pop()
            # print all error messages
            for msg in err_msgs:
                error(msg)
            raise EnvironmentError(errno.EINVAL, last_msg)

    def getenv(self):
        # type: () -> None
        '''get variables from environment
        Requirement: the environment _must_ have been set up
        May raise EnvironmentError
        '''

        try:
            self.tar_subcommand = os.environ['TAR_SUBCOMMAND']
        except KeyError:
            raise EnvironmentError(errno.EINVAL, 'environment variable TAR_SUBCOMMAND is not set')
        else:
            debug('TAR_SUBCOMMAND = %s' % self.tar_subcommand)
            if self.tar_subcommand not in ('-c', '-t', '-x', '--download',
                                           '--verify', '--regen',
                                           '--interactive'):
                raise EnvironmentError(errno.EINVAL, 'invalid value in environment var TAR_SUBCOMMAND')

        try:
            self.tar_archive = os.environ['TAR_ARCHIVE']
        except KeyError:
            raise EnvironmentError(errno.EINVAL, 'environment variable TAR_ARCHIVE is not set')
        else:
            debug('TAR_ARCHIVE = %s' % self.tar_archive)

        try:
            self.tar_volume = int(os.environ['TAR_VOLUME'])
        except KeyError:
            raise EnvironmentError(errno.EINVAL, 'environment variable TAR_VOLUME is not set')
        except ValueError:
            raise EnvironmentError(errno.EINVAL, 'invalid value in environment var TAR_VOLUME')
        else:
            debug('TAR_VOLUME = %d' % self.tar_volume)

        try:
            self.tar_fd = int(os.environ['TAR_FD'])
        except KeyError:
            raise EnvironmentError(errno.EINVAL, 'environment variable TAR_FD is not set')
        except ValueError:
            raise EnvironmentError(errno.EINVAL, 'invalid value in environment var TAR_FD')
        else:
            debug('TAR_FD = %d' % self.tar_fd)

    def putenv(self):
        # type: () -> None
        '''put variables into environment'''

        assert self.tar_subcommand is not None
        assert self.tar_archive is not None
        os.environ['TAR_SUBCOMMAND'] = self.tar_subcommand
        os.environ['TAR_ARCHIVE'] = self.tar_archive
        os.environ['TAR_VOLUME'] = '%d' % self.tar_volume
        os.environ['TAR_FD'] = '%d' % self.tar_fd

# EOB
