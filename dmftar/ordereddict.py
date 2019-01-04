#
#   dmftar ordereddict.py   WJ119
#   Copyright 2019 SURFsara
#

'''implements OrderedDict, which is an order-preserving dictionary'''

try:
    from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple, Type, Union    # pylint: disable=I0011,W0611
except ImportError:
    pass


class OrderedDict(object):              # pylint: disable=I0011,E0012,R0205
    '''order-preserving dictionary'''

    # Note: type of key can be Any, really (as long as it's hashable)
    # but I prefer to use str anyway

    def __init__(self, **kwargs):
        # type: (**str) -> None
        '''initialize instance

        Note: kwargs is _un_ordered
        so when you initialize using kwargs, the order of items
        does not appear in the order of the listed arguments
        '''

        self._dict = dict(kwargs)           # type: Dict[str, Any]
        self._keys = [x for x in kwargs]    # type: List[str]

    def __lt__(self, other):
        # type: (Any) -> bool
        '''Returns True if this dictionary is less than other'''

        return self._dict < other

    def __le__(self, other):
        # type: (Any) -> bool
        '''Returns True if this dictionary is less than or equal to other'''

        return self._dict <= other

    def __eq__(self, other):
        # type: (Any) -> bool
        '''Returns True if this dictionary is equal to other'''

        return self._dict == other

    def __ne__(self, other):
        # type: (Any) -> bool
        '''Returns True if this dictionary is not equal to other'''

        return self._dict != other

    def __gt__(self, other):
        # type: (Any) -> bool
        '''Returns True if this dictionary is greater than other'''

        return self._dict > other

    def __ge__(self, other):
        # type: (Any) -> bool
        '''Returns True if this dictionary is greater than or equal to other'''

        return self._dict >= other

    def __contains__(self, key):
        # type: (str) -> bool
        '''Returns True if key in dict'''

        return key in self._dict

    def __delitem__(self, key):
        # type: (str) -> None
        '''delete item from dict'''

        self._keys.remove(key)
        del self._dict[key]

    def __getitem__(self, key):
        # type: (str) -> Any
        '''Returns value for given key'''

        return self._dict[key]

    def __iter__(self):
        # type: () -> Iterator[Tuple[str, Any]]
        '''Returns dictionary item iterator'''

        return OrderedDictItemIterator(self)

    def __len__(self):
        # type: () -> int
        '''Returns number of items stored in dictionary'''

        return len(self._dict)

    def __missing__(self, key):
        # type: (str) -> Union[Any, None]
        '''Gets invoked when key is missing from dictionary'''

        return self._dict.__missing__(key)  # type: ignore  # pylint: disable=I0011,E1101

    def __repr__(self):
        # type: () -> str
        '''Returns string representation'''

        return repr(self._dict)

    def __setitem__(self, key, value):
        # type: (str, Any) -> None
        '''Store value by key'''

        if key not in self._dict:
            self._keys.append(key)
        self._dict[key] = value

    def __str__(self):
        # type: () -> str
        '''Returns string'''

        return str(self._dict)

    def clear(self):
        # type: () -> None
        '''Clear the dictionary, resetting it to empty'''

        self._dict = {}
        self._keys = []

    def copy(self):
        # type: () -> OrderedDict
        '''Returns copy of this dictionary'''

        od = OrderedDict()
        od._dict = self._dict.copy()    # pylint: disable=I0011,W0212
        od._keys = self._keys[:]        # pylint: disable=I0011,W0212
        return od

    @classmethod
    def fromkeys(cls, keys, value=None):
        # type: (Type[OrderedDict], List[str], Optional[Any]) -> OrderedDict
        '''Create dictionary from given keys
        Each item gets assigned the value (if passed, else None)
        '''

        od = OrderedDict()
        od._keys = keys                 # pylint: disable=I0011,W0212
        for x in keys:
            od._dict[x] = value         # pylint: disable=I0011,W0212
        return od

    def get(self, key, default=None):
        # type: (str, Optional[Any]) -> Any
        '''Returns value for given key, or default if key is not present'''

        try:
            return self._dict[key]
        except KeyError:
            return default

    def has_key(self, key):
        # type: (str) -> bool
        '''Returns True if key is present in dictionary'''

        return self._dict.has_key(key)

    def items(self):
        # type: () -> List[Tuple[str, Any]]
        '''Returns list of key, value pairs stored in dictionary'''

        return [(x, self._dict[x]) for x in self._keys]

    def iteritems(self):
        # type: () -> Iterator[Tuple[str, Any]]
        '''Returns iterator over dictionary items (which are key, value pairs)'''

        return self.__iter__()

    def iterkeys(self):
        # type: () -> Iterator[str]
        '''Returns iterator over dictionary keys'''

        return iter(self._keys)

    def itervalues(self):
        # type: () -> Iterator[Any]
        '''Returns iterator over dictionary values'''

        return OrderedDictValueIterator(self)

    def keys(self):
        # type: () -> List[str]
        '''Returns a copy of the list of dictionary keys'''

        return self._keys[:]

    def pop(self, key, default=None):
        # type: (str, Optional[Any]) -> Any
        '''Remove item from dictionary and return its value
        or default if key is not present in dictionary
        '''

        if default is None:
            item = self._dict.pop(key)
            try:
                self._keys.remove(key)
            except ValueError:
                raise KeyError(key)
            return item

        #else:
        item = self._dict.pop(key, default)
        try:
            self._keys.remove(key)
        except ValueError:
            pass
        return item

    def popitem(self):
        # type: () -> Tuple[str, Any]
        '''Remove and return the last added item'''

        try:
            key = self._keys.pop()
        except IndexError:
            raise KeyError('popitem(): dictionary is empty')

        return (key, self._dict.pop(key))

    def setdefault(self, key, default=None):
        # type: (str, Optional[Any]) -> Any
        '''Return dictionary value for key,
        or set it to default if key is not present in dictionary
        '''

        try:
            return self._dict[key]
        except KeyError:
            self._dict[key] = default
            return default

    def update(self, other=None):
        # type: (Iterable[Tuple[str, Any]]) -> None
        '''Put all key, value pairs present in other into this dictionary'''

        # Note: in Python 2.7 dict.update() also supports kwargs
        # which is not implemented here

        if other is None:
            return

        for key, value in other:
            if key not in self._dict:
                self._keys.append(key)
            self._dict[key] = value

    def values(self):
        # type: () -> List[Any]
        '''Return list of stored values'''

        return [self._dict[x] for x in self._keys]

    def viewitems(self):
        # type: () -> None
        '''not implemented'''

        raise NotImplementedError('OrderedDict.viewitems() is not implemented')

    def viewkeys(self):
        # type: () -> None
        '''not implemented'''

        raise NotImplementedError('OrderedDict.viewkeys() is not implemented')

    def viewvalues(self):
        # type: () -> None
        '''not implemented'''

        raise NotImplementedError('OrderedDict.viewvalues() is not implemented')



class OrderedDictItemIterator(object):      # pylint: disable=I0011,E0012,R0205
    '''Iterator over OrderedDict items

    Use OrderedDict.iteritems() to instantiate

    Each item is a (key, value) tuple
    The items appear in-order
    '''

    def __init__(self, orddict):
        # type: (OrderedDict) -> None
        '''initialize instance'''

        self._orddict = orddict
        self._pos = 0

    def next(self):
        # type: () -> Tuple[str, Any]
        '''Returns the next item in the dictionary'''

        if self._pos >= len(self._orddict):
            raise StopIteration

        key = self._orddict._keys[self._pos]    # pylint: disable=I0011,W0212
        self._pos += 1
        return (key, self._orddict[key])

    def __next__(self):
        # type: () -> Tuple[str, Any]
        '''Returns the next item in the dictionary'''

        return self.next()

    def __iter__(self):
        # type: () -> Iterator[Tuple[str, Any]]
        '''Returns the iterator itself'''

        return self



class OrderedDictValueIterator(object):     # pylint: disable=I0011,E0012,R0205
    '''Iterator over OrderedDict values

    Use OrderedDict.itervalues() to instantiate

    The values appear in-order
    '''

    def __init__(self, orddict):
        # type: (OrderedDict) -> None
        '''initialize instance'''

        self._orddict = orddict
        self._pos = 0

    def next(self):
        # type: () -> Any
        '''Returns the next value in the dictionary'''

        if self._pos >= len(self._orddict):
            raise StopIteration

        key = self._orddict._keys[self._pos]    # pylint: disable=I0011,W0212
        self._pos += 1
        return self._orddict[key]

    def __next__(self):
        # type: () -> Any
        '''Returns the next value in the dictionary'''

        return self.next()

    def __iter__(self):
        # type: () -> Iterator[Any]
        '''Returns the iterator itself'''

        return self

# EOB
