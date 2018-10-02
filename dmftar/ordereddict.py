# Copyright (c) 2009 Raymond Hettinger
#
# Permission is hereby granted, free of charge, to any person
# obtaining a copy of this software and associated documentation files
# (the "Software"), to deal in the Software without restriction,
# including without limitation the rights to use, copy, modify, merge,
# publish, distribute, sublicense, and/or sell copies of the Software,
# and to permit persons to whom the Software is furnished to do so,
# subject to the following conditions:
#
#     The above copyright notice and this permission notice shall be
#     included in all copies or substantial portions of the Software.
#
#     THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
#     EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES
#     OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
#     NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT
#     HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
#     WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
#     FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR
#     OTHER DEALINGS IN THE SOFTWARE.

'''implements OrderedDict, which is an order-preserving Dictionary'''

try:
    from typing import List, Dict, Tuple, Iterable, Callable, Union, Optional, Any # pylint: disable=I0011,W0611
except ImportError:
    pass

from UserDict import DictMixin


class OrderedDict(dict, DictMixin):     # type: ignore # mypy issue with built-in types
    '''order-preserving dictionary'''

    def __init__(self, *args, **kwds):
        # type: (*str, **str) -> None
        '''initialize instance'''

        if len(args) > 1:
            raise TypeError('expected at most 1 arguments, got %d' % len(args))

        super(OrderedDict, self).__init__(*args, **kwds)    # type: ignore

        try:
            self.__end
        except AttributeError:
            self.clear()
        self.update(*args, **kwds)

    def clear(self):
        # type: () -> None
        '''reset to empty dictionary'''

        self.__end = end = []           # type: List[Any]
        end += [None, end, end]         # sentinel node for doubly linked list
        self.__map = {}                 # type: Dict[str, List[Any]] # key --> [key, prev, next]
        dict.clear(self)

    def __setitem__(self, key, value):
        # type: (str, Any) -> None
        '''put item into dictionary by key'''

        if key not in self:
            end = self.__end
            curr = end[1]
            curr[2] = end[1] = self.__map[key] = [key, curr, end]
        dict.__setitem__(self, key, value)

    def __delitem__(self, key):
        # type: (str) -> None
        '''delete item from dictionary by key'''

        dict.__delitem__(self, key)
        key, prev_elem, next_elem = self.__map.pop(key)
        prev_elem[2] = next_elem
        next_elem[1] = prev_elem

    def __iter__(self):
        # type: () -> Any
        '''iterate in-order over dictionary'''

        end = self.__end
        curr = end[2]
        while curr is not end:
            yield curr[0]
            curr = curr[2]

    def __reversed__(self):
        # type: () -> Any
        '''iterate in-order reversed over dictionary'''

        end = self.__end
        curr = end[1]
        while curr is not end:
            yield curr[0]
            curr = curr[1]

    def popitem(self, last=True):
        # type: (Optional[bool]) -> Any
        '''pop lastly added value'''

        if not self:
            raise KeyError('dictionary is empty')
        if last:
            key = reversed(self).next()
        else:
            key = iter(self).next()
        value = self.pop(key)
        return key, value

    def __reduce__(self):
        # type: () -> Union[Tuple[type, Tuple[Any, ...], Dict[str, Any]], Tuple[type, Tuple[Any, ...]]]
        '''called during pickling
        Returns tuple: (class, (items,))
        '''

        items = [[k, self[k]] for k in self]
        tmp = self.__map, self.__end
        del self.__map, self.__end
        inst_dict = vars(self).copy()
        self.__map, self.__end = tmp    # pylint: disable=I0011,W0201
        if inst_dict:
            return (self.__class__, (items,), inst_dict)
        return self.__class__, (items,)

    def keys(self):
        # type: () -> List[str]
        '''Returns list of keys'''

        return list(self)

    setdefault = DictMixin.setdefault   # type: ignore # Callable[something]
    update = DictMixin.update           # type: ignore # Callable[something]
    pop = DictMixin.pop                 # type: ignore # Callable[something]
    values = DictMixin.values           # type: ignore # Callable[something]
    items = DictMixin.items             # type: ignore # Callable[something]
    iterkeys = DictMixin.iterkeys       # type: ignore # Callable[something]
    itervalues = DictMixin.itervalues   # type: ignore # Callable[something]
    iteritems = DictMixin.iteritems     # type: ignore # Callable[something]

    def __repr__(self):
        # type: () -> str
        '''Returns string representation'''

        if not self:
            return '%s()' % (self.__class__.__name__,)
        return '%s(%r)' % (self.__class__.__name__, self.items())

    def copy(self):
        # type: () -> OrderedDict
        '''Returns copy'''

        return self.__class__(self)

    @classmethod
    def fromkeys(cls, iterable, value=None):
        # type: (type, Iterable, Optional[Any]) -> OrderedDict
        '''Returns new instance from iterable keys,
        all initialized with value'''

        d = cls()
        for key in iterable:
            d[key] = value
        return d

    def __eq__(self, other):
        # type: (Any) -> bool
        '''Returns True if equal to other'''

        if isinstance(other, OrderedDict):
            if len(self) != len(other):
                return False
            for p, q in  zip(self.items(), other.items()):
                if p != q:
                    return False
            return True
        return dict.__eq__(self, other)

    def __ne__(self, other):
        # type: (Any) -> bool
        '''Returns True if not equal to other'''

        return not self == other
