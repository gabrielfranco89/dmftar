dmftar-testing
==============

Automated testing for `dmftar`.
See also ds-tg ticket #4515

Note: This is put into a seperate repository _on purpose_.

* functionality tests
* code unit tests

Initial focus is on functionality testing.


Setting it up
-------------

To create a dataset, run `generate_dataset.sh`.
The dataset is randomized, but will be around 200 MB in size.
Note that the dataset will be created in the _current working_ directory.

```
$ mkdir /some/path/testdir
$ cd /some/path/testdir

$ $SRCDIR/generate_dataset.sh
...
```

Running the test suite
----------------------

*FIXME* adapt this text

You should run test suite from within the basedir where the dataset dir is.

```
$ cd /some/path/testdir

$ $SRCDIR/runtests.sh
```

You can also run a single test, for example:

```
$ cd /some/path/testdir

$ $SRCDIR/run_single.sh test_53_encrypt_dir_key_delete.sh
```

EOB
