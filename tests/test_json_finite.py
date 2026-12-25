"""Reject exponent overflow at the same strict JSON boundary as literal infinity."""
import unittest
from clausewright.model import DraftError, load_json

class JsonBoundedFinite(unittest.TestCase):
    def test_nested_overflow_is_invalid_json(self):
        for token in ("1e309","-1e309","Infinity","NaN"):
            with self.subTest(token=token):
                with self.assertRaises(DraftError) as caught:
                    load_json(('{"nested":['+token+']}').encode())
                self.assertEqual(caught.exception.code,"invalid-json")
    def test_finite_values_remain_exact_where_possible(self):
        self.assertEqual(load_json(b'{"values":[1e308,1e-300,9007199254740993]}'),
                         {"values":[1e308,1e-300,9007199254740993]})
