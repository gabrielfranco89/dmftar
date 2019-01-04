#
#   dmftar lrucache.py  WJ117
#   Copyright 2017 SURFsara
#

'''implements an LRU caching class'''

try:
    from typing import Any  # pylint: disable=I0011,W0611
except ImportError:
    pass

from dmftar.ordereddict import OrderedDict


class LRUCache(object):
    '''an LRU cache storage container'''

    def __init__(self, maxsize=1000):
        # type: (int) -> None
        '''initialize instance'''

        self.maxsize = maxsize
        self.contents = OrderedDict()

    def __str__(self):
        # type: () -> str
        '''Returns string value'''

        return str(self.contents)

    def __len__(self):
        # type: () -> int
        '''Returns number of stored items'''

        return len(self.contents)

    def __getitem__(self, key):
        # type: (str) -> Any
        '''Returns item by key
        Raises KeyError if no such item
        '''

        return self.contents[key]

    def __setitem__(self, key, item):
        # type: (str, Any) -> None
        '''add item to the cache'''

        if len(self.contents) >= self.maxsize:
            self.expire()

        self.contents[key] = item

    def expire(self):
        # type: () -> None
        '''expire items from cache'''

        while len(self.contents) >= self.maxsize:
            # pop the first item (FIFO manner)
            i = self.contents.iterkeys()
            key = i.next()
            _value = self.contents.pop(key)

    def __delitem__(self, key):
        # type: (str) -> None
        '''delete item from cache by key'''

        del self.contents[key]

    def __contains__(self, key):
        # type: (str) -> bool
        '''Returns True if key is present'''

        return key in self.contents

# EOB
