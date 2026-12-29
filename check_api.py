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
expected=len(CFG["leagues"])
budget=min(250,max(100,4*expected+10))
s={}; api=API(token,s,run_budget=budget,daily_budget=budget)
try:
    leagues=list(api.pages("leagues/"))
    mapped,err=matches_mapping(CFG,leagues)
    print(f"{len(mapped)}/{expected} e\u015fle\u015fme")
    for e in err:print(e)
    print("Kod | BSD id | sezon id | Fikst\u00fcr say\u0131s\u0131")
    public_state={"matches":{},"odds":{}}
    for code, lid in mapped.items():
        raw=api.get(f"leagues/{lid}/seasons/")
        rows=raw if isinstance(raw,list) else (raw or {}).get("results",(raw or {}).get("seasons",[]))
        season=choose_season(rows,CFG["seasons"][0])
        if not season:
            print(code,lid,"sezon e\u015fle\u015fmedi");continue
        sid=season["id"]
        sample=api.get("events/",season_id=sid,limit=1)
        count=sample.get("count") if isinstance(sample,dict) else len(sample or [])
        print(code,lid,sid,count,sep=" | ")
        for row in api.pages("events/",league_id=lid,season_id=sid,date_from=(now().date()-timedelta(days=1)).isoformat(),date_to=(now().date()+timedelta(days=7)).isoformat()):
            e=project_event(row,code,CFG["seasons"][0])
            if e:public_state["matches"][e["id"]]=e
    update_public(public_state)
    print("BSD halka a\u00e7\u0131k as\u0131l se\u00e7im do\u011frulamas\u0131:", public_state.get("public_calls_status"))
    print("Ger\u00e7ek sayfa ile ID e\u015fle\u015fen se\u00e7im:",len(public_state.get("official_calls",{})))
    if len(mapped)!=expected:sys.exit("Eksik e\u015fle\u015fme: config.json league_ids alan\u0131n\u0131 sa\u011flay\u0131c\u0131 ID ile d\u00fczeltin.")
except (APIError,StopBudget) as e:
    sys.exit(str(e))
