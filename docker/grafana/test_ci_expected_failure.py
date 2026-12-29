import unittest


class CIFailureVerification(unittest.TestCase):
    def test_intentional_failure(self):
        self.fail("STEP 39-5 intentional CI failure verification")
