dmftar
======

This software is a tool for archiving large datasets in SURFsara's
archiving facility. dmftar uses GNU `tar` to pack files together, and
splitting the total dataset into multiple volumes, allowing for easier
transfers.

`dmftar` has builtin checksumming to verify the integrity of the archive.
Separate index files allow for quick searches of specific files.

SURFsara's long term archive uses HPE DMF (Data Management Framework), and
is backed by tape. `dmftar` detects DMF and takes care of staging files
from tape, if needed.


Copyright and license
---------------------

Copyright 2014 by SURFsara B.V.
Copyright 2021 by SURF bv

You may use the `dmftar` software under terms described in the Apache
License Version 2.0 ("the License").

* http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.


Installation
------------

Requirements:

* Python >= 3.6 is required
* GNU tar is required


Building dmftar by hand
-----------------------

Build requirements:

* pip
* build
* flit
* wheel
* xxhash (optional)

The recommended way to build Python software is to use a virtual environment.
Create and activate a virtual environment:

```
    $ cd $HOME
    $ python3 -m venv dmftar
    $ source dmftar/bin/activate
```

Install the build requirements from the source dir:

```
    $ pip install -r requirements.txt
```

Build the software:

```
    $ python3 -m build
```

The output should end with `Successfully built dmftar-...`.

Install:

```
    $ pip install .
```




* recreating the man page `dmftar.1`:

```
    $ ronn --organization SURFsara -r dmftar.1.ronn
```

* or use `build_rpm.sh` to make an RPM package

```
    $ ./build_rpm.sh release-2.0
```

* for remote functionality to work correctly, the `dmftar-volume-changer`
  and `dmftar-server` must be available in the user's default PATH

* xxhash is suggested (but not required).
  Either install the `xxhash` Python module or the `xxhash` package
  containing the external commands


Running the test-suite
----------------------

Python unittests are run with the command:

```
$ python3 -m unittest test_dmftar
```

The `testing/` directory contains a test-suite for functionality tests.
To be able to run it, you must first set it up.
The `runtests.sh` script finds dmftar (and dmftar-volume-changer) on PATH,
so to test a specific version of dmftar you have to be careful that
PATH points to the correct version.

```
$ SRCDIR=$(pwd)/testing
$ mkdir -p $HOME/dmftar-testing/sw
$ ./setup.py install --prefix=$HOME/dmftar-testing/sw
$ PATH=$HOME/dmftar-testing/sw/bin:$PATH
```

The test-suite runs on a dataset created by `generate_dataset.sh`.
The dataset is randomized, but will be around 900 MB in size.
The dataset will be created in a directory named `dataset1` under
the _current working_ directory.

```
$ cd $HOME/dmftar-testing && $SRCDIR/generate_dataset.sh
```

Multiple datasets may be generated, they will be numbered in sequence.

You should run test suite from within the dir where the dataset dir is.

```
$ cd $HOME/dmftar-testing && $SRCDIR/runtests.sh
```

* set env var `DATASET` to pass an alternate dataset


gitlab CI/CD
------------

gitlab CI/CD is supported;

* runs build test and unittest on every tag
* runs a functionality test on tag `test*` and/or `release-*`
* builds a .rpm file on tag `release-*`
