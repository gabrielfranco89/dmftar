#
#   test_dmftar.py   WJ119
#   Copyright 2019 SURFsara
#

'''dmftar unit tests'''

import unittest

from dmftar import bytesize


class TestBytesize(unittest.TestCase):
    '''tests module bytesize'''

    def test_bytesize_multiplier(self):
        '''test bytesize.multiplier(s)'''

        self.assertEqual(bytesize.multiplier('B'), 1)
        self.assertEqual(bytesize.multiplier('kB'), 1000)
        self.assertEqual(bytesize.multiplier('MB'), 10**6)
        self.assertEqual(bytesize.multiplier('GB'), 10**9)
        self.assertEqual(bytesize.multiplier('TB'), 10**12)
        self.assertEqual(bytesize.multiplier('PB'), 10**15)
        self.assertEqual(bytesize.multiplier('EB'), 10**18)
        self.assertEqual(bytesize.multiplier('ZB'), 10**21)
        self.assertEqual(bytesize.multiplier('YB'), 10**24)
        self.assertEqual(bytesize.multiplier('kiB'), 1024)
        self.assertEqual(bytesize.multiplier('MiB'), 1024*1024)
        self.assertEqual(bytesize.multiplier('GiB'), 1024**3)
        self.assertEqual(bytesize.multiplier('TiB'), 1024**4)
        # case in-sensitivity
        self.assertEqual(bytesize.multiplier('KB'), 1000)
        self.assertEqual(bytesize.multiplier('KIB'), 1024)
        # even without bytes
        self.assertEqual(bytesize.multiplier('K'), 1000)
        # ValueError exception
        self.assertRaises(ValueError, bytesize.multiplier, 'QB')
        # return type
        self.assertIsInstance(bytesize.multiplier('K'), int)

    def test_bytesize_parse(self):
        '''test method bytesize.parse()'''

        self.assertEqual(bytesize.parse('128 B'), 128)
        self.assertEqual(bytesize.parse('40 kB'), 40 * 1000)
        self.assertEqual(bytesize.parse('4 MiB'), 4 * 1024 * 1024)
        # ValueError exception
        self.assertRaises(ValueError, bytesize.parse, '')
        # bytes can not be a float, but larger values can be
        self.assertRaises(ValueError, bytesize.parse, '1.10')
        self.assertEqual(bytesize.parse('1.10 MB'), 1100000)
        self.assertRaises(ValueError, bytesize.parse, '1 2 3')
        self.assertRaises(ValueError, bytesize.parse, '1 MiB kiB')

    def test_sprint(self):
        '''test method bytesize.sprint(s)'''

        # Note: bytesize.sprint() also implicitly tests bytesize.prefix()

        self.assertEqual(bytesize.sprint(1000), '1.0 kB')
        self.assertEqual(bytesize.sprint(1024, factor=1024), '1.0 kiB')
        self.assertRaises(RuntimeError, bytesize.sprint, value=1, factor=256)



if __name__ == '__main__':
    unittest.main()

# EOB
