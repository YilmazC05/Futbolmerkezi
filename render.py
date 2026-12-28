"""Static match-centre renderer. Only browser-visible HTML, no API credentials or JSON feed."""
import html, shutil, math
from collections import defaultdict, Counter
from pathlib import Path
from core import *
from markets import grade, normalized_quote, bsd_candidates, GROUPS, title as market_title, code as market_code

MARKETS={"1x2":"Maç sonucu","over_under_05":"0.5 Alt/Üst","over_under_15":"1.5 Alt/Üst","over_under_25":"2.5 Alt/Üst","over_under_35":"3.5 Alt/Üst","over_under_45":"4.5 Alt/Üst","total_goals":"Toplam gol","over_under":"Toplam gol","btts":"Karşılıklı gol","double_chance":"Çifte şans","draw_no_bet":"Beraberlikte iade","asian_handicap":"Asya handikapı","european_handicap":"Avrupa handikapı","total_corners":"Toplam korner","corners_1x2":"Korner sonucu","clean_sheet":"Gol yememe","win_to_nil":"Gol yemeden kazanma","total_red_cards":"Kırmızı kart toplamı","red_card":"Kırmızı kart"}
OUT={"HOME":"1","H":"1","DRAW":"X","D":"X","AWAY":"2","A":"2","over":"Üst","under":"Alt","yes":"Var","no":"Yok"}
STATUS={"upcoming":"Başlamadı","live":"CANLI","finished":"MS","cancelled":"İptal","postponed":"Ertelendi","unresolved":"Sonuç yok"}
STAT={"ball_possession":"Topa sahip olma","total_shots":"Şut","shots_on_target":"İsabetli şut","shots_off_target":"İsabetsiz şut","blocked_shots":"Engellenen şut","xg":"xG","xga":"xGA","expected_goals":"xG","expected_goals_against":"xGA","corner_kicks":"Korner","corners":"Korner","yellow_cards":"Sarı kart","red_cards":"Kırmızı kart","fouls":"Faul","offsides":"Ofsayt","big_chances":"Büyük fırsat","passes":"Pas","accurate_passes":"İsabetli pas","tackles":"Top kapma"}
def esc(v): return html.escape(str(v if v is not None else "—"),quote=True)
def fmt(v,n=2):
    if isinstance(v,bool): return "Evet" if v else "Hayır"
    if isinstance(v,dict):
        if "actual" in v: return fmt(v["actual"],n)+(" (tahmini)" if v.get("estimated") else "")
        if "name" in v: return esc(v["name"])
        return " · ".join(f"{esc(k.replace('_',' '))}: {fmt(x,n)}" for k,x in v.items() if x is not None)
    if isinstance(v,list): return " · ".join(fmt(x,n) for x in v) or "—"
    if isinstance(v,(int,float)): return f"{v:.{n}f}" if isinstance(v,float) else str(v)
    return esc(v)
def time_str(value):
    d=date(value); return d.astimezone(TZ).strftime("%d.%m.%Y %H:%M") if d else "—"
def clock(e):
    d=date(e["date"]); return d.astimezone(TZ).strftime("%H:%M") if d else "—"
def score(e):
    return f"{e['hs']} – {e['as']}" if e.get("hs") is not None and e.get("as") is not None else "–"
def label(r):
    return OUT.get(str(r),str(r))
def muted(msg="Veri henüz yok."): return f'<p class="muted">{esc(msg)}</p>'
def panel(title,body,sub=""):
    return f'<section class="panel"><div class="section-head"><h2>{esc(title)}</h2>{f"<p>{esc(sub)}</p>" if sub else ""}</div>{body}</section>'
def table(headers,rows):
    if not rows:return muted()
    return '<div class="scroll"><table><thead><tr>'+''.join(f'<th>{esc(h)}</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join(f'<td>{x}</td>' for x in r)+'</tr>' for r in rows)+'</tbody></table></div>'
def resultbadge(e,p):
    v=verdict(e,p)
    if not p: return '<span class="pick unknown">Tahmin yok</span>'
    b={"win":"✓ Doğru","loss":"✗ Yanlış","pending":"Bekliyor","unknown":"Doğrulanmadı"}[v]
    return f'<span class="pick {v}">MS {esc(label(p["pick"]))} · {b}</span>'
def pick_grade(e,x,verified=True):
    return grade(e,x,verified)
def selection_badge(e,x,kind="observed"):
    if not x:return '<span class="pick unknown">Seçim yok</span>'
    v=grade(e,x,kind in ("observed","page_archive"))
    names={"win":"✓ Doğru","loss":"✗ Yanlış","pending":"Bekliyor","unknown":"Belirsiz","provisional":"Geçici gerçekleşti"}
    if kind=="page_archive": names={**names,"win":"✓ Arşiv","loss":"✗ Arşiv"}
    return f'<span class="pick {v}">{esc(x["label"])} <span class="pick-status">· {names[v]}</span></span>'
def public_pick(s,e):
    return s.get("official_calls",{}).get(e["id"])
def own_pick(s,e):
    return (s.get("own_picks",{}).get(e["id"]) or {}).get("main")
def dual_pick(s,e,wide=False):
    a=public_pick(s,e); b=own_pick(s,e)
    def line(label,x,kind,main):
        badge=selection_badge(e,x,kind)
        if not x:badge='<span class="pick unknown">'+("Yayımlanmış seçim yok / doğrulanamadı" if main else "Yeterli veri yok / kayıt yok")+'</span>'
        info=f'%{x["prob"]:.1f}'+(f' · {fmt(x.get("price"))}' if x.get("price") is not None else "") if x else ""
        if main and x and x.get("additional_count"):info+=f' · +{x["additional_count"]}'
        return f'<div class="pick-line {"primary" if main else "secondary"}"><span class="pick-label">{esc(label)}</span>{badge}<small>{esc(info)}</small></div>'
    return '<div class="dual-picks'+(" wide" if wide else "")+'">'+line("BSD · Ana",a,(a or {}).get("kind","unknown"),True)+line("FM · İkinci",b,"observed",False)+'</div>'
def official_html(s,e,p):
    x=public_pick(s,e)
    if not x:
        return muted("BSD'nin halka açık tahmin sayfasında bu maç için doğrulanmış bir seçim kaydedilemedi. API olasılıklarından bir seçim uydurulmaz.")+'<p><a class="source-link" href="https://sports.bzzoiro.com/predictions/" target="_blank" rel="noopener noreferrer">BSD yüksek güvenli tahmin sayfası</a></p>'
    kind=x.get("kind")
    desc="Maç öncesinde sitemizce görüldü ve kayıt altına alındı." if kind=="observed" else "Sağlayıcının daha sonra görülen arşiv satırı; bağımsız maç öncesi performansına dahil edilmez."
    method="Bu seçim, BSD'nin kamuya açık yüksek güvenli tahmin listesindeki ilk satırdan alınmıştır. API'nin en yüksek olasılığı olarak yeniden hesaplanmamıştır."
    return f'<div class="model-top">{selection_badge(e,x,kind)}<div><span class="muted">Yayımlanan olasılık</span><strong>%{fmt(x.get("prob"))}</strong></div><div><span class="muted">Yakalanan maç öncesi oran</span><strong>{fmt(x.get("price"))}</strong></div></div><p>{esc(method)}</p><p>{esc(desc)}</p><p>Diğer seçim sayısı: {esc(x.get("additional_count",0))}. Açık listede tek tek gösterilmeyen seçeneklerin isimleri tahmin edilmez.</p><p class="muted">Kayıt: {esc(time_str(x.get("observed")))} · <a class="source-link" href="https://sports.bzzoiro.com/predictions/" target="_blank" rel="noopener noreferrer">BSD tahmin sayfası</a> · <a class="source-link" href="{esc(x.get("source_url"))}" target="_blank" rel="noopener noreferrer">BSD maç sayfası</a></p>'
def independent_html(s,e):
    p=s.get("own_picks",{}).get(e["id"])
    if not p:return muted("Bağımsız model: yeterli örneklem yok, çok erken bir fikstür veya maç öncesi kayıt alınmamış. Maç bittikten sonra yeni tahmin üretilmez.")
    a=p["home_strength"];b=p["away_strength"]
    group_rows=[]
    for group in ("core","totals","halves","combined","score"):
        x=p.get("selections",{}).get(group)
        if x:group_rows.append([esc(GROUPS.get(group,group)),selection_badge(e,x),"%"+fmt(x["prob"]),fmt(x.get("price")),("%"+fmt(x["market_prob"])) if x.get("market_prob") is not None else "—"])
    ranks=table(["Kategori","Seçim","FM olasılık","Maç öncesi oran","Piyasa olasılığı"],group_rows)
    diagnostics=table([e["home"],"Maç öncesi güç hesabı",e["away"]],[[fmt(p["home_goals"]),"Gol beklentisi",fmt(p["away_goals"])],[fmt(a["attack"]),"Hücum katsayısı",fmt(b["attack"])],[fmt(a["defence"]),"Yenilen gol katsayısı (az daha iyi)",fmt(b["defence"])],[fmt(a["power"]),"Göreli güç endeksi",fmt(b["power"])],[fmt(a["n"]),"Örnek maç",fmt(b["n"])],[fmt(a["venue_n"]),"İlgili iç/dış saha maçları",fmt(b["venue_n"])],[fmt(a["xg_n"]),"Ölçülmüş xG bulunan maç",fmt(b["xg_n"])]])
    allgroups=[]
    for group in ("core","totals","halves","combined","score"):
        items=[x for x in p.get("markets",[]) if x.get("group")==group]
        if not items:continue
        allgroups.append(f'<details class="odds-group"><summary>{esc(GROUPS[group])} · {len(items)} olasılık</summary>'+table(["Seçenek","FM olasılık (%)","Maç öncesi oran","Piyasa (%)"],[[esc(x["label"]),fmt(x["prob"]),fmt(x.get("price")),fmt(x.get("market_prob"))] for x in items])+'</details>')
    return f'<p class="muted">Maç öncesi son kayıt: {esc(time_str(p["observed"]))} · {esc(p["version"])} · Lig örneklemi {esc(p["league_n"])} maç · Yarı skoru örneklemi {esc(p["half_n"])} maç.</p>'+ranks+diagnostics+'<h3>Seçimin açıklaması</h3><p>Geçmiş sonuçlardan zaman ağırlıklı hücum ve savunma güçleri elde edildi. İç saha/deplasman ve son beş formu hesaba katıldı. Ölçülen xG bulunan maçlarda skor ve xG birlikte kullanıldı. Lig ortalamasına doğru düzeltme ve Poisson skor dağılımına sabit Dixon–Coles düşük skor düzeltmesi uygulandı. Yarı ve birleşik seçenekler aynı skor dağılımından türetildi. Oranlar yalnızca karşılaştırma için kullanılır; FM olasılık hesabına girmez.</p><p class="muted">Model henüz bağımsız backtest ile kalibre edilmedi. Ana FM seçimi temel marketlerin en yüksek olasılığıdır. Diğer kategoriler ayrı gösterilir.</p>'+''.join(allgroups)
def smallbadge(r):
    return f'<span class="form {r}">{r}</span>'
def meta_score(e): return fmt(e.get("meta",{}).get("extra_time_score")) if e.get("meta",{}).get("extra_time_score") else ""
def page(title,body,root="./",active="matches",updated="",demo=False):
    return f'''<!doctype html><html lang="tr"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{esc(title)} · Futbol Merkezi</title><link rel="stylesheet" href="{root}assets/style.css"></head><body>
<header class="topbar"><a class="brand" href="{root}index.html"><span class="mark">FM</span> Futbol Merkezi</a><nav><a class="{"active" if active=="matches" else ""}" href="{root}index.html">Maçlar</a><a class="{"active" if active=="performance" else ""}" href="{root}performance.html">Model performansı</a><a class="{"active" if active=="coverage" else ""}" href="{root}coverage.html">Veri kapsamı</a></nav><span class="source">BSD · {esc(time_str(updated))}</span></header>
{"<div class='demo'>ÖRNEK VERİ — gerçek maç veya tahmin değildir</div>" if demo else ""}
<main class="shell">{body}</main><footer>Veri ve olasılıklar: <a href="https://sports.bzzoiro.com/" rel="noopener noreferrer">Bzzoiro Sports Data (BSD)</a> · 90 dakika sonucu · Türkiye saati · Yalnızca istatistiksel değerlendirme. Resmî lig verisi değildir. Güncellemeler gecikebilir.</footer><script src="{root}assets/app.js" defer></script></body></html>'''
def predictions_html(e,p,odds):
    if not p: return muted("BSD bu karşılaşma için henüz model tahmini yayımlamadı veya alınamadı.")
    v=p["probs"]; pick=p["pick"]
    bars=''.join(f'<div class="prob"><span>{esc({"H":"Ev sahibi","D":"Beraberlik","A":"Deplasman"}[k])}</span><div class="track"><i style="width:{max(0,min(100,v[k]))}%"></i></div><b>%{v[k]:.1f}</b></div>' for k in ("H","D","A"))
    extra=[]
    goals=p.get("goals") or {}
    if goals: extra.append(("Model gol beklentisi",fmt(goals.get("home"))+" / "+fmt(goals.get("away"))))
    for k,n in (("totals","Alt/üst olasılıkları (%)"),("btts","KG olasılığı (%)"),("corners","Korner olasılıkları (%)"),("dnb","Beraberlikte iade olasılığı (%)"),("score","En olası skor")):
        if p.get(k): extra.append((n,fmt(p[k])))
    kind={"observed":"Maç öncesinde sitemizce kaydedildi","provider_archive":"Sağlayıcının maç öncesi zaman damgalı arşiv kaydı","unverified":"Maç öncesi olduğu doğrulanamadı; başarıya katılmaz"}.get(p.get("kind"),"")
    price=p.get("observed_price")
    if price is None: price=offered_price(odds,pick,finished(e))
    evidence=f'BSD, maç sonucu için {label(pick)} seçeneğine %{v[pick]:.1f} olasılık vermiştir. Diğer sonuçlar yukarıda gösterilmiştir. Bu alan API maç sonucu öngörüsüdür; açık tahmin sayfasındaki asıl BSD seçimi yerine kullanılmaz.'
    return f'<div class="model-top"><span class="pick">API 1X2: {esc(label(pick))} · %{v[pick]:.1f}</span><div><span class="muted">{"Kaydedilmiş maç öncesi" if p.get("observed_price") is not None else "Kapanış" if finished(e) else "Son konsensüs"} oran</span><strong>{fmt(price)}</strong></div></div>{bars}{table(["Model alanı","Değer"],[[esc(k),x] for k,x in extra])}<div class="reason"><h3>Seçimin açıklaması</h3><p>{esc(evidence)}</p><p>Sağlayıcı, geçmiş sonuçlarla kurduğu Dixon–Coles gol modelini, marjı arındırılmış piyasa olasılığıyla birleştiriyor. API maç başına değişken katkısı veya kişisel gerekçe sunmuyor; burada yalnızca açıklanmış model çıktıları yorumlanıyor.</p><small>{esc(kind)} · Model: {esc(p.get("version"))} · BSD güncellemesi: {esc(time_str(p.get("updated")))} · Alınma: {esc(time_str(p.get("observed")))} · Oran kaydı: {esc(time_str(p.get("price_observed_at")))}</small></div>'
def odds_html(e,p,odds,official=None,own=None):
    if not odds:return muted("Bu maç için ücretsiz konsensüs oranları henüz alınmadı / bulunamadı.")
    groups=defaultdict(list)
    for r in odds.values():
        market=r.get("market_name") or MARKETS.get(str(r.get("market")),r.get("market") or "Diğer")
        period=r.get("period") or "Tam maç"
        period={"FT":"Tam maç","full_time":"Tam maç","full-time":"Tam maç","1H":"İlk yarı","2H":"İkinci yarı","first_half":"İlk yarı","second_half":"İkinci yarı"}.get(str(period),str(period))
        scope={"pre-match":"maç öncesi","latest":"son görülen"}.get(r.get("scope"),"")
        groups[(str(market),str(period)+(" · "+scope if scope else ""),str(r.get("line") if r.get("line") is not None else ""))].append(r)
    sections=[]
    for (m,period,line),rows in sorted(groups.items(),key=lambda g:(0 if g[0][0]=="Maç sonucu" else 1,g[0])):
        body=[]
        for r in rows:
            qkey=normalized_quote(r)
            selected=official and qkey==official.get("key")
            secondary=own and qkey==own.get("key")
            row_class="chosen" if selected else "secondary-chosen" if secondary else ""
            price=number(r.get("decimal_odds")); prev=number(r.get("previous_decimal_odds")); opening=number(r.get("opening_decimal_odds"))
            move=(price-prev) if price is not None and prev is not None else None
            delta=f'<span class="{"up" if move>0 else "down" if move<0 else ""}">{move:+.2f}</span>' if move is not None else "—"
            hist=r.get("history",[])
            hist_html=" → ".join(f'<span title="{esc(time_str(x[0]))}">{float(x[1]):.2f}</span>' for x in hist[-8:])
            if not hist_html: hist_html="—"
            body.append([f'<span class="{row_class}">{esc(label(r.get("outcome")))}</span>',fmt(opening),fmt(prev),f'<b class="{row_class}">{fmt(price)}</b>',delta,fmt(r.get("closing_decimal_odds")),fmt(r.get("bookmaker_count")),hist_html])
        sections.append(f'<details class="odds-group" {"open" if m=="Maç sonucu" else ""}><summary>{esc(m)} · {esc(period)} {esc(line)}</summary>{table(["Seçenek","Açılış","Önceki","Son oran","Δ","Kapanış","Şirket","Gözlenen değişimler"],body)}</details>')
    return '<p class="muted">Konsensüs (ücretsiz API). Son oran, başlamış maçta maç içi değerle karışabilir; kapanış sütunu maç öncesi son değerdir. Gözlenen değişimler yalnızca kendi sistemimizin kayıtlarına dayanır.</p>'+''.join(sections)
def draw_form(rows,team):
    rows=rows[:5]
    return '<div class="formstrip">'+''.join(smallbadge(side_result(x,team)[0]) for x in rows)+'</div>'+match_rows(rows,team=team)
def match_rows(rows,team=None):
    if not rows:return muted("Karşılaşma bulunamadı.")
    return table(["Tarih","Ev sahibi","Skor","Deplasman","Sonuç"] if team else ["Tarih","Ev sahibi","Skor","Deplasman"],
       [[esc(time_str(x["date"])),esc(x["home"]),f'<b>{esc(score(x))}</b>',esc(x["away"])]+([smallbadge(side_result(x,team)[0])] if team and side_result(x,team) else (["—"] if team else [])) for x in rows])
def comparison(rows_h,rows_a,e):
    a=averages(rows_h,e["home_id"]); b=averages(rows_a,e["away_id"])
    names=[("n","Maç sayısı"),("gf","Atılan gol / maç"),("ga","Yenilen gol / maç"),("g","Galibiyet"),("b","Beraberlik"),("m","Mağlubiyet"),("o25","2.5 üst (%)"),("btts","KG var (%)"),("clean","Gol yememe (%)"),("ht_gf","İY atılan gol / maç"),("ht_ga","İY yenilen gol / maç"),("sh_gf","2Y atılan gol / maç"),("sh_ga","2Y yenilen gol / maç"),("ht_n","İY skoru bulunan maç")]
    return table([e["home"],"İlgili sezon ve organizasyon",e["away"]],[[fmt(a.get(k)),esc(n),fmt(b.get(k))] for k,n in names])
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
            category=("tahmini" if x.get("estimated") else "ölçülen" if x.get("estimated") is False else "türü belirsiz") if isinstance(x,dict) else "türü belirsiz"
            buckets[k+" ("+category+")"].append(val)
    return buckets
def season_stat_table(s,a,b,e):
    x=season_stats(s,a,e["home_id"]); y=season_stats(s,b,e["away_id"])
    def show(v):
        return f'{sum(v)/len(v):.2f} <small>({len(v)} maç)</small>' if v else "—"
    return table([e["home"],"Sezon · maç başına",e["away"]],[[show(x.get(k,[])),esc(STAT.get(k,k.replace("_"," "))),show(y.get(k,[]))] for k in sorted(set(x)|set(y))])
def rank_calc(rows,e,team):
    records=defaultdict(lambda:[0,0,0,0])
    cutoff=date(e["date"])
    for r in rows:
        if r.get("code")!=e["code"] or r.get("season")!=e["season"] or not finished(r) or not date(r["date"]) or date(r["date"])>=cutoff: continue
        for tid in (r["home_id"],r["away_id"]):
            s,gf,ga=side_result(r,tid)
            n=records[tid]; n[0]+=3 if s=="G" else 1 if s=="B" else 0; n[1]+=gf-ga; n[2]+=gf; n[3]+=1
    order=sorted(records,key=lambda k:records[k][:3],reverse=True)
    return f'{order.index(team)+1}. · {records[team][0]} puan ({records[team][3]} maç)' if team in order else "—"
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
    if not rows:return muted("Güncel resmî tablo alınamadı. Maç öncesi hesaplanan sıralama üstte yer alır.")
    return table(["Sıra","Takım","O","G","B","M","AG","YG","P"],[[fmt(r.get("position")),esc(name(r.get("team") or r.get("team_name"))),fmt(r.get("played")),fmt(r.get("won")),fmt(r.get("drawn")),fmt(r.get("lost")),fmt(first(r,"gf","goals_for")),fmt(first(r,"ga","goals_against")),fmt(first(r,"pts","points"))] for r in rows])
def form_stats(det):
    forms=det.get("forms",{})
    a=forms.get("home:all",{}).get("stats",{}); b=forms.get("away:all",{}).get("stats",{})
    if not a and not b:return muted("Son 10 maç ayrıntılı ortalamaları henüz alınmadı.")
    def desc(o,k):
        obj=o.get(k)
        if isinstance(obj,dict):return f'{fmt(obj.get("average"))} <small>({fmt(obj.get("matches"))} maç)</small>'
        return fmt(obj)
    keys=sorted(set(a)|set(b),key=lambda k:(0 if k in STAT else 1,STAT.get(k,k)))
    output=table(["Ev sahibi","Son 10 maç · ortalama","Deplasman"],[[desc(a,k),esc(STAT.get(k,k.replace("_"," "))),desc(b,k)] for k in keys])
    for side in ("home","away"):
        f=forms.get(side+":"+side,{}).get("stats",{})
        if f:
            output+=f'<h3>{"Ev sahibi / iç saha" if side=="home" else "Deplasman / dış saha"} — son 10 maç</h3>'+table(["İstatistik","Ortalama"],[[esc(STAT.get(k,k.replace("_"," "))),desc(f,k)] for k in sorted(f)])
    return output
def current_stats(det):
    st=det.get("stats") or {}; base=st.get("stats") or {}
    def comp(h,a,title):
        if not h and not a:return ""
        return f'<h3>{esc(title)}</h3>'+table(["Ev sahibi","İstatistik","Deplasman"],[[fmt(h.get(k)),esc(STAT.get(k,k.replace("_"," "))),fmt(a.get(k))] for k in sorted(set(h)|set(a))])
    out=comp(base.get("home",{}),base.get("away",{}),"Maç istatistikleri")
    for half,title in [("first_half","İlk yarı"),("second_half","İkinci yarı")]:
        d=base.get(half) or {};out+=comp(d.get("home",{}),d.get("away",{}),title)
    if st.get("xg_estimated"):out+='<p class="muted">Bazı şut xG değerleri BSD tarafından tahmin edilmiştir.</p>'
    shots=st.get("shotmap") or []
    if shots:
        points=[]
        for x in shots:
            p=x.get("pos") or {}; px=number(p.get("x")); py=number(p.get("y"))
            if px is None or py is None:continue
            points.append(f'<circle cx="{max(0,min(100,px))*6:.1f}" cy="{max(0,min(100,py))*3.6:.1f}" r="{4 if x.get("type")!="goal" else 7}" class="{"home-shot" if x.get("home") else "away-shot"}"><title>{esc(x.get("min"))}. dk · {esc(x.get("type"))} · xG {fmt(x.get("xg"))}</title></circle>')
        out+='<h3>Şut haritası</h3><div class="pitch"><svg viewBox="0 0 600 360" role="img" aria-label="Şut koordinatları"><rect x="1" y="1" width="598" height="358" fill="none" stroke="#70948b"/><path d="M300 0V360 M0 90H100V270H0 M600 90H500V270H600" fill="none" stroke="#70948b"/><circle cx="300" cy="180" r="52" fill="none" stroke="#70948b"/>'+''.join(points)+'</svg></div><p class="muted">Mavi: ev sahibi · turuncu: deplasman · büyük işaret: gol</p>'
    mom=st.get("momentum") or []
    if mom:
        vals=[number(x.get("v")) for x in mom]; maxv=max([abs(v) for v in vals if v is not None]+[1])
        bars=''.join(f'<i title="{esc(x.get("m"))}. dk: {v}" style="height:{abs(v)/maxv*42:.1f}px;{"bottom:50%" if v>=0 else "top:50%"}" class="{"pos" if v>=0 else "neg"}"></i>' for x,v in zip(mom,vals) if v is not None)
        out+='<h3>Maç momentumu</h3><div class="momentum">'+bars+'</div>'
    return out or muted("Maç istatistikleri yok veya henüz başlamadı.")
def generic_data(v, maxdepth=4, depth=0):
    # Safe renderer for response structures with varying layouts; never inject raw markup.
    if v is None or v==[] or v=={}:return muted()
    if depth>=maxdepth:return fmt(v)
    if isinstance(v,list):
        return '<ul class="plain">'+''.join(f'<li>{generic_data(x,maxdepth,depth+1)}</li>' for x in v)+'</ul>'
    if isinstance(v,dict):
        return '<dl class="facts">'+''.join(f'<dt>{esc(k.replace("_"," "))}</dt><dd>{generic_data(x,maxdepth,depth+1)}</dd>' for k,x in v.items() if x is not None and k not in ("id","player_id","team_id","image","image_url"))+'</dl>'
    return fmt(v)
def lineups_html(det,s,e):
    line=det.get("lineups") or {}; status={"confirmed":"Kesin kadro","predicted":"Tahmini kadro (BSD)","unavailable":"Kadro yok"}.get(line.get("lineup_status"),"Kadro henüz alınmadı")
    out=f'<p class="muted">{esc(status)} · {esc(time_str(line.get("updated_at")))}</p>'+generic_data(line.get("lineups"))
    if line.get("unavailable_players"):out+='<h3>Maça özgü eksikler</h3>'+generic_data(line["unavailable_players"])
    if e["status"]=="upcoming":
        for side in ("home","away"):
            c=s["teams"].get(e[side+"_id"],{})
            out+=f'<h3>{esc(e[side])} · Güncel eksikler</h3>'
            if c.get("squad_checked"):out+=f'<p class="muted">Kontrol: {esc(time_str(c["squad_checked"]))}. Liste boşsa kesin sağlık durumu anlamına gelmez.</p>'+generic_data(c.get("missing")) 
            else:out+=muted("Güncel eksik listesi henüz alınmadı.")
    return out
def h2h_html(det,rows,e):
    h=det.get("h2h") or {}; found={}
    for x in rows:
        if set((x["home_id"],x["away_id"]))==set((e["home_id"],e["away_id"])) and finished(x) and date(x["date"]) and date(x["date"])<date(e["date"]):found[x["id"]]=x
    for x in h.get("recent_matches") or []:
        r=project_event({"id":x.get("event_id"),"event_date":x.get("date"),"home_team":x.get("home"),"away_team":x.get("away"),"home_team_id":x.get("home_team_id"),"away_team_id":x.get("away_team_id"),"home_score":x.get("home_score"),"away_score":x.get("away_score"),"status":"finished"})
        if r and finished(r) and date(r["date"]) and date(r["date"])<date(e["date"]):found[r["id"]]=r
    rr=sorted(found.values(),key=lambda r:date(r["date"]),reverse=True)
    record=averages(rr,e["home_id"])
    banner=f'<p>{esc(e["home"])}: {record.get("g",0)}G · {record.get("b",0)}B · {record.get("m",0)}M · <b>{len(rr)} görüntülenen maç</b></p>' if rr else ""
    if h.get("total_matches") is not None:banner+=f'<p class="muted">BSD H2H toplamı: {esc(h["total_matches"])}; yukarıdaki sayım yalnızca bu maçın tarihinden önceki erişilebilen listeyi kapsar.</p>'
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
def detail_page(s,e,all_rows):
    eid=e["id"]; det=s["details"].get(eid,{}); p=s["picks"].get(eid); odds=s["odds"].get(eid,{})
    team_rows={}
    season_rows={}
    for side in ("home","away"):
        tid=e[side+"_id"]; cache=s["teams"].get(tid,{}).get("matches",[])
        # Merge selected schedules with all-competition team fixtures; do not overwrite known league ids.
        rr={r["id"]:r for r in cache}; rr.update({r["id"]:r for r in all_rows if tid in (r["home_id"],r["away_id"])})
        team_rows[side]=list(rr.values()); season_rows[side]=previous(all_rows,e,tid,same_league=True)
    ha=previous(team_rows["home"],e,e["home_id"]); aa=previous(team_rows["away"],e,e["away_id"])
    hv=previous(team_rows["home"],e,e["home_id"],"home"); av=previous(team_rows["away"],e,e["away_id"],"away")
    def rest(rows):
        if not rows:return "—"
        return f'{(date(e["date"])-date(rows[0]["date"])).total_seconds()/86400:.1f} gün · son 14 günde {sum((date(e["date"])-date(x["date"])).days<14 for x in rows)} maç'
    top=f'<a href="../index.html?day={day(e["date"])}" class="back">← Maçlara dön</a><section class="hero"><p>{esc(e["code"])} · {esc(e["league_name"] or "")} · {esc(e["season"])} · {esc(time_str(e["date"]))}</p><div class="scoreline"><div>{esc(e["home"])}</div><div class="score">{esc(score(e))}<small>{esc(STATUS.get(e["status"],e["status"]))} {esc(e["minute"] if e["minute"] is not None and e["status"]=="live" else "")}</small></div><div>{esc(e["away"])}</div></div>{dual_pick(s,e,True)}<p class="muted">İY: {fmt(e.get("hh"))} – {fmt(e.get("ah"))} {("· Uzatma: "+meta_score(e)) if meta_score(e) else ""} {("· Penaltılar: "+fmt(e["meta"]["penalty_shootout"])) if e.get("meta",{}).get("penalty_shootout") else ""}</p></section><nav class="tabs"><a href="#comparison">Karşılaştırma</a><a href="#odds">Oranlar</a><a href="#lineups">Kadrolar</a><a href="#stats">İstatistik</a><a href="#prediction">Model</a></nav>'
    comp=comparison(season_rows["home"],season_rows["away"],e)
    comp+="<h3>Ayrıntılı sezon ortalamaları · veri bulunan maçlar</h3>"+season_stat_table(s,season_rows["home"],season_rows["away"],e)
    comp+=table(["Ev sahibi","Maç öncesi durum","Deplasman"],[[esc(rank_calc(all_rows,e,e["home_id"])),"Hesaplanan sıralama*",esc(rank_calc(all_rows,e,e["away_id"]))],[esc(rest(ha)),"Dinlenme / fikstür yoğunluğu",esc(rest(aa))]])
    comp+='<p class="muted">* Puan, averaj ve atılan gole göre oynanmış maçlardan hesaplanır; ceza puanı ve özel lig eşitlik kuralları dahil değildir. Kupa organizasyonlarında bu hesap resmî grup sırası değildir.</p>'
    out=top+'<div id="comparison">'+panel("Sezon karşılaştırması",comp,"Yalnızca karşılaşmadan önceki, aynı sezon ve organizasyondaki biten maçlar.")+'</div>'
    out+=panel("Son beş maç",f'<div class="two"><div><h3>{esc(e["home"])} · Genel son 5</h3>{draw_form(ha,e["home_id"])}</div><div><h3>{esc(e["away"])} · Genel son 5</h3>{draw_form(aa,e["away_id"])}</div><div><h3>{esc(e["home"])} · Evinde son 5</h3>{draw_form(hv,e["home_id"])}</div><div><h3>{esc(e["away"])} · Deplasmanda son 5</h3>{draw_form(av,e["away_id"])}</div></div><p class="muted">En yeni maç solda. G: galibiyet · B: beraberlik · M: mağlubiyet. Genel form tüm erişilen organizasyonları kapsar; eksik tarihçe varsa daha az maç görünür.</p>')
    out+=panel("Son 10 maç",f'<div class="two"><div><h3>{esc(e["home"])}</h3>{match_rows(ha[:10],e["home_id"])}</div><div><h3>{esc(e["away"])}</h3>{match_rows(aa[:10],e["away_id"])}</div></div>'+form_stats(det))
    out+=panel("Aralarındaki maçlar",h2h_html(det,team_rows["home"]+team_rows["away"],e),"Erişilen tüm önceki karşılaşmalar")
    th=timing(season_rows["home"],e["home_id"],s);ta=timing(season_rows["away"],e["away_id"],s)
    out+=panel("Gol dakikaları",table(["Ev sahibi AG / YG","Dakika","Deplasman AG / YG"],[[f"{th[1][i]} / {th[2][i]}",f"{i*15+1}–{(i+1)*15}",f"{ta[1][i]} / {ta[2][i]}"] for i in range(6)])+f'<p class="muted">Olay verisi erişilen maç sayısı: {th[0]} / {ta[0]}. Veri yoksa sıfır gerçek ortalama değildir.</p>' if th[0] or ta[0] else muted("Gol dakikaları için yeterli olay verisi henüz toplanmadı."))
    out+=panel("Güncel lig sıralaması",standings_html(s,e),"Güncelleme anındaki sağlayıcı tablosu; geçmiş maçın öncesini temsil etmez.")
    ref=e.get("meta",{}).get("referee"); rid=e.get("meta",{}).get("referee_id") or (ref.get("id") if isinstance(ref,dict) else None)
    out+=panel("Kritik maç bilgileri",generic_data(e.get("meta"))+(f'<h3>Hakem istatistikleri</h3>'+generic_data(s.get("referees",{}).get(str(rid))) if rid else "")+('<h3>BSD maç önizlemesi</h3>'+generic_data(det["metadata"]) if det.get("metadata") else ""))
    out+='<div id="lineups">'+panel("Kadrolar · sakat ve cezalılar",lineups_html(det,s,e))+'</div>'
    out+='<div id="odds">'+panel("Tüm erişilebilen oranlar ve değişimleri",odds_html(e,p,odds,public_pick(s,e),own_pick(s,e)))+'</div>'
    out+='<div id="stats">'+panel("Maç içi veriler",current_stats(det))+'</div>'
    if det.get("incidents"):out+=panel("Maç olayları",generic_data(det["incidents"]))
    out+='<div id="prediction">'+panel("Bzzoiro · Asıl seçim",official_html(s,e,p))+panel("Futbol Merkezi · İkinci seçim",independent_html(s,e))+panel("BSD API · Diğer olasılıklar",predictions_html(e,p,odds))+'</div>'
    return out
def listing(s,config,events,days,target,root):
    by=defaultdict(list)
    for e in events:
        if day(e["date"])==target: by[e["code"]].append(e)
    title={r[0]:r[1]+" · "+r[3] for r in config["leagues"]}
    side='<aside class="league-list"><h2>Ligler <span>24</span></h2><button class="league active" data-league="all">Tüm ligler <b>'+str(sum(len(x) for x in by.values()))+'</b></button>'+''.join(f'<button class="league" data-league="{esc(c)}"><span>{esc(n)}</span><b>{len(by[c])}</b></button>' for c,n in title.items())+'</aside>'
    options=''.join(f'<option value="{root}dates/{d}.html" {"selected" if d==target else ""}>{esc(d)}</option>' for d in days)
    tabs='<div class="datebar"><button id="prev-day" aria-label="Önceki gün">‹</button><select id="date-picker" aria-label="Maç tarihi">'+options+'</select><button id="next-day" aria-label="Sonraki gün">›</button><a href="'+root+'index.html">Bugün</a></div>'
    body=f'<div class="workspace">{side}<div class="board"><div class="board-header"><div><h1>Maçlar</h1><p>{esc(target)} · {sum(len(x) for x in by.values())} karşılaşma</p></div>{tabs}</div><div class="filters"><button class="state active" data-state="all">Tümü</button><button class="state" data-state="live">Canlı</button><button class="state" data-state="upcoming">Başlamadı</button><button class="state" data-state="finished">Bitenler</button><input id="search" placeholder="Takım ara" aria-label="Takım ara"></div><div class="board-key"><span>Karşılaşma</span><span>1</span><span>X</span><span>2</span><span>Ana ve ikinci seçim</span></div>'
    for code,n in title.items():
        rr=sorted(by[code],key=lambda e:e["date"])
        if not rr:continue
        body+=f'<section class="league-group" data-group="{esc(code)}"><h2><span class="league-code">{esc(code)}</span>{esc(n)} <small>{len(rr)} maç</small></h2>'
        for e in rr:
            p=s["picks"].get(e["id"]); odds=s["odds"].get(e["id"],{})
            prices=[offered_price(odds,k,finished(e)) for k in ("H","D","A")]
            official=public_pick(s,e); own=own_pick(s,e)
            odds_cells=''.join(f'<span class="odd {"chosen" if official and official["key"]==market_code("FT","1x2","",k) else "secondary-chosen" if own and own["key"]==market_code("FT","1x2","",k) else ""}">{fmt(v)}</span>' for k,v in zip(("H","D","A"),prices))
            body+=f'<a class="match-row" data-state="{esc(e["status"])}" data-search="{esc(e["home"]+" "+e["away"])}" href="{root}matches/{e["id"]}.html"><span class="fixture"><span class="kick {"live" if e["status"]=="live" else ""}">{esc(STATUS.get(e["status"],"")) if e["status"]!="upcoming" else esc(clock(e))}{(" "+str(e["minute"])+"′") if e["status"]=="live" and e["minute"] is not None else ""}</span><span class="teams"><b>{esc(e["home"])}</b><b>{esc(e["away"])}</b></span><strong class="row-score">{esc(score(e))}</strong></span>{odds_cells}<div class="row-pick">{dual_pick(s,e)}</div></a>'
        body+='</section>'
    body+='<div id="empty" class="empty" '+("hidden" if by else "")+'>Bu filtrede maç yok.</div></div></div>'
    return body
def performance(s,events):
    # Only independently observed pre-kickoff records are used for prospective evaluation.
    cohorts={"bsd":[],"fm":[],"archive":[]}; agreed=[];different=[]; categories=defaultdict(list)
    for e in events:
        if not finished(e):continue
        a=public_pick(s,e);p=s.get("own_picks",{}).get(e["id"]);b=(p or {}).get("main")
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
        return f'<div class="metrics"><div><small>Değerlendirilen</small><strong>{n}</strong></div><div><small>Doğru</small><strong class="good">{w}</strong></div><div><small>Yanlış</small><strong class="bad">{l}</strong></div><div><small>İsabet</small><strong>{fmt(rate)+"%" if rate is not None else "—"}</strong></div></div>'
    out='<h1>Model performansı</h1><p class="muted">Yalnızca maç öncesi kaydedilmiş seçimler ana performans hesabına girer. Biten maç sayısı '+str(sum(finished(e) for e in events))+'; tahmin/sonuç verisi bulunmayanlar hesaba katılmaz. Henüz backtest yapılmadı.</p>'
    for kind,name in [("bsd","BSD · Gerçek yayımlanmış ilk seçim (maç öncesi kayıt)"),("fm","Futbol Merkezi · Bağımsız temel seçim"),("archive","BSD · Sonradan görülen arşiv (ayrı; prospektif başarı değildir)")]:
        rows=cohorts[kind]
        out+=panel(name,metrics(rows))
        for title,fn in [("Lig ve sezon",lambda e,x:e["season"]+" · "+e["code"]),("Günlük",lambda e,x:day(e["date"])),("Haftalık",lambda e,x:date(e["date"]).astimezone(TZ).strftime("%G-W%V")),("Aylık",lambda e,x:day(e["date"])[:7]),("Market",lambda e,x:" | ".join(x["key"].split("|")[:3]).strip(" |"))]:
            groups=defaultdict(list)
            for e,x,v in rows:groups[fn(e,x)].append((e,x,v))
            out+=f'<details class="panel"><summary>{esc(title)}</summary>'+table(["Grup","Tahmin","Doğru","Yanlış","İsabet"],[[esc(k),str(n),str(w),str(l),fmt(r)+"%" if r is not None else "—"] for k,rr in sorted(groups.items(),reverse=True) for n,w,l,r in [summary(rr)]])+'</details>'
    out+=panel("FM kategorileri",table(["Kategori","Tahmin","Doğru","Yanlış","İsabet"],[[esc(GROUPS.get(g,g)),str(n),str(w),str(l),fmt(r)+"%" if r is not None else "—"] for g,rr in categories.items() for n,w,l,r in [summary(rr)]]))
    out+=panel("Modellerin karşılaştırması",table(["Karşılaştırma","Ortak maçlar","BSD doğru","FM doğru","İkisi de doğru"],[[name,str(len(rr)),str(sum(a=="win" for a,b in rr)),str(sum(b=="win" for a,b in rr)),str(sum(a==b=="win" for a,b in rr))] for name,rr in [("Aynı seçim",agreed),("Farklı seçim",different)]]))
    return out
def coverage(s,config,events):
    rr=[]
    for c,country,_,title,_ in config["leagues"]:
        ms=[e for e in events if e["code"]==c and e["season"]==config["seasons"][0]]; fin=[e for e in ms if finished(e)]
        p=sum(e["id"] in s["picks"] for e in ms); o=sum(bool(s["odds"].get(e["id"])) for e in ms)
        stats=sum(bool(s["details"].get(e["id"],{}).get("stats",{}).get("stats")) for e in fin)
        rr.append([esc(c),esc(country+" · "+title),esc(s["leagues"].get(c,"Eşleşmedi")),str(len(ms)),str(len(fin)),str(p),str(o),str(stats),str(sum(e["id"] in s.get("official_calls",{}) for e in ms)),str(sum(e["id"] in s.get("own_picks",{}) for e in ms))])
    notes=s.get("mapping_errors",[])+s.get("errors",[])
    return '<h1>Veri kapsamı</h1><p class="muted">Gerçek alınan kayıtlar, sağlayıcıda teorik olarak bulunan verilerden farklı olabilir. İlk günlerde ayrıntı ve oran kapsamı kademeli artar.</p>'+panel("2026/27 veri envanteri",table(["Kod","Organizasyon","BSD ID","Maç","Biten","BSD API","Oran","İstatistikli biten","BSD asıl","FM bağımsız"],rr))+panel("Güncelleme durumu",f'<p>Son çalışma: {esc(time_str(s.get("synced")))}</p><p>Bugünkü yerel API kullanım sayacı: {esc(s.get("quota",{}).get("used"))}</p><p>{esc(s.get("public_calls_status","BSD halka açık sayfa henüz kontrol edilmedi."))}</p>'+("".join(f'<p class="muted">{esc(n)}</p>' for n in notes[-30:]) if notes else '<p>Son çalışmada kaydedilmiş hata yok.</p>'))
def build(s,config,dest,demo=False):
    dest=Path(dest);dest.mkdir(exist_ok=True,parents=True)
    for sub in ("dates","matches"):
        p=dest/sub
        if p.exists():shutil.rmtree(p)
        p.mkdir()
    shutil.copytree(Path(__file__).parent/"assets",dest/"assets",dirs_exist_ok=True)
    (dest/".nojekyll").touch()
    events=[e for e in s["matches"].values() if e.get("code") and e.get("season") and day(e.get("date"))]
    today=now().astimezone(TZ).date().isoformat()
    days=sorted({day(e["date"]) for e in events}|{today})
    demo_today=s.get("demo_day",today) if demo else today
    if demo_today not in days: days.append(demo_today);days.sort()
    kw={"updated":s.get("synced"),"demo":demo}
    (dest/"index.html").write_text(page("Maçlar",listing(s,config,events,days,demo_today,"./"),**kw),encoding="utf-8")
    for d in days:
        (dest/"dates"/(d+".html")).write_text(page("Maçlar · "+d,listing(s,config,events,days,d,"../"),root="../",**kw),encoding="utf-8")
    for e in events:
        (dest/"matches"/(e["id"]+".html")).write_text(page(e["home"]+" – "+e["away"],detail_page(s,e,events),root="../",**kw),encoding="utf-8")
    (dest/"performance.html").write_text(page("Model performansı",performance(s,events),active="performance",**kw),encoding="utf-8")
    (dest/"coverage.html").write_text(page("Veri kapsamı",coverage(s,config,events),active="coverage",**kw),encoding="utf-8")
