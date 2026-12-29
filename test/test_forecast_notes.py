import unittest
from render import forecast_note, odds_html

class ForecastNotes(unittest.TestCase):
    def test_limits_and_direction(self):
        for diff, tone in [(0,'neutral'),(2.99,'neutral'),(3,'mild'),(5.99,'mild'),(6,'medium'),(10,'medium'),(10.01,'large')]:
            for sign in (-1,1):
                note = forecast_note(dict(prob=50+sign*diff,market_prob=50))
                self.assertIn('fm-'+tone, note)
                if diff:
                    self.assertIn('yüksek' if sign>0 else 'düşük', note)

    def test_no_market(self):
        for v in (None, -1, 101, float('nan'), 'abc'):
            self.assertEqual(forecast_note(dict(prob=56,market_prob=v)), '')

    def test_history(self):
        for out, gap in [('U','9,30'), ('O','7,38')]:
            x = dict(key='FT|ou|2.5|'+out)
            self.assertIn(gap,forecast_note(x,'FM-DC-PROTOTYPE-2.0'))
            self.assertEqual(forecast_note(x), '')
            self.assertEqual(forecast_note(x,'new'), '')

    def test_close_separate(self):
        r=dict(market='1x2',period='FT',outcome='HOME',decimal_odds=1.89,is_live=False)
        def show(): return odds_html({},None,{'1':r})
        self.assertEqual(show().count('1.89'),1)
        r.update(closing_decimal_odds=2.16,closing_at='2026-12-29T14:25:00Z')
        self.assertIn('2.16',show())
        r.update(is_live=True)
        self.assertNotIn('2.16',show())
