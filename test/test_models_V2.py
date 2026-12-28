import unittest, math
from datetime import datetime,timezone,timedelta
from core import update_odds
from markets import *
from model import *
from official_calls import parse_page

T=datetime(2026,12,29,12,tzinfo=timezone.utc)
def event(i,home,away,hs,as_,days=-5,status="finished",hh=0,ah=0):
    return {"id":str(i),"home_id":str(home),"away_id":str(away),"home":"Kuzey FK" if home==1 else f"Takım {home}","away":"Güney SK" if away==2 else f"Takım {away}","hs":hs,"as":as_,"hh":hh,"ah":ah,"date":(T+timedelta(days=days)).isoformat(),"status":status,"code":"T1","season":"2026/27","meta":{}}
class Markets(unittest.TestCase):
    def test_exact_published_primary(self):
        e=event(7,1,2,None,None,days=1,status="upcoming")
        html='<a href="/matches/7/"><span>20:00 Tue 29/12</span><span>Kuzey FK — Güney SK</span><span>Super Lig</span><b>Güney SK to win or draw</b><span>· +2 more</span><i>86% sure</i></a><a href="/predictions/?date=week&amp;page=2">Next →</a>'
        d,n,r,u=parse_page(html,{"7":e})
        self.assertEqual(d["7"]["key"],code("FT","dc","","DA"))
        self.assertEqual(d["7"]["prob"],86)
        self.assertEqual(d["7"]["additional_count"],2)
        self.assertIn("page=2",n)
    def test_unknown_not_substituted(self):
        e=event(7,1,2,None,None,1,"upcoming")
        d,n,r,u=parse_page('<a href="/matches/7/">Some Unknown Team to win or draw 89% sure</a>',{"7":e})
        self.assertEqual(d,{})
        self.assertEqual(u,1)
    def test_published_goals(self):
        e=event(7,1,2,2,0)
        d,*_=parse_page('<a href="/matches/7/">Kuzey FK — Güney SK 2-0 Super Lig Under 3.5 goals ✓ 80% confidence</a>',{"7":e})
        self.assertEqual(d["7"]["key"],code("FT","ou","3.5","U"))
        self.assertEqual(grade(e,d["7"]),"win")
    def test_result_btts_joint(self):
        a=candidate(code("FT","resultbtts","","H+Y"),20)
        self.assertEqual(grade(event(1,1,2,2,1),a),"win")
        self.assertEqual(grade(event(1,1,2,2,0),a),"loss")
    def test_half_and_void(self):
        a=candidate(code("HT","ou","1.5","O"),30)
        self.assertEqual(grade(event(1,1,2,3,1,hh=1,ah=1),a),"win")
        self.assertEqual(grade(event(1,1,2,3,1,hh=None,ah=None),a),"unknown")
        self.assertEqual(grade(event(1,1,2,None,None,status="cancelled"),a),"unknown")
    def test_live_color_is_not_final(self):
        self.assertEqual(grade(event(1,1,2,2,0,status="live"),candidate(code("FT","ou","1.5","O"),80)),"provisional")
        self.assertEqual(grade(event(1,1,2,2,0,status="live"),candidate(code("FT","1x2","","H"),80)),"pending")
    def test_market_probability(self):
        q={}
        for o,v in [("HOME",2),("DRAW",4),("AWAY",4)]:
            update_odds(q,[{"market":"1x2","period":"FT","outcome":o,"decimal_odds":v,"scope":"pre-match"}],T.isoformat())
        x=candidate(code("FT","1x2","","H"),51);attach_quotes([x],q)
        self.assertAlmostEqual(x["market_prob"],50)
        self.assertEqual(x["price"],2)
    def test_joint_matrix_and_half_sums(self):
        m=score_matrix(1.7,1.3);self.assertAlmostEqual(sum(m.values()),1)
        cs={x["key"]:x["prob"] for x in build_candidates(m,.45,.46)}
        for per in ("FT","HT","SH"):
            self.assertAlmostEqual(sum(cs[code(per,"1x2","",x)] for x in ("H","D","A")),100,places=3)
        self.assertAlmostEqual(sum(cs[code("FT","htft","",x+"+"+y)] for x in ("H","D","A") for y in ("H","D","A")),100,places=3)
        self.assertAlmostEqual(cs[code("FT","resultbtts","","H+Y")],100*sum(v for (h,a),v in m.items() if h>a and a>0),places=3)
    def test_pre_kickoff_and_no_future_result(self):
        events=[event(i,1,2,2,1,-i,hh=1,ah=0) for i in range(1,25)]
        fixture=event(99,1,2,None,None,1,"upcoming",None,None)
        later=event(98,1,2,15,0,2,"finished")
        a=fit_leagues(events,{},T);b=fit_leagues(events+[later],{},T)
        self.assertEqual(a,b)
        p=estimate(fixture,a["T1"],{},T)
        self.assertIsNotNone(p)
        self.assertEqual(p["version"],VERSION)
        self.assertEqual(p["main"]["group"],"core")
        self.assertIsNone(estimate({**fixture,"status":"finished"},a["T1"],{},T))
        self.assertIsNone(estimate(fixture,a["T1"],{},T+timedelta(days=2)))
        self.assertEqual(p["main"]["prob"],max(x["prob"] for x in p["markets"] if x["group"]=="core"))
    def test_independent_odds_no_effect_and_lock(self):
        events=[event(i,1,2,2,1,-i,hh=1,ah=0) for i in range(1,25)]
        fixture=event(99,1,2,None,None,1,"upcoming",None,None)
        state={"matches":{e["id"]:e for e in events+[fixture]},"odds":{},"details":{}}
        update_independent(state,T);first=state["own_picks"]["99"]
        state["odds"]["99"]={"x":{"market":"1x2","period":"FT","outcome":"HOME","decimal_odds":1.25,"scope":"pre-match"}}
        update_independent(state,T)
        self.assertEqual(first["main"]["key"],state["own_picks"]["99"]["main"]["key"])
        self.assertEqual(first["main"]["prob"],state["own_picks"]["99"]["main"]["prob"])
        last=state["own_picks"]["99"]
        state["matches"]["99"].update(status="finished",hs=9, **{"as":0})
        update_independent(state,T+timedelta(days=2))
        self.assertEqual(last,state["own_picks"]["99"])
if __name__=="__main__":unittest.main()
