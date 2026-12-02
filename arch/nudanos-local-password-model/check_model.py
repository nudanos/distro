import copy
import unittest

from crypt_r import METHOD_SHA512, crypt, mksalt
from password_hook import changed_password


class Changes(unittest.TestCase):
    def setUp(self):
        self.old_hash = crypt("old test password", mksalt(METHOD_SHA512))
        self.new_hash = crypt("new test password", mksalt(METHOD_SHA512, rounds=100000))
        self.old = {"system": {"login": {"user": [
            {"tagnode": "fixture", "authentication": {"encrypted-password": self.old_hash}}
        ]}}}
        self.new = copy.deepcopy(self.old)
        self.new["system"]["login"]["user"][0]["authentication"]["encrypted-password"] = self.new_hash

    def test_one_hash(self):
        self.assertEqual(changed_password(self.old, self.new), ("fixture", self.old_hash, self.new_hash))

    def test_no_change(self):
        self.assertIsNone(changed_password(self.old, copy.deepcopy(self.old)))

    def test_group_change(self):
        self.new["system"]["login"]["user"][0]["group"] = ["new"]
        with self.assertRaises(ValueError):
            changed_password(self.old, self.new)

    def test_account_removal(self):
        self.new["system"]["login"]["user"] = []
        with self.assertRaises(ValueError):
            changed_password(self.old, self.new)

    def test_other_model_change(self):
        self.new["system"]["other"] = 3
        with self.assertRaises(ValueError):
            changed_password(self.old, self.new)

    def test_configured_password_policy(self):
        for tree in (self.old, self.new):
            tree["system"]["password"] = {"requirements": {"history": 4}}
        with self.assertRaises(ValueError):
            changed_password(self.old, self.new)


if __name__ == "__main__":
    unittest.main()
