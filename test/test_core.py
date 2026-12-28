import unittest
from datetime import datetime, timezone
from core import *

def e(id="1",dt="2026-12-29T18:00:00Z",status="finished",hs=2,as_=1):
    return {"id":id,"date":dt,"status":status,"home":"A","away":"B","home_id":"10","away_id":"20","hs":hs,"as":as_,"hh":1,"ah":0,"code":"T1","season":"2026/27"}
p={"event":{"id":1},"updated_at":"2026-12-29T12:00:00Z","markets":{"match_result":{"prob_home":60,"prob_draw":25,"prob_away":15,"predicted":"H"}},"model":{"version":"dc-blend-v1"}}
class Test(unittest.TestCase):
    def test_selection_and_lock(self):
        state={"picks":{}}
        update_pick(state,e(status="upcoming"),p,datetime(2026,12,29,13,tzinfo=timezone.utc))
        self.assertEqual(state["picks"]["1"]["kind"],"observed")
        self.assertEqual(verdict(e(),state["picks"]["1"]),"win")
        p2={**p,"updated_at":"2026-12-29T20:00:00Z","markets":{"match_result":{"prob_home":15,"prob_draw":25,"prob_away":60,"predicted":"A"}}}
        update_pick(state,e(),p2,datetime(2026,12,29,21,tzinfo=timezone.utc))
        self.assertEqual(state["picks"]["1"]["pick"],"H")
    def test_archive(self):
        s={"picks":{}}
        update_pick(s,e(),p,datetime(2026,12,30,1,tzinfo=timezone.utc))
        self.assertEqual(s["picks"]["1"]["kind"],"provider_archive")
        self.assertEqual(verdict(e(hs=0,as_=1),s["picks"]["1"]),"loss")
    def test_unverified(self):
        s={"picks":{}}
        update_pick(s,e(),{**p,"updated_at":"2026-12-29T20:00:00Z"},datetime(2026,12,30,1,tzinfo=timezone.utc))
        self.assertEqual(verdict(e(),s["picks"]["1"]),"unknown")
    def test_form_cutoff_and_null(self):
        fixture=e(status="upcoming",hs=None,as_=None)
        rows=[e("2","2026-12-28T13:00:00Z"),e("3","2026-12-30T13:00:00Z"),e("4","2026-12-27T13:00:00Z",hs=None,as_=None)]
        prev=previous(rows,fixture,"10")
        self.assertEqual([x["id"] for x in prev],["2"])
        self.assertEqual(averages(prev,"10")["gf"],2)
    def test_odds_changes(self):
        o={}; row={"market":"1x2","outcome":"HOME","period":"FT","decimal_odds":1.8,"closing_decimal_odds":1.9}
        update_odds(o,[row],"2026-12-28T12:00:00Z")
        update_odds(o,[row],"2026-12-28T13:00:00Z")
        update_odds(o,[{**row,"decimal_odds":1.7}],"2026-12-29T13:00:00Z")
        self.assertEqual(len(next(iter(o.values()))["history"]),2)
        self.assertEqual(offered_price(o,"H",True),1.9)
    def test_invalid_probs(self):
        self.assertIsNone(forecast({"markets":{"match_result":{"prob_home":.7,"prob_draw":.2,"prob_away":.1}}}))
    def test_league_disambiguation(self):
        c={"leagues":[["D1","Almanya","Germany","Bundesliga",["Bundesliga"]]],"league_ids":{}}
        data=[{"id":42,"country":"Germany","name":"Bundesliga","is_women":False},{"id":43,"country":"Austria","name":"Bundesliga","is_women":False}]
        self.assertEqual(matches_mapping(c,data)[0],{"D1":"42"})
    def test_no_null_score_as_draw(self):
        self.assertIsNone(outcome(e(hs=None,as_=None)))
if __name__=="__main__":unittest.main()
