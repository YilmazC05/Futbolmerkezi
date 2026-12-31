# Futbol Merkezi V2.1 - UI label update
# Static match-centre renderer...
import html, shutil, math, json
from hashlib import sha256
from collections import defaultdict, Counter
from pathlib import Path
from core import *
from markets import quote_period, grade, normalized_quote, bsd_candidates, GROUPS, title as market_title, code as market_code
from model import score_matrix
from forecast_archive import current
from odds_snapshot import closing as verified_close, snapshot
from markets import condition as market_condition
from ui_tr import field as tr_field, value as tr_value, market_label, outcome_label, market_period, LEAGUES, lineup_html, POS

MARKETS={"1x2":"Ma\u00e7 sonucu","over_under_05":"0.5 Alt/\u00dcst","over_under_15":"1.5 Alt/\u00dcst","over_under_25":"2.5 Alt/\u00dcst","over_under_35":"3.5 Alt/\u00dcst","over_under_45":"4.5 Alt/\u00dcst","total_goals":"Toplam gol","over_under":"Toplam gol","btts":"Kar\u015f\u0131l\u0131kl\u0131 gol","double_chance":"\u00c7ifte \u015fans","draw_no_bet":"Beraberlikte iade","asian_handicap":"Asya handikap\u0131","european_handicap":"Avrupa handikap\u0131","total_corners":"Toplam korner","corners_1x2":"Korner sonucu","clean_sheet":"Gol yememe","win_to_nil":"Gol yemeden kazanma","total_red_cards":"K\u0131rm\u0131z\u0131 kart toplam\u0131","red_card":"K\u0131rm\u0131z\u0131 kart"}
OUT={"HOME":"1","H":"1","DRAW":"X","D":"X","AWAY":"2","A":"2","over":"\u00dcst","under":"Alt","yes":"Var","no":"Yok"}
STATUS={"upcoming":"Ba\u015flamad\u0131","live":"CANLI","finished":"MS","cancelled":"\u0130ptal","postponed":"Ertelendi","unresolved":"Sonu\u00e7 yok"}
STAT={"ball_possession":"Topa sahip olma","total_shots":"\u015eut","shots_on_target":"\u0130sabetli \u015fut","shots_off_target":"\u0130sabetsiz \u015fut","blocked_shots":"Engellenen \u015fut","xg":"Gol beklentisi (xG)","xga":"Rakibin gol beklentisi (xGA)","expected_goals":"Gol beklentisi (xG)","expected_goals_against":"Rakibin gol beklentisi (xGA)","corner_kicks":"Korner","corners":"Korner","yellow_cards":"Sar\u0131 kart","red_cards":"K\u0131rm\u0131z\u0131 kart","fouls":"Faul","offsides":"Ofsayt","big_chances":"B\u00fcy\u00fck f\u0131rsat","passes":"Pas","accurate_passes":"\u0130sabetli pas","tackles":"Top kapma"}
def esc(v): return html.escape(str(v if v is not None else "\u2014"),quote=True)
def fmt(v,n=2):
    if isinstance(v,bool): return "Evet" if v else "Hay\u0131r"
    if isinstance(v,dict):
        if "actual" in v: return fmt(v["actual"],n)+(" (tahmini)" if v.get("estimated") else "")
        if "name" in v: return esc(v["name"])
        return " \u00b7 ".join(f"{esc(tr_field(k))}: {fmt(x,n)}" for k,x in v.items() if x is not None)
    if isinstance(v,list): return " \u00b7 ".join(fmt(x,n) for x in v) or "\u2014"
    if isinstance(v,(int,float)): return f"{v:.{n}f}" if isinstance(v,float) else str(v)
    return esc(tr_value(v))
def time_str(value):
    d=date(value); return d.astimezone(TZ).strftime("%d.%m.%Y %H:%M") if d else "\u2014"
def clock(e):
    d=date(e["date"]); return d.astimezone(TZ).strftime("%H:%M") if d else "\u2014"
def score(e):
    return f"{e['hs']} \u2013 {e['as']}" if e.get("hs") is not None and e.get("as") is not None else "\u2013"
def label(r):
    return OUT.get(str(r),outcome_label(r))
def muted(msg="Veri hen\u00fcz yok."): return f'<p class="muted">{esc(msg)}</p>'
def panel(title,body,sub=""):
    return f'<section class="panel"><div class="section-head"><h2>{esc(title)}</h2>{f"<p>{esc(sub)}</p>" if sub else ""}</div>{body}</section>'
def table(headers,rows,kind="",notes=None):
    if not rows:return muted()
    body=[]
    for i,row in enumerate(rows):
        body.append('<tr>'+''.join(f'<td>{x}</td>' for x in row)+'</tr>')
        if notes and notes[i]:
            body.append(f'<tr class="fm-note"><td colspan="{len(headers)}">{notes[i]}</td></tr>')
    return '<div class="scroll"><table class="'+esc(kind)+'"><thead><tr>'+''.join(f'<th>{esc(h)}</th>' for h in headers)+'</tr></thead><tbody>'+''.join(body)+'</tbody></table></div>'
def resultbadge(e,p):
    v=verdict(e,p)
    if not p: return '<span class="pick unknown">Tahmin yok</span>'
    b={"win":"\u2713 Do\u011fru","loss":"\u2717 Yanl\u0131\u015f","pending":"Bekliyor","unknown":"Do\u011frulanmad\u0131"}[v]
    return f'<span class="pick {v}">MS {esc(label(p["pick"]))} \u00b7 {b}</span>'
def pick_grade(e,x,verified=True):
    return grade(e,x,verified)
def selection_badge(e,x,kind="observed"):
    if not x:return '<span class="pick unknown">Se\u00e7im yok</span>'
    v=grade(e,x,kind in ("observed","page_archive"))
    names={"win":"\u2713 Do\u011fru","loss":"\u2717 Yanl\u0131\u015f","pending":"Bekliyor","unknown":"Belirsiz","provisional":"Ge\u00e7ici ger\u00e7ekle\u015fti"}
    if kind=="page_archive": names={**names,"win":"\u2713 Ar\u015fiv","loss":"\u2717 Ar\u015fiv"}
    return f'<span class="pick {v}">{esc(x["label"])} <span class="pick-status">\u00b7 {names[v]}</span></span>'
def public_pick(s,e):
    return s.get("official_calls",{}).get(e["id"])
def own_pick(s,e):
    return (current(s,e) or {}).get("main")
def hybrid(s,e):
    return current({"forecast_archive":s.get("hyb_archive",{})},e)

def hybrid_panel(s,e):
    p = hybrid(s,e)
    if not p:
        return muted("Bu ma\u00e7 i\u00e7in ma\u00e7 \u00f6ncesi HYB kayd\u0131 yok.")
    main = p["main"]
    rows = [[selection_badge(e,x),f'%{x["prob"]:.2f}',fmt(x.get("price"))] for x in p["markets"]]
    return (f'<div class="model-top">{selection_badge(e,main)}<strong>%{main["prob"]:.2f}</strong></div>'
            '<p>Dixon\u2013Coles ve Elo olas\u0131l\u0131klar\u0131n\u0131n e\u015fit a\u011f\u0131rl\u0131kl\u0131 ortalamas\u0131. Yedi se\u00e7enek aras\u0131ndan en y\u00fcksek olas\u0131l\u0131k se\u00e7ilir.</p>'
            +table(["Se\u00e7enek","Ma\u00e7 \u00f6ncesi olas\u0131l\u0131k","Oran"],rows)
            +f'<p class="muted">Kay\u0131t {time_str(p["observed"])} \u00b7 {p["league_n"]} lig ma\u00e7\u0131 \u00b7 HYB-1</p>')

def second_half_ready(e):
    if e.get("status")!="live":return False
    if any(type(e.get(k)) is not int or e[k]<0 for k in ("hs","as")):return False
    if any(e.get(k) is not None and (type(e[k]) is not int or not 0<=e[k]<=e[v]) for k,v in (("hh","hs"),("ah","as"))):return False
    period = norm(e.get("period") or "")
    if period in ("2","2h","h2","secondhalf","2ndhalf","half2"):
        return e.get("minute") is None or (integer(e.get("minute")) or 0)>=45
    # When period is absent require both a completed half score and a running minute.
    return not period and e.get("hh") is not None and e.get("ah") is not None and 46<=(integer(e.get("minute")) or 0)<=90

def waiting_options(s,e,all_candidates=False,minimum=70,with_key=False):
    from forecast_archive import instant
    if not all_candidates and not second_half_ready(e):return []
    kick = instant(e.get("date"))
    if not kick:return []
    eid = e["id"]
    result = {}
    for name,p,source in (
        ("Ana Model",public_pick(s,e),"call"),
        ("Ana Model \u00b7 ek",s.get("picks",{}).get(eid),"extra"),
        ("Dixon\u2013Coles",current(s,e),"local"),
        ("HYB",hybrid(s,e),"local")):
        if not p or p.get("kind")!="observed":continue
        seen = instant(p.get("observed"))
        if not seen or seen>=kick:continue
        if p.get("kickoff") and instant(p["kickoff"])!=kick:continue
        items = [p] if source=="call" else bsd_candidates(p,threshold=minimum) if source=="extra" else p.get("markets",[])
        for x in items:
            key = x.get("key","")
            prob = number(x.get("prob"))
            if prob is None or not minimum<=prob<=100 or key.count("|")!=3:continue
            period,market,line,out = key.split("|")
            if period not in ("FT","SH"):continue
            if market in ("ou","teamh","teama"):
                if out!="O" or number(line) is None:continue
            elif market=="btts":
                if out!="Y":continue
            elif market not in ("1x2","dc"):continue
            if not all_candidates and market_condition(key,e["hs"],e["as"],e.get("hh"),e.get("ah")) is not False:continue
            if source=="extra" and ("Ana Model",key) in result:continue
            label = market_title(key)
            if market in ("teamh","teama") and line=="0.5":
                label = ("\u0130kinci yar\u0131 " if period=="SH" else "")+("Ev sahibi" if market=="teamh" else "Deplasman")+" gol atar"
            result[name,key] = (prob,name,label)
    if all_candidates or with_key:return sorted([(*v,k[1]) for k,v in result.items()],reverse=True)
    return sorted(result.values(),reverse=True)

def follow_data(s,events):
    data=[]
    ref=now()
    for e in events:
        kick=date(e.get("date"))
        if not kick or e.get("status") not in ("live","upcoming") or not str(e["id"]).isdigit():continue
        if not ref-timedelta(hours=4)<=kick<=ref+timedelta(hours=48):continue
        choices=waiting_options(s,e,all_candidates=True)
        if not choices:continue
        stats=((s.get("details",{}).get(e["id"],{}).get("stats") or {}).get("stats") or {})
        reds=[e[k]+" \u00b7 "+str(n)+" k\u0131rm\u0131z\u0131 kart" for k in ("home","away")
              if (n:=integer((stats.get(k) or {}).get("red_cards"))) and n>0]
        data.append(dict(id=str(e["id"]),kick=int(kick.timestamp()*1000),home=e["home"],away=e["away"],
                         choices=choices,reds=reds,initial=second_half_ready(e),
                         **{k:e.get(k) for k in ("hs","as","hh","ah","minute")}))
    return '<script id="fm-follow" type="application/json">'+json.dumps(data,ensure_ascii=True,allow_nan=False).replace("<",r"\u003c")+'</script>'

def google_history(s,e):
    kick=date(e.get("date"))
    if not kick:return []
    ms=int(kick.timestamp()*1000)
    records=s.get("google_pre_v1") or {}
    history=[]
    for slot in range(1,7):
        r=records.get(f'{e["id"]}:{ms}:{slot}')
        if not isinstance(r,dict) or r.get("id")!=e["id"] or r.get("kick")!=ms or r.get("slot")!=slot:continue
        if r.get("source")!="google_consensus" or r.get("kind")!="last_observed_pre_match":continue
        at=r.get("observed")
        if type(at)!=int or not 0<ms-at<=slot*300000:continue
        raw=r.get("prices")
        if not isinstance(raw,dict):continue
        clean={}
        for group in ("HDA","OU","YN"):
            if all(type(raw.get(k)) in (int,float) and 1<raw[k]<float("inf") for k in group):
                clean.update({k:raw[k] for k in group})
        if clean:history.append((at,clean))
    return sorted(history,reverse=True)

def google_panel(s,e):
    history=google_history(s,e)
    if not history:return ""
    rows=[[datetime.fromtimestamp(t/1000,TZ).strftime("%d.%m %H:%M:%S")]+
          [f"{prices[k]:.3f}" if k in prices else "\u2014" for k in "HDAOUYN"] for t,prices in history]
    return panel("Google \u00b7 Ma\u00e7 \u00f6ncesi oran ar\u015fivi",
        '<p class="muted">Son g\u00f6zlem '+rows[0][0]+' \u00b7 T\u00fcrkiye saati \u00b7 Resm\u00ee kapan\u0131\u015f ayr\u0131ca g\u00f6sterilir.</p>'+
        table(["Saat","1","X","2","2,5 \u00dcst","2,5 Alt","KG Var","KG Yok"],rows))

def follow_boxes(options):
    grouped={}
    for prob,name,label,key in options:
        grouped.setdefault(key,[label,[]])[1].append((name,prob))
    blocks=[]
    for label,entries in grouped.values():
        lines=''.join(f'<div><span>{esc(name)}</span><b>%{prob:.2f}</b></div>' for name,prob in entries)
        blocks.append(f'<article class="fm18-box"><strong>{esc(label)}</strong>{lines}</article>')
    grid=lambda rows:'<div class="fm18-grid">'+''.join(rows)+'</div>'
    extra=(f'<details class="fm18-more"><summary>Diğer seçenekler ({len(blocks)-4})</summary>{grid(blocks[4:])}</details>' if len(blocks)>4 else '')
    return grid(blocks[:4])+extra

def track_second(s,e,at,google=None):
    """Only called on fresh score observations, never from a page render."""
    kick=date(e.get("date"))
    if not kick or not kick<at<=kick+timedelta(hours=4) or not second_half_ready(e):return
    if not str(e["id"]).isdigit():return
    group=str(e["id"])+":"+str(round(kick.timestamp()*1000))
    records=s.get("follow_v1",{}).get(group,{})
    h,a,hh,ah=(e.get(k) for k in ("hs","as","hh","ah"))
    m=integer(e.get("minute"))
    stamp=at.isoformat()
    for rec in records.values():
        prior=date(rec["first"][0])
        if (prior<at and (not rec.get("hit") or at<date(rec["hit"][0]))
                and market_condition(rec["key"],h,a,hh,ah) is True):
            rec["hit"]=[stamp,m,h,a]
    for prob,name,label,key in waiting_options(s,e,True,60):
        uid=name+"|"+key
        if market_condition(key,h,a,hh,ah) is not False:continue
        prior=records.get(uid)
        if prior and date(prior["first"][0])<=at:continue
        prices=[]
        for row in s.get("odds",{}).get(e["id"],{}).values():
            if row.get("is_live") is not True or row.get("bookmaker_slug")!="consensus":continue
            if not row.get("period") or normalized_quote(row)!=key:continue
            when,seen=date(row.get("updated_at")),date(row.get("last_observed_at"))
            value=number(row.get("decimal_odds"))
            if (when and seen and kick<when<=seen<=at and at-when<=timedelta(minutes=5)
                    and value and 1<value<float("inf")):
                prices.append((when,value))
        if google is not None:
            prices=[]
            tag={"FT|1x2||H":"H","FT|1x2||D":"D","FT|1x2||A":"A",
                 "FT|ou|2.5|O":"O","FT|btts||Y":"Y"}.get(key)
            if tag in google:
                price,ms=google[tag]
                prices.append((datetime.fromtimestamp(ms/1000,timezone.utc),price))
        best=max(prices) if prices else None
        records[uid]=dict(key=key,label=label,model=name,prob=prior["prob"] if prior else prob,first=[stamp,m,h,a],
                          source="FM18" if google is not None else "GitHub",hit=(prior or {}).get("hit"),
                          price=best[1] if best else None,price_at=best[0].isoformat() if best else None)
    if records:s.setdefault("follow_v1",{})[group]=records

def follow_report(s):
    counts=defaultdict(Counter)
    recent=[]
    for group,entries in s.get("follow_v1",{}).items():
        eid,ms=group.split(":",1)
        e=s.get("matches",{}).get(eid,{})
        dt=date(e.get("date"))
        if not dt or str(round(dt.timestamp()*1000))!=ms:continue
        for r in entries.values():
            prob=r["prob"]
            lower=min(95,int(prob//5)*5)
            grade_value=market_condition(r["key"],e.get("hs"),e.get("as"),e.get("hh"),e.get("ah")) if finished(e) else None
            counts[lower,r["model"]][grade_value]+=1
            recent.append((r["first"][0],eid,r,e,grade_value))
    if not recent:return muted("Henüz ikinci yarı takip kaydı yok.")
    summary=[]
    for (low,model),c in sorted(counts.items()):
        n=c[True]+c[False]
        summary.append([esc(model),f"%{low}–{low+5}" if low<95 else "%95+",str(n),str(c[True]),
                        f"%{100*c[True]/n:.1f}" if n else "—",str(c[None])])
    detail=[]
    for stamp,eid,r,e,v in sorted(recent,key=lambda x:x[0],reverse=True)[:100]:
        _,m,h,a=r["first"]
        hit=r.get("hit")
        detail.append([time_str(stamp),esc(e.get("code")),esc(e.get("home"))+" – "+esc(e.get("away")),
                       esc(r["label"]),esc(r["model"]),f'%{r["prob"]:.2f}',
                       (str(m)+"′" if m is not None else "2Y")+f" · {h}–{a}",fmt(r.get("price")),
                       str(hit[1])+"′" if hit and hit[1] is not None else "—",
                       score(e) if finished(e) else "—","Bekliyor / belirsiz" if v is None else "Doğru" if v else "Yanlış"])
    return ('<p class="muted">İlk kayıt ve ilk isabet, Google veya GitHub’ın gördüğü anı gösterir. Oran varsa yakın zamanda gözlenen canlı ortalamadır. '
            'Başarı yalnızca sonucu belirlenen seçeneklerden hesaplanır. Aynı maçta birden fazla kayıt olabilir.</p>'+
            table(["Model","Dilim","Sonuçlanan","Doğru","Başarı","Açık"],summary)+
            '<h3>Son 100 kayıt</h3>'+table(["İlk kayıt","Lig","Maç","Seçenek","Model","Olasılık","İlk skor","Oran","İlk isabet","MS","Sonuç"],detail))

FOLLOW_STYLE="""<style>
.fm18-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,145px),1fr));gap:9px;margin-top:12px}
.fm18-box{min-width:0;border:1px solid var(--line);border-radius:10px;padding:11px;background:#f6fafb;overflow-wrap:anywhere}
.fm18-box strong{display:block;margin-bottom:7px;color:var(--nav)}
.fm18-box div{display:flex;flex-wrap:wrap;align-items:baseline;gap:2px 6px;justify-content:space-between;font-size:12px;color:#455d65}
.fm18-box b{font-size:14px;color:#086a60;font-variant-numeric:tabular-nums}
.fm18-more{margin-top:10px}.fm18-more summary,.fm18-report summary{cursor:pointer;font-weight:700;color:var(--teal)}
@media(max-width:540px){.fm18-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
</style>"""

def second_half_page(s,events):
    cards=[]
    for e in events:
        options=waiting_options(s,e,with_key=True)
        if not options:continue
        stats=((s.get("details",{}).get(e["id"],{}).get("stats") or {}).get("stats") or {})
        reds=[]
        for side,team in (("home","home"),("away","away")):
            count=integer((stats.get(side) or {}).get("red_cards"))
            if count and count>0:reds.append(f'{esc(e[team])} \u00b7 {count} k\u0131rm\u0131z\u0131 kart')
        alert='<p style="color:#a12e32">'+ " \u00b7 ".join(reds)+'</p>' if reds else ""
        minute=integer(e.get("minute"))
        clock_text=f"{minute}\u2032" if minute is not None else "2. yar\u0131"
        from urllib.parse import quote
        path = quote(str(e["id"]),safe="")
        head = (f'<a href="matches/{path}.html" style="color:inherit;overflow-wrap:anywhere">'
                f'{esc(e["home"])} {score(e)} {esc(e["away"])}</a>')
        half=f'İY {e["hh"]}–{e["ah"]}' if e.get("hh") is not None and e.get("ah") is not None else "Devre skoru bekleniyor"
        info=f'<p>{clock_text} · {half}</p>'
        body=alert+follow_boxes(options)
        card = (f'<section class="panel"><div class="section-head"><h2>{head}</h2></div>'
                f'{info}{body}</section>')
        cards.append((options[0][0],card))
    return (FOLLOW_STYLE+'<h1>2. Yarı · %70 ve üzeri</h1><p>Maç öncesi olasılığı en az %70 olup son skorda henüz gerçekleşmeyen seçenekler. '
            'Devre skoru eksikse yaln\u0131z ma\u00e7 geneli se\u00e7enekler g\u00f6sterilir.</p>'
            '<p class="muted">Y\u00fczdeler ma\u00e7 \u00f6ncesine aittir. Skor, dakika ve kart bilgileri son g\u00fcncellemeye ba\u011fl\u0131d\u0131r. '
            'Gol \u00fcst\u00fc, tak\u0131m gol\u00fc, KG Var, ma\u00e7 sonucu ve \u00e7ifte \u015fans takip edilir.</p>'
            +'<details class="panel fm18-report"><summary>Takip geçmişi · %60 ve üzeri</summary>'+follow_report(s)+'</details>'
            +follow_data(s,events)+'<div id="fm-cards">'+(''.join(body for _,body in sorted(cards,reverse=True)) if cards else
              panel("\u015eu anda e\u015fle\u015fen ma\u00e7 yok",muted("Son g\u00fcncellemede t\u00fcm ko\u015fullar\u0131 sa\u011flayan kay\u0131t bulunmad\u0131.")))+'</div>')


def dual_pick(s,e,wide=False):
    a=public_pick(s,e); b=own_pick(s,e); h=hybrid(s,e)
    def line(label,x,kind,main):
        badge=selection_badge(e,x,kind)
        if not x:badge='<span class="pick unknown">'+("Yay\u0131mlanm\u0131\u015f se\u00e7im yok / do\u011frulanamad\u0131" if main else "Yeterli veri yok / kay\u0131t yok")+'</span>'
        info=f'%{x["prob"]:.1f}'+(f' \u00b7 {fmt(x.get("price"))}' if x.get("price") is not None else "") if x else ""
        if main and x and x.get("additional_count"):info+=f' \u00b7 +{x["additional_count"]}'
        return f'<div class="pick-line {"primary" if main else "secondary"}"><span class="pick-label">{esc(label)}</span>{badge}<small>{esc(info)}</small></div>'
    third = line("HYB \u00b7 Deney",h["main"] if h else None,"observed",False)
    third = third.replace('class="pick-line secondary"', 'class="pick-line hybrid"')
    return '<div class="dual-picks'+(" wide" if wide else "")+'">'+line("Ana Model",a,(a or {}).get("kind","unknown"),True)+line("Dixon\u2013Coles",b,"observed",False)+third+'</div>'
def official_html(s,e,p):
    x=public_pick(s,e)
    if not x:
        return muted("Veri sa\u011flay\u0131c\u0131s\u0131n\u0131n yay\u0131mlad\u0131\u011f\u0131 tahmin bu ma\u00e7 i\u00e7in do\u011frulanamad\u0131. API olas\u0131l\u0131klar\u0131ndan bir se\u00e7im uydurulmaz.")
    kind=x.get("kind")
    desc="Ma\u00e7 \u00f6ncesinde sitemizce g\u00f6r\u00fcld\u00fc ve kay\u0131t alt\u0131na al\u0131nd\u0131." if kind=="observed" else "Sa\u011flay\u0131c\u0131n\u0131n daha sonra g\u00f6r\u00fclen ar\u015fiv sat\u0131r\u0131; ba\u011f\u0131ms\u0131z ma\u00e7 \u00f6ncesi performans\u0131na dahil edilmez."
    method="Bu se\u00e7im, Harici veri sa\u011flay\u0131c\u0131s\u0131n\u0131n yay\u0131mlad\u0131\u011f\u0131 tahmin listesindeki ilk sat\u0131rdan al\u0131nm\u0131\u015ft\u0131r. API'nin en y\u00fcksek olas\u0131l\u0131\u011f\u0131 olarak yeniden hesaplanmam\u0131\u015ft\u0131r."
    return f'<div class="model-top">{selection_badge(e,x,kind)}<div><span class="muted">Yay\u0131mlanan olas\u0131l\u0131k</span><strong>%{fmt(x.get("prob"))}</strong></div><div><span class="muted">Yakalanan ma\u00e7 \u00f6ncesi oran</span><strong>{fmt(x.get("price"))}</strong></div></div><p>{esc(method)}</p><p>{esc(desc)}</p><p>Di\u011fer se\u00e7im say\u0131s\u0131: {esc(x.get("additional_count",0))}. A\u00e7\u0131k listede tek tek g\u00f6sterilmeyen se\u00e7eneklerin isimleri tahmin edilmez.</p><p class="muted">Kay\u0131t: {esc(time_str(x.get("observed")))}</p>'
def matrix_html(p):
    h=number(p.get("home_goals")); a=number(p.get("away_goals"));rho=number(p.get("rho"))
    if h is None or a is None or rho is None:return ""
    m=score_matrix(h,a,rho); key=(p.get("main") or {}).get("key")
    rows=[]
    for i in range(5):
        row=[]
        for j in range(5):
            prob=100*m.get((i,j),0)
            highlighted=bool(key and market_condition(key,i,j))
            row.append(f'<span class="matrix-cell {"matrix-on" if highlighted else ""}">{prob:.1f}</span>')
        rows.append([str(i)]+row)
    other=100*(1-sum(m.get((i,j),0) for i in range(5) for j in range(5)))
    return '<h3>Skor olas\u0131l\u0131k matrisi (%)</h3><p class="muted">Sat\u0131r: ev sahibi gol\u00fc \u00b7 s\u00fctun: deplasman gol\u00fc. Ye\u015fil h\u00fccreler Dixon\u2013Coles modelinin temel se\u00e7imini sa\u011flayan skorlar; ba\u015far\u0131 garantisi de\u011fildir.</p>'+table(["Ev \u2193 / Dep. \u2192","0","1","2","3","4"],rows,kind="score-matrix")+f'<p class="muted">G\u00f6sterilmeyen 5 ve \u00fczeri gol i\u00e7eren skorlar: %{max(0,other):.2f}. Matris, ma\u00e7 \u00f6ncesinde kaydedilen gol beklentilerinden g\u00f6rselle\u015ftirilir; k\u00fc\u00e7\u00fck yuvarlama farklar\u0131 olabilir.</p>'
# Presentation only. Never correct a forecast using the result of a backtest.
# reliability.py, STAT pick, 2025/26 + 2026/27, core leader only.
_CORE_HISTORY = {
    "FT|ou|2.5|U": ("3.801", "61,39", "52,09", "9,30"),
    "FT|ou|2.5|O": ("1.304", "69,11", "61,73", "7,38"),
}

def forecast_note(item, version=None):
    model, market = number(item.get("prob")), number(item.get("market_prob"))
    notes = []
    if all(v is not None and 0 <= v <= 100 for v in (model, market)):
        # Compare the percentages as printed in the two columns.
        delta = round(round(model, 2) - round(market, 2), 2)
        gap = abs(delta)
        if gap < 3:
            tone, title = "neutral", "Uyumlu"
        elif gap < 6:
            tone, title = "mild", "Hafif ayr\u0131\u015fma"
        elif gap <= 10:
            tone, title = "medium", "Belirgin ayr\u0131\u015fma"
        else:
            tone, title = "large", "Y\u00fcksek ayr\u0131\u015fma"
        direction = "y\u00fcksek" if delta > 0 else "d\u00fc\u015f\u00fck"
        points = f"{gap:.2f}".replace(".", ",")
        detail = f"Model piyasadan {points} puan {direction}" if gap else "Model ve piyasa e\u015fit"
        notes.append(f'<div class="fm-gap fm-{tone}"><b>{title}</b> \u00b7 {detail}</div>')
    history = _CORE_HISTORY.get(item.get("key")) if version == "FM-DC-PROTOTYPE-2.0" else None
    if history:
        n, predicted, actual, diff = history
        notes.append(f'<details class="fm-gap fm-history"><summary>Ge\u00e7mi\u015f testte model {diff} puan fazla g\u00fcvenmi\u015f</summary>'
                     f'2025/26 ve 2026/27 testinde bu se\u00e7ene\u011fin ilk tercih oldu\u011fu {n} ma\u00e7ta '
                     f'ortalama tahmin %{predicted}, ger\u00e7ekle\u015fme %{actual}. Bu fark bu ma\u00e7\u0131n olas\u0131l\u0131\u011f\u0131ndan d\u00fc\u015f\u00fclmez.</details>')
    return "".join(notes)

def independent_html(s,e):
    p=current(s,e)
    if not p:return muted("Dixon\u2013Coles: yeterli \u00f6rneklem yok, \u00e7ok erken bir fikst\u00fcr veya ma\u00e7 \u00f6ncesi kay\u0131t al\u0131nmam\u0131\u015f. Ma\u00e7 bittikten sonra yeni tahmin \u00fcretilmez.")
    a=p["home_strength"];b=p["away_strength"]
    group_rows=[]
    notes=[]
    for group in ("core","totals","halves","combined","score"):
        x=p.get("selections",{}).get(group)
        if not x:continue
        notes.append(forecast_note(x, p.get("version") if group=="core" else None))
        group_rows.append([esc(GROUPS.get(group,group).replace("marketleri","se\u00e7enekleri").replace("marketler","se\u00e7enekler")),selection_badge(e,x),"%"+fmt(x["prob"]),fmt(x.get("price")),("%"+fmt(x["market_prob"])) if x.get("market_prob") is not None else "\u2014"])
    ranks=table(["Kategori","Se\u00e7im","Dixon\u2013Coles (%)","Ma\u00e7 \u00f6ncesi oran","Oranlardan hesaplanan ihtimal (%)"],group_rows,"fm-forecast",notes)
    diagnostics=table([e["home"],"Ma\u00e7 \u00f6ncesi g\u00fc\u00e7 hesab\u0131",e["away"]],[[fmt(p["home_goals"]),"Gol beklentisi",fmt(p["away_goals"])],[fmt(a["attack"]),"H\u00fccum katsay\u0131s\u0131",fmt(b["attack"])],[fmt(a["defence"]),"Yenilen gol katsay\u0131s\u0131 (az daha iyi)",fmt(b["defence"])],[fmt(a["power"]),"G\u00f6reli g\u00fc\u00e7 endeksi",fmt(b["power"])],[fmt(a["n"]),"\u00d6rnek ma\u00e7",fmt(b["n"])],[fmt(a["venue_n"]),"\u0130lgili i\u00e7/d\u0131\u015f saha ma\u00e7lar\u0131",fmt(b["venue_n"])],[fmt(a["xg_n"]),"\u00d6l\u00e7\u00fclm\u00fc\u015f xG bulunan ma\u00e7",fmt(b["xg_n"])]])
    allgroups=[]
    for group in ("core","totals","halves","combined","score"):
        items=[x for x in p.get("markets",[]) if x.get("group")==group]
        if not items:continue
        allgroups.append(f'<details class="odds-group"><summary>{esc(GROUPS[group].replace("marketleri","se\u00e7enekleri").replace("marketler","se\u00e7enekler"))} \u00b7 {len(items)} olas\u0131l\u0131k</summary>'+table(["Se\u00e7enek","Dixon\u2013Coles (%)","Ma\u00e7 \u00f6ncesi oran","Oranlardan hesaplanan ihtimal (%)"],[[esc(x["label"]),fmt(x["prob"]),fmt(x.get("price")),fmt(x.get("market_prob"))] for x in items], 'fm-forecast', [forecast_note(x) for x in items])+'</details>')
    archive=s.get("forecast_archive",{}).get(e["id"],{})
    first=archive.get("first")
    info="Kilitli" if archive.get("locked") else "Son kay\u0131t"
    if first:
        label="06.00\u201306.59" if archive.get("first_window")=="06" else "Ge\u00e7 kay\u0131t"
        info+=f' \u00b7 \u0130lk ({label}) {esc(time_str(first["observed"]))} \u00b7 {esc(market_title(first["main"]["key"]))} %{fmt(first["main"]["prob"])}'
        info+=selection_badge(e,first["main"])
    ages=p.get("prices_1x2",{})
    if ages:
        info+=" \u00b7 Oran ya\u015f\u0131 (dk) "+", ".join(f'{esc(market_title(k))} {int(v["age_seconds"]//60)}' for k,v in ages.items())
    if "xg_n" in p:
        info+=f' \u00b7 \u00d6l\u00e7\u00fclen xG i\u00e7eren ma\u00e7 {p["xg_n"]} \u00b7 Veri kesimi {esc(time_str(p["training_cutoff"]))}'
    return f'<p>{info}</p><p class="muted">Ma\u00e7 \u00f6ncesi son kay\u0131t: {esc(time_str(p["observed"]))} \u00b7 {esc(p["version"])} \u00b7 Lig \u00f6rneklemi {esc(p["league_n"])} ma\u00e7 \u00b7 Yar\u0131 skoru \u00f6rneklemi {esc(p["half_n"])} ma\u00e7.</p>'+'<p class="model-explain"><b>Dixon\u2013Coles (Futbol Merkezi):</b> Ge\u00e7mi\u015f form ve gol da\u011f\u0131l\u0131m\u0131ndan hesaplanan ihtimal. <b>Oranlardan hesaplanan ihtimal:</b> Ayn\u0131 se\u00e7enek i\u00e7in bahis oranlar\u0131ndan \u015firket marj\u0131 ar\u0131nd\u0131r\u0131larak \u00e7\u0131kar\u0131lan ihtimal. \u0130kisi de kesinlik de\u011fildir. Renkler yaln\u0131zca olas\u0131l\u0131k fark\u0131n\u0131 g\u00f6sterir. B\u00fcy\u00fck fark, modelin daha do\u011fru oldu\u011fu anlam\u0131na gelmez.</p>'+ranks+matrix_html(p)+diagnostics+'<h3>Se\u00e7imin a\u00e7\u0131klamas\u0131</h3><p>Ge\u00e7mi\u015f sonu\u00e7lardan zaman a\u011f\u0131rl\u0131kl\u0131 h\u00fccum ve savunma g\u00fc\u00e7leri elde edildi. \u0130\u00e7 saha/deplasman ve son be\u015f formu hesaba kat\u0131ld\u0131. \u00d6l\u00e7\u00fclen xG bulunan ma\u00e7larda skor ve xG birlikte kullan\u0131ld\u0131. Lig ortalamas\u0131na do\u011fru d\u00fczeltme ve Poisson skor da\u011f\u0131l\u0131m\u0131na sabit Dixon\u2013Coles d\u00fc\u015f\u00fck skor d\u00fczeltmesi uyguland\u0131. Yar\u0131 ve birle\u015fik se\u00e7enekler ayn\u0131 skor da\u011f\u0131l\u0131m\u0131ndan t\u00fcretildi. Oranlar yaln\u0131zca kar\u015f\u0131la\u015ft\u0131rma i\u00e7in kullan\u0131l\u0131r; Dixon\u2013Coles olas\u0131l\u0131k hesab\u0131na girmez.</p><p class="muted">Model hen\u00fcz ge\u00e7mi\u015fe d\u00f6n\u00fck ba\u011f\u0131ms\u0131z test ile ayarlanmad\u0131. Dixon\u2013Coles modelinin temel se\u00e7imi temel se\u00e7eneklerin en y\u00fcksek olas\u0131l\u0131\u011f\u0131d\u0131r. Di\u011fer kategoriler ayr\u0131 g\u00f6sterilir.</p>'+''.join(allgroups)
def smallbadge(r):
    return f'<span class="form {r}">{r}</span>'
def meta_score(e): return fmt(e.get("meta",{}).get("extra_time_score")) if e.get("meta",{}).get("extra_time_score") else ""
def page(title,body,root="./",active="matches",updated="",demo=False):
    return f'''<!doctype html><html lang="tr"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{esc(title)} \u00b7 Futbol Merkezi</title><link rel="stylesheet" href="{root}assets/style.css"><style>.pick-line.hybrid{{background:#f6f2ff;border-color:#ded4f5}}.hybrid .pick-label{{color:#624398}}.dual-picks.wide .hybrid{{grid-column:1/-1}}.topbar nav{{flex-wrap:wrap}}@media(max-width:600px){{.topbar nav{{gap:0 12px}}.topbar nav a{{font-size:11px}}}}</style></head><body>
<header class="topbar"><a class="brand" href="{root}index.html"><span class="mark">FM</span> Futbol Merkezi</a><nav><a class="{"active" if active=="matches" else ""}" href="{root}index.html">Ma\u00e7lar</a><a class="{"active" if active=="second" else ""}" href="{root}second.html">2. Yar\u0131</a><a class="{"active" if active=="performance" else ""}" href="{root}performance.html">Model performans\u0131</a><a class="{"active" if active=="coverage" else ""}" href="{root}coverage.html">Veri kapsam\u0131</a></nav><span class="source">G\u00fcncelleme: {esc(time_str(updated))}</span></header>
{"<div class='demo'>\u00d6RNEK VER\u0130 \u2014 ger\u00e7ek ma\u00e7 veya tahmin de\u011fildir</div>" if demo else ""}
<main class="shell">{body}</main><footer>90 dakika sonucu \u00b7 T\u00fcrkiye saati \u00b7 Yaln\u0131zca istatistiksel de\u011ferlendirme. Resm\u00ee lig verisi de\u011fildir. G\u00fcncellemeler gecikebilir.<details><summary style="cursor:pointer;margin-top:8px">Veri kaynaklar\u0131 ve y\u00f6ntem</summary><p>Ana Model tahminleri, ma\u00e7 verileri ve sa\u011flay\u0131c\u0131 olas\u0131l\u0131klar\u0131: <a class="source-link" href="https://sports.bzzoiro.com/" rel="noopener noreferrer" target="_blank">Bzzoiro Sports Data (BSD)</a>. <a class="source-link" href="https://sports.bzzoiro.com/predictions/" rel="noopener noreferrer" target="_blank">Tahmin kayna\u011f\u0131</a> \u00b7 <a class="source-link" href="https://sports.bzzoiro.com/docs/api-license/" rel="noopener noreferrer" target="_blank">Veri lisans\u0131</a>.</p><p>Dixon\u2013Coles, Futbol Merkezi taraf\u0131ndan hesaplanan ba\u011f\u0131ms\u0131z, zaman a\u011f\u0131rl\u0131kl\u0131 Poisson\u2013Dixon\u2013Coles modelidir.</p></details></footer><script src="{root}assets/app.js?v=fm18-70a" defer></script></body></html>'''
def board_prices(e, odds):
    if e["status"] == "live":
        return {}
    kick=date(e.get("date"))
    if not kick:return {}
    quotes=snapshot(odds,kick,mode="close" if finished(e) else "pre")
    return {k:quotes.get("FT|1x2||"+k,{}).get("price") for k in "HDA"}


def predictions_html(e,p,odds):
    if not p: return muted("Ana Model i\u00e7in ek olas\u0131l\u0131klar hen\u00fcz yay\u0131mlanmad\u0131 veya al\u0131namad\u0131.")
    v=p["probs"]; pick=p["pick"]
    bars=''.join(f'<div class="prob"><span>{esc({"H":"Ev sahibi","D":"Beraberlik","A":"Deplasman"}[k])}</span><div class="track"><i style="width:{max(0,min(100,v[k]))}%"></i></div><b>%{v[k]:.1f}</b></div>' for k in ("H","D","A"))
    extra=[]
    goals=p.get("goals") or {}
    if goals: extra.append(("Model gol beklentisi",fmt(goals.get("home"))+" / "+fmt(goals.get("away"))))
    for k,n in (("totals","Alt/\u00fcst olas\u0131l\u0131klar\u0131 (%)"),("btts","KG olas\u0131l\u0131\u011f\u0131 (%)"),("corners","Korner olas\u0131l\u0131klar\u0131 (%)"),("dnb","Beraberlikte iade olas\u0131l\u0131\u011f\u0131 (%)"),("score","En olas\u0131 skor")):
        if p.get(k): extra.append((n,fmt(p[k])))
    kind={"observed":"Ma\u00e7 \u00f6ncesinde sitemizce kaydedildi","provider_archive":"Sa\u011flay\u0131c\u0131n\u0131n ma\u00e7 \u00f6ncesi zaman damgal\u0131 ar\u015fiv kayd\u0131","unverified":"Ma\u00e7 \u00f6ncesi oldu\u011fu do\u011frulanamad\u0131; ba\u015far\u0131ya kat\u0131lmaz"}.get(p.get("kind"),"")
    price=p.get("observed_price")
    if price is None: price=board_prices(e,odds).get(pick)
    evidence=f'Harici model, ma\u00e7 sonucu i\u00e7in {label(pick)} se\u00e7ene\u011fine %{v[pick]:.1f} olas\u0131l\u0131k vermi\u015ftir. Di\u011fer sonu\u00e7lar yukar\u0131da g\u00f6sterilmi\u015ftir. Bu alan sa\u011flay\u0131c\u0131n\u0131n ma\u00e7 sonucu \u00f6ng\u00f6r\u00fcs\u00fcd\u00fcr; a\u00e7\u0131k tahmin sayfas\u0131ndaki Ana Model se\u00e7imi yerine kullan\u0131lmaz.'
    return f'<div class="model-top"><span class="pick">Ma\u00e7 sonucu \u00f6ng\u00f6r\u00fcs\u00fc: {esc(label(pick))} \u00b7 %{v[pick]:.1f}</span><div><span class="muted">{"Kaydedilmi\u015f ma\u00e7 \u00f6ncesi" if p.get("observed_price") is not None else "Kapan\u0131\u015f" if finished(e) else "Son ortak"} oran</span><strong>{fmt(price)}</strong></div></div>{bars}{table(["Model alan\u0131","De\u011fer"],[[esc(k),x] for k,x in extra])}<div class="reason"><h3>Se\u00e7imin a\u00e7\u0131klamas\u0131</h3><p>{esc(evidence)}</p><p>Sa\u011flay\u0131c\u0131, ge\u00e7mi\u015f sonu\u00e7larla kurdu\u011fu Dixon\u2013Coles gol modelini, marj\u0131 ar\u0131nd\u0131r\u0131lm\u0131\u015f piyasa olas\u0131l\u0131\u011f\u0131yla birle\u015ftiriyor. Veri sa\u011flay\u0131c\u0131s\u0131 ma\u00e7 ba\u015f\u0131na de\u011fi\u015fken katk\u0131s\u0131 veya ki\u015fisel gerek\u00e7e sunmuyor; burada yaln\u0131zca a\u00e7\u0131klanm\u0131\u015f model \u00e7\u0131kt\u0131lar\u0131 yorumlan\u0131yor.</p><small>{esc(kind)} \u00b7 Model: {esc(p.get("version"))} \u00b7 Kaynak g\u00fcncellemesi: {esc(time_str(p.get("updated")))} \u00b7 Al\u0131nma: {esc(time_str(p.get("observed")))} \u00b7 Modelin oran kayd\u0131: {esc(time_str(p.get("price_observed_at")))}</small></div>'
def odds_html(e,p,odds,official=None,own=None):
    if not odds:return muted("Bu ma\u00e7 i\u00e7in \u00fccretsiz ortak oranlar hen\u00fcz al\u0131nmad\u0131 / bulunamad\u0131.")
    groups=defaultdict(list)
    for r in odds.values():
        market=market_label(r.get("market"),r.get("market_name"))
        period=market_period(quote_period(r))
        scope={"pre-match":"ma\u00e7 \u00f6ncesi","latest":"son g\u00f6r\u00fclen \u00b7 canl\u0131l\u0131\u011f\u0131 teyitsiz"}.get(r.get("scope"),"")
        groups[(str(market),str(period)+(" \u00b7 "+scope if scope else ""),str(r.get("line") if r.get("line") is not None else ""),str(r.get("market") or r.get("market_name") or ""))].append(r)
    sections=[]
    for (m,period,line,source_code),rows in sorted(groups.items(),key=lambda g:(0 if g[0][0]=="Ma\u00e7 sonucu" else 1,g[0])):
        body=[]
        for r in rows:
            qkey=normalized_quote(r)
            selected=official and qkey==official.get("key")
            secondary=own and qkey==own.get("key")
            row_class="chosen" if selected else "secondary-chosen" if secondary else ""
            price=number(r.get("decimal_odds")); prev=number(r.get("previous_decimal_odds")); opening=number(r.get("opening_decimal_odds"))
            move=(price-prev) if price is not None and prev is not None else None
            delta=f'<span class="{"up" if move>0 else "down" if move<0 else ""}">{move:+.2f}</span>' if move is not None else "\u2014"
            hist=r.get("history",[])
            hist_html=" \u2192 ".join(f'<span title="{esc(time_str(x[0]))}">{float(x[1]):.2f}</span>' for x in hist[-8:])
            if not hist_html: hist_html="\u2014"
            close = verified_close(r,date(e.get("date"))) if e.get("date") else None
            closing = number((close or {}).get("price") if e.get("date") else r.get("closing_decimal_odds"))
            close_cell = "\u2014"
            if closing and closing >= 1 and not r.get("is_live"):
                close_cell = f"<b>{closing:.2f}</b>"
                if close:
                    close_cell += f'<small>{esc(time_str(close["at"]))} \u00b7 \u00d6\u011frenildi {esc(time_str(close.get("learned")))}</small>'
                elif date(r.get("closing_at")):
                    close_cell += f'<small style="display:block">{esc(time_str(r["closing_at"]))}</small>'
            body.append([f'<span class="{row_class}">{esc(outcome_label(r.get("outcome")))+ (f'<small class="source-code">{esc(r.get("outcome"))}</small>' if outcome_label(r.get("outcome"))=="Di\u011fer se\u00e7enek" else "")}</span>',fmt(opening),fmt(prev),f'<b class="{row_class}">{fmt(price)}</b>',delta,close_cell,fmt(r.get("bookmaker_count")),hist_html])
        sections.append(f'<details class="odds-group" {"open" if m=="Ma\u00e7 sonucu" else ""}><summary>{esc(m)} \u00b7 {esc(period)} {esc(line)}</summary>'+(f'<p class="muted">Sa\u011flay\u0131c\u0131n\u0131n oran t\u00fcr\u00fc kodu: {esc(source_code)}</p>' if m=="Di\u011fer oran t\u00fcr\u00fc" else "")+f'{table(["Se\u00e7enek","A\u00e7\u0131l\u0131\u015f","\u00d6nceki","Son oran","\u0394","Kapan\u0131\u015f","\u015eirket","G\u00f6zlenen de\u011fi\u015fimler"],body)}</details>')
    return '<p class="muted">Son oran ma\u00e7 i\u00e7inde de\u011fi\u015febilir. <b>Kapan\u0131\u015f</b> \u015firketlerin ma\u00e7 \u00f6ncesi son oranlar\u0131n\u0131n ortalamas\u0131d\u0131r. Kaynak hen\u00fcz bildirmediyse veya veri yoksa \u2014 g\u00f6sterilir. G\u00f6zlenen de\u011fi\u015fimler yaln\u0131zca sistemin kaydetti\u011fi fiyatlar\u0131 i\u00e7erir.</p>'+''.join(sections)
def draw_form(rows,team):
    rows=rows[:5]
    return '<div class="formstrip">'+''.join(smallbadge(side_result(x,team)[0]) for x in rows)+'</div>'+match_rows(rows,team=team)
def match_rows(rows,team=None):
    if not rows:return muted("Kar\u015f\u0131la\u015fma bulunamad\u0131.")
    return table(["Tarih","Ev sahibi","Skor","Deplasman","Sonu\u00e7"] if team else ["Tarih","Ev sahibi","Skor","Deplasman"],
       [[f'<time title="{esc(time_str(x["date"]))}">{esc(date(x["date"]).astimezone(TZ).strftime("%d.%m.%y") if date(x["date"]) else "\u2014")}<small>{esc(clock(x))}</small></time>',esc(x["home"]),f'<b class="match-score">{esc(score(x).replace(" \u2013 ","\u2013"))}</b>',esc(x["away"])]+([smallbadge(side_result(x,team)[0])] if team and side_result(x,team) else (["\u2014"] if team else [])) for x in rows],kind="match-history"+(" has-result" if team else ""))
def comparison(rows_h,rows_a,e):
    a=averages(rows_h,e["home_id"]); b=averages(rows_a,e["away_id"])
    names=[("n","Ma\u00e7 say\u0131s\u0131"),("gf","At\u0131lan gol / ma\u00e7"),("ga","Yenilen gol / ma\u00e7"),("g","Galibiyet"),("b","Beraberlik"),("m","Ma\u011flubiyet"),("o25","2.5 \u00fcst (%)"),("btts","KG var (%)"),("clean","Gol yememe (%)"),("ht_gf","\u0130Y at\u0131lan gol / ma\u00e7"),("ht_ga","\u0130Y yenilen gol / ma\u00e7"),("sh_gf","2Y at\u0131lan gol / ma\u00e7"),("sh_ga","2Y yenilen gol / ma\u00e7"),("ht_n","\u0130Y skoru bulunan ma\u00e7")]
    def indicators(k,v,w):
        numeric=number(v); other=number(w)
        positive=k in ("gf","g","clean","ht_gf","sh_gf")
        negative=k in ("ga","m","ht_ga","sh_ga")
        better=(numeric>other if positive else numeric<other if negative else False) if numeric is not None and other is not None else False
        return f'<span class="stat-number {"stat-better" if better else ""}">{fmt(v)}</span>'
    return table([e["home"],"Sezon \u00b7 lig",e["away"]],[[indicators(k,a.get(k),b.get(k)),esc(n),indicators(k,b.get(k),a.get(k))] for k,n in names],kind="compare-table")
def season_stats(s,rows,team):
    buckets=defaultdict(list)
    for r in rows:
        stat=s["details"].get(r["id"],{}).get("stats") or {}
        v=stat.get("stats") or {}
        side="home" if r["home_id"]==team else "away";other="away" if side=="home" else "home"
        a=v.get(side) or {}; b=v.get(other) or {}
        for k in ("total_shots","shots_on_target","corner_kicks","corners","yellow_cards","red_cards","fouls","ball_possession"):
            val=number(a.get(k))
            if val is not None: buckets[k].append(val)
        for k,x in (("xG",a.get("xg")),("xGA",b.get("xg"))):
            val=number(x)
            if val is None:continue
            category=("tahmini" if x.get("estimated") else "\u00f6l\u00e7\u00fclen" if x.get("estimated") is False else "t\u00fcr\u00fc belirsiz") if isinstance(x,dict) else "t\u00fcr\u00fc belirsiz"
            buckets[k+" ("+category+")"].append(val)
    return buckets
def season_stat_table(s,a,b,e):
    x=season_stats(s,a,e["home_id"]); y=season_stats(s,b,e["away_id"])
    def show(v):
        return f'{sum(v)/len(v):.2f} <small>({len(v)} ma\u00e7)</small>' if v else "\u2014"
    return table([e["home"],"Sezon \u00b7 ma\u00e7 ba\u015f\u0131na",e["away"]],[[show(x.get(k,[])),esc(STAT.get(k,tr_field(k))),show(y.get(k,[]))] for k in sorted(set(x)|set(y))])
def rank_calc(rows,e,team):
    records=defaultdict(lambda:[0,0,0,0])
    cutoff=date(e["date"])
    for r in rows:
        if r.get("code")!=e["code"] or r.get("season")!=e["season"] or not finished(r) or not date(r["date"]) or date(r["date"])>=cutoff: continue
        for tid in (r["home_id"],r["away_id"]):
            s,gf,ga=side_result(r,tid)
            n=records[tid]; n[0]+=3 if s=="G" else 1 if s=="B" else 0; n[1]+=gf-ga; n[2]+=gf; n[3]+=1
    order=sorted(records,key=lambda k:records[k][:3],reverse=True)
    return f'{order.index(team)+1}. \u00b7 {records[team][0]} puan ({records[team][3]} ma\u00e7)' if team in order else "\u2014"
def flatten_standings(x):
    if isinstance(x,list):return x
    if isinstance(x,dict):
        for k in ("standings","rows","results","table"):
            if isinstance(x.get(k),list): return x[k]
        if isinstance(x.get("groups"),list):
            return [r for g in x["groups"] for r in flatten_standings(g)]
    return []
def standings_html(s,e):
    raw=s["standings"].get(e["code"]+":"+e["season"],{})
    rows=flatten_standings(raw)
    if not rows:return muted("G\u00fcncel resm\u00ee tablo al\u0131namad\u0131. Ma\u00e7 \u00f6ncesi hesaplanan s\u0131ralama \u00fcstte yer al\u0131r.")
    return table(["S\u0131ra","Tak\u0131m","O","G","B","M","AG","YG","P"],[[fmt(r.get("position")),esc(name(r.get("team") or r.get("team_name"))),fmt(r.get("played")),fmt(r.get("won")),fmt(r.get("drawn")),fmt(r.get("lost")),fmt(first(r,"gf","goals_for")),fmt(first(r,"ga","goals_against")),fmt(first(r,"pts","points"))] for r in rows])
def form_stats(det):
    forms=det.get("forms",{})
    a=forms.get("home:all",{}).get("stats",{}); b=forms.get("away:all",{}).get("stats",{})
    if not a and not b:return muted("Son 10 ma\u00e7 ayr\u0131nt\u0131l\u0131 ortalamalar\u0131 hen\u00fcz al\u0131nmad\u0131.")
    def desc(o,k):
        obj=o.get(k)
        if isinstance(obj,dict):return f'{fmt(obj.get("average"))} <small>({fmt(obj.get("matches"))} ma\u00e7)</small>'
        return fmt(obj)
    keys=sorted(set(a)|set(b),key=lambda k:(0 if k in STAT else 1,STAT.get(k,k)))
    output=table(["Ev sahibi","Son 10 ma\u00e7 \u00b7 ortalama","Deplasman"],[[desc(a,k),esc(STAT.get(k,tr_field(k))),desc(b,k)] for k in keys])
    for side in ("home","away"):
        f=forms.get(side+":"+side,{}).get("stats",{})
        if f:
            output+=f'<h3>{"Ev sahibi / i\u00e7 saha" if side=="home" else "Deplasman / d\u0131\u015f saha"} \u2014 son 10 ma\u00e7</h3>'+table(["\u0130statistik","Ortalama"],[[esc(STAT.get(k,tr_field(k))),desc(f,k)] for k in sorted(f)])
    return output
def current_stats(det):
    st=det.get("stats") or {}; base=st.get("stats") or {}
    def comp(h,a,title):
        if not h and not a:return ""
        return f'<h3>{esc(title)}</h3>'+table(["Ev sahibi","\u0130statistik","Deplasman"],[[fmt(h.get(k)),esc(STAT.get(k,tr_field(k))),fmt(a.get(k))] for k in sorted(set(h)|set(a))])
    out=comp(base.get("home",{}),base.get("away",{}),"Ma\u00e7 istatistikleri")
    for half,title in [("first_half","\u0130lk yar\u0131"),("second_half","\u0130kinci yar\u0131")]:
        d=base.get(half) or {};out+=comp(d.get("home",{}),d.get("away",{}),title)
    if st.get("xg_estimated"):out+='<p class="muted">Baz\u0131 \u015fut xG de\u011ferleri veri sa\u011flay\u0131c\u0131s\u0131 taraf\u0131ndan tahmin edilmi\u015ftir.</p>'
    shots=st.get("shotmap") or []
    if shots:
        points=[]
        for x in shots:
            p=x.get("pos") or {}; px=number(p.get("x")); py=number(p.get("y"))
            if px is None or py is None:continue
            points.append(f'<circle cx="{max(0,min(100,px))*6:.1f}" cy="{max(0,min(100,py))*3.6:.1f}" r="{4 if x.get("type")!="goal" else 7}" class="{"home-shot" if x.get("home") else "away-shot"}"><title>{esc(x.get("min"))}. dk \u00b7 {esc(tr_value(x.get("type")))} \u00b7 xG {fmt(x.get("xg"))}</title></circle>')
        out+='<h3>\u015eut haritas\u0131</h3><div class="pitch"><svg viewBox="0 0 600 360" role="img" aria-label="\u015eut koordinatlar\u0131"><rect x="1" y="1" width="598" height="358" fill="none" stroke="#70948b"/><path d="M300 0V360 M0 90H100V270H0 M600 90H500V270H600" fill="none" stroke="#70948b"/><circle cx="300" cy="180" r="52" fill="none" stroke="#70948b"/>'+''.join(points)+'</svg></div><p class="muted">Mavi: ev sahibi \u00b7 turuncu: deplasman \u00b7 b\u00fcy\u00fck i\u015faret: gol</p>'
    mom=st.get("momentum") or []
    if mom:
        vals=[number(x.get("v")) for x in mom]; maxv=max([abs(v) for v in vals if v is not None]+[1])
        bars=''.join(f'<i title="{esc(x.get("m"))}. dk: {v}" style="height:{abs(v)/maxv*42:.1f}px;{"bottom:50%" if v>=0 else "top:50%"}" class="{"pos" if v>=0 else "neg"}"></i>' for x,v in zip(mom,vals) if v is not None)
        out+='<h3>Ma\u00e7\u0131n bask\u0131 dengesi</h3><div class="momentum">'+bars+'</div>'
    return out or muted("Ma\u00e7 istatistikleri yok veya hen\u00fcz ba\u015flamad\u0131.")
def generic_data(v, maxdepth=4, depth=0):
    if v is None or v==[] or v=={}:return muted()
    if depth>=maxdepth:return fmt(v)
    if isinstance(v,list):
        return '<ul class="plain">'+''.join(f'<li>{generic_data(x,maxdepth,depth+1)}</li>' for x in v)+'</ul>'
    if isinstance(v,dict):
        fields=[]; unknown=[]
        hidden={"id","player_id","team_id","image","image_url"}
        prose={"preview","ai_preview","match_preview","fun_facts","facts","key_facts","description","text","comment"}
        for k,x in v.items():
            if x is None or k in hidden:continue
            label=tr_field(k)
            if label=="Di\u011fer kaynak alan\u0131" or (k in prose and isinstance(x,(str,list,dict))):
                unknown.append(f'<dt>{esc(k if label=="Di\u011fer kaynak alan\u0131" else label)}</dt><dd>{fmt(x)}</dd>')
            else:fields.append(f'<dt>{esc(label)}</dt><dd>{generic_data(x,maxdepth,depth+1)}</dd>')
        return ('<dl class="facts">'+''.join(fields)+'</dl>' if fields else '')+('<details class="source-facts"><summary>Kaynak ayr\u0131nt\u0131lar\u0131 (orijinal dil)</summary><dl class="facts">'+''.join(unknown)+'</dl></details>' if unknown else '')
    return fmt(tr_value(v))
def lineups_html(det,s,e,season_rows):
    return lineup_html(s,e,det,season_rows,time_str)
def h2h_html(det,rows,e):
    h=det.get("h2h") or {}; found={}
    for x in rows:
        if set((x["home_id"],x["away_id"]))==set((e["home_id"],e["away_id"])) and finished(x) and date(x["date"]) and date(x["date"])<date(e["date"]):found[x["id"]]=x
    for x in h.get("recent_matches") or []:
        r=project_event({"id":x.get("event_id"),"event_date":x.get("date"),"home_team":x.get("home"),"away_team":x.get("away"),"home_team_id":x.get("home_team_id"),"away_team_id":x.get("away_team_id"),"home_score":x.get("home_score"),"away_score":x.get("away_score"),"status":"finished"})
        if r and finished(r) and date(r["date"]) and date(r["date"])<date(e["date"]):found[r["id"]]=r
    rr=sorted(found.values(),key=lambda r:date(r["date"]),reverse=True)
    record=averages(rr,e["home_id"])
    banner=f'<p>{esc(e["home"])}: {record.get("g",0)}G \u00b7 {record.get("b",0)}B \u00b7 {record.get("m",0)}M \u00b7 <b>{len(rr)} g\u00f6r\u00fcnt\u00fclenen ma\u00e7</b></p>' if rr else ""
    if h.get("total_matches") is not None:banner+=f'<p class="muted">Kayna\u011f\u0131n kar\u015f\u0131la\u015fma toplam\u0131: {esc(h["total_matches"])}; yukar\u0131daki say\u0131m yaln\u0131zca bu ma\u00e7\u0131n tarihinden \u00f6nceki eri\u015filebilen listeyi kapsar.</p>'
    return banner+match_rows(rr)
def timing(rows,team,s):
    counts=[0]*6; against=[0]*6;n=0
    for r in rows:
        events=s["details"].get(r["id"],{}).get("incidents")
        if not isinstance(events,list) or not events:continue
        n+=1
        for v in events:
            if v.get("type")!="goal" or v.get("is_home") is None:continue
            minute=integer(v.get("minute"))
            if minute is None or minute>90:continue
            idx=min(5,max(0,(minute-1)//15))
            own=(r["home_id"]==team)==bool(v["is_home"])
            (counts if own else against)[idx]+=1
    return n,counts,against
def detail_page(s,e,all_rows,by_team=None,ranks=None):
    eid=e["id"]; det=s["details"].get(eid,{}); p=s["picks"].get(eid); odds=s["odds"].get(eid,{})
    team_rows={}
    season_rows={}
    for side in ("home","away"):
        tid=e[side+"_id"]; cache=s["teams"].get(tid,{}).get("matches",[])
        # Merge selected schedules with all-competition team fixtures; do not overwrite known league ids.
        selected = by_team[tid] if by_team is not None else all_rows
        rr={r["id"]:r for r in cache}; rr.update({r["id"]:r for r in selected if tid in (r["home_id"],r["away_id"])})
        team_rows[side]=list(rr.values()); season_rows[side]=previous(selected,e,tid,same_league=True)
    ha=previous(team_rows["home"],e,e["home_id"]); aa=previous(team_rows["away"],e,e["away_id"])
    hv=previous(team_rows["home"],e,e["home_id"],"home"); av=previous(team_rows["away"],e,e["away_id"],"away")
    def rest(rows):
        if not rows:return "\u2014"
        return f'{(date(e["date"])-date(rows[0]["date"])).total_seconds()/86400:.1f} g\u00fcn \u00b7 son 14 g\u00fcnde {sum((date(e["date"])-date(x["date"])).days<14 for x in rows)} ma\u00e7'
    top=f'<a href="../index.html?day={day(e["date"])}" class="back">\u2190 Ma\u00e7lara d\u00f6n</a><section class="hero"><p>{esc(e["code"])} \u00b7 {esc(LEAGUES.get(e["code"],e["league_name"] or ""))} \u00b7 {esc(e["season"])} \u00b7 {esc(time_str(e["date"]))}</p><div class="scoreline"><div>{esc(e["home"])}</div><div class="score">{esc(score(e))}<small>{esc(STATUS.get(e["status"],e["status"]))} {esc(e["minute"] if e["minute"] is not None and e["status"]=="live" else "")}</small></div><div>{esc(e["away"])}</div></div>{dual_pick(s,e,True)}<p class="muted">\u0130Y: {fmt(e.get("hh"))} \u2013 {fmt(e.get("ah"))} {("\u00b7 Uzatma: "+meta_score(e)) if meta_score(e) else ""} {("\u00b7 Penalt\u0131lar: "+fmt(e["meta"]["penalty_shootout"])) if e.get("meta",{}).get("penalty_shootout") else ""}</p></section><nav class="tabs"><a href="#comparison">Kar\u015f\u0131la\u015ft\u0131rma</a><a href="#odds">Oranlar</a><a href="#lineups">Kadrolar</a><a href="#stats">\u0130statistik</a><a href="#prediction">Model</a></nav>'
    comp=comparison(season_rows["home"],season_rows["away"],e)
    comp+="<h3>Ayr\u0131nt\u0131l\u0131 sezon ortalamalar\u0131 \u00b7 veri bulunan ma\u00e7lar</h3>"+season_stat_table(s,season_rows["home"],season_rows["away"],e)
    if ranks is None:
        ranks = {tid: rank_calc(all_rows,e,tid) for tid in (e["home_id"],e["away_id"])}
    comp+=table(["Ev sahibi","Ma\u00e7 \u00f6ncesi durum","Deplasman"],[[esc(ranks[e["home_id"]]),"Hesaplanan s\u0131ralama*",esc(ranks[e["away_id"]])],[esc(rest(ha)),"Dinlenme / fikst\u00fcr yo\u011funlu\u011fu",esc(rest(aa))]])
    comp+='<p class="muted">* Puan, averaj ve at\u0131lan gole g\u00f6re oynanm\u0131\u015f ma\u00e7lardan hesaplan\u0131r; ceza puan\u0131 ve \u00f6zel lig e\u015fitlik kurallar\u0131 dahil de\u011fildir. Kupa organizasyonlar\u0131nda bu hesap resm\u00ee grup s\u0131ras\u0131 de\u011fildir.</p>'
    out=top+'<div id="comparison">'+panel("Sezon kar\u015f\u0131la\u015ft\u0131rmas\u0131",comp,"Yaln\u0131zca kar\u015f\u0131la\u015fmadan \u00f6nceki, ayn\u0131 sezon ve organizasyondaki biten ma\u00e7lar.")+'</div>'
    out+=panel("Son be\u015f ma\u00e7",f'<div class="two"><div><h3>{esc(e["home"])} \u00b7 Genel son 5</h3>{draw_form(ha,e["home_id"])}</div><div><h3>{esc(e["away"])} \u00b7 Genel son 5</h3>{draw_form(aa,e["away_id"])}</div><div><h3>{esc(e["home"])} \u00b7 Evinde son 5</h3>{draw_form(hv,e["home_id"])}</div><div><h3>{esc(e["away"])} \u00b7 Deplasmanda son 5</h3>{draw_form(av,e["away_id"])}</div></div><p class="muted">En yeni ma\u00e7 solda. G: galibiyet \u00b7 B: beraberlik \u00b7 M: ma\u011flubiyet. Genel form t\u00fcm eri\u015filen organizasyonlar\u0131 kapsar; eksik tarih\u00e7e varsa daha az ma\u00e7 g\u00f6r\u00fcn\u00fcr.</p>')
    out+=panel("Son 10 ma\u00e7",f'<div class="two"><div><h3>{esc(e["home"])}</h3>{match_rows(ha[:10],e["home_id"])}</div><div><h3>{esc(e["away"])}</h3>{match_rows(aa[:10],e["away_id"])}</div></div>'+form_stats(det))
    out+=panel("Aralar\u0131ndaki ma\u00e7lar",h2h_html(det,team_rows["home"]+team_rows["away"],e),"Eri\u015filen t\u00fcm \u00f6nceki kar\u015f\u0131la\u015fmalar")
    th=timing(season_rows["home"],e["home_id"],s);ta=timing(season_rows["away"],e["away_id"],s)
    out+=panel("Gol dakikalar\u0131",table(["Ev sahibi AG / YG","Dakika","Deplasman AG / YG"],[[f"{th[1][i]} / {th[2][i]}",f"{i*15+1}\u2013{(i+1)*15}",f"{ta[1][i]} / {ta[2][i]}"] for i in range(6)])+f'<p class="muted">Olay verisi eri\u015filen ma\u00e7 say\u0131s\u0131: {th[0]} / {ta[0]}. Veri yoksa s\u0131f\u0131r ger\u00e7ek ortalama de\u011fildir.</p>' if th[0] or ta[0] else muted("Gol dakikalar\u0131 i\u00e7in yeterli olay verisi hen\u00fcz toplanmad\u0131."))
    out+=panel("G\u00fcncel lig s\u0131ralamas\u0131",standings_html(s,e),"G\u00fcncelleme an\u0131ndaki sa\u011flay\u0131c\u0131 tablosu; ge\u00e7mi\u015f ma\u00e7\u0131n \u00f6ncesini temsil etmez.")
    ref=e.get("meta",{}).get("referee"); rid=e.get("meta",{}).get("referee_id") or (ref.get("id") if isinstance(ref,dict) else None)
    out+=panel("Kritik ma\u00e7 bilgileri",generic_data(e.get("meta"))+(f'<h3>Hakem istatistikleri</h3>'+generic_data(s.get("referees",{}).get(str(rid))) if rid else "")+('<h3>Kaynak ma\u00e7 \u00f6nizlemesi</h3>'+generic_data(det["metadata"]) if det.get("metadata") else ""))
    out+='<div id="lineups">'+panel("Kadrolar \u00b7 sakat ve cezal\u0131lar",lineups_html(det,s,e,season_rows))+'</div>'
    out+='<div id="odds">'+google_panel(s,e)+panel("T\u00fcm eri\u015filebilen oranlar ve de\u011fi\u015fimleri",odds_html(e,p,odds,public_pick(s,e),own_pick(s,e)))+'</div>'
    out+='<div id="stats">'+panel("Ma\u00e7 i\u00e7i veriler",current_stats(det))+'</div>'
    if det.get("incidents"):out+=panel("Ma\u00e7 olaylar\u0131",generic_data(det["incidents"]))
    out+='<div id="prediction">'+panel("Ana Model",official_html(s,e,p))+panel("Dixon\u2013Coles",independent_html(s,e))+panel("HYB \u00b7 Deneysel",hybrid_panel(s,e))+panel("Ana Model \u00b7 Di\u011fer olas\u0131l\u0131klar",predictions_html(e,p,odds))+'</div>'
    return out
def carry_matches(by_day,target,ref):
    # Only include the previous Istanbul date during the four-hour FM15 window.
    if target!=ref.astimezone(TZ).date().isoformat():return []
    previous=(ref.astimezone(TZ).date()-timedelta(days=1)).isoformat()
    return [e for e in by_day.get(previous,()) if e.get("status") in ("live","upcoming")
            and ref-timedelta(hours=4)<=date(e["date"])<=ref]

def listing(s,config,events,days,target,root,carry=()):
    by=defaultdict(list)
    for e in events:
        if day(e["date"])==target: by[e["code"]].append(e)
    known={e["id"] for e in events}
    extra=set()
    for e in carry:
        if e["id"] not in known and e.get("status") in ("live","upcoming") and day(e["date"])!=target:
            by[e["code"]].append(e)
            extra.add(e["id"])
            known.add(e["id"])
    title={r[0]:LEAGUES.get(r[0],r[1]+" \u00b7 "+r[3]) for r in config["leagues"]}
    side='<aside class="league-list"><h2>Ligler <span>'+str(len(title))+'</span></h2><button class="league active" data-league="all">T\u00fcm ligler <b>'+str(sum(len(x) for x in by.values()))+'</b></button>'+''.join(f'<button class="league" data-league="{esc(c)}"><span>{esc(n)}</span><b>{len(by[c])}</b></button>' for c,n in title.items())+'</aside>'
    options=''.join(f'<option value="{root}dates/{d}.html" {"selected" if d==target else ""}>{esc(d)}</option>' for d in days)
    tabs='<div class="datebar"><button id="prev-day" aria-label="\u00d6nceki g\u00fcn">\u2039</button><select id="date-picker" aria-label="Ma\u00e7 tarihi">'+options+'</select><button id="next-day" aria-label="Sonraki g\u00fcn">\u203a</button><a href="'+root+'index.html">Bug\u00fcn</a></div>'
    body=f'<div class="workspace">{side}<div class="board"><div class="board-header"><div><h1>Ma\u00e7lar</h1><p>{esc(target)} \u00b7 {sum(len(x) for x in by.values())} kar\u015f\u0131la\u015fma</p></div>{tabs}</div><div class="filters"><button class="state active" data-state="all">T\u00fcm\u00fc</button><button class="state" data-state="live">Canl\u0131</button><button class="state" data-state="upcoming">Ba\u015flamad\u0131</button><button class="state" data-state="finished">Bitenler</button><input id="search" placeholder="Tak\u0131m ara" aria-label="Tak\u0131m ara"></div><div class="board-key"><span>Kar\u015f\u0131la\u015fma</span><span>1</span><span>X</span><span>2</span><span>Model tahminleri</span></div>'
    for code,n in title.items():
        rr=sorted(by[code],key=lambda e:e["date"])
        if not rr:continue
        body+=f'<section class="league-group" data-group="{esc(code)}"><h2><span class="league-code">{esc(code)}</span>{esc(n)} <small>{len(rr)} ma\u00e7</small></h2>'
        for e in rr:
            p=s["picks"].get(e["id"]); odds=s["odds"].get(e["id"],{})
            board=board_prices(e,odds)
            if e["status"]=="upcoming":
                if date(e["date"])<=now():board={}
                else:
                    g=next(((t,v) for t,v in google_history(s,e) if all(k in v for k in "HDA")),None)
                    if g:
                        native=snapshot(odds,date(e["date"]),mode="pre")
                        if all((date(native.get("FT|1x2||"+k,{}).get("at")) or date(e["date"])-timedelta(days=1)).timestamp()*1000<=g[0] for k in "HDA"):board=g[1]
            prices=[board.get(k) for k in "HDA"]
            official=public_pick(s,e); own=own_pick(s,e)
            odds_cells=''.join(f'<span class="odd {"chosen" if official and official["key"]==market_code("FT","1x2","",k) else "secondary-chosen" if own and own["key"]==market_code("FT","1x2","",k) else ""}">{fmt(v)}</span>' for k,v in zip(("H","D","A"),prices))
            carry_label='<small style="display:block">D&#252;nden devam</small>' if e["id"] in extra else ""
            body+=f'<a class="match-row" data-carry="{int(e["id"] in extra)}" data-kick="{int(date(e["date"]).timestamp()*1000)}" data-state="{esc(e["status"])}" data-search="{esc(e["home"]+" "+e["away"])}" href="{root}matches/{e["id"]}.html"><span class="fixture"><span class="kick {"live" if e["status"]=="live" else ""}">{esc(STATUS.get(e["status"],"")) if e["status"]!="upcoming" else esc(clock(e))}{(" "+str(e["minute"])+"\u2032") if e["status"]=="live" and e["minute"] is not None else ""}</span><span class="teams">{carry_label}<b>{esc(e["home"])}</b><b>{esc(e["away"])}</b></span><strong class="row-score">{esc(score(e))}</strong></span>{odds_cells}<div class="row-pick">{dual_pick(s,e)}</div></a>'
        body+='</section>'
    body+='<div id="empty" class="empty" '+("hidden" if by else "")+'>Bu filtrede ma\u00e7 yok.</div></div></div>'
    return body
def performance(s,events):
    # Only independently observed pre-kickoff records are used for prospective evaluation.
    cohorts={"bsd":[],"fm":[],"archive":[]}; agreed=[];different=[]; categories=defaultdict(list)
    for e in events:
        if not finished(e):continue
        a=public_pick(s,e);p=current(s,e);b=(p or {}).get("main")
        if a:
            key="bsd" if a.get("kind")=="observed" else "archive"
            v=grade(e,a,a.get("kind") in ("observed","page_archive"))
            if v in ("win","loss"):cohorts[key].append((e,a,v))
        if b and p.get("kind")=="observed":
            v=grade(e,b)
            if v in ("win","loss"):cohorts["fm"].append((e,b,v))
            for g,x in p.get("selections",{}).items():
                v2=grade(e,x)
                if v2 in ("win","loss"):categories[g].append((e,x,v2))
        if a and a.get("kind")=="observed" and b and p and p.get("kind")=="observed":
            av=grade(e,a); bv=grade(e,b)
            if av in ("win","loss") and bv in ("win","loss"):
                (agreed if a["key"]==b["key"] else different).append((av,bv))
    def summary(rows):
        n=len(rows);w=sum(v=="win" for _,_,v in rows)
        return n,w,n-w,(w/n*100 if n else None)
    def metrics(rows):
        n,w,l,rate=summary(rows)
        return f'<div class="metrics"><div><small>De\u011ferlendirilen</small><strong>{n}</strong></div><div><small>Do\u011fru</small><strong class="good">{w}</strong></div><div><small>Yanl\u0131\u015f</small><strong class="bad">{l}</strong></div><div><small>\u0130sabet</small><strong>{fmt(rate)+"%" if rate is not None else "\u2014"}</strong></div></div>'
    out='<h1>Model performans\u0131</h1><p class="muted">Yaln\u0131zca ma\u00e7 \u00f6ncesi kaydedilmi\u015f se\u00e7imler ana performans hesab\u0131na girer. Biten ma\u00e7 say\u0131s\u0131 '+str(sum(finished(e) for e in events))+'; tahmin/sonu\u00e7 verisi bulunmayanlar hesaba kat\u0131lmaz. Hen\u00fcz ge\u00e7mi\u015fe d\u00f6n\u00fck test yap\u0131lmad\u0131.</p>'
    for kind,name in [("bsd","Ana Model \u00b7 Ma\u00e7 \u00f6ncesinde kaydedilen se\u00e7im"),("fm","Dixon\u2013Coles \u00b7 Ma\u00e7 \u00f6ncesinde kaydedilen temel se\u00e7im"),("archive","Ana Model \u00b7 Sonradan g\u00f6r\u00fclen ar\u015fiv (ayr\u0131; ma\u00e7 \u00f6ncesi ba\u015far\u0131 \u00f6l\u00e7\u00fcm\u00fcne dahil de\u011fildir)")]:
        rows=cohorts[kind]
        out+=panel(name,metrics(rows))
        for title,fn in [("Lig ve sezon",lambda e,x:e["season"]+" \u00b7 "+e["code"]),("G\u00fcnl\u00fck",lambda e,x:day(e["date"])),("Haftal\u0131k",lambda e,x:date(e["date"]).astimezone(TZ).strftime("%G-W%V")),("Ayl\u0131k",lambda e,x:day(e["date"])[:7]),("Se\u00e7enek t\u00fcr\u00fc",lambda e,x:market_period(x["key"].split("|")[0])+" \u00b7 "+{"ou":"Alt/\u00dcst","1x2":"Ma\u00e7 sonucu","dc":"\u00c7ifte \u015fans","btts":"Kar\u015f\u0131l\u0131kl\u0131 gol","teamh":"Ev sahibi gol\u00fc","teama":"Deplasman gol\u00fc","resultou":"Ma\u00e7 sonucu ve gol","resultbtts":"Ma\u00e7 sonucu ve kar\u015f\u0131l\u0131kl\u0131 gol","htft":"\u0130lk yar\u0131 / ma\u00e7 sonucu","score":"Do\u011fru skor"}.get(x["key"].split("|")[1],"Di\u011fer"))]:
            groups=defaultdict(list)
            for e,x,v in rows:groups[fn(e,x)].append((e,x,v))
            out+=f'<details class="panel"><summary>{esc(title)}</summary>'+table(["Grup","Tahmin","Do\u011fru","Yanl\u0131\u015f","\u0130sabet"],[[esc(k),str(n),str(w),str(l),fmt(r)+"%" if r is not None else "\u2014"] for k,rr in sorted(groups.items(),reverse=True) for n,w,l,r in [summary(rr)]])+'</details>'
    out+=panel("Dixon\u2013Coles se\u00e7enek gruplar\u0131",table(["Kategori","Tahmin","Do\u011fru","Yanl\u0131\u015f","\u0130sabet"],[[esc(GROUPS.get(g,g)),str(n),str(w),str(l),fmt(r)+"%" if r is not None else "\u2014"] for g,rr in categories.items() for n,w,l,r in [summary(rr)]]))
    out+=panel("Modellerin kar\u015f\u0131la\u015ft\u0131rmas\u0131",table(["Kar\u015f\u0131la\u015ft\u0131rma","Ortak ma\u00e7lar","Ana Model do\u011fru","Dixon\u2013Coles do\u011fru","\u0130kisi de do\u011fru"],[[name,str(len(rr)),str(sum(a=="win" for a,b in rr)),str(sum(b=="win" for a,b in rr)),str(sum(a==b=="win" for a,b in rr))] for name,rr in [("Ayn\u0131 se\u00e7im",agreed),("Farkl\u0131 se\u00e7im",different)]]))
    return out
def coverage(s,config,events):
    rr=[]
    for c,country,_,title,_ in config["leagues"]:
        ms=[e for e in events if e["code"]==c and e["season"]==config["seasons"][0]]; fin=[e for e in ms if finished(e)]
        p=sum(e["id"] in s["picks"] for e in ms); o=sum(bool(s["odds"].get(e["id"])) for e in ms)
        stats=sum(bool(s["details"].get(e["id"],{}).get("stats",{}).get("stats")) for e in fin)
        rr.append([esc(c),esc(LEAGUES.get(c,country+" \u00b7 "+title)),esc(s["leagues"].get(c,"E\u015fle\u015fmedi")),str(len(ms)),str(len(fin)),str(p),str(o),str(stats),str(sum(e["id"] in s.get("official_calls",{}) for e in ms)),str(sum(e["id"] in s.get("own_picks",{}) for e in ms))])
    notes=s.get("mapping_errors",[])+s.get("errors",[])
    return '<h1>Veri kapsam\u0131</h1><p class="muted">Ger\u00e7ek al\u0131nan kay\u0131tlar, sa\u011flay\u0131c\u0131da teorik olarak bulunan verilerden farkl\u0131 olabilir. \u0130lk g\u00fcnlerde ayr\u0131nt\u0131 ve oran kapsam\u0131 kademeli artar.</p>'+panel("2026/27 veri envanteri",table(["Kod","Organizasyon","Kaynak ID","Ma\u00e7","Biten","Kaynak tahmini","Oran","\u0130statistikli biten","Ana Model","Dixon\u2013Coles"],rr))+panel("G\u00fcncelleme durumu",f'<p>Son \u00e7al\u0131\u015fma: {esc(time_str(s.get("synced")))}</p><p>Bug\u00fcnk\u00fc yerel API kullan\u0131m sayac\u0131: {esc(s.get("quota",{}).get("used"))}</p><details><summary>Teknik kay\u0131tlar</summary><p>{esc(s.get("public_calls_status","Kaynak tahmin sayfas\u0131 hen\u00fcz kontrol edilmedi."))}</p>'+("".join(f'<p class="muted">{esc(n)}</p>' for n in notes[-30:]) if notes else '<p>Son \u00e7al\u0131\u015fmada kaydedilmi\u015f hata yok.</p>')+'</details>')
def prior_ranks(events):
    """Apply scores only after all matches at the same kickoff have been ranked."""
    from itertools import groupby
    leagues = defaultdict(list)
    for pos, e in enumerate(events):
        leagues[e["code"], e["season"]].append((date(e["date"]), pos, e))
    ranks = {}
    for schedule in leagues.values():
        records = defaultdict(lambda: [0, 0, 0, 0])
        first = {}
        for _, group in groupby(sorted(schedule), key=lambda item: item[0]):
            batch = list(group)
            # Stable ties follow input order, including out-of-order imports.
            order = sorted(records, key=lambda k: (*records[k][:3], -first[k]), reverse=True)
            table = {k: f"{n}. \u00b7 {records[k][0]} puan ({records[k][3]} ma\u00e7)"
                     for n, k in enumerate(order, 1)}
            for _, pos, e in batch:
                teams = (e["home_id"], e["away_id"])
                ranks[e["id"]] = {k: table.get(k, "\u2014") for k in teams}
                if finished(e):
                    for side, tid in enumerate(teams):
                        first[tid] = min(first.get(tid, 2*pos+side), 2*pos+side)
                        result, gf, ga = side_result(e, tid)
                        row = records[tid]
                        row[0] += {"G": 3, "B": 1}.get(result, 0)
                        row[1] += gf-ga
                        row[2] += gf
                        row[3] += 1
    return ranks


def digest(value):
    # Preserve dictionary order because the UI prints some mappings in order.
    return sha256(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


class FinishedPages:
    """Disposable public HTML fragments. Never store provider responses or state."""
    def __init__(self, folder, state, teams):
        self.folder = Path(folder)
        self.hits = 0
        self.version = digest([(p.name, sha256(p.read_bytes()).hexdigest())
                               for p in sorted(Path(__file__).parent.glob("*.py"))])
        self.team = {tid: digest([state["teams"].get(tid),
                     [(e, state["details"].get(e["id"])) for e in rows]])
                     for tid, rows in teams.items()}
        self.tables = {k: digest(v) for k, v in state["standings"].items()}

    def get(self, s, e, ranks, generate):
        eid = e["id"]
        meta = e.get("meta", {})
        ref = meta.get("referee")
        rid = meta.get("referee_id") or (ref.get("id") if isinstance(ref, dict) else None)
        key = digest([self.version, google_history(s,e), e, ranks, self.team[e["home_id"]], self.team[e["away_id"]],
                      self.tables.get(e["code"]+":"+e["season"]), s.get("referees", {}).get(str(rid)),
                      [s.get(k, {}).get(eid) for k in ("odds", "picks", "official_calls",
                                                       "own_picks", "forecast_archive", "hyb_archive")]]).encode()
        path = self.folder / digest(eid)
        try:
            data = path.read_bytes()
            if data[:64] == key and data[64:96] == sha256(data[96:]).digest():
                body = data[96:].decode()
                self.hits += 1
                return body
        except (OSError, UnicodeError):
            pass
        body = generate()
        payload = body.encode()
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            path.write_bytes(key + sha256(payload).digest() + payload)
        except OSError:
            pass
        return body


def fixture_feed(events, synced, generated, demo=False):
    """Public schedule for the read-only consumer. kick is Unix milliseconds."""
    from forecast_archive import instant
    source = instant(synced)
    ref = source if demo and source else generated
    end = ref + timedelta(hours=48)
    rows = {}
    conflicts = set()
    for e in events:
        status = e.get("status")
        if status not in ("upcoming", "live"):
            continue
        eid = str(e.get("id", ""))
        if not eid.isascii() or not eid.isdecimal() or eid.startswith("0"):
            continue
        kickoff = instant(e.get("date"))
        if kickoff is None:
            continue
        if status == "upcoming":
            if not ref - timedelta(hours=4) <= kickoff <= end:
                continue
        elif not ref - timedelta(hours=4) <= kickoff <= ref + timedelta(minutes=5):
            continue
        item = dict(id=eid, code=e["code"], status=status, kick=int(kickoff.timestamp()*1000))
        if eid in rows and rows[eid] != item:
            conflicts.add(eid)
        rows[eid] = item
    fixtures = sorted((v for k,v in rows.items() if k not in conflicts),
                      key=lambda v:(v["kick"], v["id"]))
    return dict(schema=1, demo=bool(demo), generated_at=generated.astimezone(timezone.utc).isoformat(),
                source_synced_at=source.astimezone(timezone.utc).isoformat() if source else None,
                count=len(fixtures), fixtures=fixtures)


def build(s,config,dest,demo=False,cache_dir=None):
    dest=Path(dest);dest.mkdir(exist_ok=True,parents=True)
    for sub in ("dates","matches"):
        p=dest/sub
        if p.exists():shutil.rmtree(p)
        p.mkdir()
    shutil.copytree(Path(__file__).parent/"assets",dest/"assets",dirs_exist_ok=True)
    (dest/".nojekyll").touch()
    active_codes={row[0] for row in config["leagues"]}
    events=[e for e in s["matches"].values() if e.get("code") in active_codes and e.get("season") and day(e.get("date"))]
    generated=now()
    feed=fixture_feed(events,s.get("synced"),generated,demo)
    (dest/"fixtures.json").write_text(json.dumps(feed,separators=(",",":")),encoding="utf-8")
    today=generated.astimezone(TZ).date().isoformat()
    by_day, by_team = defaultdict(list), defaultdict(list)
    for e in events:
        by_day[day(e["date"])].append(e)
        for tid in {e["home_id"], e["away_id"]}:
            by_team[tid].append(e)
    ranks = prior_ranks(events)
    cache = FinishedPages(cache_dir,s,by_team) if cache_dir else None
    days=sorted(set(by_day)|{today})
    demo_today=s.get("demo_day",today) if demo else today
    if demo_today not in days: days.append(demo_today);days.sort()
    kw={"updated":s.get("synced"),"demo":demo}
    (dest/"index.html").write_text(page("Ma\u00e7lar",listing(s,config,by_day[demo_today],days,demo_today,"./",carry_matches(by_day,demo_today,generated) if not demo else ()),**kw),encoding="utf-8")
    for d in days:
        (dest/"dates"/(d+".html")).write_text(page("Ma\u00e7lar \u00b7 "+d,listing(s,config,by_day[d],days,d,"../",carry_matches(by_day,d,generated) if not demo else ()),root="../",**kw),encoding="utf-8")
    for e in events:
        rank = ranks[e["id"]]
        def generate():
            return detail_page(s,e,events,by_team,rank)
        body = cache.get(s,e,rank,generate) if cache and finished(e) else generate()
        (dest/"matches"/(e["id"]+".html")).write_text(page(e["home"]+" \u2013 "+e["away"],body,root="../",**kw),encoding="utf-8")
    if cache:
        print(f"HTML cache hits {cache.hits}/{sum(finished(e) for e in events)}")
    (dest/"second.html").write_text(page("2. Yar\u0131",second_half_page(s,events),active="second",**kw),encoding="utf-8")
    (dest/"performance.html").write_text(page("Model performans\u0131",performance(s,events),active="performance",**kw),encoding="utf-8")
    (dest/"coverage.html").write_text(page("Veri kapsam\u0131",coverage(s,config,events),active="coverage",**kw),encoding="utf-8")
