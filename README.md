dmftar
======

This t00L is a wrapper around GNU tar and is DMF-aware.
For large data sets it handles multiple volumes.


Installation
------------

* Python >= 3.6 is required

* recreating the man page `dmftar.1`:

```
    $ ronn --organization SURFsara -r dmftar.1.ronn
```

* use `setup.py` to install

```
    # ./setup.py install --prefix=/usr/local
```

* or use `build_rpm.sh` to make an RPM package

```
    $ ./build_rpm.sh release-2.0
```

* for remote functionality to work correctly, the `dmftar-volume-changer`
  and `dmftar-server` must be available in the user's default PATH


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
$ SRCDIR=$(pwd)
$ mkdir $HOME/dmftar-testing/sw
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


Copyright and License information
---------------------------------

'dmftar' was made by SURFsara's Data Services group.

Copyright (c) 2014 SURFsara B.V.

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

     http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
