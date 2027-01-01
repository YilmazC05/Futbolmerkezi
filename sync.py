#!/usr/bin/env python3
"""
KARAR 015 / 015-C — Salt-Okunur (Read-Only) 3 Arsiv Envanter ve Capraz Dogrulama
- Tek gecisli (single-pass) calisir; kaynak dosyalari degistirmez, silmez veya uzerine yazmaz.
- Yeni BSD API sorgusu veya harici indirme yapmaz.
- A3 oranlarini football_data_no_ts olarak etiketler; BSD uzerine yazmaz.
- Karar 015-B sinirlari: yalniz sayim, butunluk, doluluk, tutarlilik ve eslestirme raporu uretir.
"""

import os
import re
import csv
import gzip
import json
import hashlib
import sqlite3
import tarfile
import zipfile
import unicodedata
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter, defaultdict

# =====================================================================
# 1. GERCEK YARDIMCI FONKSIYONLAR (Sentetik testler bunlari import eder)
# =====================================================================
def classify_value(obj, key):
    """Gercek sifir, null, bos liste, bos dict, bos string ve eksik alani ayirir."""
    if not isinstance(obj, dict) or key not in obj:
        return "MISSING_FIELD"
    val = obj[key]
    if val is None:
        return "NULL"
    if isinstance(val, list) and len(val) == 0:
        return "EMPTY_LIST"
    if isinstance(val, dict) and len(val) == 0:
        return "EMPTY_DICT"
    if isinstance(val, bool):
        return "PRESENT"
    if val == 0 or val == 0.0:
        return "TRUE_ZERO"
    if isinstance(val, str) and val.strip() == "":
        return "EMPTY_STRING"
    return "PRESENT"

def normalize_date_utc(raw_str):
    """
    ISO-8601 (Z, +03:00, +00:00, milisaniye dahil) ve Football-data (DD/MM/YY, DD/MM/YYYY)
    tarihlerini deterministik olarak UTC YYYY-MM-DD formatina donusturur.
    """
    if raw_str is None:
        return None
    s = str(raw_str).strip()
    if not s:
        return None

    iso_candidate = s.replace("Z", "+00:00")
    try:
        if "T" in iso_candidate or re.match(r"^\d{4}-\d{2}-\d{2}$", iso_candidate):
            dt = datetime.fromisoformat(iso_candidate)
            if dt.tzinfo is not None:
                dt = dt.astimezone(timezone.utc)
            return dt.strftime("%Y-%m-%d")
    except ValueError:
        pass

    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d"):
        try:
            slice_len = 19 if fmt == "%Y-%m-%d %H:%M:%S" else 10
            dt = datetime.strptime(s[:slice_len], fmt)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue

    return "INVALID_DATE"

def normalize_team_name(name):
    """Deterministik takim adi kanoniklestirmesi (eslestirme anahtari icin)."""
    if not name:
        return ""
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode("ascii")
    s = s.lower().strip()
    s = re.sub(r"\b(fc|cf|sc|ac|as|afc|fk|sk|sv|vfb|tsg|rb|rc|cd|ud|sd|ca|us|ss)\b", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def build_match_key(date_raw, home_raw, away_raw):
    """Skor kullanmadan kaynaklar arasi eslestirme anahtari uretir."""
    d = normalize_date_utc(date_raw)
    h = normalize_team_name(home_raw)
    a = normalize_team_name(away_raw)
    if not d or d == "INVALID_DATE" or not h or not a:
        return None
    return (d, h, a)

def fill_rate(present_count, eligible_total):
    """Doluluk yuzdesini hesaplar; payda 0 ise None doner."""
    if eligible_total <= 0:
        return None
    return round((present_count / eligible_total) * 100.0, 2)

def safe_int(val):
    try:
        if val is None or str(val).strip() == "":
            return None
        return int(float(str(val).strip()))
    except Exception:
        return None

def safe_float(val):
    try:
        if val is None or str(val).strip() == "":
            return None
        return float(str(val).strip())
    except Exception:
        return None

def sha256_file(path_obj: Path, chunk_size=65536):
    """Dosyanin SHA-256 ozetini bellek dostu sekilde hesaplar."""
    h = hashlib.sha256()
    with open(path_obj, "rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()

def _parse_json_or_jsonl(txt):
    """Tek JSON nesnesi, JSON listesi veya JSONL satirlarini guvenli ayristirir."""
    out = []
    txt_s = txt.strip()
    if not txt_s:
        return out
    try:
        data = json.loads(txt_s)
        if isinstance(data, list):
            out.extend([x for x in data if isinstance(x, dict)])
        elif isinstance(data, dict):
            for list_key in ("matches", "events", "data", "items", "fixtures", "results"):
                if list_key in data and isinstance(data[list_key], list):
                    out.extend([x for x in data[list_key] if isinstance(x, dict)])
                    break
            else:
                out.append(data)
        return out
    except json.JSONDecodeError:
        for line in txt_s.splitlines():
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            if isinstance(obj, dict):
                out.append(obj)
        return out

def safe_read_json_container(file_path: Path):
    """
    JSON, JSONL, JSON.GZ, TAR.GZ/TGZ veya ZIP icindeki kayitlari guvenli okur.
    Bozuk dosya durumunda cokmez; (kayit_listesi, hata_nedeni) doner.
    """
    name = file_path.name.lower()
    records = []
    try:
        raw_texts = []
        if name.endswith(".json") or name.endswith(".jsonl"):
            raw_texts.append(file_path.read_text(encoding="utf-8"))
        elif name.endswith(".tar.gz") or name.endswith(".tgz"):
            with tarfile.open(file_path, "r:gz") as tf:
                for member in tf.getmembers():
                    if member.isfile() and member.name.lower().endswith((".json", ".jsonl")):
                        fobj = tf.extractfile(member)
                        if fobj is not None:
                            raw_texts.append(fobj.read().decode("utf-8"))
        elif name.endswith(".gz"):
            with gzip.open(file_path, "rt", encoding="utf-8") as f:
                raw_texts.append(f.read())
        elif name.endswith(".zip"):
            with zipfile.ZipFile(file_path, "r") as zf:
                for zname in zf.namelist():
                    if zname.lower().endswith((".json", ".jsonl")):
                        raw_texts.append(zf.read(zname).decode("utf-8"))
        else:
            return [], f"UNSUPPORTED_EXT:{file_path.suffix}"

        for txt in raw_texts:
            records.extend(_parse_json_or_jsonl(txt))
        return records, None
    except Exception as exc:
        return [], f"CORRUPT_FILE:{type(exc).__name__}:{str(exc)[:120]}"

def get_dir_size_bytes(path_obj: Path):
    if not path_obj.exists():
        return 0
    if path_obj.is_file():
        return path_obj.stat().st_size
    return sum(f.stat().st_size for f in path_obj.rglob("*") if f.is_file())

def check_odds_triple(h, d, a):
    """Ondalik 1X2 uclusunu kontrol eder: eksik, gecersiz (<=1.0), gecerli."""
    vals = [safe_float(h), safe_float(d), safe_float(a)]
    if all(v is None for v in vals):
        return "MISSING"
    if any(v is None for v in vals):
        return "PARTIAL"
    if any(v <= 1.0 for v in vals):
        return "INVALID_LE_1"
    return "COMPLETE_VALID"

# =====================================================================
# 2. ARSIV TARAYICILARI (Tek Gecisli / Salt-Okunur)
# =====================================================================
def scan_a1(db_path: Path, csv_dir: Path):
    out = {
        "status": "OK",
        "sqlite_exists": db_path.exists(),
        "sqlite_bytes": get_dir_size_bytes(db_path),
        "sqlite_sha256": sha256_file(db_path) if db_path.exists() and db_path.is_file() else None,
        "csv_exists": csv_dir.exists(),
        "csv_bytes": get_dir_size_bytes(csv_dir),
        "csv_file_count": 0,
        "sqlite_tables": [],
        "raw_sqlite_rows": 0,
        "raw_csv_rows": 0,
        "accepted_unique": 0,
        "rejected_rows": 0,
        "duplicate_rows": 0,
        "unreadable_files": [],
        "keys": set(),
    }
    if not out["sqlite_exists"] and not out["csv_exists"]:
        out["status"] = "ERISILEMEDI"
        return out

    if out["sqlite_exists"]:
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            cur = conn.cursor()
            tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
            out["sqlite_tables"] = tables
            match_table = next((t for t in tables if "match" in t.lower() and "stat" not in t.lower()), None)
            if match_table:
                cols = [c[1] for c in cur.execute(f"PRAGMA table_info({match_table})").fetchall()]
                c_low = {c.lower(): c for c in cols}
                c_d = next((c_low[k] for k in c_low if "date" in k or "utc" in k), None)
                c_h = next((c_low[k] for k in c_low if ("home" in k and "team" in k) or k == "home"), None)
                c_a = next((c_low[k] for k in c_low if ("away" in k and "team" in k) or k == "away"), None)
                if c_d and c_h and c_a:
                    for row in cur.execute(f"SELECT {c_d}, {c_h}, {c_a} FROM {match_table}"):
                        out["raw_sqlite_rows"] += 1
                        k = build_match_key(row[0], row[1], row[2])
                        if k is None:
                            out["rejected_rows"] += 1
                        elif k in out["keys"]:
                            out["duplicate_rows"] += 1
                        else:
                            out["keys"].add(k)
            conn.close()
        except Exception as exc:
            out["unreadable_files"].append({"path": str(db_path), "reason": f"SQLITE_ERR:{type(exc).__name__}:{str(exc)[:120]}"})

    if out["csv_exists"]:
        files = sorted(csv_dir.rglob("*.csv"))
        out["csv_file_count"] = len(files)
        for fp in files:
            try:
                with open(fp, "r", encoding="utf-8-sig", errors="strict") as f:
                    for row in csv.DictReader(f):
                        out["raw_csv_rows"] += 1
                        k = build_match_key(
                            row.get("Date") or row.get("date"),
                            row.get("HomeTeam") or row.get("home_team"),
                            row.get("AwayTeam") or row.get("away_team"),
                        )
                        if k is None:
                            out["rejected_rows"] += 1
                        elif k in out["keys"]:
                            out["duplicate_rows"] += 1
                        else:
                            out["keys"].add(k)
            except Exception as exc:
                out["unreadable_files"].append({"path": str(fp), "reason": f"CSV_ERR:{type(exc).__name__}:{str(exc)[:120]}"})

    out["accepted_unique"] = len(out["keys"])
    return out

def scan_a2(bsd_dir: Path):
    fields = [
        "xg", "momentum", "shotmap", "goal_minutes",
        "cards", "lineups", "half_stats", "player_stats",
        "substitutions", "opening_odds", "closing_odds", "odds_timestamp",
    ]
    out = {
        "status": "OK",
        "exists": bsd_dir.exists(),
        "bytes": get_dir_size_bytes(bsd_dir),
        "file_count": 0,
        "raw_records": 0,
        "accepted_unique": 0,
        "unique_fixture_ids": 0,
        "rejected_rows": 0,
        "duplicate_rows": 0,
        "unreadable_files": [],
        "keys": set(),
        "fixture_ids": set(),
        "field_status": {f: Counter() for f in fields},
        "file_hashes": {},
    }
    if not out["exists"]:
        out["status"] = "ERISILEMEDI"
        return out

    files = sorted([
        f for f in bsd_dir.rglob("*")
        if f.is_file() and f.name.lower().endswith((".json", ".jsonl", ".gz", ".tgz", ".zip"))
    ])
    out["file_count"] = len(files)

    for fp in files:
        try:
            out["file_hashes"][str(fp)] = sha256_file(fp)
        except Exception as exc:
            out["unreadable_files"].append({"path": str(fp), "reason": f"HASH_ERR:{type(exc).__name__}"})
            continue

        recs, err = safe_read_json_container(fp)
        if err:
            out["unreadable_files"].append({"path": str(fp), "reason": err})
            continue

        for m in recs:
            out["raw_records"] += 1
            fid = m.get("fixture_id") or m.get("event_id") or m.get("id")
            if fid is not None:
                out["fixture_ids"].add(str(fid))

            h = m.get("home_canonical") or m.get("home_team") or m.get("home")
            a = m.get("away_canonical") or m.get("away_team") or m.get("away")
            if isinstance(h, dict):
                h = h.get("name")
            if isinstance(a, dict):
                a = a.get("name")

            k = build_match_key(m.get("date_utc") or m.get("date") or m.get("kickoff") or m.get("kickoff_time"), h, a)
            if k is None:
                out["rejected_rows"] += 1
                continue
            if k in out["keys"]:
                out["duplicate_rows"] += 1
                continue
            out["keys"].add(k)
            for f in fields:
                out["field_status"][f][classify_value(m, f)] += 1

    out["accepted_unique"] = len(out["keys"])
    out["unique_fixture_ids"] = len(out["fixture_ids"])
    return out

def scan_a3(fd_dir: Path):
    out = {
        "status": "OK",
        "exists": fd_dir.exists(),
        "bytes": get_dir_size_bytes(fd_dir),
        "csv_count": 0,
        "raw_rows": 0,
        "accepted_unique": 0,
        "rejected_rows": 0,
        "duplicate_rows": 0,
        "b365_status": Counter(),
        "psc_status": Counter(),
        "psc_by_season": defaultdict(Counter),
        "unreadable_files": [],
        "keys": set(),
    }
    if not out["exists"]:
        out["status"] = "ERISILEMEDI"
        return out

    files = sorted(fd_dir.rglob("*.csv"))
    out["csv_count"] = len(files)

    for fp in files:
        season = fp.parent.name if fp.parent != fd_dir else "UNKNOWN"
        try:
            with open(fp, "r", encoding="utf-8-sig", errors="strict") as f:
                for row in csv.DictReader(f):
                    out["raw_rows"] += 1
                    k = build_match_key(row.get("Date"), row.get("HomeTeam"), row.get("AwayTeam"))
                    if k is None:
                        out["rejected_rows"] += 1
                        continue
                    if k in out["keys"]:
                        out["duplicate_rows"] += 1
                        continue
                    out["keys"].add(k)

                    b_st = check_odds_triple(row.get("B365CH"), row.get("B365CD"), row.get("B365CA"))
                    p_st = check_odds_triple(row.get("PSCH"), row.get("PSCD"), row.get("PSCA"))
                    out["b365_status"][b_st] += 1
                    out["psc_status"][p_st] += 1
                    out["psc_by_season"][season][p_st] += 1
        except Exception as exc:
            out["unreadable_files"].append({"path": str(fp), "reason": f"CSV_ERR:{type(exc).__name__}:{str(exc)[:120]}"})

    out["accepted_unique"] = len(out["keys"])
    return out

def main():
    a1_db = Path(os.getenv("A1_SQLITE_DB", "analiz/data/futbol.db"))
    a1_csv = Path(os.getenv("A1_CSV_DIR", "analiz/data/csv_archive"))
    a2_dir = Path(os.getenv("A2_BSD_DIR", "deneysel/data/bsd_releases"))
    a3_dir = Path(os.getenv("A3_FD_DIR", "deneysel/data/football_data_raw"))

    t_start = datetime.now(timezone.utc).isoformat()
    a1 = scan_a1(a1_db, a1_csv)
    a2 = scan_a2(a2_dir)
    a3 = scan_a3(a3_dir)

    s1, s2, s3 = a1["keys"], a2["keys"], a3["keys"]
    summary = {
        "schema_version": "karar015-c-v1",
        "scan_time_utc": t_start,
        "A1": {k: (len(v) if isinstance(v, set) else v) for k, v in a1.items()},
        "A2": {
            k: (
                len(v) if isinstance(v, set)
                else ({fk: dict(fv) for fk, fv in v.items()} if k == "field_status" else v)
            )
            for k, v in a2.items()
        },
        "A3": {
            k: (
                len(v) if isinstance(v, set)
                else (
                    dict(v) if isinstance(v, Counter)
                    else ({sk: dict(sv) for sk, sv in v.items()} if isinstance(v, defaultdict) else v)
                )
            )
            for k, v in a3.items()
        },
        "overlaps": {
            "A1_A2_includes_triple": len(s1 & s2),
            "A1_A3_includes_triple": len(s1 & s3),
            "A2_A3_includes_triple": len(s2 & s3),
            "A1_A2_A3_triple": len(s1 & s2 & s3),
            "only_A1": len(s1 - (s2 | s3)),
            "only_A2": len(s2 - (s1 | s3)),
            "only_A3": len(s3 - (s1 | s2)),
            "union_unique_total": len(s1 | s2 | s3),
        },
        "odds_policy": "A3 oranlari football_data_no_ts olarak etiketlendi; BSD uzerine yazilmadi.",
    }

    out_path = Path(os.getenv("AUDIT_OUTPUT_JSON", "karar015_envanter_raporu.json"))
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
