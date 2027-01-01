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


def valid_period(r):
    return (not isinstance(r.get("period"), bool)
            and (norm(r.get("market")) != "1x2" or
                 norm(quote_period(r)) in ("fulltime", "ft", "match")))


def eligible(r):
    return r.get("is_live") is False and valid_period(r)


def closing(r, kick):
    if r.get("scope") == "filtered_close":
        # Separate provider closing records never participate in pre-match prices.
        x = r.get("close_snapshot") or {}
        book = r.get("bookmaker_slug")
        if (not kick or instant(x.get("kickoff")) != kick
                or x.get("source") != "bsd_filtered_close"
                or r.get("close_filter_verified") is not True
                or book not in ("consensus", "bet365") or "is_live" not in r
                or not (r["is_live"] is False or (book == "consensus" and r["is_live"] is None))
                or not valid_period(r) or normalized_quote(r) not in RESULTS):
            return None
        at, learned = instant(x.get("at")), instant(x.get("learned"))
        if at and learned and at <= kick <= learned and price(x.get("price")):
            return x
        return None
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
    unknown = r.get("is_live") is None
    if not kick or not valid_period(r) or r.get("scope") != "pre-match":
        return
    if not unknown and r.get("is_live") is not False:
        return
    if unknown and not r.get("pre_checked"):
        return None
    if unknown or "pre_history" in r or "pre_latest" in r or r.get("pre_checked"):
        saved = list(r.get("pre_history", []))
        if r.get("pre_latest"):
            saved.append(r["pre_latest"])
        points = (x for x in saved if instant(x["kickoff"]) == kick
                  and (not unknown or x.get("source") == "filtered_pre"))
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


def capture(p, old, event, seen, *, filtered=False):
    # Retain existing protected data even on a date-less provider update.
    for name in ("pre_history", "pre_latest", "close_snapshot", "pre_checked"):
        if name in old:
            p[name] = old[name]
    kick = instant(event.get("date"))
    fallback = (filtered is True and p.get("is_live") is None and p.get("scope") == "pre-match"
                and valid_period(p) and normalized_quote(p) in COMPARED
                and (p.get("bookmaker_slug") or "consensus") == "consensus")
    if not kick or not (eligible(p) or fallback):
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

        if not fallback and "pre_history" not in old and not old.get("pre_checked"):
            for prior in sorted(observations(old, kick, seen), key=lambda x:instant(x["at"])):
                remember(dict(prior, kickoff=kick.isoformat()))
        updated = instant(p.get("updated_at"))
        value = price(p["decimal_odds"])
        if (key and event["status"] == "upcoming" and seen < kick and value
                and (p["updated_at"] in (None, "") or updated and updated <= seen)):
            point = dict(at=seen.isoformat(), price=value, kickoff=kick.isoformat())
            if fallback:
                point["source"] = "filtered_pre"
            remember(point)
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

