import unittest
from one_off_pilot import summarize_html
class OneOffTests(unittest.TestCase):
    def test_candidate(self):
        r=summarize_html('<div class="ProductCard"><h3>Knitting pattern</h3><span>$8</span><button>Buy</button></div>')
        self.assertEqual(r["candidate_count"],1)
        self.assertEqual(r["one_off_candidates"][0]["price_text"],"$8")
        self.assertEqual(r["one_off_candidates"][0]["public_title_candidate"],"Knitting pattern")
    def test_subscription(self):
        self.assertEqual(summarize_html('<div class="SubscriptionLevelsItem"><h3>Basic</h3>$5 per month<button>Buy</button></div>')["candidate_count"],0)
    def test_donation(self):
        self.assertEqual(summarize_html('<div class="DonationGoal"><h3>Support</h3>$10<button>Buy</button></div>')["candidate_count"],0)
    def test_hidden(self):
        self.assertEqual(summarize_html('<div hidden><h3>Hidden</h3>$10<button>Buy</button></div>')["candidate_count"],0)
    def test_ambiguous_prices(self):
        self.assertEqual(summarize_html('<div class="ProductCard">$8 $12<button>Buy</button></div>')["candidate_count"],0)
    def test_no_price(self):
        self.assertEqual(summarize_html('<div>Buy a pattern</div>')["candidate_count"],0)
