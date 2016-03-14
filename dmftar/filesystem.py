#
#   dmftar filesystem.py    WJ116
#   Copyright 2016 SURFsara
#

'''filesystem functions'''

import os

from dmftar.stdio import error, debug


# global cache of mount info
MOUNTINFO = None


class MountInfo(object):
    '''represents mount info'''

    def __init__(self, device, mountpoint=None, fstype=None, options=None):
        '''initialize'''

        self.device = device
        self.mountpoint = mountpoint
        self.fstype = fstype
        if options is None:
            self.options = []
        else:
            self.options = options


def init():
    '''gather mount info'''

    global MOUNTINFO

    MOUNTINFO = {}

    try:
        f = open('/etc/mtab')
    except IOError as err:
        error('failed to open /etc/mtab: %s' % err.strerror)
        return

    with f:
        for line in f:
            line = line.strip()
            if not line:
                continue

            arr = line.split()
            if len(arr) < 4:
                error('invalid line in /etc/mtab: %s' % line)
                return

            device = arr[0]
            mountpoint = arr[1]
            fstype = arr[2]
            options = arr[3].split(',')
            debug('mountinfo: %s %s %s %s' % (device, mountpoint, fstype,
                                              arr[3]))
            MOUNTINFO[mountpoint] = MountInfo(device, mountpoint, fstype,
                                              options)


def dmf_capable(path):
    '''Returns True if filesystem for path is (r)DMF capable'''

    if MOUNTINFO is None:
        init()

    path = os.path.realpath(path)
    debug('realpath: %s' % path)

    # sort mountpoints so that overmounts will work correctly
    mountpoints = MOUNTINFO.keys()
    mountpoints.sort(reverse=True)
    for mntpnt in mountpoints:
        leading = mntpnt
        if leading[-1] != os.sep:
            leading += os.sep

        if path[:len(leading)] == leading:
            # this is the filesystem mount
            mountinfo = MOUNTINFO[mntpnt]
            if 'dmapi' in mountinfo.options:
                debug('%s is mounted with dmapi' % mntpnt)
                # DMF utils can be used
                return True

            if (mountinfo.fstype == 'nfs' and
                    ':/cxfs/archive' in mountinfo.device):
                debug('%s is an NFS mounted /cxfs/archive filesystem' % mntpnt)
                # rdmf can be used
                return True

            debug('%s is not DMF capable' % mntpnt)
            return False

    # not found?
    debug('no mountpoint found for %s' % path)
    return False



# unit test
if __name__ == '__main__':
    import dmftar.stdio
    dmftar.stdio.DEBUG = True
    dmf_capable('/')
    dmf_capable('/usr/people/walter/.bashrc')
    dmf_capable('TODO')
    dmf_capable('/archive/sscpjong/test1g.dat')
    dmf_capable('flauwekul')
    dmf_capable('/archive/sscpjong/flauwekul')
    dmf_capable('/backup/dmf_test/test01.dat')


# EOB
