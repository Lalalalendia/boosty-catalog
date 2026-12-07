import unittest
from offer_enrich import extract_tiers

ROOT='SubscriptionLevelsItem-scss--module_root_test'
TITLE='SubscriptionLevelsItem-scss--module_title_test'
def card(title,content):
    return '<div class="'+ROOT+'"><div class="'+TITLE+'">'+title+'</div>'+content+'</div>'
class TestEnrich(unittest.TestCase):
    def test_exact_card(self):
        r=extract_tiers('<h2>Subscription levels 1</h2>'+card('Basic','<span>$</span><span>5 per month</span><p>early access and PSD files</p>'))
        self.assertEqual(r["complete_tier_count"],1)
        t=r["tiers"][0]
        self.assertEqual(t["name"],"Basic")
        self.assertEqual(t["monthly_price_text"],["$ 5 per month"])
        self.assertEqual(set(t["benefit_signals"]),{"early_access","digital_assets"})
    def test_ignore_teaser(self):
        r=extract_tiers('<div class="PostSubscriptionBlockBase"><h3>Paid post</h3>$8 per month</div>')
        self.assertEqual(r["card_count"],0)
    def test_no_generic_title(self):
        r=extract_tiers(card("Subscription levels 1","<p>$3 per month</p>"))
        self.assertIsNone(r["tiers"][0]["name"])
        self.assertEqual(r["complete_tier_count"],0)
    def test_multiple_prices(self):
        r=extract_tiers(card("Gold","<p>$10 per month</p><p>$8 per month</p>"))
        self.assertEqual(r["tiers"][0]["monthly_price_text"],["$10 per month","$8 per month"])
    def test_hidden_not_collected(self):
        r=extract_tiers('<div hidden>'+card("hidden","$50 per month")+'</div>'+card("Visible","$2 per month"))
        self.assertEqual([x["name"] for x in r["tiers"]],["Visible"])
    def test_distinct_cards(self):
        r=extract_tiers(card("A","$1 per month")+card("B","$1 per month"))
        self.assertEqual(r["complete_tier_count"],2)
