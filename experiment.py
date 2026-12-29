"""Offline only. Daily forecasts, delayed feedback, no changes to live model."""
from collections import Counter, defaultdict
from datetime import datetime,time,timedelta
from math import exp,log,sqrt
import os
import numpy as np
from scipy.optimize import minimize
from core import TZ,date
from model import fit_leagues,score_matrix,clamp
from backtest import valid
from inventory import GROUPS,price
from markets import normalized_quote

# H,D,A / O,U / Y,N
KEYS=[f'FT|{m}|{l}|{o}' for _,m,l,opts in GROUPS for o in opts]
PARTS=((0,1,2),(3,4),(5,6))
def best(p,idx=range(7)):
    return min(idx,key=lambda i:(-round(100*p[i],4),KEYS[i]))

def vector(h,a,rho=-.07):
    m=score_matrix(clamp(h,.15,4.5),clamp(a,.15,4.5),rho)
    win=draw=under=no=0.
    for (x,y),v in m.items():
        if x>y:win+=v
        if x==y:draw+=v
        if x+y<3:under+=v
        if not x or not y:no+=v
    return (win,draw,1-win-draw,1-under,under,1-no,no)

def fit_dc(rows,base):
    # Penalized Dixon-Coles joint likelihood with fixed league rates and rho.
    ids={t:i for i,t in enumerate(dict.fromkeys(t for x,y,*_ in rows for t in (x,y)))}
    n=len(ids)
    i,j,x,y,w,neutral=np.array([(ids[a],ids[b],u,v,r,z) for a,b,u,v,r,z in rows]).T
    i=i.astype(int);j=j.astype(int)
    h,a=base
    home=np.where(neutral,(h+a)/2,h)
    away=np.where(neutral,(h+a)/2,a)
    r=-.07
    c=np.where((x==0)&(y==0),-r,0)
    d=np.where((x==0)&(y==1),r,0)
    f=np.where((x==1)&(y==0),r,0)
    z=1-r*((x==1)&(y==1))
    def loss(b):
        u=home*np.exp(b[i]+b[n+j]);v=away*np.exp(b[j]+b[n+i])
        tau=z+c*u*v+d*u+f*v
        val=w@(u+v-x*np.log(u)-y*np.log(v)-np.log(tau))+3*(b@b)
        g=w*(u-x-(c*v+d)*u/tau);t=w*(v-y-(c*u+f)*v/tau)
        def bc(k,l):return np.bincount(k,weights=l,minlength=n)
        return val,np.r_[bc(i,g)+bc(j,t),bc(j,g)+bc(i,t)]+6*b
    opt=minimize(loss,np.zeros(2*n),jac=True,method="L-BFGS-B",bounds=[(-.65,.65)]*(2*n))
    if not opt.success:raise RuntimeError(opt.message)
    return {k:(exp(opt.x[v]),exp(opt.x[n+v])) for k,v in ids.items()}

def train(prior,cut):
    l=next(iter(fit_leagues(prior,{},cut).values()),None)
    if not l:return None
    base=(l['home'],l['away'])
    rows=[]
    for e in sorted(prior,key=lambda e:date(e['date'])):
        days=(cut-date(e['date'])).total_seconds()/86400
        if days<=730:
            rows.append((e['home_id'],e['away_id'],e['hs'],e['as'],days,bool((e.get('meta') or {}).get('neutral_ground'))))
    dc=fit_dc([(a,b,x,y,2**(-age/180),z) for a,b,x,y,age,z in rows],base)
    models={}
    for half in (90,180,365):
        rates=defaultdict(float);strong=defaultdict(float);team=defaultdict(list)
        for a,b,x,y,age,z in rows:
            w=2**(-age/half)
            for rating,mult in [(rates,1),(strong,min(2,sqrt(max(1,abs(x-y)))))]:
                delta=20*mult*(w if half!=180 else 1)*((1 if x>y else .5 if x==y else 0)-1/(1+10**((rating[b]-rating[a]-(0 if z else 55))/400)))
                rating[a]+=delta;rating[b]-=delta
            team[a].append((0,x,y,w));team[b].append((1,y,x,w))
        models[half]=(rates,strong,team)
    # League-specific draw adjustment, shrunk toward global rho.
    diff=scale=0.
    for _,_,x,y,age,_ in rows:
        w=2**(-age/180)
        diff+=w*((x==1 and y==1)-(x==0 and y==1)-(x==1 and y==0)+(x==0 and y==0))
        scale+=w
    rho=clamp(-.07-.15*(diff/(scale+100)), -.18,.03)
    return base,dc,models,rho,l

def mix(x,y,w=.5):return tuple(w*a+(1-w)*b for a,b in zip(x,y))
def predict(f,a,b,neutral,cal):
    base,dc,models,rho,l=f
    if (a,'home') not in l['strengths'] or (b,'away') not in l['strengths']:return {}
    h,v=[sum(base)/2]*2 if neutral else base
    out={}
    for key,half in [('A',180),('B',180),('S',180),('C',180),('D90',90),('D365',365),('E',180)]:
        rates,strong,team=models[half]
        def strength(t,side,attack):
            def avg(items,prior):
                return (5*prior+sum(w*(x if attack else y)/base[k if attack else 1-k] for k,x,y,w in items))/(5+sum(row[3] for row in items))
            allr=avg(team[t],1)
            local=avg([r for r in team[t] if r[0]==side],allr)
            recent=avg(team[t][-5:],allr)
            return clamp((.65*local+.25*allr)/.9 if key=='C' else .65*local+.25*allr+.1*recent,.25,3)
        if key in ('B','S'):
            u=h*dc[a][0]*dc[b][1];w=v*dc[b][0]*dc[a][1]
        elif key in ('A','E'):
            m=l['strengths'][a,'home'];n=l['strengths'][b,'away']
            u=h*m['attack']*n['defence'];w=v*n['attack']*m['defence']
        else:
            u=h*strength(a,0,True)*strength(b,1,False)
            w=v*strength(b,1,True)*strength(a,0,False)
        if key=='S':
            factor=.5+.5*(h+v)/(u+w)
            u*=factor;w*=factor
        r=rho if key=='E' else -.07
        p=vector(u,w,r)
        rating=strong if key in ('B','S') else rates
        def form(t):return sum((x>y)-(x<y) for _,x,y,_ in team[t][-5:])/5
        gap=rating[a]-rating[b]+(0 if key=='C' else 25*(form(a)-form(b)))
        ratio=exp(clamp(gap/600,-.8,.8))
        g=h*ratio;j=v/ratio
        if key=='S':g,j=mix((g,j),(h,v))
        q=vector(g,j,r if key=='E' else 0)
        out['DC'+key]=p;out['EL'+key]=q;out['HY'+key]=mix(p,q)
    for family in ['DC','EL','HY']:
        p=out[family+'A']
        adjusted=[]
        for k,idx in enumerate(PARTS):
            weights=cal[family,k]
            adjusted.extend(sum(weights[t]*p[i]**t/sum(p[j]**t for j in idx) for t in weights) for i in idx)
        out[family+'F']=tuple(adjusted)
    for family,weight in [('DC',.75),('EL',.25),('HY',.5)]:
        out[family+'G']=mix(out['DCS'],out['ELS'],weight)
    geo=[sqrt(x*y) for x,y in zip(out['DCS'],out['ELS'])]
    out['HYG']=tuple(geo[i]/sum(geo[j] for j in idx) for idx in PARTS for i in idx)
    return out

def market(rows,kick,ages=None):
    from odds_snapshot import snapshot
    out={}
    books=sorted({r.get("bookmaker_slug") or "consensus" for r in rows.values()},
                 key=lambda b:(b!="consensus",b))
    for mode in ("pre","close"):
        for book in books:
            q=snapshot(rows,kick,mode=mode,book=book)
            for k,idx in enumerate(PARTS):
                if (mode,k) in out or not all(KEYS[i] in q for i in idx):continue
                d={i:1/q[KEYS[i]]["price"] for i in idx}
                out[mode,k]={i:v/sum(d.values()) for i,v in d.items()}
                if ages is not None:
                    ages[mode,k]={i:q[KEYS[i]]["age_seconds"] for i in idx}
    return out

def fresh():return {t:.2 for t in (.5,.7,.85,1.,1.15)}
def update(cal,pred,y):
    for family in ('DC','EL','HY'):
        p=pred[family+'A']
        for k,idx in enumerate(PARTS):
            weights=cal[family,k]
            for t in weights:
                weights[t]*=(p[y[k]]**t/sum(p[j]**t for j in idx))**.1
            total=sum(weights.values())
            for t in weights:weights[t]=weights[t]/total

def run(s,cfg,audit=None):
    codes={r[0] for r in cfg['leagues']}
    days=defaultdict(list);counts=Counter()
    def ident(e):return (e['code'],date(e['date']),e['home_id'],e['away_id'])
    for e in s['matches'].values():
        if e.get('code') in codes and e.get('season') in cfg['seasons'] and valid(e):
            counts[ident(e)]+=1
            days[date(e['date']).astimezone(TZ).date()].append(e)
    cal=defaultdict(fresh);pending=[];hist=defaultdict(list)
    stats=defaultdict(Counter);lines=defaultdict(Counter);quotes=defaultdict(Counter)
    n=0;eligible=0;ndays=0
    for day,events in sorted(days.items()):
        cut=datetime.combine(day,time.min,TZ)-timedelta(microseconds=1)
        limit=cut-timedelta(hours=24)
        while pending and pending[0][0]<=limit:
            _,pred,y=pending.pop(0)
            update(cal,pred,y)
        batch=[];fits={}
        for e in sorted(events,key=lambda e:date(e['date'])):
            if counts[ident(e)]!=1 or e['season']=='2024/25':continue
            eligible+=1
            c=e['code']
            if c not in fits:fits[c]=train([r for r in hist[c] if date(r['date'])<=limit],cut)
            if fits[c] and audit is not None:
                audit[c,day]=(limit.isoformat(),fits[c][-1]["n"])
            if fits[c]:
                p=predict(fits[c],e['home_id'],e['away_id'],bool((e.get('meta') or {}).get('neutral_ground')),cal)
                if p:batch.append((e,p))
        ndays+=bool(batch)
        for e,pred in batch:
            n+=1
            a,b=e['hs'],e['as']
            y=(0 if a>b else 1 if a==b else 2,3 if a+b>=3 else 4,5 if a and b else 6)
            kick=date(e['date'])
            pending.append((kick,pred,y))
            sea=e['season'][:4]
            ages={}
            prices=market(s.get('odds',{}).get(e['id'],{}),kick,ages)
            for name,p in pred.items():
                top=best(p)
                picks=[best(p,idx) for idx in PARTS]
                loss=[-log(max(1e-12,p[i])) for i in y]
                bs=sum((v-(j in y))**2 for j,v in enumerate(p))/3
                for period in ('all',sea):
                    r=stats[period,name]
                    r['n']+=1;r['ok']+=top in y;r['prob']+=p[top];r['bs']+=bs
                    for k,i in enumerate(picks):
                        r[k]+=i in y;r[k+3]+=loss[k]
                t=lines[name,e['code']]
                t['n']+=1;t['ok']+=top in y;t['loss']+=sum(loss)/3
                r=stats['all',name]
                r[10+top]+=1;r[20+top]+=top in y
                for (mode,k),d in prices.items():
                    q=quotes[mode,k,name]
                    for i,age in ages[mode,k].items():q["age",i]+=age
                    q['n']+=1;q['abs']+=sum(abs(p[i]-d[i]) for i in d)/len(d)
                    q['loss']+=loss[k];q['ref']-=log(d[y[k]])
                    q['same']+=picks[k]==max(d,key=d.get)
        for e in events:
            if counts[ident(e)]==1:hist[e['code']].append(e)
    return (eligible,n,ndays),stats,lines,quotes

def emit(s,cfg):
    audit={}
    meta,stats,lines,quotes=run(s,cfg,audit)
    for (c,day),(cut,n) in sorted(audit.items()):
        print("OFFLINE-v2",c,day,"cutoff",cut,"xG=False","training_n",n)
    assert meta[1]>0
    report=['# Model deneyleri','OFFLINE-v2 Â· xG yok. Kesim, Ä°stanbul gÃ¼n baÅlangÄ±cÄ±ndan 24 saat ve 1 Âµs Ã¶nce. CanlÄ± DC performansÄ± ayrÄ±dÄ±r.',str(s.get('synced')),str(meta),
        '|DÃ¶nem|Model|N|DoÄru|GÃ¼ven %|MS doÄru|2,5 doÄru|KG doÄru|MS kayÄ±p|2,5 kayÄ±p|KG kayÄ±p|Brier|',
        '|---|---|'+'---:|'*10]
    for (period,name),r in sorted(stats.items()):
        n=r['n']
        assert r['ok']<=n and all(r[k]<=n for k in range(3))
        data=[period,name,n,r['ok'],round(100*r['prob']/n,3),*[r[k] for k in range(3)],*[round(r[k]/n,6) for k in (3,4,5,'bs')]]
        report.append('|'+ '|'.join(map(str,data))+'|')
        if period=='all':
            assert sum(r[10+i] for i in range(7))==n and sum(r[20+i] for i in range(7))==r['ok']
            print('SIDE',name,*[str(r[20+i])+'/'+str(r[10+i]) for i in range(7)])
            print('LIG',name,*[f"{c}/{x['ok']}/{x['n']}/{x['loss']/x['n']:.5f}" for (m,c),x in sorted(lines.items()) if m==name])
    for (mode,k,name),q in sorted(quotes.items()):
        n=q['n']
        print('PRICE',mode,k,name,n,{KEYS[i]:round(q['age',i]/n) for i in PARTS[k]},round(100*q['abs']/n,4),round(q['loss']/n,5),round(q['ref']/n,5),q['same'])
    print('META',*meta,len(quotes))
    body='\n'.join(report)
    print(body)
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:f.write(body+'\n')
