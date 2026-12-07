import unittest
from public_html_pilot import extract_profile

class TestMetadata(unittest.TestCase):
    def test_extract(self):
        r=extract_profile('<title>Test</title><div>123 subscribers</div><div>$5 per month</div><div>Public creator metadata and descriptions of products available to the public.</div>')
        self.assertEqual(r["subscriber_counts_text"],["123"])
        self.assertEqual(r["subscription_price_text"],["$5 per month"])
        self.assertIsNone(r["revenue"])
    def test_ignore_script(self):
        r=extract_profile('<title>Test</title><script>1234 subscribers $99 per month</script><div>Public description</div>')
        self.assertEqual(r["subscriber_counts_text"],[])
        self.assertEqual(r["subscription_price_text"],[])
    def test_missing_counts(self):
        r=extract_profile('<title>Profile</title><meta name="description" content="Test">')
        self.assertEqual(r["meta"]["description"],"Test")
        self.assertIsNone(r["paid_subscribers"])
