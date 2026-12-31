import unittest

from accord.policy import can_update, status_change


class PolicyTests(unittest.TestCase):
    def test_roles(self):
        for user in range(1, 5):
            self.assertEqual(can_update(user, 1, 2), user in (1, 2))

    def test_duplicate_status(self):
        self.assertEqual(status_change("done", "done"), "")

    def test_changes(self):
        for src in ("open", "active", "done"):
            for dst in ("open", "active", "done"):
                self.assertEqual(bool(status_change(src, dst)), src != dst)

    def test_unknown_status(self):
        with self.assertRaises(ValueError):
            status_change("active", "lost")
