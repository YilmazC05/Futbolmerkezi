"""Offline walk-forward. No network, no writes to the production state."""
from collections import Counter, defaultdict
from datetime import datetime,time,timedelta
from math import log
import os,json
from core import TZ,date
from model import fit_leagues, estimate, VERSION
from markets import condition

def valid(e):
    m=e.get("meta") or {}
    return (e.get("status")=="finished" and date(e.get("date")) and e.get("home_id")
        and e.get("away_id") and e["home_id"]!=e["away_id"]
        and all(type(e.get(k)) is int and 0<=e[k]<=30 for k in ("hs","as"))
        and not m.get("extra_time_score") and not m.get("penalty_shootout"))

def official(p,kick):
    t=date(p.get("observed"))
    return p if p.get("kind")=="observed" and t and t<kick and p.get("key") else None

def predict(e,league,asof):
    x={k:e[k] for k in ("date","home_id","away_id")}
    x.update(status="upcoming",meta={"neutral_ground":bool((e.get("meta") or {}).get("neutral_ground"))})
    # Half-time branches do not affect the seven core choices.
    p=estimate(x,dict(league,fh=None,fa=None) if league else None,{},asof)
    if p:
        return [dict(v, total=p["home_goals"]+p["away_goals"]) for v in p["markets"] if v["group"]=="core"]
    return []

def add(c,k,x,e):
    if not x:return False
    y=condition(x["key"],e["hs"],e["as"],e.get("hh"),e.get("ah"))
    if y is None:return False
    p=float(x["prob"])/100
    assert 0<=p<=1
    c[k]+=1;c[k+"ok"]+=int(y);c[k+"prob"]+=p
    c[k+"bs"]+=(p-int(y))**2
    c[k+"ll"]-=log(max(1e-12,p if y else 1-p))
    return True

def evaluate(s,cfg):
    codes={r[0] for r in cfg["leagues"]}
    days=defaultdict(list); history=defaultdict(list); results=defaultdict(Counter)
    skipped=Counter(); duplicate=Counter()
    for e in s["matches"].values():
        if e.get("code") not in codes or e.get("season") not in cfg["seasons"]:continue
        if not valid(e):
            skipped["excluded"]+=1;continue
        stamp=date(e["date"]).astimezone(TZ)
        duplicate[e["code"],stamp,e["home_id"],e["away_id"]]+=1
        days[stamp.date()].append(e)
    for day,events in sorted(days.items()):
        cutoff=datetime.combine(day,time.min,TZ)-timedelta(microseconds=1)
        batch=[];fits={}
        for e in events:
            c=e["code"];sea=e["season"];kick=date(e["date"])
            if duplicate[c,kick,e["home_id"],e["away_id"]]>1:
                skipped["duplicate"]+=1;continue
            if sea=="2024/25":continue
            if c not in fits:
                # Final whistle timestamps unavailable. Keep a conservative 24h gap.
                prior=[v for v in history[c] if date(v["date"])<=cutoff-timedelta(hours=24)]
                fits[c]=fit_leagues(prior,{},cutoff).get(c)
            picks=predict(e,fits[c],cutoff)
            a=official(s.get("official_calls",{}).get(e["id"],{}),kick)
            batch.append((e,picks,a))
        # Freeze the entire day's choices before grading any match.
        for e,picks,a in batch:
            sea=e["season"];c=e["code"];b=picks[0] if picks else None
            row=Counter(n=1)
            aa=add(row,"A",a,e);bb=add(row,"D",b,e)
            if aa and bb:
                add(row,"commonA",a,e);add(row,"commonD",b,e)
                if a["key"].split("|")[:3]==b["key"].split("|")[:3]:
                    add(row,"sameA",a,e);add(row,"sameD",b,e)
            for x in picks:
                k=x["key"].split("|")[1]
                if not row[k]:add(row,k,x,e)
            if b:
                ou=next(x for x in picks if x["key"].startswith("FT|ou|2.5|"))
                side={"O":"Üst","U":"Alt"}[ou["key"].split("|")[-1]]
                group="Seçilen" if ou is b else "Diğer"
                split=Counter(n=1)
                add(split,"D",ou,e)
                split["expected"]=ou["total"]
                split["actual"]=e["hs"]+e["as"]
                for scope in ("Tümü",group):
                    for period in ("Genel",sea):
                        results[f"Gol {scope} {period} {side}"].update(split)
            for label in ["GENEL",sea,sea+" "+c,day.isoformat()]:
                results[label].update(row)
            if b:
                results["Seçilen "+b["key"].split("|")[1]].update(row)
                results["Güven "+str(int(b["prob"]//10)*10)].update(row)
        for e in events:
            if duplicate[e["code"],date(e["date"]),e["home_id"],e["away_id"]]==1:
                history[e["code"]].append(e)
    return results,skipped

def emit(s,cfg):
    results,skipped=evaluate(s,cfg)
    assert results["GENEL"]["D"]>0
    lines=["# Geçmiş test · günlük simülasyon",VERSION+" · Arşiv "+str(s.get("synced")),"",
        "2024/25 başlangıç geçmişi. Türkiye gün sınırı, önceki 24 saat hariç. Sonuçlar sonradan düzeltilmiş olabilir. Ölçüm zamanı belirsiz xG ve oranlar kullanılmadı. Açık uzatma/penaltı işaretliler ve yinelenen eşleşmeler hariç.",
        "Ana = maçtan önce kaydedilen dış seçim. DC = skor tabanlı geçmiş simülasyonu. Ortak ve aynı pazar karşılaştırmaları ayrıca verilir. Brier ve log kaybı seçilen olayın ikili skorlarıdır. MS, 2,5 ve KG kendi gruplarının en olası seçeneğidir.",
        "Hariç (tüm sezonlar, bitmemişler dahil) "+str(skipped["excluded"])+" · Yinelenen "+str(skipped["duplicate"]),"",
        "|Grup|Model|Aday|Tahmin|Doğru|Yanlış|İsabet %|Ort. olasılık %|Brier|Log kaybı|",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for label in ["GENEL","2025/26","2026/27"]+sorted(set(results)-{"GENEL","2025/26","2026/27"}):
        if label.startswith("Gol "):continue
        r=results[label]
        keys=["A","D","commonA","commonD","sameA","sameD","1x2","ou","btts"] if label in ("GENEL","2025/26","2026/27") else ["A","D"] if label.startswith("20") else ["D"]
        for k in keys:
            n=r[k];w=r[k+"ok"]
            name=dict(A="Ana",D="DC",commonA="Ortak Ana",commonD="Ortak DC",sameA="Aynı Ana",sameD="Aynı DC",ou="2,5",btts="KG").get(k,k)
            data=f"{w}|{n-w}|{100*w/n:.2f}|{100*r[k+'prob']/n:.2f}|{r[k+'bs']/n:.4f}|{r[k+'ll']/n:.4f}" if n else "—|—|—|—|—|—"
            lines.append(f"|{label}|{name}|{r['n']}|{n}|{data}|")
    lines.extend(["","Diğer = ana seçimin MS veya KG olduğu maçlardaki 2,5 yönü.",
        "|Kapsam|N|Doğru|Olasılık toplamı|Beklenen toplam gol|Gerçek toplam gol|",
        "|---|---:|---:|---:|---:|---:|"])
    for label in sorted(k for k in results if k.startswith("Gol ")):
        r=results[label]
        lines.append(f"|{label}|{r['D']}|{r['Dok']}|{r['Dprob']:.4f}|{r['expected']:.4f}|{r['actual']}|")
    for scope,ref,key in [("Tümü","GENEL","ou"),("Seçilen","Seçilen ou","D")]:
        for suffix in ("","ok","prob"):
            total=sum(results[f"Gol {scope} Genel {side}"]["D"+suffix] for side in ("Alt","Üst"))
            assert abs(total-results[ref][key+suffix])<1e-6
    body="\n".join(lines)
    print(body)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as f:f.write(body+"\n")
