"""Common market keys, grading, quoted prices and BSD >=80% reconstruction."""
from core import number, norm, finished, date, now
import math

PERIODS={"FT":"Maç","HT":"İlk yarı","SH":"İkinci yarı"}
OUT={"H":"1","D":"X","A":"2","O":"Üst","U":"Alt","Y":"Var","N":"Yok","HD":"1X","HA":"12","DA":"X2"}
GROUPS={"core":"Temel marketler","totals":"Diğer gol marketleri","halves":"Yarı ve takım marketleri","combined":"Birleşik marketler","score":"Doğru skor","bsd":"BSD ≥ %80"}
def code(period,market,line,outcome): return f"{period}|{market}|{line}|{outcome}"
def parse(key): return key.split("|",3)
def title(key):
    period,market,line,out=parse(key)
    prefix="" if period=="FT" else PERIODS.get(period,period)+" "
    if market=="1x2":return prefix+"MS "+OUT.get(out,out) if period=="FT" else prefix+"sonucu "+OUT.get(out,out)
    if market=="ou":return prefix+f"{line} "+OUT[out]
    if market=="btts":return prefix+"KG "+OUT[out]
    if market=="dc":return prefix+"Çifte şans "+OUT[out]
    if market in ("teamh","teama"):return prefix+("Ev sahibi" if market=="teamh" else "Deplasman")+f" {line} "+OUT[out]
    if market=="resultbtts":
        x,y=out.split("+");return "MS "+OUT[x]+" ve KG "+OUT[y]
    if market=="resultou":
        x,y=out.split("+");return "MS "+OUT[x]+f" ve {line} "+OUT[y]
    if market=="htft":
        x,y=out.split("+");return "İY/MS "+OUT[x]+"/"+OUT[y]
    if market=="score":return prefix+"Skor "+out
    return prefix+market+" "+line+" "+out

def result(h,a):return "H" if h>a else "A" if h<a else "D"
def condition(key, h,a,hh=None,ah=None):
    """Boolean settlement for complete regulation scores, None if missing."""
    period,market,line,out=parse(key)
    if h is None or a is None:return None
    if market=="htft":
        if hh is None or ah is None:return None
        return out==result(hh,ah)+"+"+result(h,a)
    if period=="HT":
        if hh is None or ah is None:return None
        h,a=hh,ah
    if period=="SH":
        if hh is None or ah is None:return None
        h,a=h-hh,a-ah
        if h<0 or a<0:return None
    if market=="1x2":return result(h,a)==out
    if market=="dc":return result(h,a) in out
    if market=="ou":return (h+a>float(line))==(out=="O")
    if market=="btts":return (h>0 and a>0)==(out=="Y")
    if market in ("teamh","teama"):return ((h if market=="teamh" else a)>float(line))==(out=="O")
    if market=="resultbtts":
        x,y=out.split("+");return result(h,a)==x and ((h>0 and a>0)==(y=="Y"))
    if market=="resultou":
        x,y=out.split("+");return result(h,a)==x and ((h+a>float(line))==(y=="O"))
    if market=="score":return out==f"{h}-{a}"
    return None

def grade(event,selection,verified=True):
    if not selection or not verified:return "unknown"
    if not finished(event):
        if event.get("status") in ("upcoming","live"):
            if event["status"]=="live":
                p,m,line,out=parse(selection["key"]); h=event.get("hs");a=event.get("as")
                if p=="FT" and h is not None and a is not None and (
                    (m=="ou" and out=="O" and h+a>float(line)) or (m=="btts" and out=="Y" and h>0 and a>0) or (m=="teamh" and out=="O" and h>float(line)) or (m=="teama" and out=="O" and a>float(line))
                ):return "provisional"
            return "pending"
        return "unknown"
    v=condition(selection["key"],event.get("hs"),event.get("as"),event.get("hh"),event.get("ah"))
    return "unknown" if v is None else "win" if v else "loss"

def candidate(key,p,group="bsd"):
    if p is None or not math.isfinite(p) or p < -1e-8 or p > 100+1e-8:return None
    return {"key":key,"group":group,"label":title(key),"prob":round(max(0,min(100,p)),4)}

def bsd_candidates(p, threshold=80):
    """Reconstruct high-confidence options from documented API fields.
    The public predictions webpage does not supply an official call ID in REST v2.
    """
    if not p:return []
    values={}
    probs=p.get("probs") or {}
    for k in ("H","D","A"):
        if k in probs:values[code("FT","1x2","",k)]=number(probs[k])
    if all(number(probs.get(k)) is not None for k in ("H","D","A")):
        total=sum(float(probs[k]) for k in ("H","D","A"))
        if total>0:
            for k in ("HD","HA","DA"):
                values[code("FT","dc","",k)]=100*sum(float(probs[x]) for x in k)/total
    for line in (.5,1.5,2.5,3.5,4.5):
        suffix=str(int(line*10)).zfill(2)
        value=number((p.get("totals") or {}).get("prob_over_"+suffix))
        if value is not None and 0<=value<=100:
            values[code("FT","ou",str(line),"O")]=value;values[code("FT","ou",str(line),"U")]=100-value
    v=number((p.get("btts") or {}).get("prob_yes"))
    if v is not None and 0<=v<=100:
        values[code("FT","btts","","Y")]=v;values[code("FT","btts","","N")]=100-v
    items=[x for k,v in values.items() if v is not None and v>=threshold and (x:=candidate(k,v)) is not None]
    return sorted(items,key=lambda x:(-x["prob"],x["key"]))

def quote_period(row):
    # BSD legacy default. Never map an explicit unknown period to FT.
    raw = row.get("period")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return "FT"
    return raw


def normalized_quote(row):
    """Interpret documented BSD odds vocabulary; use the legacy default for blank periods."""
    p=norm(quote_period(row))
    if p in ("ft","fulltime","match","0","all","full","regular"):period="FT"
    elif p in ("ht","1h","firsthalf","half1","1sthalf","1"):period="HT"
    elif p in ("sh","2h","secondhalf","half2","2ndhalf","2"):period="SH"
    else:return None
    m=norm(row.get("market")); o=norm(row.get("outcome"))
    l=number(row.get("line")); out=None; line=""
    if m=="1x2":
        market="1x2";out={"home":"H","h":"H","1":"H","draw":"D","d":"D","x":"D","away":"A","a":"A","2":"A"}.get(o)
    elif m in ("btts","bothteamstoscore"):
        market="btts";out={"yes":"Y","y":"Y","no":"N","n":"N"}.get(o)
    elif m=="doublechance":
        market="dc";out={"1x":"HD","12":"HA","x2":"DA"}.get(o)
    elif m.startswith("overunder") or m in ("totalgoals","goals"):
        market="ou";out={"over":"O","under":"U"}.get(o)
        if l is None:
            suffix=m.removeprefix("overunder")
            if suffix in ("05","15","25","35","45"):l=int(suffix)/10
        if l is None:return None
        line=str(l)
    else:return None
    if not out:return None
    return code(period,market,line,out)

def quote_dict(odds):
    q={}
    # Newest prematch-only observations; no mixed or closing price used as a pre-match snapshot.
    for r in odds.values():
        if r.get("scope")!="pre-match" or r.get("is_live") is True:continue
        k=normalized_quote(r);v=number(r.get("decimal_odds"))
        if not k or v is None or not math.isfinite(v) or v<=1:continue
        ts=r.get("last_observed_at") or r.get("updated_at")
        if k not in q or str(ts or "")>=str(q[k].get("at") or ""):
            q[k]={"price":v,"at":ts}
    return q

def attach_quotes(items, odds, *, verified=None):
    """Market probabilities use complete mutually exclusive groups; no fabricated odds."""
    q=quote_dict(odds) if verified is None else verified
    for x in items:
        key=x["key"];p,m,line,out=parse(key)
        price=q.get(key)
        if price:
            x["price"]=price["price"];x["price_at"]=price["at"]
        else:
            x["price"]=None;x["price_at"]=None
        if m=="1x2":outs=("H","D","A")
        elif m=="ou":outs=("O","U")
        elif m=="btts":outs=("Y","N")
        elif m=="dc":outs=("H","D","A")
        else:continue
        group_keys=[code(p,"1x2" if m=="dc" else m,line,o) for o in outs]
        if all(k in q for k in group_keys):
            inv={o:1/q[k]["price"] for o,k in zip(outs,group_keys)}
            den=sum(inv.values())
            fair=sum(inv[o] for o in out)/den if m=="dc" else inv[out]/den
            x["market_prob"]=round(fair*100,4)
        else:x["market_prob"]=None
    return items

def prepare_bsd(p,odds):
    if not p:return []
    return attach_quotes(bsd_candidates(p),odds)

def freeze_bsd(state,event):
    """Update high-confidence selections only before kickoff; archive is probability-only."""
    p=state.get("picks",{}).get(event["id"])
    if not p:return
    kick=date(event.get("date"));t=now()
    if not kick:return
    if "calls" in p and (event["status"]!="upcoming" or t>=kick):return
    if event["status"]=="upcoming" and t<kick and p.get("kind")=="observed":
        p["calls"]=prepare_bsd(p,state.get("odds",{}).get(event["id"],{}))
    else:
        p["calls"]=bsd_candidates(p)
