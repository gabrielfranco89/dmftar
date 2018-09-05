dmftar
======

This t00L is a wrapper around GNU tar and is DMF-aware.
For large data sets, it handles multiple volumes.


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

* or use `setup.py` to make an RPM package

```
    $ rm MANIFEST    # remove outdated file (if any)

    $ ./setup.py bdist_rpm
```


'dmftar' was made by SURFsara's Data Services group.

Copyright (c) 2014 SURFsara
