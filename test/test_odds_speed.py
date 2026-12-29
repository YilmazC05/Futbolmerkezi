"""Offline transport, evidence and public HTML regression tests."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import render
import sync
from api import API
from forecast_archive import protect
from odds_snapshot import snapshot, RESULTS
from test_v2_integration import BASE, T, H, fixture

ROW = dict(BASE, period="", is_live=None)


class Transport(unittest.TestCase):
    def setUp(self):
        self.s, self.e = fixture()
        self.api = API("offline", self.s)
        self.api.raw_flags = Counter()

    def fetch(self, *responses, at=T-H, retry=False):
        with patch.object(self.api, "get", side_effect=responses) as get, patch("sync.now", return_value=at):
            sync.fetch_odds(self.s,self.api,self.e,0,retry=retry)
            self.assertEqual(get.call_count, len(responses))
            if not retry and self.e["status"] == "upcoming":
                self.assertEqual(get.call_args_list[0].kwargs["is_live"], "false")
        return self.s["odds"]["99"]

    def test_full_board_and_age(self):
        away = dict(ROW, outcome="AWAY", decimal_odds=4)
        del away["is_live"]
        rows = self.fetch([ROW, dict(ROW,outcome="DRAW",decimal_odds=3), away])
        self.assertEqual(self.api.raw_flags, {"absent":1,"null":2})
        self.assertEqual(render.board_prices(self.e,rows),dict(H=2,D=3,A=4))
        self.assertEqual(sync.odds_diagnostics(self.s,T-H)["filtered_prices"],3)
        self.assertEqual(snapshot(rows,T)[RESULTS[0]]["age_seconds"],3600)
        self.assertTrue(all(r["is_live"] is None for r in rows.values()))
        sync.update_independent(self.s,T-H)
        self.assertIn("Oran yaşı",render.independent_html(self.s,self.e))

    def test_page_requires_filter_and_event(self):
        for query in ("cursor=x","is_live=true&event_id=99","is_live=false&event_id=98",
                      "is_live=false&event_id=99&is_live=true","is_live=false&event_id=99"):
            self.setUp()
            rows = self.fetch({"results":[ROW],"next":"odds/?"+query},
                              [dict(ROW,outcome="DRAW",_filtered_nonlive=True)])
            self.assertEqual(len(snapshot(rows,T)),2 if query=="is_live=false&event_id=99" else 1)

    def test_no_legacy_promotion(self):
        store = self.s["odds"]["99"] = {}
        sync.update_odds(store,[dict(ROW,decimal_odds=9,_filtered_nonlive=True)],(T-2*H).isoformat(),self.e)
        self.assertFalse(snapshot(store,T))
        self.fetch([ROW])
        self.assertFalse(snapshot(store,T,T-2*H))
        self.assertEqual(len(next(iter(store.values()))["pre_history"]),1)

    def test_bad_flags_period_and_time(self):
        bad = [dict(is_live=v) for v in (True,0,"false","0")]
        bad += [dict(updated_at=v) for v in (T.isoformat(),"bad",0,False)]
        bad += [dict(period="HT"),dict(decimal_odds=1),dict(bookmaker_slug="another")]
        for kw in bad:
            self.setUp()
            self.assertFalse(snapshot(self.fetch([ROW|kw]),T),kw)

    def test_live_finished_and_at_kickoff(self):
        for status,at in (("live",T-H),("finished",T-H),("upcoming",T),("upcoming",T+H)):
            self.setUp()
            self.e["status"]=status
            self.assertFalse(snapshot(self.fetch([ROW],at=at),T))

    def test_after_game_preserves_point_without_creating_close(self):
        self.fetch([ROW],at=T-2*H)
        rows=self.fetch([ROW])
        before=deepcopy(self.s)
        self.e["status"]="finished"
        self.fetch([dict(ROW,decimal_odds=4,closing_at=T.isoformat(),closing_decimal_odds=4)],at=T+H)
        protect(before,self.s)
        self.assertFalse(snapshot(rows,T,mode="close"))
        self.assertEqual(snapshot(rows,T)[RESULTS[0]]["price"],2)
        self.assertEqual(len(next(iter(rows.values()))["pre_history"]),1)
        self.assertFalse(snapshot(rows,T+H))


class Pages(unittest.TestCase):
    def setUp(self):
        self.s,self.e=fixture()
        for i,e in enumerate(self.s["matches"].values()):
            e.update(league_name="Test",minute=None)
            if i%3==0:
                e.update(home_id="3",date=(T-12*H).isoformat())
        self.cfg={"seasons":["2026/27"],"leagues":[["T1","TR","TR","Test",[]]]}
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest=Path(tmp.name)/"site"
        self.cache=Path(tmp.name)/"cache"

    def run_build(self,cache=True):
        render.build(self.s,self.cfg,self.dest,cache_dir=self.cache if cache else None)
        return {p.name:p.read_bytes() for p in (self.dest/"matches").glob("*.html")}

    def test_ranks_same_kickoff(self):
        rows=list(self.s["matches"].values())
        ranks=render.prior_ranks(rows)
        for e in rows:
            for tid,rank in ranks[e["id"]].items():
                self.assertEqual(rank,render.rank_calc(rows,e,tid))

    def test_warm_refresh_corruption_and_updated_score(self):
        first=self.run_build()
        with patch.object(render,"detail_page",wraps=render.detail_page) as generate:
            self.assertEqual(first,self.run_build())
            self.assertEqual(generate.call_count,1)
        next(self.cache.iterdir()).write_bytes(b"damaged")
        self.assertEqual(first,self.run_build())
        self.s["matches"]["1"]["hs"]=7
        changed=self.run_build()
        self.assertNotEqual(first,changed)
        self.assertEqual(changed,self.run_build(False))
        self.s["details"]["2"]={"metadata":{"name":"new"}}
        self.s["standings"]["T1:2026/27"]=[{"team":"Updated"}]
        self.s["synced"]=T.isoformat()
        self.assertEqual(self.run_build(),self.run_build(False))
