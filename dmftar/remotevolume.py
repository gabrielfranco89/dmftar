#
#   dmftar remotevolume.py  WJ114
#   Copyright 2014 SURFsara
#

'''implements class RemoteVolume'''

import os

from dmftar.stdio import error, debug
from dmftar.volume import Volume
from dmftar import remote, env


class RemoteVolume(Volume):
    '''represents a remote volume in a remote archive
    RemoteVolume inherits from Volume, and overrides stage()/store()
    so that it copies volume files from and to the remote server
    '''

    def __init__(self, archive):
        '''initialise instance'''

        super(RemoteVolume, self).__init__(archive)

    def stage(self):
        '''get files here
        Returns True on success, False on error
        '''

        # prefetch: dmget the _next_ volume (if it exists)
        next_vol = self.archive.volume_bynumber(self.number + 1)
        if next_vol is not None:
            if not next_vol.dmget():
                # Note: should we ignore this error?
                return False

        # copy file to here
        if not self.remote_copy_stage():
            return False

        if not self.verify_chksum():
            return False

        return True

    def store(self):
        '''put files on server
        Returns True on success, False on error
        '''

        if not self.create_index():
            return False

        if not self.create_chksum():
            return False

        # copy files to server
        if not self.remote_copy_store():
            return False

        # issue remote dmput
        if not self.dmput():
            return False

        return True

    def dmget(self):
        '''issue remote dmget command and
        copy the file over to local cache
        Returns True on success, False on error
        '''

        # issue remote dmget
        _, ret = remote.command(self.archive.remote, 'dmget %s' % self)
        if not ret:
            return False

        return True

    def dmput(self):
        '''copy the file over to remote server and
        issue remote dmput command
        Returns True on success, False on error
        '''

        # issue remote dmput
        _, ret = remote.command(self.archive.remote, 'dmput %s' % self)
        return ret

    def dmget_idx(self):
        '''dmget only the volume index'''

        # this is a no-op for remote volumes
        # There is no purpose in issueing a remote dmget just before
        # a remote index command. The server will prefetch any further
        # index files locally on the remote side
        return True

    def remote_copy_stage(self):
        '''run remote-copy-cmd to copy remote files to here
        Returns True on success, False on error
        '''

        filename = '%s' % self

        if env.TAR_SUBCOMMAND == '-t':
            # list command only stages the index file
            filelist = [filename + '.idx',]
        else:
            filelist = [filename, filename + '.idx']
            if not env.OPT_NO_CHKSUM:
                filelist.append(filename + '.chksum')

        # make sure directory exists
        if not self.mkdir():
            return False

        dstdir = os.path.dirname('%s' % self)
        if not remote.copy_stage(self.archive.remote, filelist, dstdir):
            # error message already printed
            return False

        return True

    def remote_copy_store(self):
        '''copy volume, index, and checksum files to remote server
        Returns True on success, False on error
        '''

        filename = '%s' % self
        filelist = []
        if os.path.isfile(filename):
            filelist.append(filename)

        if os.path.isfile(filename + '.idx'):
            filelist.append(filename + '.idx')

        if os.path.isfile(filename + '.chksum'):
            filelist.append(filename + '.chksum')

        if not filelist:
            debug('Volume.remote_copy_store(): filelist is empty')
            error('%s: no such file' % filename)
            return False

        dstdir = os.path.dirname(filename)
        # remote mkdir -p
        # because the destination dir has to exist
        _, ret = remote.command(self.archive.remote, 'mkdir ' + dstdir)
        if not ret:
            # error message already printed
            return False

        if not remote.copy_store(filelist, self.archive.remote, dstdir):
            # error message already printed
            return False

        # remote dmput will be issued later

        # on success, cleanup local cache
        self.cleanup_cache()
        return True

    def cleanup_cache(self):
        '''delete local cache'''

        if env.TAR_SUBCOMMAND == '-d':
            # download files; keep cache
            return

        filename = '%s' % self
        debug('cleanup cache: deleting %s' % filename)
        try:
            os.unlink(filename)
        except OSError:
            # silently ignore any errors
            pass
        else:
            # try cleanup directory
            try:
                os.rmdir(os.path.dirname(filename))
            except OSError:
                # silently ignore if dir can't be removed now
                pass

# EOB
