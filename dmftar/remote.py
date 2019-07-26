#
#   dmftar remote.py  WJ114
#   Copyright 2014 SURFsara
#

'''functions that deal with remote invocations'''

import os
import sys
import subprocess
import urllib.parse

from typing import List, Optional

from dmftar import stdio
from dmftar.stdio import debug
from dmftar.lib import ExecError

# Note: these commands must be set via init_cmd_rsh|rcp()
CMD_RSH = None
CMD_RCP = None

CMD_REMOTE_SERVER = 'dmftar-server'
SERVER_IDENT = 'dmftar-server'

RSH_TEST_MSG = 'remote shell test'
CMD_RSH_TEST = 'echo ' + RSH_TEST_MSG


class RemoteError(Exception):
    '''errors related to remote functionality'''



def init_cmd_rsh(cmd_rsh):
    # type: (str) -> None
    '''initialize module global'''

    global CMD_RSH

    CMD_RSH = cmd_rsh


def init_cmd_rcp(cmd_rcp):
    # type: (str) -> None
    '''initialize module global'''

    global CMD_RCP

    CMD_RCP = cmd_rcp


def command(remote_addr, cmd):
    # type: (Optional[str], str) -> str
    '''issue a remote command
    The command is handled by dmftar-server
    Returns output
    May raise ExecError, RemoteError, ValueError
    '''

    debug('issue remote cmd: ' + cmd)
    if remote_addr is None:
        raise ValueError('remote_addr is None')
    assert remote_addr is not None  # this helps mypy

    assert CMD_RSH is not None

    cmd_arr = CMD_RSH.split()
    cmd_arr.append(remote_addr)
    cmd_arr.append(CMD_REMOTE_SERVER)
#    if stdio.DEBUG:
#        cmd_arr.append('--debug')

    debug('running ' + ' '.join(cmd_arr))
    sys.stdout.flush()
    try:
        proc = subprocess.Popen(cmd_arr, bufsize=-1, shell=False,
                                stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE)
    except OSError as err:
        raise ExecError('failed to run %s: %s' % (cmd_arr[0], err.strerror))

    # URI encode the command argument (if any)
    arr = cmd.split(' ', 1)
    if len(arr) > 1:
        input_str = arr[0] + ' ' + urllib.parse.quote(arr[1])
    else:
        input_str = arr[0]

    debug('URI encoded remote cmd = ' + input_str)
    output_data, _ = proc.communicate(input_str.encode())
    output = output_data.decode()
    # server greeted us with a line; strip it
    arr = output.split('\n')

#    if stdio.DEBUG:
#        # filter out debug messages from server
#        arr = [x for x in arr if x[:2] != '% ']

    greeting = arr[0]
    if len(arr) == 1:
        output = ''
    else:
        output = '\n'.join(arr[1:])

    # greeting must be "dmftar-server <version>"
    arr = greeting.split(' ', 1)
    if arr[0] != SERVER_IDENT:
        debug('server responded: ' + greeting)
        raise RemoteError('invalid server response')

    if proc.returncode != 0:
        # error message will have been printed
        prog = os.path.basename(cmd_arr[0])
        raise RemoteError('%s exited with return code %d' % (prog, proc.returncode))

    return output


def test_rsh(remote_addr):
    # type: (str) -> None
    '''test if the remote shell is clean
    May raise ExecError, RemoteError
    '''

    if remote_addr is None:
        # we are not going remote
        return

    assert CMD_RSH is not None

    cmd = CMD_RSH + ' ' + remote_addr + ' ' + CMD_RSH_TEST
    cmd_arr = cmd.split()
    debug('running %s' % ' '.join(cmd_arr))
    sys.stdout.flush()
    try:
        proc = subprocess.Popen(cmd_arr, bufsize=-1, shell=False,
                                stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
    except OSError as err:
        raise ExecError('failed to run %s: %s' % (cmd_arr[0], err.strerror))

    output_data, errput_data = proc.communicate()
    output = output_data.decode()
    errput = errput_data.decode()

    output = output.rstrip()
    errput = errput.rstrip()

    debug('test_rsh output: ' + output)
    debug('test_rsh errput: ' + errput)

    proc.wait()

    if proc.returncode != 0:
        prog = os.path.basename(cmd_arr[0])
        raise RemoteError('%s exited with return code %d' % (prog, proc.returncode))

    if output != RSH_TEST_MSG:
        raise RemoteError('remote shell is not clean')


def copy_stage(remote_addr, filelist, dstdir):
    # type: (str, List[str], str) -> None
    '''remote-copy filelist from server to local destination directory
    May raise OSError, RemoteError
    '''

    assert CMD_RCP is not None

    # Note: remote dmget is not handled here
    # This func only does the remote-copy action

    if stdio.QUIET:
        opt_q = '-q'
    else:
        opt_q = ''

    # make command array
    cmd_arr = CMD_RCP.replace('$QUIET', opt_q).split()
    for filename in filelist:
        cmd_arr.append(remote_addr + ':' + filename)

    cmd_arr.append(dstdir)      # copy files to dstdir
    debug('running ' + ' '.join(cmd_arr))
    sys.stdout.flush()
    # run remote copy
    ret = subprocess.call(cmd_arr, shell=False)
    if ret != 0:
        # scp will have printed a message about this
        raise RemoteError('remote-copy error code: %d' % ret)


def copy_store(filelist, remote_addr, dstdir):
    # type: (List[str], str, str) -> None
    '''remote-copy filelist to remote destination directory
    May raise OSError, RemoteError
    '''

    assert CMD_RCP is not None

    # Note: remote dmput is not handled here
    # This func only does the remote-copy action

    if stdio.QUIET:
        opt_q = '-q'
    else:
        opt_q = ''

    # make command array
    cmd_arr = CMD_RCP.replace('$QUIET', opt_q).split()
    cmd_arr.extend(filelist)
    cmd_arr.append(remote_addr + ':' + dstdir)
    debug('running ' + ' '.join(cmd_arr))
    sys.stdout.flush()
    ret = subprocess.call(cmd_arr, shell=False)
    if ret != 0:
        # scp will have printed a message about this
        raise RemoteError('remote-copy error code: %d' % ret)

# EOB
