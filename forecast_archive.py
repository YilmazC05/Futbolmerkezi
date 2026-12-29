"""Per-fixture DC revisions. All timestamps are actual observations."""
from copy import deepcopy
from datetime import datetime
from core import TZ


def instant(value):
    try:
        t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return t if t.utcoffset() is not None else None
    except (TypeError, ValueError):
        return None


def valid(p, kick):
    t = instant(p.get("observed"))
    return (p.get("kind") == "observed" and t and t < kick
            and instant(p.get("kickoff")) == kick and (p.get("main") or {}).get("key"))


def append(a, p, legacy=False):
    kick = instant(a["kickoff"])
    if a.get("sealed_at") or a.get("locked") or not valid(p, kick):
        return False
    t = instant(p["observed"])
    if a.get("latest") and instant(a["latest"]["observed"]) >= t:
        return False
    a["latest"] = deepcopy(p)
    # Keep a compact immutable audit trail, not hundreds of score cells per poll.
    revision = {k: deepcopy(p[k]) for k in (
        "observed", "version", "main", "league_n", "training_cutoff", "xg_n",
        "home_goals", "away_goals", "prices_1x2") if k in p}
    revision["legacy"] = legacy
    a["history"].append(revision)
    local = t.astimezone(TZ)
    if (not legacy and not a.get("first") and local.date() == kick.astimezone(TZ).date()
            and local.hour >= 6):
        a["first"] = deepcopy(p)
        a["first_window"] = "06" if local.hour == 6 else "late"
    return True


def reconcile(state, e, at):
    eid = e["id"]
    kick = instant(e.get("date"))
    if not kick or not instant(at):
        return None
    store = state.setdefault("forecast_archive", {})
    a = store.get(eid)
    old = state.get("own_picks", {}).get(eid)
    if not a and not old and (e["status"] != "upcoming" or kick <= at):
        return None
    if not a or instant(a["kickoff"]) != kick:
        previous = []
        if a:
            previous = a.get("previous", []) + [{k:v for k,v in a.items() if k != "previous"}]
        elif old and instant(old.get("kickoff")) != kick:
            previous = [{"kickoff": old.get("kickoff"), "legacy": deepcopy(old)}]
        a = store[eid] = dict(kickoff=e["date"], history=[], previous=previous)
        if old and not previous and valid(old, kick) and instant(old["observed"]) <= at:
            append(a, old, legacy=True)
        elif old and not previous:
            a["legacy"] = deepcopy(old)
    if (at >= kick or e["status"] in ("live", "finished")) and not a.get("sealed_at"):
        a["sealed_at"] = at.isoformat()
        if a.get("latest"):
            a["locked"] = deepcopy(a["latest"])
    return a


def current(state, e):
    a = state.get("forecast_archive", {}).get(e["id"])
    if a:
        if instant(a["kickoff"]) != instant(e.get("date")):
            return None
        return a.get("locked") or a.get("latest")
    return state.get("own_picks", {}).get(e["id"])


def protect(before, after):
    """Check old revisions, including archived schedules, before encryption."""
    store = after.get("forecast_archive", {})
    if "forecast_archive" in before and "forecast_archive" not in after:
        raise ValueError("missing forecast archive")
    if not isinstance(store, dict):
        raise ValueError("forecast_archive")
    for eid, rows in before.get("odds", {}).items():
        saved = after.get("odds", {}).get(eid, {})
        for key, row in rows.items():
            if key not in saved:
                raise ValueError("odds row lost")
            history = row.get("pre_history", [])
            if saved[key].get("pre_history", [])[:len(history)] != history:
                raise ValueError("odds history changed")
            close = row.get("close_snapshot")
            if close and instant(close["kickoff"]) == instant(after["matches"].get(eid, {}).get("date")):
                new = saved[key].get("close_snapshot")
                if not new or instant(new["at"]) < instant(close["at"]):
                    raise ValueError("closing snapshot lost")
    for eid, old in before.get("forecast_archive", {}).items():
        new = store[eid]
        prev = old.get("previous", [])
        if new["previous"][:len(prev)] != prev:
            raise ValueError("schedule history")
        if len(new["previous"]) > len(prev):
            new = new["previous"][len(prev)]
        for k in ("kickoff", "legacy", "first", "first_window", "locked", "sealed_at"):
            if k in old and old[k] != new.get(k):
                raise ValueError("changed " + k)
        h = old["history"]
        if new["history"][:len(h)] != h or (old.get("sealed_at") and new["history"] != h):
            raise ValueError("forecast history")
        if new["history"] == h and old.get("latest") != new.get("latest"):
            raise ValueError("forecast changed without revision")
    for eid, a in store.items():
        kick = instant(a["kickoff"])
        if not kick or kick != instant(after["matches"][eid]["date"]):
            raise ValueError("forecast schedule")
        last = None
        for r in a["history"]:
            t = instant(r["observed"])
            if not t or t >= kick or (last and t <= last):
                raise ValueError("forecast chronology")
            last = t
        p = a.get("latest")
        if bool(p) != bool(last) or (p and (not valid(p, kick) or
                instant(p["observed"]) != last or p != after["own_picks"][eid]
                or p["main"] != a["history"][-1]["main"])):
            raise ValueError("forecast projection")
        if a.get("locked") != (p if a.get("sealed_at") else None):
            raise ValueError("forecast lock")
        first = next((r for r in a["history"] if not r["legacy"]
                      and instant(r["observed"]).astimezone(TZ).date() == kick.astimezone(TZ).date()
                      and instant(r["observed"]).astimezone(TZ).hour >= 6), None)
        if bool(first) != bool(a.get("first")):
            raise ValueError("daily snapshot missing or spurious")
        if first and (a["first"]["observed"] != first["observed"] or first["main"] != a["first"]["main"]):
            raise ValueError("daily snapshot mismatch")
        if a.get("first") and not valid(a["first"], kick):
            raise ValueError("first")
