dmftar-testing
==============

Automated testing for `dmftar`.
See also ds-tg ticket #4515

Note: This is put into a seperate repository _on purpose_.


Setting it up
-------------

To create a dataset, run `generate_dataset.sh`.
The dataset is randomized, but will be around 900 MB in size.
Note that the dataset will be created in a directory named `dataset1`
under the _current working_ directory.

```
$ ./generate_dataset.sh
```

Multiple datasets may be generated, they will be numbered in sequence.


Running the test suite
----------------------

You should run test suite from within the dir where the dataset dir is.

```
$ ./runtests.sh
```

* set env var `DMFTAR` to pass an alternate dmftar command
* set env var `DATASET` to pass an alternate dataset

