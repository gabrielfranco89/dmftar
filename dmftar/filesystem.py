#
#   dmftar filesystem.py    WJ116
#   Copyright 2016 SURFsara
#

'''filesystem functions'''

import os

from dmftar.stdio import error, debug

# set([]) of device numbers of filesystems that are (r)DMF capable
# use 'dmf_capable(filename)' to determine whether (r)DMF can be used
DMF_CAPABLE = None  # type: ignore  # type: Optional[Set[int]]


def _init():
    # type: () -> None
    '''gather mount info'''

    global DMF_CAPABLE

    # set of device numbers
    DMF_CAPABLE = set([])

    try:
        f = open('/etc/mtab')
    except IOError as err:
        # some OS (e.g. macOS) do not have mtab
        # since these systems are typically not dmf-capable,
        # do not bother the user with any error/warning
        debug('failed to open /etc/mtab: %s' % err.strerror)
        return

    try:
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
                dmf_cap = False
                if 'dmapi' in options:
                    debug('%s is mounted with dmapi' % mountpoint)
                    # DMF utils can be used
                    dmf_cap = True

                if fstype.startswith('nfs') and ':/cxfs/archive' in device:
                    debug('%s is an NFS mounted /cxfs/archive filesystem' %
                          mountpoint)
                    # dmf-utils can be used
                    dmf_cap = True

                if dmf_cap:
                    # get the device number by stat()ing the mountpoint
                    # Note that we could also stat the device path
                    # and examine st_rdev
                    try:
                        statbuf = os.stat(mountpoint)
                    except OSError as err:
                        debug('stat(%s): %s' % (mountpoint, err.strerror))
                    else:
                        debug('DMF_CAPABLE.add(%d)' % statbuf.st_dev)
                        DMF_CAPABLE.add(statbuf.st_dev)
    except IOError as err:
        error('read error: /etc/mtab: %s' % err.strerror)


def dmf_capable(path):
    # type: (str) -> bool
    '''Returns True if filesystem for path is (r)DMF capable'''

    if DMF_CAPABLE is None:
        _init()

    try:
        statbuf = os.stat(path)
    except OSError as err:
        debug('stat(%s): %s' % (path, err.strerror))
        debug('%s: False' % path)
        return False

    if statbuf.st_dev in DMF_CAPABLE:
#        debug('%s: True' % path)
        return True

#    debug('%s: False' % path)
    return False



# unit test
if __name__ == '__main__':
    # pylint complains: import should be in top of file
    # pylint: disable=I0011,C0413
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
