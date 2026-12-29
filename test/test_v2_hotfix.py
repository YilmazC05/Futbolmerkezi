"""Regression coverage for blank periods, bounded storage and schedule edits."""
from copy import deepcopy
from datetime import timedelta
import json
import unittest

from core import update_odds
from forecast_archive import append, current, protect, reconcile
from inventory import count
from model import update_independent
from odds_snapshot import MAX_CHANGES, RESULTS, snapshot
from render import board_prices, odds_html, independent_html
from sync import odds_diagnostics
from test_v2_integration import BASE, fixture, T, H

M = timedelta(minutes=1)


class Odds(unittest.TestCase):
    def setUp(self):
        self.s, self.e = fixture()
        self.rows = self.s["odds"]["99"] = {}

    def add(self, at, **values):
        update_odds(self.rows, [dict(BASE, period=None) | values], at.isoformat(), self.e)

    def test_real_path_blank(self):
        for i, (o, period) in enumerate(zip(("HOME","DRAW","AWAY"),(None,"","  "))):
            self.add(T-(i+1)*H, period=period, outcome=o, decimal_odds=2+i)
        self.assertEqual(board_prices(self.e,self.rows),dict(H=2,D=3,A=4))
        html=odds_html(self.e,None,self.rows)
        self.assertIn("Tam maÃ§",html)
        self.assertNotIn("DiÄer periyot",html)
        update_independent(self.s,T-H)
        self.assertIn("Oran yaÅÄ±",independent_html(self.s,self.e))
        self.e.update(status="finished",hs=2,**{"as":0})
        self.assertEqual(count(self.s,self.e)["1X2"],1)

    def test_missing_and_explicit_unknown(self):
        r=dict(BASE,last_observed_at=(T-H).isoformat())
        del r["period"]
        self.assertIn(RESULTS[0],snapshot({"r":r},T))
        for period in ("HT","SH","extra-time","n/a",False,"0"):
            self.assertFalse(snapshot({"r":dict(r,period=period)},T))

    def test_strict_live(self):
        for flag in (True,None,0,"false","False","0"):
            self.rows.clear()
            self.add(T-H,is_live=flag,closing_at=(T-2*H).isoformat(),closing_decimal_odds=2)
            self.assertFalse(snapshot(self.rows,T))
            self.assertFalse(snapshot(self.rows,T,mode="close"))

    def test_closing_only(self):
        self.add(T+H,scope="latest",closing_at=T.isoformat(),closing_decimal_odds=3)
        self.assertFalse(snapshot(self.rows,T))
        self.assertEqual(snapshot(self.rows,T,mode="close")[RESULTS[0]]["price"],3)

    def test_repeat_30(self):
        for i in range(30):
            self.add(T-(30-i)*M)
        self.assertEqual(len(next(iter(self.rows.values()))["pre_history"]),1)
        self.add(T+H,decimal_odds=9)
        self.assertEqual(snapshot(self.rows,T)[RESULTS[0]]["age_seconds"],60)

    def test_limit_100_changes(self):
        for i in range(100):
            self.add(T-(100-i)*M,decimal_odds=i+2)
            if i==35: before=deepcopy(self.s)
        protect(before,self.s)
        self.assertEqual(len(next(iter(self.rows.values()))["pre_history"]),MAX_CHANGES)
        self.assertEqual(snapshot(self.rows,T)[RESULTS[0]]["price"],101)

    def test_existing_prefix(self):
        self.add(T-H)
        r=next(iter(self.rows.values()))
        r["pre_history"]*=45
        before=deepcopy(self.s)
        self.add(T-M,decimal_odds=8)
        protect(before,self.s)
        self.assertEqual(len(next(iter(self.rows.values()))["pre_history"]),45)
        self.assertEqual(snapshot(self.rows,T)[RESULTS[0]]["price"],8)

    def test_other_markets_latest_only(self):
        for i in range(10):
            self.add(T-(10-i)*M,market="over_under",line=1.5,outcome="OVER",decimal_odds=i+2)
        self.assertNotIn("pre_history",next(iter(self.rows.values())))
        self.assertEqual(snapshot(self.rows,T)["FT|ou|1.5|O"]["price"],11)

    def test_other_comparisons(self):
        self.add(T-H,market="btts",outcome="YES")
        self.add(T-H,market="over_under",outcome="UNDER",line=2.5)
        self.assertEqual(sum(len(r["pre_history"]) for r in self.rows.values()),2)

    def test_diagnostics(self):
        self.add(T-H)
        self.add(T-H,outcome="AWAY",is_live=None)
        self.add(T-H,outcome="DRAW",period="unknown")
        d=odds_diagnostics(self.s,T-M)
        for k in ("fixtures","live_null","period_rejected","fixtures_with_1_prices"):
            self.assertEqual(d[k],1)
        self.assertEqual(d["period_blank"],2)
        self.assertNotIn("HOME",str(d))

    def test_live_and_future(self):
        self.add(T-H,updated_at=T.isoformat())
        self.assertFalse(snapshot(self.rows,T))
        self.e["status"]="live"
        self.add(T-M)
        self.assertFalse(snapshot(self.rows,T))


class Forecast(unittest.TestCase):
    def setUp(self):
        self.s,self.e=fixture()
        update_independent(self.s,T-3*H)
        self.a=self.s["forecast_archive"]["99"]

    def test_96_unchanged_and_lock(self):
        before=deepcopy(self.s)
        for i in range(1,96):
            p=deepcopy(self.a["latest"])
            p["observed"]=p["training_cutoff"]=(T-3*H+i*M).isoformat()
            self.assertTrue(append(self.a,p))
            self.s["own_picks"]["99"]=p
        self.assertEqual(len(self.a["history"]),1)
        reconcile(self.s,self.e,T)
        protect(before,json.loads(json.dumps(self.s)))
        self.assertEqual(self.a["locked"]["observed"],p["observed"])
        self.assertEqual(self.a["first"]["observed"],(T-3*H).isoformat())

    def test_first_at_06_even_unchanged(self):
        a=dict(kickoff=self.e["date"],history=[])
        for hour in (10,9,8):
            p=dict(self.a["latest"],observed=(T-hour*H).isoformat())
            append(a,p)
        self.assertEqual(len(a["history"]),2)
        self.assertEqual(a["first"]["observed"],(T-9*H).isoformat())

    def test_changed_price(self):
        p=deepcopy(self.a["latest"])
        p["observed"]=(T-H).isoformat()
        p["main"]["price"]=5
        append(self.a,p)
        self.assertEqual(len(self.a["history"]),2)

    def test_5_minute_change(self):
        reconcile(self.s,self.e,T)
        before=deepcopy(self.s)
        self.e.update(status="finished",date=(T+5*M).isoformat(),hs=1,**{"as":1})
        update_independent(self.s,T+3*H)
        protect(before,self.s)
        self.assertEqual(current(self.s,self.e),before["own_picks"]["99"])
        self.assertEqual(count(self.s,self.e)["dc"],1)

    def test_early_start_no_leak(self):
        update_independent(self.s,T-M)
        self.e.update(status="finished",date=(T-5*M).isoformat(),hs=1,**{"as":1})
        update_independent(self.s,T+3*H)
        self.assertIsNone(current(self.s,self.e))
        self.assertEqual(count(self.s,self.e)["dc"],0)

    def test_absent_date_preserves_archive(self):
        before=deepcopy(self.s)
        self.e["date"]=None
        update_independent(self.s,T+H)
        protect(before,self.s)
        self.assertIsNone(current(self.s,self.e))
        self.assertEqual(before["forecast_archive"],self.s["forecast_archive"])

    def test_guard_rejects_mutation_without_revision(self):
        before=deepcopy(self.s)
        self.a["latest"]["main"]["prob"]=3
        self.a["latest"]["observed"]=(T-H).isoformat()
        self.s["own_picks"]["99"]=deepcopy(self.a["latest"])
        with self.assertRaises(ValueError):protect(before,self.s)

    def test_unchanged_quote_fresh_clock(self):
        p=deepcopy(self.a["latest"])
        p["prices_1x2"]={RESULTS[0]:dict(at=(T-2*H).isoformat(),price=2,age_seconds=60)}
        p["observed"]=(T-2*H+M).isoformat()
        append(self.a,p)
        self.s["own_picks"]["99"]=deepcopy(p)
        before=deepcopy(self.s)
        p["prices_1x2"][RESULTS[0]].update(at=(T-H).isoformat(),age_seconds=120)
        p["observed"]=(T-H+2*M).isoformat()
        append(self.a,p)
        self.s["own_picks"]["99"]=p
        self.assertEqual(len(self.a["history"]),2)
        protect(before,self.s)

    def test_new_upcoming_schedule_does_not_reuse(self):
        before=deepcopy(self.s)
        self.e["date"]=(T+5*M).isoformat()
        update_independent(self.s,T-H)
        protect(before,self.s)
        a=self.s["forecast_archive"]["99"]
        self.assertEqual(len(a["previous"]),1)
        self.assertNotEqual(a["first"]["kickoff"],a["previous"][0]["first"]["kickoff"])
