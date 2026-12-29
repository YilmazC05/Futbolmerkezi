"""Data projection, chronology and grading. No predictions are invented."""
import re, unicodedata
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from collections import defaultdict

TZ = ZoneInfo("Europe/Istanbul")
def now(): return datetime.now(timezone.utc)
def date(s):
    try:
        d=datetime.fromisoformat(str(s).replace("Z","+00:00"))
        return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d
    except (ValueError,TypeError): return None
def day(s):
    d=date(s)
    return d.astimezone(TZ).date().isoformat() if d else ""
def norm(s):
    s=unicodedata.normalize("NFKD",str(s)).encode("ascii","ignore").decode().lower()
    return re.sub(r"[^a-z0-9]","",s)
def name(v): return v.get("name",v.get("short_name","")) if isinstance(v,dict) else str(v or "")
def integer(v):
    try: return int(v) if v is not None and not isinstance(v,bool) else None
    except (ValueError,TypeError): return None
def number(v):
    if isinstance(v,dict): v=v.get("actual",v.get("value"))
    try: return float(v) if v is not None and not isinstance(v,bool) else None
    except (ValueError,TypeError): return None
def first(d,*keys):
    for k in keys:
        if d.get(k) is not None: return d[k]
    return None
def team_id(r,side):
    v=r.get(side+"_team_id")
    t=r.get(side+"_team")
    return str(v if v is not None else t.get("id","") if isinstance(t,dict) else "")
def project_event(r, code=None, season=None):
    if not isinstance(r,dict) or not r.get("id"): return None
    status=str(r.get("status","")).lower().replace("_","")
    status={"notstarted":"upcoming","inprogress":"live","ended":"finished","completed":"finished","canceled":"cancelled"}.get(status,status)
    period=r.get("period")
    phase=norm(status)
    if phase in ("1sthalf","firsthalf","2ndhalf","secondhalf"):
        status="live"
        period="2H" if phase in ("2ndhalf","secondhalf") else "1H"
    meta={k:r[k] for k in ("referee","referee_id","venue","home_coach","away_coach","weather","pitch_condition","attendance","neutral_ground","is_derby","travel_distance","group_name","round_name","stage","extra_time_score","penalty_shootout") if r.get(k) is not None}
    ht=r.get("half_time_score",r.get("halftime_score"))
    ht=ht if isinstance(ht,dict) else {}
    return {"id":str(r["id"]),"code":code,"season":season,"league_id":str(r.get("league_id") or ""),"league_name":name(r.get("league_name") or r.get("league")),
       "date":r.get("event_date") or r.get("date"),"status":status,"home":name(r.get("home_team") or r.get("home")),"away":name(r.get("away_team") or r.get("away")),
       "home_id":team_id(r,"home"),"away_id":team_id(r,"away"),"hs":integer(r.get("home_score")),"as":integer(r.get("away_score")),
       "hh":integer(first(r,"home_score_ht","home_ht_score","home_score_half_time","home_halftime_score","home_score_halftime","ht_home_score") if first(r,"home_score_ht","home_ht_score","home_score_half_time","home_halftime_score","home_score_halftime","ht_home_score") is not None else ht.get("home")),
       "ah":integer(first(r,"away_score_ht","away_ht_score","away_score_half_time","away_halftime_score","away_score_halftime","ht_away_score") if first(r,"away_score_ht","away_ht_score","away_score_half_time","away_halftime_score","away_score_halftime","ht_away_score") is not None else ht.get("away")),
       "minute":integer(r.get("current_minute")),"period":period,"meta":meta}
def finished(e): return e.get("status")=="finished" and e.get("hs") is not None and e.get("as") is not None
def outcome(e):
    if not finished(e): return None
    return "H" if e["hs"]>e["as"] else "A" if e["hs"]<e["as"] else "D"
def side_result(e,team):
    if not finished(e): return None
    if e["home_id"]==team: gf,ga=e["hs"],e["as"]
    elif e["away_id"]==team: gf,ga=e["as"],e["hs"]
    else: return None
    return ("G" if gf>ga else "B" if gf==ga else "M",gf,ga)
def previous(rows, e, team, venue=None, same_league=False):
    cutoff=date(e["date"])
    if not cutoff: return []
    found={}
    for b in rows:
        t=date(b.get("date"))
        if not t or t>=cutoff or b["id"]==e["id"] or not finished(b): continue
        if team not in (b["home_id"],b["away_id"]): continue
        if venue and b[venue+"_id"]!=team: continue
        if same_league and (b.get("code")!=e.get("code") or b.get("season")!=e.get("season")): continue
        found[b["id"]]=b
    return sorted(found.values(),key=lambda x:date(x["date"]),reverse=True)
def averages(rows,team):
    ss=[side_result(r,team) for r in rows]; ss=[s for s in ss if s]
    if not ss: return {"n":0}
    n=len(ss)
    h=[(r["hh"],r["ah"]) if r["home_id"]==team else (r["ah"],r["hh"]) for r in rows if r.get("hh") is not None and r.get("ah") is not None]
    return {"n":n,"gf":sum(x[1] for x in ss)/n,"ga":sum(x[2] for x in ss)/n,"g":sum(x[0]=="G" for x in ss),"b":sum(x[0]=="B" for x in ss),"m":sum(x[0]=="M" for x in ss),
        "o25":sum(x[1]+x[2]>2 for x in ss)/n*100,"btts":sum(x[1]>0 and x[2]>0 for x in ss)/n*100,"clean":sum(x[2]==0 for x in ss)/n*100,
        "ht_gf":sum(x[0] for x in h)/len(h) if h else None,"ht_ga":sum(x[1] for x in h)/len(h) if h else None,"ht_n":len(h),"sh_gf":sum((side_result(r,team)[1]- (r["hh"] if r["home_id"]==team else r["ah"])) for r in rows if r.get("hh") is not None and r.get("ah") is not None)/len(h) if h else None,"sh_ga":sum((side_result(r,team)[2]- (r["ah"] if r["home_id"]==team else r["hh"])) for r in rows if r.get("hh") is not None and r.get("ah") is not None)/len(h) if h else None}
def forecast(r):
    if not isinstance(r,dict): return None
    m=r.get("markets") or {}; mr=m.get("match_result") or {}
    probs={k:number(mr.get("prob_"+f)) for k,f in (("H","home"),("D","draw"),("A","away"))}
    if any(v is None or v<0 or v>100 for v in probs.values()) or not 98 <= sum(probs.values()) <= 102: return None
    pick=mr.get("predicted")
    if pick not in probs: pick=max(probs,key=probs.get)
    return {"pick":pick,"probs":probs,"goals":m.get("expected_goals"),"totals":m.get("over_under"),"btts":m.get("btts"),"score":m.get("score"),"corners":m.get("corners"),"dnb":m.get("draw_no_bet"),"updated":r.get("updated_at"),"created":r.get("created_at"),"version":(r.get("model") or {}).get("version"),"confidence":(r.get("model") or {}).get("confidence")}
def update_pick(state,e,r,observed=None):
    p=forecast(r)
    if not p: return
    observed=observed or now()
    kick, updated=date(e["date"]),date(p["updated"])
    key=e["id"]; old=state["picks"].get(key)
    if old and old.get("kind")=="observed" and date(old.get("observed")) and date(old["observed"])>=observed:return
    if old and old.get("kind")=="observed" and updated and updated>observed:return
    # Once kickoff has passed, never overwrite a verified pre-match snapshot.
    if old and old.get("kind")=="observed" and (not kick or observed>=kick or e["status"]!="upcoming"): return
    if not kick: return
    if observed<kick and e["status"]=="upcoming" and (updated is None or updated<=observed):
        p["kind"]="observed"
    elif updated and updated<kick:
        p["kind"]="provider_archive"
    else:
        p["kind"]="unverified"
    if old and old.get("kind") in ("observed","provider_archive") and p["kind"]=="unverified": return
    p["observed"]=observed.isoformat()
    if old and old.get("kind")=="observed" and p["kind"]=="observed" and old.get("pick")==p["pick"] and old.get("observed_price") is not None:
        p["observed_price"]=old["observed_price"]
        p["price_observed_at"]=old.get("price_observed_at")
    state["picks"][key]=p
def verdict(e,p):
    if not p or p.get("kind")=="unverified": return "unknown"
    actual=outcome(e)
    if not actual: return "pending" if e["status"] in ("upcoming","live") else "unknown"
    return "win" if p["pick"]==actual else "loss"
def odds_projection(r):
    if not isinstance(r,dict): return None
    n=number(r.get("decimal_odds"))
    if n is None and r.get("closing_decimal_odds") is None: return None
    return {k:r.get(k) for k in ("bookmaker_slug","market","market_name","period","line","outcome","outcome_name","decimal_odds","opening_decimal_odds","previous_decimal_odds","closing_decimal_odds","movement","opening_at","closing_at","updated_at","bookmaker_count","is_live","push","scope")}
def odds_key(r): return "|".join(str(r.get(k)) if r.get(k) is not None else "" for k in ("market","period","line","outcome","is_live","scope"))
def update_odds(storage, rows, observed, event=None, *, requested_nonlive=False):
    from odds_snapshot import capture, instant, price
    seen = instant(observed)
    if not seen: return
    for row in rows:
        p=odds_projection(row)
        if not p: continue
        k=odds_key(p)
        if p.get("bookmaker_slug") not in (None,"","consensus"):
            k += "|" + str(p["bookmaker_slug"])
        old=storage.get(k,{})
        last=instant(old.get("last_observed_at"))
        if last and last>=seen: continue
        p["last_observed_at"]=observed
        if event:
            capture(p,old,event,seen,filtered=requested_nonlive is True and row.get("_filtered_nonlive") is True)
        hist=old.get("history",[])
        n=price(p["decimal_odds"])
        if n is not None and (not hist or hist[-1][1]!=n):
            hist=(hist+[[observed,n]])[-30:]
        p["history"]=hist; storage[k]=p
def is_fulltime(r):
    v=norm(r.get("period") or "full-time")
    return v in ("fulltime","ft","match","0","all","full","regular")
def offered_price(odds,pick,finished_match=False):
    target={"H":"HOME","D":"DRAW","A":"AWAY"}[pick]
    rows=[r for r in odds.values() if norm(r.get("market"))=="1x2" and r.get("outcome")==target and is_fulltime(r)]
    rows.sort(key=lambda r:r.get("scope")!="pre-match" if finished_match else r.get("scope")=="pre-match")
    for r in rows:
        v=number(r.get("closing_decimal_odds") if finished_match else r.get("decimal_odds"))
        if v is not None:return v
    return None
def matches_mapping(cfg, leagues):
    result={}; errors=[]
    for code, country, api_country, title, aliases in cfg["leagues"]:
        country_keys={norm(api_country)}
        if api_country=="Turkey": country_keys.update(("turkiye","tr"))
        if api_country=="Europe": country_keys.update(("uefa","international"))
        names={norm(a) for a in aliases}
        rows=[l for l in leagues if norm(name(l.get("country"))) in country_keys and norm(l.get("name")) in names and not l.get("is_women")]
        override=cfg.get("league_ids",{}).get(code)
        if override is not None:
            rows=[l for l in leagues if str(l.get("id"))==str(override) and not l.get("is_women")]
        if len(rows)==1: result[code]=str(rows[0]["id"])
        else: errors.append(f"{code}: {len(rows)} e\u015fle\u015fme. config.json league_ids ile do\u011frulay\u0131n.")
    if len(set(result.values()))!=len(result): raise ValueError("Ayn\u0131 lig ID'si iki koda e\u015fle\u015fti.")
    return result,errors
