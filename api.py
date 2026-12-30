"""Small bounded BSD v2 client. Token is only read from the process environment."""
import json, time, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timezone

from collections import Counter


def football_fields(value):
    """Only the documented BSD structured field subset. Unknown syntax is ignored."""
    if not isinstance(value, str) or len(value) > 4096:
        return {}
    found = None
    for member in value.split(","):
        name, *parts = member.strip().split(";")
        if not (name.startswith('"') and name.endswith('"') and
                name[1:-1].isascii() and name[1:-1].replace("-", "").isalnum()):
            return {}
        fields = {}
        for part in parts:
            key, sep, number = part.strip().partition("=")
            if (not sep or not key.isalpha() or key in fields or not number.isascii()
                    or not number.isdecimal() or len(number) > 15):
                return {}
            fields[key] = int(number)
        if name == '"football"':
            if found is not None:
                return {}
            found = fields
    return found or {}


class Meter:
    """Per-run aggregates only. Never retain headers, URLs, tokens or response bodies."""
    def __init__(self):
        self.counts = Counter()
        self.by_event = Counter()
        self.last_rate = {}
        self.category = 'other'
        self.event = None

    def headers(self, response, attempt):
        try:
            headers = response.headers
            rate = football_fields(headers.get("RateLimit"))
            policy = football_fields(headers.get("RateLimit-Policy"))
            if 'r' in rate:
                self.counts['rate_samples'] += 1
                self.last_rate = dict(attempt=attempt, remaining=rate['r'], reset_seconds=rate.get('t'))
                if policy.get('w') == 86400 and policy.get('q',0) >= rate['r']:
                    self.last_rate.update(limit=policy['q'], account_used=policy['q']-rate['r'])
            if getattr(response, 'code', None) == 429:
                delay = headers.get("Retry-After")
                if isinstance(delay,str) and delay.isascii() and delay.isdigit() and len(delay)<=9:
                    self.counts['retry_after_seconds'] = int(delay)
        except Exception:
            self.counts['header_errors'] += 1

    def attempt(self, category, retry):
        self.counts[category+'_http'] += 1
        if retry:
            self.counts['retries'] += 1
        if self.event is not None:
            self.by_event[self.event] += 1

    def received(self, category, data):
        if category == 'other':
            return
        self.counts[category+'_pages'] += 1
        if isinstance(data, dict) and data.get("next"):
            self.counts[category+'_with_next'] += 1
        rows = data if isinstance(data,list) else data.get('results',data.get('events',[])) if isinstance(data,dict) else []
        if not isinstance(rows, list):
            return
        self.counts[category+'_rows'] += len(rows)
        if category == 'live':
            return
        for row in rows:
            if not isinstance(row,dict):
                continue
            if row.get('closing_at') and row.get('closing_decimal_odds') is not None:
                self.counts[category+'_closing_pair_present'] += 1

    def report(self, total, quota):
        costs = list(self.by_event.values())
        print('FM_KOTA', json.dumps(dict(local_day=quota.get('day'), local_used=quota.get('used'),
              run_http=total, last_provider_sample=self.last_rate or None,
              odds_events=len(costs), odds_http_per_event=round(sum(costs)/len(costs),3) if costs else None,
              odds_max_http=max(costs,default=None), counts=dict(self.counts)),sort_keys=True))


BASE = "https://sports.bzzoiro.com/api/v2/"
class StopBudget(Exception): pass
class APIError(Exception): pass

class API:
    def __init__(self, token, state, run_budget=110, daily_budget=6000):
        self.token, self.state = token, state
        self.run_budget, self.daily_budget, self.used = run_budget, daily_budget, 0
        self.last = 0
        self.meter = Meter()
        today = datetime.now(timezone.utc).date().isoformat()
        if state.get("quota", {}).get("day") != today:
            state["quota"] = {"day": today, "used": 0}
    def get(self, path, **params):
        url = urllib.parse.urljoin(BASE, path)
        if urllib.parse.urlparse(url).hostname != "sports.bzzoiro.com" or not url.startswith(BASE):
            raise APIError("G\xfcvenli olmayan API adresi")
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        category = 'live' if path == 'events/live/' else self.meter.category
        for tries in range(3):
            if self.used >= self.run_budget or self.state["quota"]["used"] >= self.daily_budget:
                raise StopBudget("\u0130stek b\xfct\xe7esi doldu; ilerleme sonraki \xe7al\u0131\u015ft\u0131rmada s\xfcrer.")
            time.sleep(max(0, .12-(time.monotonic()-self.last)))
            self.used += 1
            self.meter.attempt(category, tries)
            self.state["quota"]["used"] += 1
            self.last = time.monotonic()
            req = urllib.request.Request(url, headers={"Authorization": "Token "+self.token, "Accept": "application/json", "User-Agent": "FutbolMerkezi/1.0"})
            try:
                with urllib.request.urlopen(req,timeout=25) as resp:
                    self.meter.headers(resp, self.used)
                    data = json.load(resp)
                    self.meter.received(category, data)
                    return data
            except urllib.error.HTTPError as e:
                self.meter.headers(e, self.used)
                self.meter.counts['http_error_'+str(e.code)] += 1
                if e.code == 401:
                    raise APIError("401: BZZOIRO_TOKEN ge\xe7ersiz veya eksik.")
                if e.code == 429:
                    raise StopBudget("BSD 429: kota/h\u0131z s\u0131n\u0131r\u0131; sonraki \xe7al\u0131\u015ft\u0131rmay\u0131 bekleyin.")
                if e.code in (403, 402, 404):
                    return None
                if e.code >= 500 and tries < 2:
                    time.sleep(2**tries); continue
                raise APIError(f"HTTP {e.code}: {urllib.parse.urlparse(url).path}")
            except (TimeoutError, urllib.error.URLError, json.JSONDecodeError):
                self.meter.counts['transport_or_json_errors'] += 1
                if tries < 2:
                    time.sleep(2**tries); continue
                raise APIError(f"Ba\u011flant\u0131 hatas\u0131: {urllib.parse.urlparse(url).path}")
    def pages(self, path, **params):
        if path != "odds/":
            yield from self._pages(path, **params)
            return
        meter = self.meter
        old = meter.category, meter.event
        category = "pre" if params.get("is_live") == "false" else "odds_other"
        meter.category, meter.event = category, params.get("event_id")
        initial = self.used
        pages = meter.counts[category+"_pages"]
        complete = False
        try:
            yield from self._pages(path, **params)
            complete = self.used > initial and meter.counts[category+"_pages"] > pages and not self._last_page_missing
        finally:
            meter.category, meter.event = old
            cost = self.used-initial
            if cost:
                meter.counts[category+("_complete" if complete else "_partial")] += 1
                if complete:
                    meter.counts[category+"_complete_http"] += cost
                    meter.counts[category+"_complete_pages"] += meter.counts[category+"_pages"]-pages

    def _pages(self, path, **params):
        params.setdefault("limit", 200)
        odds = path == "odds/"
        filtered = params.get("is_live") == "false"

        def page_rows(items):
            for row in items:
                # Overwrite any provider field with our actual request context.
                yield dict(row, _filtered_nonlive=filtered) if odds else row

        result = self.get(path, **params)
        self._last_page_missing = False
        while result is not None:
            if isinstance(result, list):
                yield from page_rows(result); return
            if "results" not in result:
                raise APIError(f"Beklenmeyen liste \u015femas\u0131: {path}")
            yield from page_rows(result["results"])
            nxt = result.get("next")
            if not nxt: return
            if odds:
                query = urllib.parse.parse_qs(urllib.parse.urlsplit(nxt).query, keep_blank_values=True)
                filtered = query.get("is_live") == ["false"] and query.get("event_id") == [str(params.get("event_id"))]
            result = self.get(nxt)
        self._last_page_missing = True
