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
    if not total["total"]:raise ValueError("Arşivde kapsam içi kayıt yok")
    text=["# Futbol Merkezi · Veri envanteri", "",
          f"Toplam {len(s['matches'])} kayıt, kapsam dışı {outside}. Kapsam içinde {total['ft']} geçerli bitiş skoru, {total['base']} tarih ve takım kimlikleri tam aday maç.",
          f"Boş lig/sezon {sum(not v['total'] for v in cells.values())}. Tarihi eksik {total['missing_date']}. Geçersiz bitiş skoru {total['bad_score']}. Zaman kontrolü uyarısı {total['time_flags']} tahmin.",
          "", "Biten = finished durumunda geçerli skorlu maç. Aday sayısı, yeterli geçmiş ve 90 dakika denetiminden önceki üst sınırdır. İY iki tarafın geçerli devre skorunu, xG iki tarafın ölçülmüş değerlerini gerektirir. Geçmiş xG’nin ne zaman erişilebilir olduğu bu sayımla kanıtlanmaz.",
          "", "Oran ve tahmin tabloları yalnızca bitenleri kapsar. Açılış ve kapanış, en az bir kayıtlı fiyatı gösterir. Önce, başlama öncesinde gözlenen en az bir orandır. 1X2, 2,5 ve KG için tüm sonuçların maç öncesi gözlenmesi gerekir. Aynı anda alındıkları garanti edilmez.",
          "", "API kayıtları ve Ana Model seçimleri ayrıdır. Önceden kaydedilmiş tahminlerde observed etiketi ve başlangıçtan erken gözlem aranır. Ortak, iki modelin de kayıtlı olduğu maçtır. Aynı pazar, dönem ve gol çizgisini de eşleştirir. Bunlar başarı oranı değildir.", ""]
    rows=[("Toplam",total)]+[(season,sum((v for (c,y),v in cells.items() if y==season),Counter())) for season in cfg["seasons"]]+[(f"{y} {c}",v) for (c,y),v in cells.items()]
    for title,columns in [
        ("Skor ve istatistik",("Kayıt:total","Bitmeyen:unfinished","Biten:ft","Aday:base","İY:ht","xG:xg","Skor hatası:bad_score","Tarih yok:missing_date")),
        ("Oran",("Biten:ft","Açılış:opening","Kapanış:closing","Önce:pre","1X2:1X2","2,5:2,5","KG:KG")),
        ("Tahmin",("Biten:ft","API kayıt:api_any","API önce:api","API diğer:api_archive","Ana kayıt:main_any","DC kayıt:dc_any","Ana önce:main","DC önce:dc","Ortak:both","Aynı pazar:same","Zaman uyarısı:time_flags"))]:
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
