"""Read-only reliability tests. Only aggregated results leave the runner."""
from experiment import train,predict,KEYS,PARTS,fresh,best
from backtest import valid
from model import estimate
from markets import condition
from core import TZ,date
from collections import Counter,defaultdict
from datetime import datetime,time,timedelta
import numpy as np
from scipy.optimize import minimize, minimize_scalar
from scipy.special import logit,expit
from scipy.optimize import isotonic_regression

def normal(p):
    a=np.clip(p,1e-6,1.)
    for g in PARTS:a[:,g]/=a[:,g].sum(axis=1)[:,None]
    return a

def power(p,y,prior=0):
    def loss(v):
        return -(y*np.log(normal(p**v))).sum()+prior*(v-1)**2
    return minimize_scalar(loss,bounds=(.2,2.),method='bounded').x

def methods(x,y,q,code,where):
    yield 'raw',q
    yield 'temp',normal(q**power(x,y))
    a=logit(x)
    def loss(t):
        z=t[0]*a+t[1]
        return (np.logaddexp(0,z)-y*z).sum()
    r=minimize(loss,[1.,0.],bounds=[(.1,3.),(-3.,3.)])
    if not r.success:raise RuntimeError('Platt')
    yield 'platt',normal(expit(r.x[0]*logit(q)+r.x[1]))
    u,inv,w=np.unique(x.ravel(),return_inverse=True,return_counts=True)
    z=isotonic_regression(np.bincount(inv,weights=y.ravel())/w,weights=w).x
    yield 'iso',normal(np.interp(q,u,z))
    markets=q.copy()
    for g in PARTS:
        def fun(v):
            f=x[:,g]**v
            return -(y[:,g]*np.log(f/f.sum(axis=1)[:,None])).sum()
        markets[:,g]**=minimize_scalar(fun,bounds=(.2,2.),method='bounded').x
    yield 'market',normal(markets)
    leagues=q.copy();combined=markets.copy()
    for c in set(where):
        take=code==c
        if sum(take)<60:continue
        leagues[where==c]**=power(x[take],y[take],50)
        for g in PARTS:
            def fun(v):
                f=x[take][:,g]**v
                return -(y[take][:,g]*np.log(f/f.sum(axis=1)[:,None])).sum()+50*(v-1)**2
            v=minimize_scalar(fun,bounds=(.2,2.),method='bounded').x
            ix=np.ix_(where==c,g)
            combined[ix]=np.sqrt(markets[ix]*q[ix]**v)
    yield 'league',normal(leagues)
    yield 'mix',normal(combined)

def measure(tag,records):
    start=min(t for t,s,*_ in records if s=='2026/27')
    tr=[r for r in records if r[1]=='2025/26' and r[0]<start-timedelta(days=1)]
    te=[r for r in records if r[1]=='2026/27']
    def arrays(data):
        return np.array([r[2] for r in data]),np.clip(np.array([r[3] for r in data]),1e-6,1-1e-6),np.array([r[4] for r in data])
    code,x,y=arrays(tr);where,q,actual=arrays(te)
    print('SIZE',tag,len(tr),len(te))
    for name,p in methods(x,y,q.copy(),code,where):
        assert all(np.allclose(p[:,g].sum(axis=1),1) for g in PARTS)
        b=np.array([best(v) for v in p]);i=np.arange(len(te))
        hit=actual[i,b];conf=p[i,b]
        ll=-(np.log(p)*actual).sum(axis=1)/3
        bs=((p-actual)**2).sum(axis=1)/3
        if name=='raw':base=ll
        delta=ll-base
        days=defaultdict(float)
        for r,d in zip(te,delta):days[r[0]]+=d-delta.mean()
        se=np.linalg.norm(list(days.values()))/len(te)
        ece=sum(abs((conf-hit)[(conf*10).astype(int)==j].sum()) for j in range(11))/len(te)
        print('TEST',tag,name,len(te),int(hit.sum()),*[round(float(v),7) for v in (conf.mean(),ll.mean(),bs.mean(),ece,se)])
        for j in range(7):
            mask=b==j
            print('SUB',tag,name,j,int(mask.sum()),int(hit[mask].sum()),round(float(conf[mask].sum()),5))

def emit(s,cfg):
    days=defaultdict(list);counts=Counter();history=defaultdict(list);acc=defaultdict(Counter)
    codes={r[0] for r in cfg['leagues']}
    def ident(e):return e['code'],date(e['date']),e['home_id'],e['away_id']
    for e in s['matches'].values():
        if valid(e) and e['code'] in codes and e['season'] in cfg['seasons']:
            days[date(e['date']).astimezone(TZ).date()].append(e)
            counts[ident(e)]+=1
    samples=defaultdict(list)
    for day,events in sorted(days.items()):
        cut=datetime.combine(day,time.min,TZ)-timedelta(microseconds=1)
        fits={};batch=[]
        for e in events:
            if counts[ident(e)]!=1 or e['season']=='2024/25':continue
            c=e['code']
            if c not in fits:fits[c]=train([v for v in history[c] if date(v['date'])<=cut-timedelta(hours=24)],cut)
            f=fits[c]
            if not f:continue
            neutral=bool((e.get('meta') or {}).get('neutral_ground'))
            x={k:e[k] for k in ('date','home_id','away_id')}
            x.update(status='upcoming',meta=dict(neutral_ground=neutral))
            forecast=estimate(x,f[-1],{},cut)
            if not forecast:continue
            hybrid=predict(f,x['home_id'],x['away_id'],neutral,defaultdict(fresh))['HYB']
            batch.append((e,forecast,hybrid))
        for e,fc,hy in batch:
            h,a=e['hs'],e['as'];hh,ah=e.get('hh'),e.get('ah')
            if not (type(hh)==type(ah)==int and 0<=hh<=h and 0<=ah<=a):hh=ah=None
            def add(label,item):
                y=condition(item['key'],h,a,hh,ah)
                if y is None:return
                r=acc[label];r['n']+=1;r['w']+=int(y);r['p']+=item['prob']/100
            p={v['key']:v['prob']/100 for v in fc['markets']}
            for tag,probs in [('DC',[p[k] for k in KEYS]),('HY',hy)]:
                samples[tag].append((day,e['season'],e['code'],probs,[int(condition(k,h,a)) for k in KEYS]))
            main=fc['main']
            for label in ('total','league:'+e['code'],'bin:'+str(int(main['prob']//10)*10),'pick:'+main['key'],'season:'+e['season']+':'+main['key']):add(label,main)
            for g,item in fc['selections'].items():
                add('group:'+g,item)
                if g!='core':add('leader:'+item['key'],item)
            for v in fc['markets']:
                if '|score|' not in v['key']:add('all:'+v['key'],v)
        for e in events:
            if counts[ident(e)]==1:history[e['code']].append(e)
    for label,r in sorted(acc.items()):
        print('STAT',label,r['n'],r['w'],round(r['p'],5))
    for tag,records in samples.items():measure(tag,records)
