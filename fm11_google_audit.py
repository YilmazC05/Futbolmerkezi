"""FM11 phase 1: read-only audit of Google snapshots against an uploaded FM4 backup."""
import datetime as dt
import gzip
import hashlib
import hmac
import io
import json
import math
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import zipfile

MAX_STATE = 256 * 1024 * 1024
MAX_REPLY = 5 * 1024 * 1024
PRE = re.compile(r"FM_PRE_([1-9]\d*)_(\d{13})\Z")
LIVE = re.compile(r"FM(17|18)_V1_([1-9]\d*)_(\d{13})\Z")
HEX = re.compile(r"[a-f0-9]{64}\Z")


def integer(x):
    return type(x) is int


def real(x):
    return type(x) in (int, float) and math.isfinite(x)


def equal(a, b):
    # JSON numeric 2 and 2.0 are equivalent; booleans are not numbers.
    if type(a) is dict and type(b) is dict:
        return a.keys() == b.keys() and all(equal(a[k], b[k]) for k in a)
    if type(a) is list and type(b) is list:
        return len(a) == len(b) and all(equal(x, y) for x, y in zip(a, b))
    if real(a) and real(b):
        return a == b
    return type(a) is type(b) and a == b


def kickoff_matches(state, eid, kick):
    try:
        event = state["matches"][eid]
        date = dt.datetime.fromisoformat(event["date"].replace("Z", "+00:00"))
        return str(event["id"]) == eid and date.tzinfo is not None and round(date.timestamp()*1000) == kick
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return False


def pre_matches(state, eid, kick, value, now):
    if not isinstance(value, dict) or set(value) != {"id", "kick", "slots"}:
        return False
    if str(value["id"]) != eid or not integer(value["kick"]) or value["kick"] != kick:
        return False
    if not isinstance(value["slots"], dict):
        return False
    observed_count = 0
    for slot, entry in value["slots"].items():
        if slot not in ("1", "2", "3", "4", "5", "6") or not isinstance(entry, dict):
            return False
        if set(entry) == {"attempt"} and integer(entry["attempt"]):
            continue  # attempt metadata is not an archived observation
        if set(entry) != {"observed", "pages", "prices", "kind"}:
            return False
        at, pages, prices = entry["observed"], entry["pages"], entry["prices"]
        if not (entry["kind"] == "last_observed_pre_match" and integer(at) and at <= now
                and 0 < kick-at <= int(slot)*300000 and integer(pages) and pages > 0
                and isinstance(prices, dict) and prices and set(prices) <= set("HDAOUYN")
                and all(real(x) and x > 1 for x in prices.values())
                and all(not set(prices).intersection(g) or set(g) <= set(prices) for g in ("HDA", "OU", "YN"))):
            return False
        expected = dict(id=eid, kick=kick, slot=int(slot), observed=at, prices=prices,
                        pages=pages, kind="last_observed_pre_match", source="google_consensus")
        actual = state.get("google_pre_v1", {}).get(f"{eid}:{kick}:{slot}")
        if not equal(expected, actual):
            return False
        observed_count += 1
    return observed_count > 0


def live_matches(state, kind, eid, kick, rows, now):
    if not isinstance(rows, list) or not rows:
        return False
    from fm_live_archive import valid
    stream = state.get("google_live_v1", {}).get(f"{eid}:{kick}", {}).get(str(kind), {})
    seen = set()
    for row in rows:
        if not valid(row, kind, kick, now):
            return False
        stamp = str(row[0])
        if stamp in seen or not equal(stream.get(stamp), row):
            return False
        seen.add(stamp)
    return True


def audit_records(state, payload, now):
    if not isinstance(payload, dict) or payload.get("mode") != "audit-read" or not isinstance(payload.get("records"), list):
        raise ValueError("invalid audit-read response")
    counts = dict(total=len(payload["records"]), archived_pre=0, archived17=0,
                  archived18=0, not_archived=0, invalid=0)
    refs = []
    names = {}
    for item in payload["records"]:
        if isinstance(item, dict) and isinstance(item.get("key"), str):
            names[item["key"]] = names.get(item["key"], 0) + 1
    for item in payload["records"]:
        if not isinstance(item, dict) or set(item) != {"key", "sha256", "value"}:
            counts["invalid"] += 1
            continue
        name, digest, value = item["key"], item["sha256"], item["value"]
        if not isinstance(name, str) or names[name] != 1 or not isinstance(digest, str) or not HEX.fullmatch(digest):
            counts["invalid"] += 1
            continue
        p, l = PRE.fullmatch(name), LIVE.fullmatch(name)
        if not p and not l:
            counts["invalid"] += 1
            continue
        if p:
            eid, rawkick = p.groups()
            kick = int(rawkick)
            kind = "pre"
        else:
            rawkind, eid, rawkick = l.groups()
            kind, kick = int(rawkind), int(rawkick)
        try:
            ok = kickoff_matches(state, eid, kick) and (
                pre_matches(state, eid, kick, value, now) if p else
                live_matches(state, kind, eid, kick, value, now))
        except (TypeError, ValueError, KeyError, AttributeError, IndexError, OverflowError):
            ok = False
        if not ok:
            counts["not_archived"] += 1
            continue
        counts["archived_" + kind if p else "archived" + str(kind)] += 1
        refs.append({"key": name, "sha256": digest})
    return refs, counts


class GoogleRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urllib.parse.urlsplit(newurl)
        if u.scheme != "https" or u.netloc != "script.googleusercontent.com" or code not in (302, 303):
            raise ValueError("unexpected redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def signed_google(action, payload=None):
    url, key = os.environ["FM_BRIDGE_URL"], os.environ["FM_BRIDGE_KEY"]
    if not re.fullmatch(r"https://script\.google\.com/macros/s/[A-Za-z0-9_-]+/exec", url):
        raise ValueError("bridge URL format")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", key):
        raise ValueError("bridge key format")
    if action not in ("audit-read", "audit-check", "receipt-record"):
        raise ValueError("action")
    def sign(message):
        return hmac.new(key.encode(), message.encode(), hashlib.sha256).hexdigest()
    stamp, nonce = int(time.time()*1000), secrets.token_hex(16)
    ident = f"{stamp}:{nonce}"
    request = dict(action=action, ts=stamp, nonce=nonce)
    message = f"FM2:{action}:{ident}"
    if payload is not None:
        request["payload"] = json.dumps(payload, ensure_ascii=True, separators=(",", ":"))
        message += ":" + request["payload"]
    request["mac"] = sign(message)
    raw = json.dumps(request, separators=(",", ":")).encode()
    if len(raw) > 195000:
        raise ValueError("audit request too large")
    req = urllib.request.Request(url, raw, {"Content-Type": "application/json"})
    with urllib.request.build_opener(GoogleRedirect()).open(req, timeout=45) as resp:
        answer = resp.read(MAX_REPLY + 1)
    if len(answer) > MAX_REPLY:
        raise ValueError("audit response too large")
    packet = json.loads(answer)
    body, mac = packet.get("body"), packet.get("mac")
    if not isinstance(body, str) or not isinstance(mac, str) or not hmac.compare_digest(sign(f"FM2:result:{ident}:{body}"), mac):
        raise ValueError("audit response signature")
    return json.loads(body)


def gh(path):
    repo = os.environ["GITHUB_REPOSITORY"]
    return subprocess.run(["gh", "api", "repos/" + repo + "/" + path],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=120, check=True).stdout


def artifact_source(a, run, repo_id):
    w = a.get("workflow_run") or {}
    return (a.get("name") == "encrypted-state-backup" and a.get("expired") is False
            and w.get("head_branch") == "main"
            and str(w.get("repository_id")) == repo_id
            and str(w.get("head_repository_id")) == repo_id
            and run.get("path") == ".github/workflows/update.yml"
            and str(run.get("id")) == str(w.get("id"))
            and run.get("head_branch") == "main" and run.get("conclusion") == "success"
            and run.get("event") in ("schedule", "workflow_dispatch"))


def decode_fm4(packet):
    key = os.environ["STATE_PASS"]
    if not (key.isascii() and key.isprintable() and 32 <= len(key) <= 128 and key.strip() == key):
        raise ValueError("state key format")
    if not packet.startswith(b"FM4:") or len(packet) <= 52:
        raise ValueError("not FM4")
    body = packet[36:]
    auth = hashlib.pbkdf2_hmac("sha256", key.encode(), b"FM-state-auth-" + body[:16], 200000)
    if not hmac.compare_digest(packet[4:36], hmac.digest(auth, b"FM4:" + body, "sha256")):
        raise ValueError("FM4 authentication failed")
    compressed = subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000",
                                 "-pass", "env:STATE_PASS", "-d"], input=body,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60, check=True).stdout
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as z:
        raw = z.read(MAX_STATE + 1)
    if len(raw) > MAX_STATE:
        raise ValueError("state too large")
    state = json.loads(raw)
    for name in ("matches", "google_pre_v1", "google_live_v1"):
        if name == "matches" or name in state:
            if not isinstance(state.get(name), dict):
                raise ValueError("invalid state")
    return state


def read_backup():
    items = json.loads(gh("actions/artifacts?name=encrypted-state-backup&per_page=100"))["artifacts"]
    repo_id = os.environ["GITHUB_REPOSITORY_ID"]
    for a in sorted(items, key=lambda x: x.get("created_at", ""), reverse=True):
        w = a.get("workflow_run") or {}
        if (a.get("expired") is not False or a.get("name") != "encrypted-state-backup"
                or str(w.get("repository_id")) != repo_id or str(w.get("head_repository_id")) != repo_id
                or w.get("head_branch") != "main"):
            continue
        run = json.loads(gh("actions/runs/" + str(int(w["id"]))))
        if not artifact_source(a, run, repo_id):
            continue
        # Fail closed if the selected newest eligible backup is corrupt.
        data = gh("actions/artifacts/" + str(int(a["id"])) + "/zip")
        if a.get("digest") and a["digest"] != "sha256:" + hashlib.sha256(data).hexdigest():
            raise ValueError("artifact digest")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            entries = [x for x in z.infolist() if x.filename == "state.enc"]
            if len(entries) != 1 or entries[0].file_size > MAX_STATE:
                raise ValueError("archive entry")
            state = decode_fm4(z.read(entries[0]))
        print("FM11_BACKUP", json.dumps({"artifact": int(a["id"]), "utc": a["created_at"], "format": "FM4"}))
        return state, {"artifact": str(a["id"]), "backupAt": round(dt.datetime.fromisoformat(a["created_at"].replace("Z", "+00:00")).timestamp()*1000)}
    raise ValueError("no eligible backup")


def run():
    state, backup = read_backup()
    payload = signed_google("audit-read")
    refs, counts = audit_records(state, payload, int(time.time()*1000))
    for name in ("malformed", "empty"):
        n = payload.get(name)
        if not integer(n) or n < 0:
            raise ValueError("invalid Google counter")
        counts[name] = n
    print("FM11_AUDIT", json.dumps(counts, sort_keys=True))
    # Batch 500: comfortably within the signed endpoint's request limits.
    totals = dict(received=0, matched=0, changed=0, missing=0, invalid=0,
                  olderKickoff48h=0, deleted=0)
    for i in range(0, len(refs), 500):
        batch = refs[i:i+500]
        answer = signed_google("audit-check", {"records": batch})
        if not isinstance(answer, dict) or answer.get("mode") != "audit-check":
            raise ValueError("invalid audit-check response")
        for k in totals:
            if not integer(answer.get(k)) or answer[k] < 0:
                raise ValueError("invalid audit-check counter")
        if (answer["received"] != len(batch) or answer["received"] != sum(answer[k] for k in ("matched","changed","missing","invalid"))
                or answer["olderKickoff48h"] > answer["matched"] or answer["deleted"] != 0):
            raise ValueError("invalid audit-check totals")
        for k in totals:
            totals[k] += answer[k]
    print("FM11_ACK_DRY_RUN", json.dumps(totals, sort_keys=True))
    if os.environ.get("FM11_RECORD_RECEIPTS") == "true":
        # Explicit workflow opt-in; never sends a deletion command.
        now = int(time.time()*1000)
        if not 0 <= now - backup["backupAt"] <= 72*3600000:
            raise ValueError("stale backup for receipt")
        receipt = dict(received=0, matched=0, changed=0, missing=0, invalid=0,
                       created=0, reset=0, retained=0, capacity=0, badReceipt=0,
                       writeError=0, ready=0, deleted=0)
        for i in range(0, len(refs), 100):
            batch = refs[i:i+100]
            answer = signed_google("receipt-record", {**backup, "records": batch})
            if not isinstance(answer, dict) or answer.get("mode") != "receipt-record":
                raise ValueError("invalid receipt response")
            for k in receipt:
                if not integer(answer.get(k)) or answer[k] < 0:
                    raise ValueError("invalid receipt counter")
            if (answer["received"] != len(batch)
                    or answer["received"] != sum(answer[k] for k in ("matched","changed","missing","invalid"))
                    or answer["matched"] != sum(answer[k] for k in ("created","reset","retained","capacity","badReceipt","writeError"))
                    or answer["ready"] > answer["retained"] or answer["deleted"] != 0):
                raise ValueError("invalid receipt totals")
            for k in receipt:
                receipt[k] += answer[k]
        print("FM11_RECEIPTS", json.dumps(receipt, sort_keys=True))
        print("FM11_RECEIPTS_ONLY: receipt metadata only, no deletion, no football API request")
        if receipt["writeError"] or receipt["badReceipt"]:
            raise ValueError("receipt storage requires review")
    else:
        print("FM11_READ_ONLY: no saved receipt, no deletion, no football API request")


if __name__ == "__main__":
    try:
        run()
    except Exception as e:
        # Never log payloads, token/URL, decrypted data or response details.
        print("::error::FM11 audit stopped (" + type(e).__name__ + "). No deletion.")
        sys.exit(1)
