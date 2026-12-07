import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from collect_public import Client, parse_profile, load_queue, batch

class Tests(unittest.TestCase):
    def test_extract(self):
        r=parse_profile('<title>A - exclusive content on Boosty</title><meta property="og:title" content="A"><div>22 675 subscribers</div><div>$1.15 per month</div>')
        self.assertEqual(r["subscribers_total"],22675)
        self.assertEqual(r["subscription_price_text"],["$1.15 per month"])
        self.assertIsNone(r["revenue"])
    def test_adjacent_label(self):
        r=parse_profile('<title>A - exclusive content on Boosty</title><meta property="og:title" content="A"><span>22675</span><span>subscribers</span>')
        self.assertEqual(r["subscribers_total"],22675)
    def test_rounded_count(self):
        r=parse_profile('<title>A - exclusive content on Boosty</title><meta property="og:title" content="A"><div>3.8K subscribers</div>')
        self.assertEqual(r["subscribers_approximate"],3800)
        self.assertIsNone(r["subscribers_total"])
    def test_ambiguous(self):
        r=parse_profile('<title>A - exclusive content on Boosty</title><meta property="og:title" content="A"><div>123 subscribers</div><div>45 subscribers</div>')
        self.assertIsNone(r["subscribers_total"])
    def test_scripts_ignored(self):
        r=parse_profile('<title>A</title><script>99 subscribers $99 per month</script>')
        self.assertEqual(r["subscriber_counts_observed"],[])
        self.assertEqual(r["subscription_price_text"],[])
    def test_redact(self):
        r=parse_profile('<meta property="og:description" content="contact me at hi@example.com">')
        self.assertNotIn("hi@example.com",r["public_description"])
    def test_rate(self):
        clock=Mock(side_effect=[0,1,3])
        opener=Mock()
        opener.open.side_effect=OSError("test")
        sleep=Mock()
        c=Client(opener,clock,sleep)
        c.get("/robots.txt")
        c.get("/abc")
        sleep.assert_called_once_with(2.0)
    def test_queue(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"q.txt"
            p.write_text("abc\nabc\nbad/path\n")
            with self.assertRaises(ValueError): load_queue(p)
    def test_stop_429(self):
        with tempfile.TemporaryDirectory() as d:
            c=Mock()
            c.delay=3.0
            c.get.side_effect=[
                ({"http_status":200},"User-agent: *\nDisallow:\n"),
                ({"http_status":429},"")
            ]
            batch(["a","b"],d,c,100)
            self.assertEqual(c.get.call_count,2)
            self.assertEqual((Path(d)/"remaining.txt").read_text(),"a\nb\n")
