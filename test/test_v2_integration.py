"""Synthetic offline fixtures only. Never read a production state or token."""
import io
import json
import os
import tempfile
import textwrap
import unittest
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from test_models_V2 import event, T
from api import API, StopBudget
from core import update_odds
from forecast_archive import current, protect
from model import update_independent
from odds_snapshot import snapshot, RESULTS
from render import independent_html, selection_badge
from inventory import count
import sync

H = timedelta(hours=1)
BASE = dict(market="1x2",period="FT",scope="pre-match",is_live=False,
            outcome="HOME",decimal_odds=2)
ROOT = Path(__file__).resolve().parents[1]


def fixture():
    e = event(99,1,2,None,None,0,"upcoming",None,None)
    s = sync.fresh({})
    s["matches"] = {str(i):event(i,1,2,2,1,-i) for i in range(1,25)}
    s["matches"]["99"] = e
    s["leagues"]["T1"]="1"
    return s,e


class Archive(unittest.TestCase):
    def setUp(self):
        self.s,self.e = fixture()

    def tick(self, t):
        update_independent(self.s,t)
        return self.s["forecast_archive"]["99"]

    def test_morning_latest_and_lock(self):
        self.assertNotIn("first",self.tick(T-10*H))
        a=self.tick(T-9*H)
        first=deepcopy(a["first"])
        self.assertEqual(a["first_window"],"06")
        self.tick(T-H)
        self.tick(T-H)
        self.tick(T-2*H)
        self.assertEqual(len(a["history"]),3)
        self.assertEqual(first,a["first"])
        self.tick(T)
        self.assertEqual(a["locked"]["observed"],(T-H).isoformat())
        before=deepcopy(self.s)
        self.e.update(status="live",hs=2)
        self.tick(T+H)
        self.e.update(status="finished",hs=3,**{"as":1})
        self.tick(T+3*H)
        protect(before,self.s)
        self.assertEqual(before["forecast_archive"],self.s["forecast_archive"])
        self.assertIn("Kilitli",independent_html(self.s,self.e))
        self.assertEqual(count(self.s,self.e)["dc"],1)

    def test_late(self):
        a=self.tick(T-H)
        self.assertEqual(a["first_window"],"late")
        self.assertEqual(a["first"]["observed"],(T-H).isoformat())

    def test_no_backfill_and_naive(self):
        with self.assertRaises(ValueError):self.tick(T.replace(tzinfo=None))
        update_independent(self.s,T)
        self.assertNotIn("99",self.s["own_picks"])

    def test_legacy_no_manufactured_first(self):
        self.tick(T-3*H)
        del self.s["forecast_archive"]
        a=self.tick(T+H)
        self.assertTrue(a["history"][0]["legacy"])
        self.assertNotIn("first",a)
        self.assertEqual(a["locked"],self.s["own_picks"]["99"])

    def test_new_schedule_isolated(self):
        self.tick(T-H)
        self.tick(T)
        before=deepcopy(self.s)
        self.e["date"]=(T+24*H).isoformat()
        self.assertIsNone(current(self.s,self.e))
        a=self.tick(T+H)
        self.assertNotIn("locked",a)
        self.assertNotIn("first",a)
        self.assertEqual(a["previous"][0]["locked"],before["own_picks"]["99"])
        protect(before,self.s)

    def test_xg_metadata(self):
        self.s["details"]["1"]={"stats":{"stats":{"home":{"xg":{"actual":1.2,"estimated":False}}}}}
        p=self.tick(T-H)["latest"]
        self.assertEqual((p["training_cutoff"],p["league_n"],p["xg_n"],p["xg_used"]),
                         ((T-H).isoformat(),24,1,True))

    def test_grading_css(self):
        self.e.update(status="finished",hs=1,**{"as":0})
        for k,v in zip(RESULTS,["win","loss","loss"]):
            self.assertIn("pick "+v,selection_badge(self.e,dict(key=k,label=k)))

    def test_guard_rejects_loss(self):
        self.tick(T-H)
        self.tick(T)
        for k in ("locked","first","latest","history"):
            changed=deepcopy(self.s)
            changed["forecast_archive"]["99"][k]=None if k!="history" else []
            with self.assertRaises(ValueError):protect(self.s,changed)
        with self.assertRaises(ValueError):protect(self.s,{})


class Prices(unittest.TestCase):
    def setUp(self):
        self.s,self.e=fixture()
        self.q=self.s["odds"]["99"]={}

    def add(self, t, **kw):
        update_odds(self.q,[dict(BASE,**kw)],t.isoformat(),self.e)

    def test_async(self):
        for i,o in enumerate(("HOME","DRAW","AWAY")):
            self.add(T-(4-i)*H,outcome=o,decimal_odds=i+2)
        self.add(T-H,decimal_odds=5)
        self.assertEqual([snapshot(self.q,T)[k]["age_seconds"] for k in RESULTS],[3600,10800,7200])
        self.assertEqual(snapshot(self.q,T,T-2*H)[RESULTS[0]]["price"],2)
        update_independent(self.s,T-H)
        self.assertEqual(self.s["own_picks"]["99"]["prices_1x2"][RESULTS[0]]["price"],5)

    def test_guard_preserves_pre_history(self):
        self.add(T-H)
        before=deepcopy(self.s)
        self.add(T+H)
        protect(before,self.s)
        next(iter(self.q.values()))["pre_history"].clear()
        with self.assertRaises(ValueError):protect(before,self.s)

    def test_same_price_and_post(self):
        self.add(T-4*H)
        self.add(T-H)
        self.add(T-2*H,decimal_odds=5)
        self.add(T,decimal_odds=8)
        self.add(T+H,decimal_odds=9)
        p=snapshot(self.q,T)[RESULTS[0]]
        self.assertEqual((p["price"],p["age_seconds"]),(2,3600))

    def test_bad_data(self):
        for kw in [dict(is_live=True),dict(is_live=None),dict(period="unknown"),dict(period="HT"),
                   dict(scope="latest"),dict(decimal_odds=1),dict(decimal_odds=float("inf")),
                   dict(updated_at=T.isoformat()),dict(updated_at="bad")]:
            self.q.clear()
            self.add(T-H,**kw)
            self.assertFalse(snapshot(self.q,T))

    def test_live_early(self):
        self.e["status"]="live"
        self.add(T-H)
        self.assertFalse(snapshot(self.q,T))

    def test_legacy_preserved(self):
        update_odds(self.q,[BASE],(T-H).isoformat())
        self.add(T+H,decimal_odds=4)
        self.assertEqual(snapshot(self.q,T)[RESULTS[0]]["price"],2)

    def test_late_close(self):
        self.add(T-H)
        update_independent(self.s,T-H)
        update_independent(self.s,T)
        locked=deepcopy(current(self.s,self.e))
        self.e.update(status="finished",hs=2,**{"as":1})
        self.add(T+3*H,scope="latest",closing_decimal_odds=3,closing_at=T.isoformat())
        self.add(T+4*H,scope="latest")
        update_independent(self.s,T+5*H)
        self.assertEqual(current(self.s,self.e),locked)
        close=snapshot(self.q,T,mode="close")[RESULTS[0]]
        self.assertEqual(close["learned"],(T+3*H).isoformat())
        self.assertEqual(snapshot(self.q,T)[RESULTS[0]]["price"],2)
        self.assertEqual(count(self.s,self.e)["closing"],1)

    def test_invalid_close(self):
        for t in (None,(T+H).isoformat(),"bad"):
            self.add(T+2*H,scope="latest",closing_decimal_odds=3,closing_at=t)
            self.assertFalse(snapshot(self.q,T,mode="close"))
            self.q.clear()

    def test_experiment(self):
        try:from experiment import market
        except ModuleNotFoundError as exc:
            if exc.name not in ("numpy","scipy"):raise
            self.skipTest("optional experiment dependencies")
        for i,o in enumerate(("HOME","DRAW","AWAY")):
            self.add(T-(i+1)*H,outcome=o,decimal_odds=[2,4,4][i])
            self.add(T+H,outcome=o,scope="latest",closing_decimal_odds=3,closing_at=T.isoformat())
        ages={}
        d=market(self.q,T,ages)
        self.assertAlmostEqual(d["pre",0][0],.5)
        self.assertAlmostEqual(d["close",0][0],1/3)
        self.assertEqual(ages["pre",0][2],10800)


class Budgets(unittest.TestCase):
    def test_ttl(self):
        e=dict(status="upcoming")
        self.assertEqual([sync.odds_ttl(e,d) for d in (168,49,48,4,3,1)],[12,12,1.5,1.5,.5,.5])
        self.assertEqual(sync.odds_ttl(dict(status="live"),-1),.5)

    @patch("api.time.sleep")
    @patch("api.urllib.request.urlopen")
    @patch("sync.now",return_value=T)
    def test_pagination(self,clock,read,sleep):
        s,e=fixture()
        e.update(status="finished",date=(T-10*H).isoformat())
        s["matches"]={"99":e}
        api=API("fake",s)
        read.side_effect=lambda *a,**k:io.BytesIO(b'{"results":[],"next":"odds/"}')
        # Each book has its own cooldown. Both share five HTTP requests per run.
        for expected in (5,10,10):
            sync.priority_odds(s,api,e["season"])
            self.assertEqual((api.used,read.call_count,s["quota"]["used"],api.run_budget),
                             (expected,expected,expected,110))
            self.assertNotIn("99",s["odds"])

    @patch("api.time.sleep")
    @patch("api.urllib.request.urlopen",side_effect=TimeoutError)
    def test_retry_daily(self,read,sleep):
        s={}
        api=API("fake",s,daily_budget=2)
        with self.assertRaises(StopBudget):api.get("odds/")
        self.assertEqual((api.used,read.call_count),(2,2))


class Workflow(unittest.TestCase):
    def test_real_guard_synthetic_roundtrip(self):
        y=(ROOT/".github/workflows/update.yml").read_text()
        src=textwrap.dedent(y.split("<<'PYGUARD'\n")[1].split("PYGUARD\n")[0])
        g={"__name__":"guard_test"}
        exec(compile(src,"guard_test","exec"),g)
        s,e=fixture()
        update_independent(s,T-H)
        s.update(synced=(T-H).isoformat(),seasons={"T1":"1"})
        s["matches"]["nodate"] = dict(e,id="nodate",date=None)
        s["picks"]["nodate"] = dict(kind="observed",observed=(T-H).isoformat())
        # Keep production minima intact; fill with synthetic IDs.
        for k,n in g["minimum"].items():
            for i in range(n):
                eid="synthetic"+str(i)
                s[k][eid]={"id":eid}
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,dict(
                CACHE_PASS="test-only",GITHUB_EVENT_NAME="workflow_dispatch",
                GITHUB_OUTPUT=str(Path(tmp)/"out"))):
            for k in ("state","baseline","cache"):
                g[k]=Path(tmp)/k
            g["baseline"].write_text(json.dumps(s))
            update_independent(s,T)
            raw=json.dumps(s).encode()
            g["state"].write_bytes(raw)
            g["save"]()
            g["restore"]()
            self.assertEqual(raw,g["state"].read_bytes())
            packet=g["cache"].read_bytes()
            with self.assertRaises(ValueError):g["decode"](packet[:-1]+bytes([packet[-1]^1]))
            with patch.dict(os.environ,CACHE_PASS="another-test-key"):
                with self.assertRaises(ValueError):g["decode"](packet)


class OfflinePipeline(unittest.TestCase):
    def test_collect_reload_render(self):
        s,e=fixture()
        for m in s["matches"].values():
            m.update(league_name="Test",league_id="1",minute=None,period=None)
        s["league_signature"]=json.dumps([sync.CFG["leagues"],sync.CFG.get("league_ids",{})],
                                          sort_keys=True,ensure_ascii=True)
        s["seasons"]={"T1:2026/27":"1"}
        s["stamps"]={"leagues":T.isoformat(),"seasons:T1":T.isoformat()}
        api=API("synthetic",s,run_budget=12)

        def response(req,**kwargs):
            data=[dict(BASE,outcome=x) for x in ("HOME","DRAW","AWAY")] if "odds/" in req.full_url else []
            return io.BytesIO(json.dumps(data).encode())

        with (tempfile.TemporaryDirectory() as tmp,
              patch.object(sync,"STATE",Path(tmp)/"state.json"),
              patch("sync.update_public"),patch("api.time.sleep"),
              patch("api.urllib.request.urlopen",side_effect=response),
              patch("model.now",return_value=T-H),patch("sync.now",return_value=T-H)):
            try:
                sync.collect(s,api,False)
            except StopBudget:
                self.assertEqual(api.used,12)
            update_independent(s,T-H/2)
            sync.save(s)
            reloaded=json.loads(sync.STATE.read_text())
            update_independent(reloaded,T)
            protect(s,reloaded)
            self.assertEqual(len(current(reloaded,e)["prices_1x2"]),3)
            sync.build(reloaded,sync.CFG,Path(tmp)/"site")
            page=(Path(tmp)/"site/matches/99.html").read_text()
            for value in ("Kilitli","Ge\u00e7 kay\u0131t","Oran ya\u015f\u0131","Veri kesimi"):
                self.assertIn(value,page)

    def test_retry_only_for_missing(self):
        s,e=fixture()
        s["matches"]={"99":e}
        kick=T-72*H
        e.update(status="finished",date=kick.isoformat())
        api=API("synthetic",s)
        legacy="closing_retry:99:"+kick.isoformat()
        s["stamps"][legacy]=T.isoformat()

        def response(path,**kw):
            self.assertEqual(kw["is_live"],"false")
            self.assertEqual(kw["market"],"1x2")
            b=kw["bookmaker_slug"]
            return [dict(BASE,event_id=99,bookmaker_slug=b,outcome=x,
                         is_live=None if b=="consensus" else False,
                         closing_decimal_odds=3 if b=="consensus" else 4,
                         closing_at=e["date"]) for x in ("HOME","DRAW","AWAY")]

        with patch("sync.now",return_value=T),patch.object(api,"get",side_effect=response) as get:
            sync.priority_odds(s,api,e["season"])
            self.assertIn(legacy,s["stamps"])
            store=s["odds"]["99"]
            for b,v in (("consensus",3),("bet365",4)):
                quotes=snapshot(store,kick,mode="close",book=b)
                self.assertEqual([quotes[k]["price"] for k in RESULTS],[v]*3)
                self.assertFalse(snapshot(store,kick,book=b))
                self.assertFalse(snapshot(store,kick+H,mode="close",book=b))
            s["stamps"].clear()
            sync.priority_odds(s,api,e["season"])
            self.assertEqual(get.call_count,2)

    def test_close_invalid_and_cooldown(self):
        s,e=fixture()
        s["matches"]={"99":e}
        kick=T-9*H
        e.update(status="finished",date=kick.isoformat())
        api=API("synthetic",s)

        def response(path,**kw):
            b=kw["bookmaker_slug"]
            row=dict(BASE,event_id=99,bookmaker_slug=b,closing_decimal_odds=3,
                     closing_at=e["date"])
            missing=dict(row)
            del missing["is_live"]
            return [missing,dict(row,is_live=True),dict(row,event_id=100),
                    dict(row,closing_at=T.isoformat()),dict(row,period="HT"),
                    dict(row,bookmaker_slug="other"),dict(row,closing_decimal_odds=1),
                    dict(row,is_live=None if b=="bet365" else True)]

        with patch("sync.now") as clock,patch.object(api,"get",side_effect=response) as get:
            for minutes,calls in ((0,2),(59,2),(60,4),(120,6),(180,6)):
                clock.return_value=T+timedelta(minutes=minutes)
                sync.priority_odds(s,api,e["season"])
                self.assertEqual(get.call_count,calls)
                self.assertNotIn("99",s["odds"])

    def test_close_partial_page(self):
        s,e=fixture()
        s["matches"]={"99":e}
        e.update(status="finished",date=(T-9*H).isoformat())
        api=API("synthetic",s)
        def response(path,**kw):
            if not kw:
                return None
            row=dict(BASE,event_id=99,bookmaker_slug=kw["bookmaker_slug"],
                     closing_decimal_odds=3,closing_at=e["date"])
            return {"results":[row],"next":"odds/?event_id=99&is_live=false"}
        with patch("sync.now",return_value=T),patch.object(api,"get",side_effect=response):
            sync.priority_odds(s,api,e["season"])
            self.assertNotIn("99",s["odds"])

    def test_different_books_not_merged(self):
        rows=[dict(BASE,outcome=o,bookmaker_slug=b) for o,b in zip(("HOME","DRAW","AWAY"),("a","a","b"))]
        s,e=fixture()
        update_odds(s["odds"],rows,(T-H).isoformat(),e)
        self.assertEqual(len(snapshot(s["odds"],T,book="a")),2)
        self.assertFalse(snapshot(s["odds"],T))
