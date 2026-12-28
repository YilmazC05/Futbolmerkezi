#!/usr/bin/env python3
"""Read-only token + league audit; output only counts and safe endpoint names."""
import os,sys,json
from pathlib import Path
from api import API, APIError, StopBudget
from core import matches_mapping, project_event, now
from datetime import timedelta
from official_calls import update_public
from sync import choose_season, CFG
token=os.getenv("BZZOIRO_TOKEN")
if not token:sys.exit("BZZOIRO_TOKEN secret eksik.")
s={}; api=API(token,s,run_budget=100,daily_budget=100)
try:
    leagues=list(api.pages("leagues/"))
    mapped,err=matches_mapping(CFG,leagues)
    print(f"{len(mapped)}/24 eşleşme")
    for e in err:print(e)
    print("Kod | BSD id | sezon id | Fikstür sayısı")
    public_state={"matches":{},"odds":{}}
    for code, lid in mapped.items():
        raw=api.get(f"leagues/{lid}/seasons/")
        rows=raw if isinstance(raw,list) else (raw or {}).get("results",(raw or {}).get("seasons",[]))
        season=choose_season(rows,CFG["seasons"][0])
        if not season:
            print(code,lid,"sezon eşleşmedi");continue
        sid=season["id"]
        sample=api.get("events/",season_id=sid,limit=1)
        count=sample.get("count") if isinstance(sample,dict) else len(sample or [])
        print(code,lid,sid,count,sep=" | ")
        for row in api.pages("events/",league_id=lid,season_id=sid,date_from=(now().date()-timedelta(days=1)).isoformat(),date_to=(now().date()+timedelta(days=7)).isoformat()):
            e=project_event(row,code,CFG["seasons"][0])
            if e:public_state["matches"][e["id"]]=e
    update_public(public_state)
    print("BSD halka açık asıl seçim doğrulaması:", public_state.get("public_calls_status"))
    print("Gerçek sayfa ile ID eşleşen seçim:",len(public_state.get("official_calls",{})))
    if len(mapped)!=24:sys.exit("Eksik eşleşme: config.json league_ids alanını sağlayıcı ID ile düzeltin.")
except (APIError,StopBudget) as e:
    sys.exit(str(e))
