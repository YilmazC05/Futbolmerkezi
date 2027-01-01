#!/usr/bin/env python3
"""GitHub Actions collector: progressively fills current season, without leaking a token."""
from time import perf_counter
from collections import Counter
import argparse, json, os, sys
from pathlib import Path
from datetime import timedelta
from api import API, APIError, StopBudget
from core import *
from render import build, track_second
from fm_live_archive import replay
from model import update_independent
from official_calls import update_public
from markets import attach_quotes
from odds_snapshot import snapshot, RESULTS, instant
from ui_tr import normalize_player_stats
ROOT=Path(__file__).parent
CFG=json.loads((ROOT/"config.json").read_text())
STATE=ROOT/".state"/"state.json"

DIAG_CLOSING_IDS = {"209713", "209711"}

def fresh(s): return {"matches":{},"picks":{},"odds":{},"details":{},"teams":{},"standings":{},"leagues":{},"seasons":{},"stamps":{},"errors":[],"official_calls":{},"own_picks":{}}
def save(state):
    STATE.parent.mkdir(exist_ok=True)
    t=STATE.with_suffix(".tmp"); t.write_text(json.dumps(state,ensure_ascii=False,separators=(",",":"))); t.replace(STATE)
def due(s,key,hours):
    d=date(s["stamps"].get(key))
    return not d or (now()-d).total_seconds()>=hours*3600
def stamp(s,key): s["stamps"][key]=now().isoformat()
def attempt(s,key,fn,hours=24):
    if not due(s,key,hours): return False,None
    try:
        v=fn()
        stamp(s,key)
        return True,v
    except APIError as exc:
        if str(exc).startswith("401"): raise
        s["errors"].append(str(exc)); return False,None

def merge_event(s,r,code=None,season=None):
    e=project_event(r,code,season)
    if not e: return
    old=s["matches"].get(e["id"],{})
    # Live / date-list responses can omit fields; preserve known metadata/HT.
    for k in ("date","code","season","league_id","league_name","home","away","home_id","away_id","hh","ah","status"):
        if e[k] in (None,""): e[k]=old.get(k,e[k])
    if not e["date"] or not e["home_id"] or not e["away_id"]: return
    e["meta"]={**old.get("meta",{}),**e["meta"]}
    if e["status"]=="live" and e.get("hs") is not None and e.get("as") is not None:
        track_second(s,e,now())
    if e["status"] in ("live","finished") and old.get("status") in ("live","finished"):
        for k in ("hs","as","minute"):
            if e.get(k) is None: e[k]=old.get(k)
    s["matches"][e["id"]]=e
def choose_season(rows, wanted):
    # Season label and start date are authoritative (year alone may be an ending year).
    year=int("20"+wanted[-2:])-1
    matches=[]
    for r in rows:
        n=str(r.get("name","")); start=date(r.get("start_date"))
        if wanted in n or wanted[2:] in n or f"{year}/{str(year+1)[-2:]}" in n or (start and start.year==year and start.month>=5):
            matches.append(r)
    if len(matches)==1: return matches[0]
    return None

def odds_ttl(e, delta):
    if e["status"] == "live" or (e["status"] == "upcoming" and 0 < delta <= 3):
        return .5
    if -8 <= delta <= 48:
        return 1.5
    return 12 if e["status"] == "upcoming" else 720


def google_pre(s,e,at):
    from odds_snapshot import COMPARED, price
    from datetime import datetime, timezone
    import math
    if e.get("status")!="upcoming":return False
    kick=instant(e.get("date"))
    if not kick or not at<kick<=at+timedelta(minutes=30):return False
    eid=e["id"]
    ms=round(kick.timestamp()*1000)
    records=s.get("google_pre_v1") or {}
    if not isinstance(records,dict):return False
    for n in range(1,7):
        item=records.get(f"{eid}:{ms}:{n}")
        if not isinstance(item,dict) or item.get("source")!="google_consensus":continue
        if item.get("id")!=eid or item.get("kick")!=ms or item.get("slot")!=n:continue
        if item.get("kind")!="last_observed_pre_match":continue
        t=item.get("observed")
        if type(t)!=int or not 0<ms-t<=300000*n or not 0<=at.timestamp()*1000-t<=300000:continue
        prices=item.get("prices")
        if not isinstance(prices,dict) or set(prices)!=set("HDAOUYN"):continue
        if not all(type(x) in (float,int) and math.isfinite(x) and price(x) for x in prices.values()):continue
        seen=datetime.fromtimestamp(t/1000,timezone.utc)
        rows=[]
        for label,outcome in zip("HDAOUYN",("HOME","DRAW","AWAY","OVER","UNDER","YES","NO")):
            market="1x2" if label in "HDA" else "over_under" if label in "OU" else "btts"
            rows.append(dict(bookmaker_slug="consensus",market=market,period="FT",
                line=2.5 if label in "OU" else None,outcome=outcome,decimal_odds=prices[label],
                scope="pre-match",is_live=False))
        saved=s.get("odds",{}).get(eid,{})
        separate={key:r for key,r in saved.items() if key.startswith("google_pre|"+str(ms)+"|")}
        stage={key.split("|",2)[2]:dict(r) for key,r in separate.items()}
        update_odds(stage,rows,seen.isoformat(),e,requested_nonlive=True)
        if not COMPARED.issubset(snapshot(stage,kick,at)):continue
        dest=s.setdefault("odds",{}).setdefault(eid,{})
        for key,row in stage.items():
            row["fm_source"]="google_consensus"
            dest[f"google_pre|{ms}|{key}"]=row
        return True
    return False


def _closing_diag(eid, rows, kick, seen, status="complete"):
    from odds_snapshot import valid_period, price
    from markets import normalized_quote
    stats = Counter(valid_pairs=0, eligible_ok=0)
    for r in rows:
        if norm(r.get("market")) != "1x2":
            continue
        stats["rows_1x2"] += 1
        if (r.get("bookmaker_slug") or "consensus") != "consensus":
            stats["rej_other_book"] += 1
            continue
        if not valid_period(r):
            stats["rej_period_invalid"] += 1
            continue
        if normalized_quote(r) not in RESULTS:
            stats["rej_unknown_outcome"] += 1
            continue
        cp = price(r.get("closing_decimal_odds"))
        ct = instant(r.get("closing_at"))
        stats["has_price"] += int(r.get("closing_decimal_odds") is not None)
        stats["has_time"] += int(r.get("closing_at") is not None)
        flag = r.get("is_live")
        kind = ("absent" if "is_live" not in r else "null" if flag is None
                else "false" if flag is False else "true" if flag is True else "other")
        stats["live_" + kind] += 1
        if cp is None:
            stats["invalid_price"] += 1
        if not ct:
            stats["invalid_time"] += 1
        elif ct > min(kick, seen):
            stats["late_time"] += 1
        if cp is not None and ct and ct <= min(kick, seen):
            stats["valid_pairs"] += 1
            stats["pairs_live_" + kind] += 1
            if flag is False:
                stats["eligible_ok"] += 1
    print("FM_CLOSING_DIAG", eid, status, json.dumps(dict(stats), sort_keys=True))
    return stats


def diagnose_two_closings(s, api):
    """Explicit call only. No archive writes, no retry stamps. API usage is metered."""
    original = api.run_budget
    for eid in sorted(DIAG_CLOSING_IDS):
        event = s["matches"].get(eid, {})
        kick = instant(event.get("date"))
        if not kick or event.get("status") != "finished":
            print("FM_CLOSING_DIAG", eid, "skipped")
            continue
        if api.used >= original or api.state["quota"]["used"] >= api.daily_budget:
            raise StopBudget("Diagnostic budget exhausted")
        api.run_budget = api.used + 1
        rows = []
        try:
            rows.extend(api.pages("odds/", event_id=eid, bookmaker_slug="consensus", cursor=""))
            status = ("partial" if api._last_page_missing else
                      "complete" if rows else "empty")
        except StopBudget as exc:
            if ("429" in str(exc) or api.used >= original or
                    api.state["quota"]["used"] >= api.daily_budget or api.used < api.run_budget):
                raise
            status = "partial_or_transport_error"
        except APIError as exc:
            if str(exc).startswith("401"):
                raise
            status = "api_error"
        finally:
            api.run_budget = original
        _closing_diag(eid, rows, kick, now(), status)


def _can_retry_closing(s, fail_key, at):
    meta = s["stamps"].get(fail_key)
    if not isinstance(meta, dict):
        return True
    if int(meta.get("count", 0)) >= 3:
        return False
    last = date(meta.get("last_at"))
    return not last or (at - last).total_seconds() >= 3600


def _record_retry_fail(s, fail_key, at):
    meta = s["stamps"].get(fail_key)
    count = int(meta.get("count", 0)) if isinstance(meta, dict) else 0
    s["stamps"][fail_key] = {"count": count + 1, "last_at": at.isoformat()}


CLOSE_BOOKS = ("consensus", "bet365")


def _closing_v2(s, api, e, kick, book):
    from core import odds_projection
    from markets import normalized_quote
    from odds_snapshot import closing, price, valid_period

    eid = e["id"]
    prefix = f"closing_v2:{eid}:{kick.isoformat()}:{book}"
    failed = prefix + ":fail"
    if not _can_retry_closing(s, failed, now()):
        return
    before = api.used
    try:
        rows = list(api.pages("odds/", event_id=eid, bookmaker_slug=book,
                              market="1x2", is_live="false", cursor=""))
    except (APIError, StopBudget) as exc:
        if api.used > before:
            _record_retry_fail(s, failed, now())
        print("FM_CLOSING_RETRY", eid, book, type(exc).__name__)
        if isinstance(exc, StopBudget) or str(exc).startswith("401"):
            raise
        s["errors"].append(str(exc))
        return
    seen = now()
    if getattr(api, "_last_page_missing", True) or not rows:
        _record_retry_fail(s, failed, seen)
        print("FM_CLOSING_RETRY", eid, book,
              "partial" if getattr(api, "_last_page_missing", True) else "empty")
        return

    # Write only validated closing points. Never replace a pre-match or live row.
    stage = {}
    rejects = Counter()
    for row in rows:
        event = row.get("event_id", row.get("event"))
        if isinstance(event, dict):
            event = event.get("id")
        outcome = normalized_quote(row)
        if (str(event) != eid or row.get("bookmaker_slug") != book
                or row.get("_filtered_nonlive") is not True
                or not valid_period(row) or outcome not in RESULTS):
            rejects["identity_or_filter"] += 1
            continue
        if "is_live" not in row or not (row["is_live"] is False or
                (book == "consensus" and row["is_live"] is None)):
            rejects["live_flag"] += 1
            continue
        value = price(row.get("closing_decimal_odds"))
        at = instant(row.get("closing_at"))
        if not at or not value or at > kick or at > seen:
            rejects["price_or_time"] += 1
            continue
        k = f"close_v2|{book}|{kick.isoformat()}|{outcome}"
        point = dict(price=value, at=at.isoformat(), learned=seen.isoformat(),
                     kickoff=kick.isoformat(), source="bsd_filtered_close")
        p = odds_projection(dict(market="1x2", period="FT", outcome=row["outcome"],
            scope="filtered_close", bookmaker_slug=book, is_live=row["is_live"],
            closing_decimal_odds=value, closing_at=point["at"]))
        p.update(close_snapshot=point, last_observed_at=seen.isoformat(),
                 history=[], close_filter_verified=True)
        old = stage.get(k) or s["odds"].get(eid, {}).get(k, {})
        prior = closing(old, kick)
        if not prior or instant(prior["at"]) < at:
            stage[k] = p
    if stage:
        s["odds"].setdefault(eid, {}).update(stage)
    quotes = snapshot(s["odds"].get(eid, {}), kick, mode="close", book=book)
    found = sum(k in quotes for k in RESULTS)
    print("FM_CLOSING_RETRY", eid, book, "response=complete",
          f"verified={found}/3", "rejected=" + json.dumps(dict(rejects), sort_keys=True))
    if found == len(RESULTS):
        stamp(s, prefix)
        s["stamps"].pop(failed, None)
    else:
        _record_retry_fail(s, failed, seen)


def fetch_odds(s, api, e, ttl, retry=False):
    eid = e["id"]
    kick = instant(e["date"])
    if not kick:
        return
    key = "odds:" + eid
    scope = "latest" if retry or e["status"] not in ("finished","upcoming") else "pre-match"
    args = dict(event_id=eid, bookmaker_slug="consensus", cursor="")
    if scope == "pre-match":
        args["is_live"] = "false"

    def read():
        return [dict(r, scope=scope) for r in api.pages("odds/", **args)]

    if due(s,key,ttl) and google_pre(s,e,now()):
        print("FM_GOOGLE_SKIP",eid)
        store=s["odds"][eid]
        p=s["picks"].get(eid)
        check=now()
        if p and p.get("kind")=="observed" and check<kick:
            q=snapshot(store,kick,check).get("FT|1x2||"+p["pick"])
            if q:p.update(observed_price=q["price"],price_observed_at=q["at"])
        return
    ok, rows = attempt(s,key,read,ttl)
    if not ok or not rows:
        return
    seen = now()
    store = s["odds"].setdefault(eid,{})
    requested = scope == "pre-match" and args.get("is_live") == "false"
    if requested and e["status"] == "upcoming":
        counts = getattr(api, "raw_flags", None)
        if counts is not None:
            for row in rows:
                if norm(row.get("market")) == "1x2":
                    flag = row.get("is_live")
                    counts["absent" if "is_live" not in row else "null" if flag is None else
                           "false" if flag is False else "true" if flag is True else "other"] += 1
                    if row.get("_filtered_nonlive") is not True:
                        counts["filter_unconfirmed"] += 1
    update_odds(store,rows,seen.isoformat(),e,requested_nonlive=requested)
    p = s["picks"].get(eid)
    if p and p.get("kind") == "observed" and e["status"] == "upcoming" and seen < kick:
        quote = snapshot(store,kick,seen).get("FT|1x2||" + p["pick"])
        if quote:
            p.update(observed_price=quote["price"],price_observed_at=quote["at"])


def odds_diagnostics(state, at):
    """Aggregate only. Count cached rows, not API calls or unique providers."""
    from collections import Counter
    from odds_snapshot import eligible
    from markets import normalized_quote
    stats = Counter()
    for eid, e in state["matches"].items():
        kick = instant(e.get("date"))
        if not kick or e.get("status") != "upcoming" or not at < kick <= at+timedelta(hours=48):
            continue
        stats["fixtures"] += 1
        rows = state["odds"].get(eid, {})
        for r in rows.values():
            if norm(r.get("market")) != "1x2" or r.get("scope") != "pre-match":
                continue
            stats["rows"] += 1
            raw = r.get("period")
            if raw is None or (isinstance(raw,str) and not raw.strip()):
                stats["period_blank"] += 1
            live = r.get("is_live")
            if live is not False:
                stats["live_null" if live is None else "live_true" if live is True else "live_non_boolean"] += 1
            elif not eligible(r):
                stats["period_rejected"] += 1
                tag = norm(raw)
                if tag in ("0","all","regular","full","ht","sh","1h","2h"):
                    stats["period_"+tag] += 1
            elif (r.get("bookmaker_slug") or "consensus") != "consensus":
                stats["other_book"] += 1
            elif normalized_quote(r) not in RESULTS:
                stats["unknown_outcome"] += 1
            else:
                stats["eligible_rows"] += 1
                seen = instant(r.get("last_observed_at"))
                updated = instant(r.get("updated_at"))
                if not seen or seen >= kick or seen > at:
                    stats["bad_observation_time"] += 1
                elif r.get("updated_at") and (not updated or updated > seen):
                    stats["bad_provider_time"] += 1
        selected = snapshot(rows,kick,at)
        stats["filtered_prices"] += sum(selected.get(k,{}).get("source") == "filtered_pre" for k in RESULTS)
        stats["fixtures_with_%d_prices" % sum(k in selected for k in RESULTS)] += 1
    return dict(stats)


def priority_odds(s, api, current):
    t = now()
    hot, missing = [], []
    for e in s["matches"].values():
        if e.get("season") != current or e.get("code") not in s["leagues"]:
            continue
        kick = instant(e.get("date"))
        if not kick:
            continue
        delta = (kick-t).total_seconds()/3600
        eid = e["id"]
        if e["status"] == "live" or (e["status"] == "upcoming" and 0 < delta <= 48):
            last = date(s["stamps"].get("odds:"+eid))
            hot.append((odds_ttl(e,delta), last or t-timedelta(days=3650), abs(delta), eid))
        elif e["status"] == "finished" and 8 < -delta <= 168:
            for book in CLOSE_BOOKS:
                quotes = snapshot(s["odds"].get(eid, {}), kick, mode="close", book=book)
                if not all(k in quotes for k in RESULTS):
                    missing.append((delta, eid, book))
    # Leave room for predictions, fixture maintenance and enrichment on busy days.
    original = api.run_budget
    reserve = max(0, (original-api.used)//4)
    try:
        api.run_budget = original-reserve
        for ttl,_,_,eid in sorted(hot):
            if api.used >= api.run_budget:break
            fetch_odds(s,api,s["matches"][eid],ttl)
    except StopBudget as exc:
        if "429" in str(exc) or api.used < api.run_budget or not reserve:raise
    finally:
        api.run_budget = original
    # Charge each HTTP attempt including next pages against both budgets.
    limit = min(original, api.used+5)
    try:
        api.run_budget = limit
        for _,eid,book in sorted(missing):
            if api.used >= limit or s["quota"]["used"] >= api.daily_budget:
                break
            event = s["matches"][eid]
            _closing_v2(s, api, event, instant(event["date"]), book)
    except StopBudget as exc:
        if "429" in str(exc) or api.used < limit or limit == original:
            raise
    finally:
        api.run_budget = original


def league_windows(s, current, at):
    known, busy = set(), set()
    for e in s["matches"].values():
        code = e.get("code")
        if e.get("season") != current or code not in s["leagues"]:
            continue
        kick = date(e.get("date"))
        if not kick:
            busy.add(code)
            continue
        known.add(code)
        hours = (kick-at).total_seconds()/3600
        if (e.get("status") == "live" or -6 <= hours <= 48 or
                (-48 <= hours < -6 and not finished(e) and
                 e.get("status") not in ("cancelled","postponed"))):
            busy.add(code)
    return {c: .35 if c in busy or c not in known else 6 for c in s["leagues"]}


def player_baselines(s, current):
    latest = {}
    for e in s["matches"].values():
        if e.get("season") != current or not finished(e): continue
        t = date(e.get("date"))
        if not t: continue
        for side in ("home","away"):
            key = (e.get("code"), e.get(side+"_id"))
            if key not in latest or t > latest[key][0]:
                latest[key] = (t, [e["id"], e["hs"], e["as"]])
    return {k:v[1] for k,v in latest.items()}


def player_interval(cache, baseline):
    if not cache.get("players") or "last_result" not in cache: return 12
    if cache.get("last_result") != baseline:
        return 0
    return 24


def audit_history(s, active, at):
    # Compare scores only. Detailed form stats still need the provider.
    teams = {e[k] for e in active for k in ("home_id","away_id")}
    local = defaultdict(list)
    for m in s["matches"].values():
        if not finished(m): continue
        for k in ("home_id","away_id"):
            if m.get(k) in teams: local[m[k]].append(m)
    counts = Counter()
    def signature(rows):
        return [(m["id"],m["home_id"],m["away_id"],m["hs"],m["as"]) for m in rows[:10]]
    for e in active:
        for side in ("home","away"):
            tid=e[side+"_id"]
            rows=s["teams"].get(tid,{}).get("matches") or []
            checked=date(s["stamps"].get("teamhistory:"+tid))
            if not checked or not timedelta(0)<=at-checked<=timedelta(hours=8):
                counts["stale_or_missing"]+=1
                continue
            for venue in (None,side):
                ref=signature(previous(rows,e,tid,venue))
                own=signature(previous(local[tid],e,tid,venue))
                key="overall" if not venue else "venue"
                result="short_reference" if len(ref)<10 else "match" if ref==own else "different"
                counts[key+"_"+result]+=1
    print("FM_HISTORY",json.dumps(dict(counts),sort_keys=True))


def collect(s,api,history):
    today=now().date()
    league_signature=json.dumps([CFG["leagues"],CFG.get("league_ids",{})],sort_keys=True,ensure_ascii=True)
    if not s["leagues"] or s.get("league_signature")!=league_signature or due(s,"leagues",168):
        rows=list(api.pages("leagues/"))
        matched, errs=matches_mapping(CFG,rows)
        # Keep unresolved league rows explicitly visible without a guessed ID.
        s["leagues"]=matched
        s["league_signature"]=league_signature
        s["mapping_errors"]=errs
        stamp(s,"leagues")
        if errs: print("\n".join(errs))
    idcode={v:k for k,v in s["leagues"].items()}
    targets=CFG["seasons"] if history else CFG["seasons"][:1]
    # Current league schedule is bootstrapped before expensive data.
    for code,lid in s["leagues"].items():
        key="seasons:"+code
        if due(s,key,72) or (history and "history_seasons:"+code not in s["stamps"]):
            def get_seasons():
                raw=api.get(f"leagues/{lid}/seasons/")
                return raw if isinstance(raw,list) else (raw or {}).get("results",(raw or {}).get("seasons",[]))
            ok,rows=attempt(s,key,get_seasons,0)
            if ok:
                if history:stamp(s,"history_seasons:"+code)
                for t in targets:
                    v=choose_season(rows,t)
                    if v: s["seasons"][code+":"+t]=str(v["id"])
    current=targets[0]
    windows=league_windows(s,current,now())
    skipped_windows=0
    # Refresh the active window first, including fixtures, live and final scores.
    for code,lid in s["leagues"].items():
        sid=s["seasons"].get(code+":"+current)
        if not sid: continue
        key="window:"+code
        if windows[code]==6 and due(s,key,.35) and not due(s,key,6):
            skipped_windows+=1
        ok,rows=attempt(s,key,lambda: list(api.pages("events/",league_id=lid,season_id=sid,date_from=(today-timedelta(days=2)).isoformat(),date_to=(today+timedelta(days=7)).isoformat())),windows[code])
        if ok:
            for r in rows: merge_event(s,r,code,current)
    print("FM_WINDOW_DEFERRED",skipped_windows)
    ok,live=attempt(s,"live",lambda:api.get("events/live/"),.25)
    if ok and live:
        rows=live if isinstance(live,list) else live.get("results",live.get("events",[]))
        for r in rows:
            code=idcode.get(str(r.get("league_id"))) or s["matches"].get(str(r.get("id")),{}).get("code")
            if code: merge_event(s,r,code,current)
    # Capture the official public list and independent probabilities as soon as the current
    # fixture window is available. Additional requests must not delay kickoff snapshots.
    if s["matches"]:
        update_independent(s)
        update_public(s)
        save(s)
    priority_odds(s,api,current)
    for code,lid in s["leagues"].items():
        sid=s["seasons"].get(code+":"+current)
        if not sid: continue
        key="schedule:"+code+":"+current
        ok,rows=attempt(s,key,lambda:list(api.pages("events/",season_id=sid)),24)
        if ok:
            for r in rows: merge_event(s,r,code,current)
    # Fetch provider forecasts by league; first full season, then rolling window.
    for code,lid in s["leagues"].items():
        sid=s["seasons"].get(code+":"+current)
        if not sid: continue
        init="predinit:"+code
        short="predwindow:"+code
        if due(s,short,1.5):
            initial=init not in s["stamps"]
            params={"league_id":lid,"season_id":sid,"status":"all"} if initial else {"league_id":lid,"date_from":(today-timedelta(days=3)).isoformat(),"date_to":(today+timedelta(days=8)).isoformat()}
            ok,rows=attempt(s,short,lambda:list(api.pages("predictions/",**params)),1.5)
            if ok:
                for r in rows:
                    eid=str((r.get("event") or {}).get("id") or r.get("event_id") or "")
                    if eid in s["matches"]: update_pick(s,s["matches"][eid],r)
                if initial: stamp(s,init)
    # Official standings are current as-of retrieval; historical comparisons use prior matches only.
    for code,lid in s["leagues"].items():
        sid=s["seasons"].get(code+":"+current)
        if not sid: continue
        key="stand:"+code+":"+current
        ok,v=attempt(s,key,lambda:api.get(f"leagues/{lid}/standings/",season_id=sid),6)
        if ok and v: s["standings"][code+":"+current]=v
    # Optional older-season scores before detail enrichment, after current forecasts.
    if history:
        for code,lid in s["leagues"].items():
            for sea in targets[1:]:
                sid=s["seasons"].get(code+":"+sea)
                if not sid: continue
                key="history:"+code+":"+sea
                ok,rows=attempt(s,key,lambda:list(api.pages("events/",season_id=sid)),720)
                if ok:
                    for r in rows: merge_event(s,r,code,sea)
    # Current pre-match player totals for imminent fixtures. Team-season cache is shared;
    # copy the observation onto each match and never update it after kickoff.
    playercache=s.setdefault("player_season_cache",{})
    requests=0
    active=sorted((e for e in s["matches"].values() if e.get("code") in s["leagues"] and e.get("season")==current and e["status"]=="upcoming" and date(e["date"]) and now()<date(e["date"])<=now()+timedelta(days=2)),key=lambda e:e["date"])
    baselines=player_baselines(s,current)
    audit_history(s,active,now())
    deferred=set()
    attempted=set()
    for e in active:
        kick=date(e["date"]);lid=s["leagues"][e["code"]];sid=s["seasons"].get(e["code"]+":"+current)
        if not sid:continue
        for side in ("home","away"):
            if now()>=kick:break
            tid=e[side+"_id"];key=f"playerseason:{tid}:{lid}:{sid}"
            cache=playercache.get(key,{})
            stamp_time=date(cache.get("asof"))
            baseline=baselines.get((e["code"],tid))
            interval=player_interval(cache,baseline)
            if interval==0 and date(s["stamps"].get(key)) != stamp_time:
                interval=12
            if interval==24 and stamp_time and timedelta(hours=12)<=now()-stamp_time<timedelta(hours=24):
                deferred.add(key)
            if key not in attempted and requests<16 and (not stamp_time or now()-stamp_time>=timedelta(hours=interval)) and due(s,key,interval):
                if api.used>=api.run_budget-8: break
                attempted.add(key)
                requests+=1
                def get_player_totals():
                    raw=api.get(f"teams/{tid}/player-stats/",season_id=sid,league_id=lid)
                    if not raw: return {}
                    players=normalize_player_stats(raw)
                    while isinstance(raw,dict) and raw.get("next"):
                        raw=api.get(raw["next"])
                        if not raw: return {}
                        players.update(normalize_player_stats(raw))
                    return players
                ok,players=attempt(s,key,get_player_totals,interval)
                if ok and players:
                    cache={"asof":s["stamps"][key],"last_result":baseline,"players":players,"code":e["code"],"season":e["season"]}
                    playercache[key]=cache
            observed=date(cache.get("asof"))
            if observed and observed<kick and cache.get("players"):
                s["details"].setdefault(e["id"],{}).setdefault("player_season",{})[side]=cache
    print("FM_PLAYER_DEFERRED",len(deferred))
    # Match enrichment is a rotating queue. Live / near fixtures first, then unfilled archive.
    t=now()
    def priority(e):
        d=date(e["date"]) or t
        delta=(d-t).total_seconds()/3600
        recent=e["status"]=="live" or -30<=delta<=48
        last=date(s["stamps"].get("enriched:"+e["id"]))
        age=(t-last).total_seconds()/3600 if last else 10**6
        # A recently updated imminent match must not starve other unfilled matches.
        group=0 if recent else 1 if -168<=delta<=168 else 2
        if age<1.5 and group<2: group=3
        return (group,-age,abs(delta))
    for e in sorted(s["matches"].values(),key=priority):
        if e.get("season")!=current or e.get("code") not in s["leagues"]: continue
        d=date(e["date"]); eid=e["id"]
        if not d: continue
        delta=(d-t).total_seconds()/3600
        if delta>168: continue
        hot=e["status"]=="live" or -8<=delta<=48
        ttl=1.5 if hot else 12 if e["status"]=="upcoming" else 720
        if e["status"] != "live" and not (e["status"] == "upcoming" and 0 < delta <= 48):
            fetch_odds(s,api,e,odds_ttl(e,delta))
        # Fetch display-specific fields. No whole API dumps published.
        det=s["details"].setdefault(eid,{})
        for endpoint,h in [("detail",ttl),("h2h",168),("lineups",ttl),("metadata",24),("stats",ttl),("incidents",ttl)]:
            if endpoint in ("stats","incidents") and e["status"]=="upcoming": continue
            key=f"{endpoint}:{eid}"
            path=f"events/{eid}/"+("" if endpoint=="detail" else endpoint+"/")
            ok,v=attempt(s,key,lambda path=path:api.get(path),h)
            if not ok or not v: continue
            if endpoint=="detail":
                merge_event(s,v,e.get("code"),e.get("season"))
                # Detail may add fields not present in the event list.
            elif endpoint=="h2h":
                det["h2h"]={k:v.get(k) for k in ("total_matches","home_wins","draws","away_wins","avg_total_goals","recent_matches")}
            elif endpoint=="lineups":
                det["lineups"]={k:v.get(k) for k in ("lineup_status","lineups","unavailable_players","updated_at","beta")}
            elif endpoint=="metadata":
                det["metadata"]={k:v[k] for k in v if k in ("preview","ai_preview","match_preview","fun_facts","facts","key_facts","weather")}
            elif endpoint=="stats":
                det["stats"]={k:v.get(k) for k in ("stats","xg_estimated","shotmap","momentum","average_positions","xg_per_minute")}
            elif endpoint=="incidents":
                det["incidents"]=v if isinstance(v,list) else v.get("incidents",v.get("results",[]))
        # Overall form uses ALL competitions, with strict kickoff cutoff; team history is reused.
        # Historical listing only uses selected league data until enrichment is available.
        if delta>=-24*250:
            for side in ("home","away"):
                tid=e[side+"_id"]; cache=s["teams"].setdefault(tid,{})
                key="teamhistory:"+tid
                ok,raw=attempt(s,key,lambda:list(api.pages("events/",team_id=tid,status="finished",date_from=(today-timedelta(days=240)).isoformat(),date_to=today.isoformat())),8)
                if ok:
                    cache["matches"]=[p for r in raw if (p:=project_event(r)) is not None]
                key="squad:"+tid
                if e["status"]=="upcoming":
                    ok,v=attempt(s,key,lambda:api.get(f"teams/{tid}/squad/"),12)
                    if ok and v:
                        players=v if isinstance(v,list) else v.get("squad",v.get("players",v.get("results",[])))
                        cache["missing"]=[{k:p.get(k) for k in ("id","player_id","name","player","position","specific_position","availability","injury_type","injury_expected_return")} for p in players if p.get("availability") in ("injured","suspended","doubtful")]
                        cache["squad_checked"]=now().isoformat()
                for venue in ("all",side):
                    key=f"form:{eid}:{side}:{venue}"
                    if due(s,key,24 if hot else 168):
                        ok,v=attempt(s,key,lambda:api.get(f"teams/{tid}/form/",last=10,venue=venue,date_to=e["date"]),24 if hot else 168)
                        if ok and v: det.setdefault("forms",{})[side+":"+venue]=v.get("overall",{})
        ref=e.get("meta",{}).get("referee")
        rid=e.get("meta",{}).get("referee_id") or (ref.get("id") if isinstance(ref,dict) else None)
        if rid:
            key="ref:"+str(rid)
            ok,v=attempt(s,key,lambda:api.get(f"referees/{rid}/"),168)
            if ok and v:
                s.setdefault("referees",{})[str(rid)]={k:x for k,x in v.items() if not isinstance(x,list)}
        stamp(s,"enriched:"+eid)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--bootstrap",action="store_true")
    parser.add_argument("--history",action="store_true")
    parser.add_argument("--render-only",action="store_true")
    args=parser.parse_args()
    state=json.loads(STATE.read_text()) if STATE.exists() else fresh(CFG)
    if not args.render_only:
        token=os.getenv("BZZOIRO_TOKEN")
        if not token: sys.exit("BZZOIRO_TOKEN eksik. GitHub Actions secret olarak tan\u0131mlay\u0131n.")
        replay(state,track_second)
        state["errors"]=[]
        api=API(token,state,CFG["bootstrap_budget"] if args.bootstrap or not state["matches"] else CFG["run_budget"],CFG["request_budget"])
        api.raw_flags = Counter()
        started = perf_counter()
        rate_denial=False
        try:
            collect(state,api,args.history or CFG["history"])
        except StopBudget as ex:
            print(ex)
            rate_denial="429" in str(ex)
        except APIError as ex:
            if str(ex).startswith("401"): sys.exit(str(ex))
            state["errors"].append(str(ex)); print(ex)
        finally:
            print(f"Bu \u00e7al\u0131\u015ft\u0131rma: {api.used} istek; bug\u00fcnk\u00fc yerel saya\u00e7: {state.get('quota',{}).get('used',0)}.")
            if hasattr(api, "meter"):
                api.meter.report(api.used, state.get("quota", {}))
            print("1X2 (raw flags)", dict(api.raw_flags))
            print(f"collect {perf_counter()-started:.2f}s")
            started = perf_counter()
            # API collection is saved first: a public page failure must not discard scores.
            state["synced"]=now().isoformat()
            save(state)
        if state["matches"]:
            # Public-page selections are loaded independently; classification is never inferred from API.
            # Only predictions made and recorded before kickoff are frozen and counted prospectively.
            if not rate_denial:update_public(state)
            for eid, sel in state.get("official_calls",{}).items():
                e=state["matches"].get(eid)
                if e and e["status"]=="upcoming" and date(e["date"]) and now()<date(e["date"]) and sel.get("kind")=="observed":
                    prior={k:sel.get(k) for k in ("price","price_at","market_prob")}
                    attach_quotes([sel],{},verified=snapshot(state.get("odds",{}).get(eid,{}),date(e["date"]),now()))
                    if sel.get("price") is None:
                        sel.update({k:v for k,v in prior.items() if v is not None})
            own_count=update_independent(state)
            print("1X2 (48h, cache)", odds_diagnostics(state,now()))
            print(f"Ba\u011f\u0131ms\u0131z model: {own_count} yerel ma\u00e7 \u00f6ncesi kay\u0131t.")
            save(state)
    if not state["matches"]: sys.exit("Hen\u00fcz veri al\u0131namad\u0131; e\u015fle\u015fme/eri\u015fim raporunu Actions logunda kontrol edin.")
    if not args.render_only: print(f"public + models + save {perf_counter()-started:.2f}s")
    started = perf_counter()
    build(state,CFG,ROOT/"site",cache_dir=os.getenv("FM_RENDER_CACHE"))
    print(f"HTML {perf_counter()-started:.2f}s")
    print(f"{len(state['matches'])} ma\u00e7; {len(state['picks'])} sa\u011flay\u0131c\u0131 tahmini; {len(state['details'])} detay kayd\u0131.")
if __name__=="__main__": main()

