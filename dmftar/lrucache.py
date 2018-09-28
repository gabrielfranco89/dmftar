#
#   dmftar lrucache.py  WJ117
#   Copyright 2017 SURFsara
#

'''implements an LRU caching class'''

from dmftar.ordereddict import OrderedDict

class LRUCache(object):
    '''an LRU cache storage container'''

    def __init__(self, maxsize=1000):
        # FIXME TODO type annotations
        '''initialize instance'''

        self.maxsize = maxsize
        self.contents = OrderedDict()

    def __str__(self):
        '''Returns string value'''

        return str(self.contents)

    def __len__(self):
        '''Returns number of stored items'''

        return len(self.contents)

    def __getitem__(self, key):
        '''Returns item by key
        Raises KeyError if no such item
        '''

        return self.contents[key]

    def __setitem__(self, key, item):
        '''add item to the cache'''

        if len(self.contents) >= self.maxsize:
            self.expire()

        self.contents[key] = item

    def expire(self):
        '''expire items from cache'''

        while len(self.contents) >= self.maxsize:
            _key, _value = self.contents.popitem(0)

    def __delitem__(self, key):
        '''delete item from cache by key'''

        del self.contents[key]

    def __contains__(self, key):
        '''Returns True if key is present'''

        return key in self.contents

# EOB
