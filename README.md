dmftar
======

This t00L is a wrapper around GNU tar and is DMF-aware.
For large data sets it handles multiple volumes.


Installation
------------

* recreating the man page `dmftar.1`:

```
    $ ronn --organization SURFsara -r dmftar.1.ronn
```

* use `setup.py` to install

```
    # ./setup.py install --prefix=/usr/local
```

* or use `setup.py` to make a package

```
    $ rm MANIFEST    # remove outdated file (if any)

    $ ./setup.py bdist_rpm
or:
	$ ./setup.py bdist_deb
```


Running the test-suite
----------------------

To create a dataset, run `generate_dataset.sh`.
The dataset is randomized, but will be around 900 MB in size.
Note that the dataset will be created in a directory named `dataset1`
under the _current working_ directory.

```
$ cd /path/to/testdir
$ /otherpath/generate_dataset.sh
```

Multiple datasets may be generated, they will be numbered in sequence.


You should run test suite from within the dir where the dataset dir is.

```
$ /otherpath/runtests.sh
```

* set env var `DMFTAR` to pass an alternate dmftar command
* set env var `DATASET` to pass an alternate dataset



gitlab CI/CD
------------

gitlab CI/CD is supported;

* runs build test on every tag
* runs a functionality test on tag `test*` and/or `release-*`
* builds a .rpm file on tag `release-*`


'dmftar' was made by SURFsara's Data Services group.

Copyright (c) 2014 SURFsara

