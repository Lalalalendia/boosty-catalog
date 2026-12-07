import unittest
from offer_layout_pilot import classify_layout
class TestOfferLayout(unittest.TestCase):
    def test_candidate(self):
        r=classify_layout('<section><h2>Subscription levels</h2><div class="subscription-card"><h3>Basic</h3><span>$</span><span>5 per month</span></div><div class="subscription-card"><h3>Pro</h3><span>$15 per month</span></div></section>')
        self.assertEqual({(x["price_text"],x["candidate_heading"]) for x in r["price_contexts"]},{("$ 5 per month","Basic"),("$15 per month","Pro")})
    def test_hidden(self):
        r=classify_layout('<script>$50 per month</script><div hidden><h3>Hidden</h3>$99 per month</div><div aria-hidden="true">$80 per month</div><div>$3 per month</div>')
        self.assertEqual([x["price_text"] for x in r["price_contexts"]],["$3 per month"])
    def test_price_without_heading(self):
        r=classify_layout('<div>$3 per month</div>')
        self.assertIsNone(r["price_contexts"][0]["candidate_heading"])
