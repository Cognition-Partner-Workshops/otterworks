import unittest

import urllib3
from urllib3.exceptions import MaxRetryError

from retry_policy import download_policy


class DownloadPolicySmokeTest(unittest.TestCase):
    def test_retryable_methods_and_statuses(self):
        policy = download_policy()
        for method in ("GET", "HEAD"):
            for status in (429, 503):
                with self.subTest(method=method, status=status):
                    self.assertTrue(policy.is_retry(method, status))

    def test_nonretryable_methods_and_statuses(self):
        policy = download_policy()
        for method, status in (("POST", 429), ("POST", 503), ("GET", 500), ("HEAD", 500)):
            with self.subTest(method=method, status=status):
                self.assertFalse(policy.is_retry(method, status))

    def test_retry_budget(self):
        policy = download_policy()
        response = urllib3.response.HTTPResponse(status=503)
        self.assertEqual(policy.total, 3)
        for remaining in (2, 1, 0):
            policy = policy.increment(method="GET", url="/download", response=response)
            self.assertEqual(policy.total, remaining)
        with self.assertRaises(MaxRetryError):
            policy.increment(method="GET", url="/download", response=response)


if __name__ == "__main__":
    print(f"Retry policy smoke test: urllib3 {urllib3.__version__}", flush=True)
    unittest.main(verbosity=2)
