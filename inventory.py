"""Read-only inventory. Only aggregate counts go into the Actions summary."""
import json
import math
import os
from collections import Counter
from pathlib import Path
from core import date, number
from odds_snapshot import closing, pre
from forecast_archive import current
from markets import normalized_quote
from model import measured_xg

GROUPS = (("1X2", "1x2", "", "HDA"), ("2,5", "ou", "2.5", "OU"), ("KG", "btts", "", "YN"))

def price(x):
    n = number(x)
    return n is not None and math.isfinite(n) and n > 1

def before(t, kick):
    d = date(t)
    return bool(d and kick and d < kick)

def snapshot(row, kick):
    return bool(pre(row,kick,kick))

def count(s, event):
    eid = event["id"]
    out = Counter(total=1)
    kick = date(event.get("date"))
    if not kick:
        out["missing_date"] += 1
    if event.get("status") != "finished":
        out["unfinished"] += 1
        return out
    def goal(x):
        return type(x) is int and 0 <= x <= 30
    if not all(goal(event.get(k)) for k in ("hs","as")):
        out["bad_score"] += 1
        return out
    out["ft"] += 1
    if kick and event.get("home_id") and event.get("away_id") and event["home_id"] != event["away_id"]:
        out["base"] += 1
    if all(goal(event.get(h)) and event[h] <= event[g] for h,g in (("hh","hs"),("ah","as"))):
        out["ht"] += 1
    if all(measured_xg(s["details"],event,side) is not None for side in ("home","away")):
        out["xg"] += 1
    flags = {}
    for bucket,label in (("picks","api"),("official_calls","main"),("own_picks","dc")):
        p = s.get(bucket,{}).get(eid) or {}
        if label=="dc":p=current(s,event) or {}
        if p:
            out[label+"_any"] += 1
        if p and p.get("kind")!="observed":out[label+"_archive"]+=1
        observed = p.get("kind") == "observed"
        timed = before(p.get("observed"),kick)
        if observed and not timed:
            out["time_flags"] += 1
        if observed and timed and (label=="api" or ((p.get("main") if label=="dc" else p) or {}).get("key")):
            out[label] += 1
            flags[label] = (p.get("main") if label=="dc" else p)
    if "main" in flags and "dc" in flags:
        out["both"] += 1
        if flags["main"]["key"].split("|")[:3] == flags["dc"]["key"].split("|")[:3]:
            out["same"] += 1
    available = set()
    for r in s["odds"].get(eid,{}).values():
        if r.get("is_live") is True or (r.get("scope")!="pre-match" and r.get("is_live") is not False):
            continue
        if price(r.get("opening_decimal_odds")):out["opening"]=1
        if closing(r,kick):out["closing"]=1
        if snapshot(r,kick):
            out["pre"]=1
            if r.get("period") is not None and str(r["period"]).strip():
                available.add(normalized_quote(r))
    for label,m,line,options in GROUPS:
        if all(f"FT|{m}|{line}|{o}" in available for o in options):
            out[label]=1
    return out

def report(s, cfg):
    labels=[(row[0],season) for season in cfg["seasons"] for row in cfg["leagues"]]
    cells={k:Counter() for k in labels}
    if len(cells)!=len(labels):raise ValueError("Tekrarlanan lig/sezon")
    outside=0
    for e in s["matches"].values():
        k=e.get("code"),e.get("season")
        if k not in cells:
            outside+=1
            continue
        cells[k].update(count(s,e))
    total=sum(cells.values(),Counter())
    if not total["total"]:raise ValueError("ArÅivde kapsam iÃ§i kayÄ±t yok")
    text=["# Futbol Merkezi Â· Veri envanteri", "",
          f"Toplam {len(s['matches'])} kayÄ±t, kapsam dÄ±ÅÄ± {outside}. Kapsam iÃ§inde {total['ft']} geÃ§erli bitiÅ skoru, {total['base']} tarih ve takÄ±m kimlikleri tam aday maÃ§.",
          f"BoÅ lig/sezon {sum(not v['total'] for v in cells.values())}. Tarihi eksik {total['missing_date']}. GeÃ§ersiz bitiÅ skoru {total['bad_score']}. Zaman kontrolÃ¼ uyarÄ±sÄ± {total['time_flags']} tahmin.",
          "", "Biten = finished durumunda geÃ§erli skorlu maÃ§. Aday sayÄ±sÄ±, yeterli geÃ§miÅ ve 90 dakika denetiminden Ã¶nceki Ã¼st sÄ±nÄ±rdÄ±r. Ä°Y iki tarafÄ±n geÃ§erli devre skorunu, xG iki tarafÄ±n Ã¶lÃ§Ã¼lmÃ¼Å deÄerlerini gerektirir. GeÃ§miÅ xGânin ne zaman eriÅilebilir olduÄu bu sayÄ±mla kanÄ±tlanmaz.",
          "", "Oran ve tahmin tablolarÄ± yalnÄ±zca bitenleri kapsar. AÃ§Ä±lÄ±Å ve kapanÄ±Å, en az bir kayÄ±tlÄ± fiyatÄ± gÃ¶sterir. Ãnce, baÅlama Ã¶ncesinde gÃ¶zlenen en az bir orandÄ±r. 1X2, 2,5 ve KG iÃ§in tÃ¼m sonuÃ§larÄ±n maÃ§ Ã¶ncesi gÃ¶zlenmesi gerekir. AynÄ± anda alÄ±ndÄ±klarÄ± garanti edilmez.",
          "", "API kayÄ±tlarÄ± ve Ana Model seÃ§imleri ayrÄ±dÄ±r. Ãnceden kaydedilmiÅ tahminlerde observed etiketi ve baÅlangÄ±Ã§tan erken gÃ¶zlem aranÄ±r. Ortak, iki modelin de kayÄ±tlÄ± olduÄu maÃ§tÄ±r. AynÄ± pazar, dÃ¶nem ve gol Ã§izgisini de eÅleÅtirir. Bunlar baÅarÄ± oranÄ± deÄildir.", ""]
    rows=[("Toplam",total)]+[(season,sum((v for (c,y),v in cells.items() if y==season),Counter())) for season in cfg["seasons"]]+[(f"{y} {c}",v) for (c,y),v in cells.items()]
    for title,columns in [
        ("Skor ve istatistik",("KayÄ±t:total","Bitmeyen:unfinished","Biten:ft","Aday:base","Ä°Y:ht","xG:xg","Skor hatasÄ±:bad_score","Tarih yok:missing_date")),
        ("Oran",("Biten:ft","AÃ§Ä±lÄ±Å:opening","KapanÄ±Å:closing","Ãnce:pre","1X2:1X2","2,5:2,5","KG:KG")),
        ("Tahmin",("Biten:ft","API kayÄ±t:api_any","API Ã¶nce:api","API diÄer:api_archive","Ana kayÄ±t:main_any","DC kayÄ±t:dc_any","Ana Ã¶nce:main","DC Ã¶nce:dc","Ortak:both","AynÄ± pazar:same","Zaman uyarÄ±sÄ±:time_flags"))]:
        cols=[x.split(":") for x in columns]
        text.extend(["## "+title,"","|Sezon ve lig|"+"|".join(h for h,k in cols)+"|","|---|"+"---:|"*len(cols)])
        for label,v in rows:
            text.append("|"+label+"|"+"|".join(str(v[k]) for h,k in cols)+"|")
        text.append("")
    return "\n".join(text)

def emit(s,cfg):
    body=report(s,cfg)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as f:
            f.write(body+"\n")
    print(body)

if __name__=="__main__":
    emit(json.loads(Path(".state/state.json").read_text()),json.loads(Path("config.json").read_text()))
