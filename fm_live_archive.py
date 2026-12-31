"""Signed Google bridge payloads. No network or secret access in this module."""
import math
import re
from datetime import datetime, timezone
from core import date

def real(n):
    return type(n) in (int, float) and math.isfinite(n)

def score(n):
    return type(n) is int and 0 <= n < 100

def valid(row, kind, kick, now):
    if not isinstance(row,list) or len(row)!=(12 if kind==17 else 7):return False
    at=row[0]
    if type(at) is not int or not kick < at <= min(now,kick+14400000):return False
    if kind==17:
        _,start,end,phase,half,m,h,a,home,away,mom,estimate=row
        if not (type(start) is type(end) is int and at<=start<=at+90000 and start<=end<=now):return False
        if phase not in ('HT','LIVE') or type(half) is not int or half not in (0,1,2):return False
        if not ((phase=='HT' and m is None) or type(m) is int and 0<=m<=150):return False
        for side in (home,away):
            if not isinstance(side,list) or len(side)!=8 or not any(v is not None for v in side[:7]):return False
            if not all(v is None or real(v) and 0<=v<=10000 for v in side[:7]):return False
            if side[7] is not None and type(side[7]) is not bool:return False
        if estimate is not None and type(estimate) is not bool:return False
        if not isinstance(mom,list) or len(mom)>6:return False
        for point in mom:
            if not (isinstance(point,list) and len(point)==2 and all(map(real,point))
                    and 0<=point[0]<=(45.5 if phase=='HT' else m)):return False
    else:
        _,m,h,a,hh,ah,prices=row
        if at<kick+45*60000 or not (m is None or type(m) is int and 45<=m<=150):return False
        if not score(h) or not score(a):return False
        if (hh,ah)!=(None,None) and not (score(hh) and score(ah) and hh<=h and ah<=a):return False
        if not isinstance(prices,dict) or not set(prices)<=set('HDAOUYN'):return False
        for data in prices.values():
            if not isinstance(data,list) or len(data)!=2:return False
            price,stamp=data
            if not (real(price) and 1<price<100000 and type(stamp) is int and
                    kick<stamp<=min(now,at+90000) and at-stamp<=300000):return False
    return score(h) and score(a)

def merge_live(state,payload,now):
    stats=dict(new17=0,new18=0,duplicate=0,conflict=0,rejected=0)
    for entry in payload.get('live',[]):
        try:
            kind,eid,kick,rows=entry
            if type(kind) is not int or kind not in (17,18) or not re.fullmatch('[1-9][0-9]*',eid):raise ValueError()
            event=state['matches'][eid]
            if type(kick) is not int or round(date(event['date']).timestamp()*1000)!=kick or not isinstance(rows,list):raise ValueError()
        except (KeyError,TypeError,ValueError,AttributeError):
            stats['rejected']+=1
            continue
        for row in rows:
            if not valid(row,kind,kick,now):
                stats['rejected']+=1
                continue
            store=state.setdefault('google_live_v1',{}).setdefault(f'{eid}:{kick}',{}).setdefault(str(kind),{})
            key=str(row[0])
            if key in store:
                stats['duplicate' if store[key]==row else 'conflict']+=1
            else:
                store[key]=row
                stats[f'new{kind}']+=1
    return stats

def replay(state,track):
    # Bind to the original kickoff. No score is written back into matches.
    store=state.get("google_live_v1",{})
    done=state.get("follow_replayed_v1",{})
    for group,streams in store.items():
        count=len(streams.get("18",{}))
        if not count or done.get(group)==count:continue
        eid,kick=group.split(':')
        event=state['matches'].get(eid)
        if not event or not date(event.get('date')) or round(date(event['date']).timestamp()*1000)!=int(kick):continue
        for _,row in sorted(streams.get('18',{}).items()):
            at,m,h,a,hh,ah,prices=row
            live={**event,'status':'live','period':'2H','hs':h,'as':a,'hh':hh,'ah':ah,'minute':m}
            track(state,live,datetime.fromtimestamp(at/1000,timezone.utc),prices)
        state.setdefault("follow_replayed_v1",{})[group]=count
