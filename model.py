"""Independent, pre-match only prototype.
Weighted and shrunk league strengths, Poisson + fixed Dixon-Coles low-score correction.
No fitting on future matches, no market odds in probabilities; quotes are annotations.
"""
import math
from forecast_archive import append, reconcile, instant
from odds_snapshot import snapshot, RESULTS
from collections import defaultdict
from datetime import timedelta
from core import now,date,finished,number
from markets import code, candidate, attach_quotes, result

VERSION="FM-DC-PROTOTYPE-2.0"
RHO=-.07
HALFLIFE=180
PRIOR=5.0
MIN_TEAM=3
MIN_LEAGUE=20

def clamp(x,lo,hi):return max(lo,min(hi,x))
def weighted_rate(rows, getter, default, prior=PRIOR):
    sw=0.;sx=0.;n=0
    for r,w in rows:
        v=getter(r)
        if v is None:continue
        n+=1;sw+=w;sx+=v*w
    return (sx+prior*default)/(sw+prior) if sw+prior else default,n

def measured_xg(details,e,side):
    try:x=details[e["id"]]["stats"]["stats"][side]["xg"]
    except (KeyError,TypeError):return None
    if not isinstance(x,dict) or x.get("estimated") is not False:return None
    v=number(x.get("actual"))
    return v if v is not None and math.isfinite(v) and 0<=v<=12 else None

def goal_mix(details,r,side):
    goals=r["hs"] if side=="home" else r["as"]
    xg=measured_xg(details,r,side)
    return goals if xg is None else .75*goals+.25*xg

def fit_leagues(events,details,asof):
    groups=defaultdict(list)
    for e in events:
        d=date(e.get("date"))
        if not d or d>=asof or not finished(e) or not e.get("code"):continue
        days=(asof-d).total_seconds()/86400
        if days>730:continue
        if not (0<=e["hs"]<=30 and 0<=e["as"]<=30):continue
        groups[e["code"]].append((e,2**(-days/HALFLIFE)))
    out={}
    for c,rows in groups.items():
        if len(rows)<MIN_LEAGUE:continue
        # Competition prior home/away mean, goal and measured-xG mix.
        home,_=weighted_rate(rows,lambda r:goal_mix(details,r,"home"),1.4,10)
        away,_=weighted_rate(rows,lambda r:goal_mix(details,r,"away"),1.1,10)
        home=clamp(home,.45,3.5);away=clamp(away,.45,3.5)
        team=defaultdict(list);venue=defaultdict(list)
        for e,w in rows:
            for side in ("home","away"):
                tid=e[side+"_id"];team[tid].append((e,w));venue[(tid,side)].append((e,w))
        # Estimate first-half proportions using only rows with valid 90 and HT scores.
        def share(side):
            g="hs" if side=="home" else "as";h="hh" if side=="home" else "ah"
            a=b=0.;n=0
            for r,w in rows:
                if r.get(h) is None or not 0<=r[h]<=r[g]:continue
                a+=w*r[h];b+=w*r[g];n+=1
            if n<MIN_LEAGUE:return None,n
            return clamp((a+.45*10)/(b+10),.3,.65),n
        fh,nh=share("home");fa,na=share("away")
        def strength(tid,side):
            allrows=team[tid];rr=venue[tid,side]
            if len(allrows)<MIN_TEAM:return None
            b_for,b_against=(home,away) if side=="home" else (away,home)
            opp="away" if side=="home" else "home"
            # All-venue normalized ratings shrink toward 1; venue rating adds information.
            def ratio(r,attack):
                own="home" if r["home_id"]==tid else "away";other="away" if own=="home" else "home"
                k=own if attack else other;base=home if k=="home" else away
                return goal_mix(details,r,k)/base
            ar,_=weighted_rate(allrows,lambda r:ratio(r,True),1,PRIOR)
            dr,_=weighted_rate(allrows,lambda r:ratio(r,False),1,PRIOR)
            vr,_=weighted_rate(rr,lambda r:goal_mix(details,r,side)/b_for,ar,PRIOR)
            vd,_=weighted_rate(rr,lambda r:goal_mix(details,r,opp)/b_against,dr,PRIOR)
            recent=sorted(allrows,key=lambda rw:date(rw[0]["date"]),reverse=True)[:5]
            f_attack,_=weighted_rate(recent,lambda r:ratio(r,True),ar,PRIOR)
            f_def,_=weighted_rate(recent,lambda r:ratio(r,False),dr,PRIOR)
            a=clamp(.65*vr+.25*ar+.1*f_attack,.25,3.0)
            d=clamp(.65*vd+.25*dr+.1*f_def,.25,3.0)
            xg_n=sum(measured_xg(details,r,"home" if r["home_id"]==tid else "away") is not None for r,_ in allrows)
            return {"attack":a,"defence":d,"power":round(100*a/d,1),"n":len(allrows),"venue_n":len(rr),"xg_n":xg_n}
        strengths={}
        for tid in team:
            for side in ("home","away"):
                v=strength(tid,side)
                if v:strengths[tid,side]=v
        xg_n=sum(any(measured_xg(details,r,side) is not None for side in ("home","away")) for r,_ in rows)
        out[c]={"xg_n":xg_n,"home":home,"away":away,"n":len(rows),"strengths":strengths,"fh":fh,"fa":fa,"half_n":min(nh,na)}
    return out

def poisson(lam,nmax=18):
    p=[math.exp(-lam)]
    for k in range(1,nmax+1):p.append(p[-1]*lam/k)
    return p

def score_matrix(h,a,rho=RHO):
    """Low-score dependence corrected and renormalized; tail tiny for capped lambdas."""
    hp=poisson(h);ap=poisson(a)
    out={}
    for x,px in enumerate(hp):
        for y,py in enumerate(ap):
            tau=1.
            if x==0 and y==0:tau=1-h*a*rho
            elif x==0 and y==1:tau=1+h*rho
            elif x==1 and y==0:tau=1+a*rho
            elif x==1 and y==1:tau=1-rho
            out[x,y]=px*py*max(tau,0)
    z=sum(out.values());return {k:v/z for k,v in out.items()}

def binom(n,p):
    return [math.comb(n,k)*p**k*(1-p)**(n-k) for k in range(n+1)]

def build_candidates(matrix,fh,fa):
    prob=defaultdict(float)
    groups={}
    def add(period,market,line,out,v,group):
        k=code(period,market,str(line),out);prob[k]+=v;groups[k]=group
    def add_period(p,h,a,v):
        res=result(h,a); both="Y" if h and a else "N"
        add(p,"1x2","",res,v,"core" if p=="FT" else "halves")
        for l in (.5,1.5,2.5,3.5):
            if p!="FT" and l not in (.5,1.5):continue
            add(p,"ou",l,"O" if h+a>l else "U",v,"core" if p=="FT" and l==2.5 else "totals" if p=="FT" else "halves")
        add(p,"btts","",both,v,"core" if p=="FT" else "halves")
        if p=="FT":
            for l in (.5,1.5):
                add(p,"teamh",l,"O" if h>l else "U",v,"halves")
                add(p,"teama",l,"O" if a>l else "U",v,"halves")
            add(p,"resultbtts","",res+"+"+both,v,"combined")
            for l in (1.5,2.5,3.5):
                add(p,"resultou",l,res+"+"+("O" if h+a>l else "U"),v,"combined")
            add(p,"score","",f"{h}-{a}",v,"score")
    # Full result and joint markets derived from the same corrected distribution.
    for (h,a),v in matrix.items():
        add_period("FT",h,a,v)
    # Half distributions use binomial thinning conditional on full score plus observed HT shares.
    # This conserves the FT distribution and supports joint HT/FT, rather than multiplying independent forecasts.
    if fh is not None and fa is not None:
        bh={i:binom(i,fh) for i in range(19)};ba={i:binom(i,fa) for i in range(19)}
        hm=defaultdict(float);sm=defaultdict(float);joint=defaultdict(float)
        for (h,a),v in matrix.items():
            if v<1e-14:continue
            ftr=result(h,a)
            for x,px in enumerate(bh[h]):
                for y,py in enumerate(ba[a]):
                    w=v*px*py
                    hm[x,y]+=w;sm[h-x,a-y]+=w;joint[result(x,y)+"+"+ftr]+=w
        for (h,a),v in hm.items():add_period("HT",h,a,v)
        for (h,a),v in sm.items():add_period("SH",h,a,v)
        for k,v in joint.items():add("FT","htft","",k,v,"combined")
    result_rows=[]
    for k,v in prob.items():
        # Exclude negligible exact scores from display, but preserve probabilities of displayed options.
        if groups[k]=="score" and v<.0005:continue
        x=candidate(k,100*v,groups[k])
        if x:result_rows.append(x)
    return sorted(result_rows,key=lambda x:(x["group"],-x["prob"],x["key"]))

def estimate(event,league,odds,asof):
    # No creation of independent historical predictions after the scheduled start.
    kick=date(event.get("date"))
    if not kick or asof>=kick or event["status"]!="upcoming":return None
    if not league:return None
    a=league["strengths"].get((event["home_id"],"home"));b=league["strengths"].get((event["away_id"],"away"))
    if not a or not b:return None
    home=clamp(league["home"]*a["attack"]*b["defence"],.15,4.5)
    away=clamp(league["away"]*b["attack"]*a["defence"],.15,4.5)
    if event.get("meta",{}).get("neutral_ground"):
        mean=(league["home"]+league["away"])/2
        home=clamp(mean*a["attack"]*b["defence"],.15,4.5)
        away=clamp(mean*b["attack"]*a["defence"],.15,4.5)
    matrix=score_matrix(home,away)
    prices=snapshot(odds,kick,asof)
    items=attach_quotes(build_candidates(matrix,league["fh"],league["fa"]),odds,verified=prices)
    picks={}
    for x in items:
        if x["group"] not in picks:picks[x["group"]]=x
    # Main own pick: highest probability within comparable primary 1X2, O/U2.5, BTTS set.
    # Other classes displayed separately, not allowed to swamp the primary.
    return {"kind":"observed","version":VERSION,"observed":asof.isoformat(),"kickoff":event["date"],
        "home_goals":round(home,4),"away_goals":round(away,4),"home_strength":a,"away_strength":b,
        "training_cutoff":asof.isoformat(),"xg_n":league.get("xg_n",0),"xg_used":bool(league.get("xg_n")),
        "prices_1x2":{k:prices[k] for k in RESULTS if k in prices},
        "league_n":league["n"],"half_n":league["half_n"],"half_share":[league["fh"],league["fa"]],
        "rho":RHO,"selections":picks,"main":picks.get("core"),"markets":items}

def update_independent(state,asof=None):
    realtime=asof is None
    asof=asof or now()
    if not instant(asof): raise ValueError("timezone required")
    dest=state.setdefault("own_picks",{})
    events=list(state.get("matches",{}).values())
    leagues=fit_leagues(events,state.get("details",{}),asof)
    for e in events:
        kick=instant(e.get("date"))
        if not kick:continue
        if kick>asof+timedelta(days=14) and e["id"] not in dest and e["id"] not in state.get("forecast_archive",{}):continue
        a=reconcile(state,e,now() if realtime else asof)
        if not a or a.get("sealed_at") or e["status"]!="upcoming":continue
        # Far-future fixtures are shown on the board, but forecast within 14 days only.
        if kick>asof+timedelta(days=14):continue
        p=estimate(e,leagues.get(e.get("code")),state.get("odds",{}).get(e["id"],{}),asof)
        if p:
            recorded=now() if realtime else asof
            if recorded>=kick:
                reconcile(state,e,recorded)
                continue
            p["observed"]=recorded.isoformat()
            if append(a,p):dest[e["id"]]=p
    update_hybrid(state, now() if realtime else asof, realtime)
    return len(dest)

# HYB from experiment.py. No SciPy dependency in the daily workflow.
HY_KEYS = ("FT|1x2||H","FT|1x2||D","FT|1x2||A","FT|ou|2.5|O",
           "FT|ou|2.5|U","FT|btts||Y","FT|btts||N")

def _hy_fit(rows, base):
    """Same bounded penalized DC likelihood, solved by projected gradient."""
    ids = {t:i for i,t in enumerate(dict.fromkeys(t for a,b,*_ in rows for t in (a,b)))}
    n = len(ids)
    data = []
    for a,b,x,y,w,z in rows:
        h,v = (sum(base)/2,)*2 if z else base
        data.append((ids[a],ids[b],x,y,w,h,v))
    def objective(beta):
        grad = [6*t for t in beta]
        loss = 3*sum(t*t for t in beta)
        scale = list(map(math.exp,beta))
        for i,j,x,y,w,h,v in data:
            u = h*scale[i]*scale[n+j]
            v = v*scale[j]*scale[n+i]
            c = .07*u*v if x==y==0 else 0.
            d = -.07*u if x==0 and y==1 else 0.
            f = -.07*v if x==1 and y==0 else 0.
            tau = 1+c+d+f+.07*(x==y==1)
            loss += w*(u+v-x*math.log(u)-y*math.log(v)-math.log(tau))
            g = w*(u-x-(c+d)/tau)
            t = w*(v-y-(c+f)/tau)
            grad[i]+=g; grad[n+j]+=g
            grad[j]+=t; grad[n+i]+=t
        return loss,grad
    beta = [0.]*(2*n)
    loss,grad = objective(beta)
    step = .02
    for _ in range(160):
        if max(abs(clamp(b-g,-.65,.65)-b) for b,g in zip(beta,grad)) < 1e-5:
            return {t:(math.exp(beta[i]),math.exp(beta[n+i])) for t,i in ids.items()}
        for _ in range(24):
            nxt = [clamp(b-step*g,-.65,.65) for b,g in zip(beta,grad)]
            shift = [a-b for a,b in zip(nxt,beta)]
            val,newgrad = objective(nxt)
            if val <= loss + .0001*sum(a*b for a,b in zip(shift,grad)):
                break
            step *= .5
        else:
            return None
        denom = sum(s*(a-b) for s,a,b in zip(shift,newgrad,grad))
        if denom>0:
            step = min(.2,sum(s*s for s in shift)/denom)
        beta,loss,grad = nxt,val,newgrad
    return None

def _hy_train(prior,cut):
    league = next(iter(fit_leagues(prior,{},cut).values()),None)
    if not league:return None
    base = league["home"],league["away"]
    rating,form = defaultdict(float),defaultdict(list)
    rows = []
    for e in sorted(prior,key=lambda e:date(e["date"])):
        age = (cut-date(e["date"])).total_seconds()/86400
        if not 0<age<=730:continue
        a,b,x,y = e["home_id"],e["away_id"],e["hs"],e["as"]
        z = bool((e.get("meta") or {}).get("neutral_ground"))
        rows.append((a,b,x,y,2**(-age/180),z))
        sign = (x>y)-(x<y)
        expect = 1/(1+10**((rating[b]-rating[a]-(0 if z else 55))/400))
        delta = 20*min(2,math.sqrt(max(1,abs(x-y))))*((1+sign)/2-expect)
        rating[a]+=delta; rating[b]-=delta
        form[a].append(sign); form[b].append(-sign)
    dc = _hy_fit(rows,base)
    if not dc:return None
    return league,dc,rating,form

def _hy_probs(fit,e):
    league,dc,rating,form = fit
    a,b = e["home_id"],e["away_id"]
    if (a,"home") not in league["strengths"] or (b,"away") not in league["strengths"]:return
    h,v = league["home"],league["away"]
    if (e.get("meta") or {}).get("neutral_ground"):h=v=(h+v)/2
    def vector(u,w,rho):
        matrix = score_matrix(clamp(u,.15,4.5),clamp(w,.15,4.5),rho)
        home=draw=under=no=0.
        for (x,y),p in matrix.items():
            if x>y:home+=p
            if x==y:draw+=p
            if x+y<3:under+=p
            if not x or not y:no+=p
        return home,draw,1-home-draw,1-under,under,1-no,no
    p = vector(h*dc[a][0]*dc[b][1],v*dc[b][0]*dc[a][1],-.07)
    gap = rating[a]-rating[b]+5*(sum(form[a][-5:])-sum(form[b][-5:]))
    ratio = math.exp(clamp(gap/600,-.8,.8))
    q = vector(h*ratio,v/ratio,0)
    return tuple((u+w)/2 for u,w in zip(p,q))

def update_hybrid(state,at,realtime=False):
    from core import TZ
    from backtest import valid
    from collections import Counter
    # Use a separate first/latest/locked archive. Do not touch DC records.
    archive = state.setdefault("hyb_archive",{})
    view = {"forecast_archive":archive}
    events = list(state["matches"].values())
    pending,history = defaultdict(list),defaultdict(list)
    def identity(e):
        return e["code"],date(e["date"]),e["home_id"],e["away_id"]
    counts = Counter()
    for e in events:
        kick = instant(e.get("date"))
        if not kick or not e.get("code") or not e.get("home_id") or not e.get("away_id"):continue
        if valid(e):
            history[e["code"]].append(e)
            counts[identity(e)]+=1
        if e["id"] in archive:
            reconcile(view,e,at)
        if e["status"]=="upcoming" and at<kick<=at+timedelta(days=14) and e["home_id"]!=e["away_id"]:
            counts[identity(e)]+=1
            pending[e["code"]].append(e)
    cut = at.astimezone(TZ).replace(hour=0,minute=0,second=0,microsecond=0)-timedelta(microseconds=1)
    limit = cut-timedelta(hours=24)
    total = 0
    for league,fixtures in pending.items():
        prior = [e for e in history[league] if counts[identity(e)]==1 and date(e["date"])<=limit]
        fit = _hy_train(prior,cut)
        if not fit:continue
        for e in fixtures:
            if counts[identity(e)]!=1:continue
            probs = _hy_probs(fit,e)
            if not probs:continue
            kick = instant(e["date"])
            items = [candidate(k,100*p,"core") for k,p in zip(HY_KEYS,probs)]
            odds = state.get("odds",{}).get(e["id"],{})
            attach_quotes(items,odds,verified=snapshot(odds,kick,at))
            main = min(items,key=lambda x:(-x["prob"],x["key"]))
            seen = now() if realtime else at
            if seen>=kick:continue
            entry = reconcile(view,e,seen)
            p = dict(kind="observed",version="HYB-1",observed=seen.isoformat(),
                     kickoff=e["date"],training_cutoff=limit.isoformat(),league_n=fit[0]["n"],
                     main=main,markets=items)
            if entry and append(entry,p):total+=1
    print("HYB forecasts",total)
