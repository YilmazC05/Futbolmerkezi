"""Observation time and provider closing time are different clocks."""
import math
from core import number, norm
from forecast_archive import instant
from markets import normalized_quote, quote_period

RESULTS = tuple("FT|1x2||" + o for o in "HDA")


COMPARED = frozenset(RESULTS + ("FT|ou|2.5|O", "FT|ou|2.5|U", "FT|btts||Y", "FT|btts||N"))
MAX_CHANGES = 30


def price(value):
    n = number(value)
    return n if n is not None and math.isfinite(n) and n > 1 else None


def eligible(r):
    return (r.get("is_live") is False and not isinstance(r.get("period"), bool)
            and (norm(r.get("market")) != "1x2" or
                 norm(quote_period(r)) in ("fulltime", "ft", "match")))


def closing(r, kick):
    if not kick or not eligible(r) or r.get("scope") not in ("pre-match", "latest"):
        return None
    options = []
    saved = r.get("close_snapshot") or {}
    if instant(saved.get("kickoff")) == kick:
        options.append(saved)
    options.append(dict(at=r.get("closing_at"), price=r.get("closing_decimal_odds"),
                        learned=r.get("last_observed_at"), kickoff=kick.isoformat()))
    valid = []
    for x in options:
        t, seen = instant(x["at"]), instant(x.get("learned"))
        if t and t <= kick and price(x["price"]) and (not x.get("learned") or seen and t <= seen):
            valid.append(x)
    return max(valid, key=lambda x: instant(x["at"]), default=None)


def observations(r, kick, cutoff):
    if not kick or not eligible(r) or r.get("scope") != "pre-match":
        return None
    if "pre_history" in r or "pre_latest" in r or r.get("pre_checked"):
        saved = list(r.get("pre_history", []))
        if r.get("pre_latest"):
            saved.append(r["pre_latest"])
        points = (x for x in saved if instant(x["kickoff"]) == kick)
    else:
        # Legacy history records local price changes, not provider update times.
        seen = instant(r.get("last_observed_at"))
        updated = instant(r.get("updated_at"))
        ok = not r.get("updated_at") or (updated and seen and updated <= seen)
        points = [dict(at=x[0], price=x[1]) for x in r.get("history") or []
                  if isinstance(x,(list,tuple)) and len(x)==2 and
                  (ok or seen and instant(x[0]) and instant(x[0]) < seen)]
        if ok and seen:
            points.append(dict(at=r["last_observed_at"], price=r.get("decimal_odds")))
    for x in points:
        t = instant(x["at"])
        if t and t < kick and t <= cutoff and price(x["price"]):
            yield x


def pre(r, kick, cutoff):
    return max(observations(r,kick,cutoff), key=lambda x:instant(x["at"]), default=None)


def capture(p, old, event, seen):
    # Retain existing protected data even on a date-less provider update.
    for name in ("pre_history", "pre_latest", "close_snapshot", "pre_checked"):
        if name in old:
            p[name] = old[name]
    kick = instant(event.get("date"))
    if not kick or not eligible(p):
        if p.get("scope") == "pre-match":
            p["pre_checked"] = True
        return
    if p["scope"] == "pre-match":
        p["pre_checked"] = True
        key = normalized_quote(p)
        track = key in COMPARED and (p.get("bookmaker_slug") or "consensus") == "consensus"
        history = list(old.get("pre_history", []))

        def remember(point):
            # Immutable prefix, including pre-existing lists longer than the cap.
            # The newest verified observation remains available even at capacity.
            if track and len(history) < MAX_CHANGES and (
                    not history or instant(history[-1]["kickoff"]) != kick
                    or price(history[-1]["price"]) != price(point["price"])):
                history.append(point)
            p["pre_latest"] = point

        if "pre_history" not in old and not old.get("pre_checked"):
            for prior in sorted(observations(old, kick, seen), key=lambda x:instant(x["at"])):
                remember(dict(prior, kickoff=kick.isoformat()))
        updated = instant(p.get("updated_at"))
        value = price(p["decimal_odds"])
        if (key and event["status"] == "upcoming" and seen < kick and value
                and (not p["updated_at"] or updated and updated <= seen)):
            remember(dict(at=seen.isoformat(), price=value, kickoff=kick.isoformat()))
        if track:
            p["pre_history"] = history
    prior = closing(old, kick)
    new = closing(p, kick)
    if prior and (not new or instant(prior["at"]) >= instant(new["at"])):
        new = prior
    if new:
        p["close_snapshot"] = new


def snapshot(rows, kick, cutoff=None, mode="pre", book="consensus"):
    cutoff = cutoff or kick
    out = {}
    for r in rows.values():
        if (r.get("bookmaker_slug") or "consensus") != book:
            continue
        x = closing(r, kick) if mode == "close" else pre(r, kick, cutoff)
        if not x:
            continue
        k = normalized_quote(r)
        t = instant(x["at"])
        if k and (k not in out or t > instant(out[k]["at"])):
            out[k] = dict(x, price=price(x["price"]), age_seconds=(cutoff-t).total_seconds())
    return out
