"""Offline demo: entirely fictional clubs, scores, probabilities and prices."""
from pathlib import Path
from datetime import datetime,timezone,timedelta
from sync import fresh,CFG
from core import *
from render import build
from model import fit_leagues, estimate
from markets import candidate, code
s=fresh(CFG)
t=datetime(2026,12,29,12,tzinfo=timezone.utc)
def event(i,home,away,hi,ai,d,code,status,hs=None,as_=None):
    title=next(x[3] for x in CFG["leagues"] if x[0]==code)
    e={"id":str(i),"date":d.isoformat(),"status":status,"home":home,"away":away,"home_id":str(hi),"away_id":str(ai),"hs":hs,"as":as_,"hh":0 if status=="finished" else None,"ah":0 if status=="finished" else None,"code":code,"season":"2026/27","league_id":"","league_name":title,"minute":52 if status=="live" else None,"meta":{"venue":"Örnek Stadyum"}}
    s["matches"][str(i)]=e
    return e
names=[("Kuzey FK","Deniz SK",1,2,"T1","finished",2,0),("Atlas Spor","Mavişehir",3,4,"T1","live",1,1),("Kaya United","Nehir City",5,6,"E0","upcoming",None,None),("Vadi FC","Güneş Athletic",7,8,"E0","upcoming",None,None),("Orman 04","Yıldız 09",9,10,"D1","finished",0,2),("Limankent","Çınar FK",11,12,"UCL","upcoming",None,None)]
for i,(a,b,hi,ai,c,stat,hs,as_) in enumerate(names,1):
    e=event(i,a,b,hi,ai,t+timedelta(hours=i),c,stat,hs,as_)
    forecasts={"updated_at":(t-timedelta(hours=3)).isoformat(),"markets":{"match_result":{"prob_home":58,"prob_draw":24,"prob_away":18,"predicted":"H"},"expected_goals":{"home":1.8,"away":.9},"over_under":{"prob_over_25":55.0},"btts":{"prob_yes":49.0},"score":{"most_likely":"2-0"}},"model":{"version":"DEMO"}}
    update_pick(s,e,forecasts,t-timedelta(hours=2) if stat=="upcoming" else t+timedelta(hours=12))
    odds=[]
    for o,v in [("HOME",1.82),("DRAW",3.55),("AWAY",4.45)]:
        odds.append({"market":"1x2","period":"FT","outcome":o,"decimal_odds":v,"previous_decimal_odds":v+.15,"opening_decimal_odds":v+.2,"closing_decimal_odds":v if stat=="finished" else None,"bookmaker_count":10})
    for market in ("over_under_25","btts","total_corners"):
        for o,v in ([("yes",1.95),("no",1.89)] if market=="btts" else [("over",1.88),("under",1.94)]):
            odds.append({"market":market,"period":"FT","outcome":o,"decimal_odds":v,"previous_decimal_odds":v-.05,"line":9.5 if market=="total_corners" else None})
    update_odds(s["odds"].setdefault(str(i),{}),odds,t.isoformat())
    for j in range(10):
        event(100+i*30+j,a if j%2==0 else "Örnek Rakip "+str(j), "Örnek Rakip "+str(j) if j%2==0 else a,hi if j%2==0 else 1000+j,1000+j if j%2==0 else hi,t-timedelta(days=3+j*5),c,"finished",j%3,(j+1)%3)
        event(500+i*30+j,b if j%2==0 else "Örnek Takım "+str(j), "Örnek Takım "+str(j) if j%2==0 else b,ai if j%2==0 else 2000+j,2000+j if j%2==0 else ai,t-timedelta(days=2+j*5),c,"finished",j%2,(j+2)%3)
    s["details"][str(i)]={"lineups":{"lineup_status":"predicted","lineups":{"home":{"formation":"4-2-3-1","players":[{"name":"Örnek Oyuncu 1","position":"F"}]},"away":{"formation":"4-4-2","players":[{"name":"Örnek Oyuncu 2","position":"D"}]}}},"stats":{"stats":{"home":{"total_shots":12,"xg":{"actual":1.62,"estimated":False}},"away":{"total_shots":8,"xg":{"actual":.93,"estimated":False}}}}}
# Fabricated public-call examples for demo; never queried or added to actual state.
future=t-timedelta(hours=2)
leagues=fit_leagues(list(s["matches"].values()),s["details"],future)
for i in range(1,7):
    e=s["matches"][str(i)]
    temp={**e,"status":"upcoming","hs":None,"as":None}
    own=estimate(temp,leagues.get(e["code"]),s["odds"].get(str(i),{}),future)
    if own:s["own_picks"][str(i)]=own
    k=code("FT","dc","","HD") if i==5 or i%2==0 else code("FT","ou","1.5","O")
    main=candidate(k,84.2)
    main.update({"kind":"observed","observed":future.isoformat(),"source":"demo","source_url":"https://sports.bzzoiro.com/predictions/","additional_count":1,"price":1.25})
    s["official_calls"][str(i)]=main
s["public_calls_status"]="Sentetik demo verileri; gerçek BSD satırı yok."
s["synced"]=t.isoformat();s["demo_day"]="2026-12-29"
build(s,CFG,Path(__file__).parent/"demo_site",demo=True)
print("ÖRNEK arayüz hazır: demo_site/index.html (gerçek veri DEĞİL)")
