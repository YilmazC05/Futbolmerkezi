import unittest, json
from datetime import timedelta
import render
from core import now

class FM18(unittest.TestCase):
    def setUp(self):
        self.t=now()
        kick=(self.t-timedelta(minutes=71)).isoformat()
        self.e=dict(id="12",date=kick,home="Ev",away="Dep",status="live",period="2H",minute=56,hs=0,hh=0,ah=0,**{"as":0})
        self.p=dict(kind="observed",observed=(self.t-timedelta(minutes=80)).isoformat(),kickoff=kick,
            markets=[dict(key=k,prob=v) for k,v in [("FT|teamh|0.5|O",70),("FT|teama|0.5|O",69.99),
            ("FT|ou|2.5|O",60),("FT|ou|3.5|O",59.99),("SH|btts||Y",81)]])
        self.s={"matches":{"12":self.e},"own_picks":{"12":self.p},"hyb_archive":{"12":{"locked":self.p,"kickoff":kick}}}
    def collect(self):
        render.track_second(self.s,self.e,self.t)
        return list(next(iter(self.s["follow_v1"].values())).values())
    def test_limits_and_grouping(self):
        html=render.second_half_page(self.s,[self.e])
        self.assertEqual(html.count('class="fm18-box"'),2)
        self.assertEqual(html.count('%70.00'),2)
        self.assertNotIn('69.99',html)
        self.assertEqual(len(self.collect()),8)
        self.assertEqual(len(self.collect()),8)
    def test_main_extra(self):
        self.s['picks']={'12':dict(self.p,btts={'prob_yes':70},totals={'prob_over_15':60})}
        self.assertEqual(len(render.waiting_options(self.s,self.e)),5)
        self.assertEqual(len(self.collect()),10)
    def test_first_score_and_settlement(self):
        self.collect()
        self.e.update(hs=1,minute=64)
        self.t+=timedelta(minutes=8)
        entry=next(r for r in self.collect() if r['prob']==70)
        self.assertEqual(entry['first'][1:],[56,0,0])
        self.assertEqual(entry['hit'][1:],[64,1,0])
        self.assertEqual(len(render.waiting_options(self.s,self.e)),2)
        self.e.update(status='finished')
        report=render.follow_report(json.loads(json.dumps(self.s)))
        self.assertIn('%100.0',report)
        self.assertIn('%0.0',report)
    def test_missing_half(self):
        self.e.pop('hh')
        self.assertEqual(len(self.collect()),6)
        self.assertEqual(len(render.waiting_options(self.s,self.e)),2)
    def test_timing(self):
        self.e.update(period='1H')
        render.track_second(self.s,self.e,self.t)
        self.assertNotIn('follow_v1',self.s)
        self.e.update(period='2H')
        self.p['observed']=self.e['date']
        self.assertFalse(render.waiting_options(self.s,self.e))
    def test_live_price(self):
        q=dict(market='over_under_25',period='FT',outcome='over',decimal_odds=2.6,
               is_live=True,bookmaker_slug='consensus',updated_at=self.t.isoformat(),last_observed_at=self.t.isoformat())
        self.s['odds']={'12':{'q':q}}
        self.assertEqual([r['price'] for r in self.collect() if r['prob']==60],[2.6,2.6])
        self.s.pop('follow_v1')
        q['is_live']=False
        self.assertTrue(all(r['price'] is None for r in self.collect()))
    def test_signed_payload_replay(self):
        from fm_live_archive import merge_live,replay
        at=int(self.t.timestamp()*1000)
        kick=round(render.date(self.e['date']).timestamp()*1000)
        side=[0.2,4,1,None,None,53,None,False]
        stat=[at,at+1,at+2,"LIVE",2,56,0,0,side,side,[[55,7]],False]
        first=[at-300000,51,0,0,0,0,{"O":[1.9,at-300100]}]
        last=[at,56,1,0,0,0,{}]
        payload={'live':[[17,'12',kick,[stat]],[18,'12',kick,[last,first]]]}
        s=self.s
        self.collect()
        self.e.update(status="finished",hs=3)
        self.assertEqual(merge_live(s,payload,at+3)['new18'],2)
        self.assertEqual(merge_live(s,payload,at+3)['duplicate'],3)
        replay(s,render.track_second)
        before=json.dumps(s,sort_keys=True)
        replay(s,render.track_second)
        self.assertEqual(json.dumps(s,sort_keys=True),before)
        self.assertEqual(self.e['hs'],3)
        rows=list(next(iter(s["follow_v1"].values())).values())
        self.assertEqual(next(r for r in rows if r['prob']==70)['hit'][1],56)
        self.assertEqual(next(r for r in rows if r['prob']==60)['price'],1.9)
        self.assertTrue(all(r['first'][1]==51 for r in rows))
        changed=[at,56,2,0,0,0,{}]
        self.assertEqual(merge_live(s,{'live':[[18,'12',kick,[changed]]]},at)['conflict'],1)
        self.assertEqual(json.dumps(s,sort_keys=True),before)

    def test_invalid_live(self):
        from fm_live_archive import merge_live
        t=int(self.t.timestamp()*1000)
        kick=round(render.date(self.e['date']).timestamp()*1000)
        row=[t,56,0,0,None,None,{}]
        bad=[row[:1]+[44]+row[2:],[t+1]+row[1:],row[:-1]+[{'H':[1,t]}],row[:4]+[1,0,{}],[],None]
        data={'live':[[18,'12',kick,bad],[18,'12',kick+1,[row]],[18,'13',kick,[row]]]}
        self.assertEqual(merge_live(self.s,data,t)['rejected'],8)
        self.assertNotIn('google_live_v1',self.s)
