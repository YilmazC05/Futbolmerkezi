"""Presentation helpers. Do not invent player identity, starting XI or missing statistics."""
import html, re
from collections import Counter
from core import date, first, integer, number, norm, finished

FIELDS = {
"home":"Ev sahibi","away":"Deplasman","draw":"Beraberlik","name":"Ad","short_name":"K\u0131sa ad","team":"Tak\u0131m","team_name":"Tak\u0131m","player":"Oyuncu","player_name":"Oyuncu","position":"Mevki","specific_position":"As\u0131l mevki","formation":"Dizili\u015f","players":"Futbolcular","starting_xi":"\u0130lk 11","starting":"\u0130lk 11","starters":"\u0130lk 11","substitutes":"Yedekler","unavailable_players":"Eksikler","availability":"Durum","injury_type":"Sakatl\u0131k nedeni","injury_expected_return":"Beklenen d\u00f6n\u00fc\u015f","captain":"Kaptan","shirt_number":"Forma numaras\u0131","number":"Forma numaras\u0131","confidence":"G\u00fcven","ai_score":"Tahmin puan\u0131","venue":"Stadyum","city":"\u015eehir","country":"\u00dclke","capacity":"Kapasite","referee":"Hakem","referee_id":"Hakem kimli\u011fi","home_coach":"Ev sahibi teknik direkt\u00f6r\u00fc","away_coach":"Deplasman teknik direkt\u00f6r\u00fc","coach":"Teknik direkt\u00f6r","weather":"Hava durumu","temperature":"S\u0131cakl\u0131k","temperature_c":"S\u0131cakl\u0131k (\u00b0C)","wind_speed":"R\u00fczg\u00e2r h\u0131z\u0131","humidity":"Nem","pitch_condition":"Zemin durumu","attendance":"Seyirci say\u0131s\u0131","neutral_ground":"Tarafs\u0131z saha","is_derby":"Derbi","travel_distance":"Seyahat mesafesi","group_name":"Grup","round_name":"Tur","stage":"A\u015fama","round":"Hafta / tur","extra_time_score":"Uzatma skoru","penalty_shootout":"Penalt\u0131lar","preview":"Ma\u00e7 \u00f6nizlemesi","ai_preview":"Yapay zek\u00e2 \u00f6nizlemesi","match_preview":"Ma\u00e7 \u00f6nizlemesi","fun_facts":"\u0130lgi \u00e7ekici bilgiler","facts":"Bilgiler","key_facts":"Kritik bilgiler","status":"Durum","type":"T\u00fcr","minute":"Dakika","period_second":"Periyot saniyesi","is_home":"Ev sahibi mi?","period":"Periyot","time":"Zaman","date":"Tarih","updated_at":"G\u00fcncelleme zaman\u0131","description":"A\u00e7\u0131klama","reason":"Neden","text":"Metin","score":"Skor","goals":"Gol","assists":"Asist","matches":"Ma\u00e7","minutes":"Dakika","starts":"\u0130lk 11","appearances":"Ma\u00e7","average":"Ortalama","total":"Toplam","avg_rating":"Ortalama puan","rating":"Oyuncu puan\u0131","played":"Oynanan ma\u00e7","won":"Galibiyet","drawn":"Beraberlik","lost":"Ma\u011flubiyet","points":"Puan","goals_for":"At\u0131lan gol","goals_against":"Yenilen gol","total_shots":"Toplam \u015fut","shots":"\u015eut","shots_on_target":"\u0130sabetli \u015fut","shots_off_target":"\u0130sabetsiz \u015fut","blocked_shots":"Engellenen \u015fut","possession":"Topa sahip olma","ball_possession":"Topa sahip olma","corners":"Korner","corner_kicks":"Korner","yellow_cards":"Sar\u0131 kart","red_cards":"K\u0131rm\u0131z\u0131 kart","yellow_red_cards":"\u0130kinci sar\u0131 kart","fouls":"Faul","offsides":"Ofsayt","big_chances":"Net gol f\u0131rsat\u0131","big_chances_missed":"Ka\u00e7\u0131r\u0131lan net f\u0131rsat","passes":"Pas","accurate_passes":"\u0130sabetli pas","pass_accuracy":"Pas isabeti","key_passes":"Kilit pas","tackles":"Top kapma","interceptions":"Pas aras\u0131","clearances":"Uzakla\u015ft\u0131rma","saves":"Kurtar\u0131\u015f","goalkeeper_saves":"Kaleci kurtar\u0131\u015f\u0131","dribbles":"\u00c7al\u0131m","successful_dribbles":"Ba\u015far\u0131l\u0131 \u00e7al\u0131m","duels_won":"Kazan\u0131lan ikili m\u00fccadele","duels":"\u0130kili m\u00fccadele","crosses":"Orta","accurate_crosses":"\u0130sabetli orta","long_balls":"Uzun pas","accurate_long_balls":"\u0130sabetli uzun pas","throw_ins":"Ta\u00e7","free_kicks":"Serbest vuru\u015f","goal_kicks":"Aut at\u0131\u015f\u0131","xg":"Gol beklentisi (xG)","xga":"Rakibin gol beklentisi (xGA)","xa":"Asist beklentisi (xA)","expected_goals":"Gol beklentisi (xG)","expected_goals_against":"Rakibin gol beklentisi (xGA)","expected_assists":"Asist beklentisi (xA)","prob_yes":"Var olas\u0131l\u0131\u011f\u0131 (%)","prob_no":"Yok olas\u0131l\u0131\u011f\u0131 (%)","prob_home":"Ev sahibi olas\u0131l\u0131\u011f\u0131 (%)","prob_draw":"Beraberlik olas\u0131l\u0131\u011f\u0131 (%)","prob_away":"Deplasman olas\u0131l\u0131\u011f\u0131 (%)","most_likely":"En olas\u0131 skor","probability":"Olas\u0131l\u0131k","prob":"Olas\u0131l\u0131k","actual":"\u00d6l\u00e7\u00fclen de\u011fer","estimated":"Tahmini","value":"De\u011fer","player_in":"Giren oyuncu","player_out":"\u00c7\u0131kan oyuncu","assist":"Asist","comment":"A\u00e7\u0131klama","matches_played":"Oynanan ma\u00e7","penalties":"Penalt\u0131","penalty_won":"Kazan\u0131lan penalt\u0131","penalty_miss":"Ka\u00e7\u0131r\u0131lan penalt\u0131","penalty_save":"Kurtar\u0131lan penalt\u0131","penalty_conceded":"Neden olunan penalt\u0131","penalty_faced":"Kar\u015f\u0131la\u015f\u0131lan penalt\u0131","prob_over":"\u00dcst olas\u0131l\u0131\u011f\u0131","prob_under":"Alt olas\u0131l\u0131\u011f\u0131","points_per_match":"Ma\u00e7 ba\u015f\u0131na puan","first_half":"\u0130lk yar\u0131","second_half":"\u0130kinci yar\u0131","total_matches":"Toplam ma\u00e7","home_wins":"Ev sahibi galibiyetleri","away_wins":"Deplasman galibiyetleri","avg_total_goals":"Ortalama toplam gol","manager":"Teknik direkt\u00f6r","stadium":"Stadyum"}
VALUES={"home":"Ev sahibi","away":"Deplasman","draw":"Beraberlik","confirmed":"Kesinle\u015fti","predicted":"Tahmini","unavailable":"Veri yok","upcoming":"Ba\u015flamad\u0131","live":"Canl\u0131","finished":"Bitti","cancelled":"\u0130ptal","postponed":"Ertelendi","available":"Eksik olarak listelenmiyor","injured":"Sakat","doubtful":"\u015e\u00fcpheli","suspended":"Cezal\u0131","goal":"Gol","card":"Kart","substitution":"Oyuncu de\u011fi\u015fikli\u011fi","period":"Periyot","injuryTime":"Uzatma dakikas\u0131","varDecision":"VAR karar\u0131","penalty_missed":"Ka\u00e7an penalt\u0131","yellow":"Sar\u0131 kart","red":"K\u0131rm\u0131z\u0131 kart","own_goal":"Kendi kalesine gol","penalty":"Penalt\u0131","blocked":"Engellendi","saved":"Kurtar\u0131ld\u0131","missed":"\u0130sabetsiz","on_target":"\u0130sabetli","off_target":"\u0130sabetsiz","FT":"Tam ma\u00e7","HT":"\u0130lk yar\u0131","SH":"\u0130kinci yar\u0131","1H":"\u0130lk yar\u0131","2H":"\u0130kinci yar\u0131","first_half":"\u0130lk yar\u0131","second_half":"\u0130kinci yar\u0131","regular_season":"Normal sezon","group_stage":"Grup a\u015famas\u0131","league_phase":"Lig a\u015famas\u0131","knockout":"Eleme a\u015famas\u0131","quarterfinal":"\u00c7eyrek final","semifinal":"Yar\u0131 final","final":"Final","clear":"A\u00e7\u0131k","cloudy":"Bulutlu","rain":"Ya\u011fmur","snow":"Kar","overcast":"Kapal\u0131","Knee Injury":"Diz sakatl\u0131\u011f\u0131","Hamstring Injury":"Arka adale sakatl\u0131\u011f\u0131","Muscle Injury":"Kas sakatl\u0131\u011f\u0131","Ankle Injury":"Ayak bile\u011fi sakatl\u0131\u011f\u0131","Illness":"Hastal\u0131k","Injury":"Sakatl\u0131k","Suspended":"Cezal\u0131","over":"\u00dcst","under":"Alt","yes":"Var","no":"Yok","win":"Galibiyet","loss":"Ma\u011flubiyet"}
POS={"G":"Kaleci","GK":"Kaleci","D":"Defans","DF":"Defans","CB":"Stoper","LB":"Sol bek","RB":"Sa\u011f bek","LWB":"Sol kanat bek","RWB":"Sa\u011f kanat bek","M":"Orta saha","MF":"Orta saha","DM":"\u00d6n libero","CDM":"\u00d6n libero","CM":"Merkez orta saha","AM":"Ofansif orta saha","CAM":"Ofansif orta saha","LM":"Sol orta saha","RM":"Sa\u011f orta saha","F":"Forvet","FW":"Forvet","ST":"Santrfor","CF":"Santrfor","LW":"Sol kanat","RW":"Sa\u011f kanat","Goalkeeper":"Kaleci","Defender":"Defans","Midfielder":"Orta saha","Forward":"Forvet"}
MARKET_NAMES={"1x2":"Ma\u00e7 sonucu","match_result":"Ma\u00e7 sonucu","double_chance":"\u00c7ifte \u015fans","draw_no_bet":"Beraberlikte iade","btts":"Kar\u015f\u0131l\u0131kl\u0131 gol","both_teams_to_score":"Kar\u015f\u0131l\u0131kl\u0131 gol","over_under":"Toplam gol","total_goals":"Toplam gol","asian_handicap":"Asya handikap\u0131","european_handicap":"Avrupa handikap\u0131","total_corners":"Toplam korner","corners_1x2":"Korner sonucu","corner_handicap":"Korner handikap\u0131","total_cards":"Toplam kart","total_yellow_cards":"Toplam sar\u0131 kart","total_red_cards":"Toplam k\u0131rm\u0131z\u0131 kart","red_card":"K\u0131rm\u0131z\u0131 kart","clean_sheet":"Gol yememe","win_to_nil":"Gol yemeden kazanma","correct_score":"Do\u011fru skor","exact_score":"Do\u011fru skor","half_time_full_time":"\u0130lk yar\u0131 / ma\u00e7 sonucu","ht_ft":"\u0130lk yar\u0131 / ma\u00e7 sonucu","first_team_to_score":"\u0130lk gol\u00fc atan tak\u0131m","team_total_goals":"Tak\u0131m toplam gol\u00fc","result_and_btts":"Ma\u00e7 sonucu ve kar\u015f\u0131l\u0131kl\u0131 gol","result_and_total":"Ma\u00e7 sonucu ve toplam gol"}
LEAGUES={"A1":"Avusturya Bundesliga","B1":"Bel\u00e7ika 1. Ligi","D1":"Almanya Bundesliga","D2":"Almanya 2. Bundesliga","E0":"\u0130ngiltere Premier Lig","E1":"\u0130ngiltere 2. Ligi (Championship)","E2":"\u0130ngiltere 3. Ligi (League One)","F1":"Fransa 1. Ligi","F2":"Fransa 2. Ligi","G1":"Yunanistan S\u00fcper Ligi","I1":"\u0130talya Serie A","I2":"\u0130talya Serie B","N1":"Hollanda 1. Ligi","P1":"Portekiz 1. Ligi","SC0":"\u0130sko\u00e7ya Premiership","SC1":"\u0130sko\u00e7ya 2. Ligi","SP1":"\u0130spanya La Liga","SP2":"\u0130spanya 2. Ligi","SW1":"\u0130svi\u00e7re S\u00fcper Ligi","T1":"T\u00fcrkiye S\u00fcper Lig","T2":"T\u00fcrkiye 1. Lig","UCL":"UEFA \u015eampiyonlar Ligi","UEL":"UEFA Avrupa Ligi","UECL":"UEFA Konferans Ligi"}
def field(k):
    k=str(k)
    if k in FIELDS:return FIELDS[k]
    m=re.fullmatch(r"prob_(over|under)_(\d+)",k)
    if m:return f"{int(m[2])/10:g} {'\u00dcst' if m[1]=='over' else 'Alt'} olas\u0131l\u0131\u011f\u0131 (%)"
    if k.lower() in FIELDS:return FIELDS[k.lower()]
    if re.fullmatch(r"[a-zA-Z0-9_]+",k):return "Di\u011fer kaynak alan\u0131"
    return k
def value(v):return VALUES.get(v,v) if isinstance(v,str) else v
def market_label(code,display=None):
    k=str(code or "").lower().replace("-","_")
    if k in MARKET_NAMES:return MARKET_NAMES[k]
    m=re.fullmatch(r"(?:over_under|total_goals)_(\d+)",k)
    if m:return f"{int(m[1])/10:g} Alt/\u00dcst"
    for pattern,n in (("home","Ev sahibi"),("away","Deplasman")):
        if pattern in k and ("total" in k or "over_under" in k):return n+" tak\u0131m gol\u00fc"
    if display:
        known={"match result":"Ma\u00e7 sonucu","match winner":"Ma\u00e7 sonucu","both teams to score":"Kar\u015f\u0131l\u0131kl\u0131 gol","total goals":"Toplam gol","double chance":"\u00c7ifte \u015fans","asian handicap":"Asya handikap\u0131","correct score":"Do\u011fru skor","total corners":"Toplam korner"}
        if str(display).lower() in known:return known[str(display).lower()]
    return "Di\u011fer oran t\u00fcr\u00fc"
def outcome_label(v):
    x=str(v or "")
    y={"home":"1","h":"1","draw":"X","d":"X","away":"2","a":"2","over":"\u00dcst","under":"Alt","yes":"Var","no":"Yok","home_draw":"1X","home_away":"12","draw_away":"X2","home_or_draw":"1X","home_or_away":"12","draw_or_away":"X2","true":"Var","false":"Yok","odd":"Tek","even":"\u00c7ift","none":"Yok"}
    return y.get(x.lower(),x if re.fullmatch(r"[0-9Xx+ .:/-]+",x) else VALUES.get(x,"Di\u011fer se\u00e7enek"))
def market_period(v):
    k=norm(v);return {"ft":"Tam ma\u00e7","fulltime":"Tam ma\u00e7","match":"Tam ma\u00e7","0":"Tam ma\u00e7","all":"Tam ma\u00e7","regular":"Tam ma\u00e7","1h":"\u0130lk yar\u0131","ht":"\u0130lk yar\u0131","firsthalf":"\u0130lk yar\u0131","1":"\u0130lk yar\u0131","2h":"\u0130kinci yar\u0131","sh":"\u0130kinci yar\u0131","secondhalf":"\u0130kinci yar\u0131","2":"\u0130kinci yar\u0131"}.get(k,"Di\u011fer periyot")
def esc(v):return html.escape(str(v if v is not None else "\u2014"),quote=True)
def player_id(p):
    if not isinstance(p,dict):return ""
    a=p.get("player")
    return str(first(p,"player_id","id") if p.get("player_id") is not None else a.get("id","") if isinstance(a,dict) and a.get("id") is not None else p.get("id","") or "")
def player_name(p):
    if not isinstance(p,dict):return str(p or "")
    a=p.get("player")
    return str(first(p,"player_name","name","short_name") or (first(a,"name","short_name") if isinstance(a,dict) else a) or "Oyuncu ad\u0131 yok")
def player_pos(p):
    a=p.get("player") if isinstance(p.get("player"),dict) else {}
    return str(first(p,"specific_position","position","pos") or first(a,"specific_position","position") or "")
def player_number(p):
    a=p.get("player") if isinstance(p.get("player"),dict) else {}
    return first(p,"shirt_number","jersey_number","number") or first(a,"shirt_number","jersey_number","number")
def side_lineup(line,side):
    raw=line.get("lineups") if isinstance(line,dict) else None
    if isinstance(raw,dict):return raw.get(side) or raw.get(side+"_team") or {}
    return {}
def records(x):
    if isinstance(x,list):return [r for r in x if isinstance(r,dict)]
    if isinstance(x,dict):
        for k in ("results","players","data","player_stats","stats","rows"):
            if isinstance(x.get(k),list):return records(x[k])
    return []
def lineup_players(side):
    if isinstance(side,list):return records(side),[]
    if not isinstance(side,dict):return [],[]
    firsts=[]
    for k in ("starting","starting_xi","startingXI","startXI","starters","starting_lineup","first_eleven","starting_eleven","starting_11","first11","players","lineup"):
        if isinstance(side.get(k),list):
            firsts=records(side[k]);break
    bench=[]
    for k in ("substitutes","bench","substitute_players","reserves"):
        if isinstance(side.get(k),list):
            bench=records(side[k]);break
    tagged=[p for p in firsts if p.get("substitute") is True or p.get("is_substitute") is True or p.get("starter") is False or p.get("is_starter") is False]
    if tagged:
        firsts=[p for p in firsts if p not in tagged]
        if not bench:bench=tagged
    return firsts,bench
def position_group(p):
    k=player_pos(p).upper()
    if k in ("G","GK","GOALKEEPER"):return "G"
    if k in ("D","DF","CB","LB","RB","LWB","RWB","DEFENDER","DEFENCE","DEFENSE"):return "D"
    if k in ("M","MF","DM","CDM","CM","AM","CAM","LM","RM","MIDFIELDER"):return "M"
    if k in ("F","FW","ST","CF","LW","RW","FORWARD","ATTACKER"):return "F"
    return None
def pitch_rows(players,formation):
    # Formation rows are illustrative and keep the provider order, not measured coordinates.
    if len(players)!=11:return []
    groups={g:[p for p in players if position_group(p)==g] for g in ("G","D","M","F")}
    if len(groups["G"])!=1 or sum(map(len,groups.values()))!=11:return []
    nums=[int(x) for x in str(formation or "").split("-") if x.isdigit()]
    if nums and sum(nums)==10 and len(nums)>=2 and nums[0]==len(groups["D"]) and all(0<x<=5 for x in nums):
        ordered=groups["D"]+groups["M"]+groups["F"];rows=[groups["G"]];i=0
        for n in nums:rows.append(ordered[i:i+n]);i+=n
        return rows
    return [groups[g] for g in ("G","D","M","F") if groups[g]]
def normalize_player_stats(raw):
    result={}
    for p in records(raw):
        pid=player_id(p)
        if not pid:continue
        values={**p}
        for k in ("stats","totals","statistics","season_stats"):
            if isinstance(p.get(k),dict):values.update(p[k])
        vals={}
        for key,aliases in {"matches":("matches","matches_played","appearances"),"starts":("starts","matches_started","starting_matches","lineups","starting_xi"),"goals":("goals","goals_scored"),"assists":("assists","goal_assists"),"minutes":("minutes","minutes_played")}.items():
            v=number(first(values,*aliases))
            if v is not None and 0<=v<=100000:vals[key]=int(v)
        if vals:result[pid]=vals
    return result
def starts_before(s,e,side,prior):
    wanted=e[side+"_id"]; count=Counter(); covered=0
    for m in prior:
        if not finished(m) or not date(m["date"]) or date(m["date"])>=date(e["date"]):continue
        d=s.get("details",{}).get(m["id"],{}).get("lineups") or {}
        if d.get("lineup_status")!="confirmed":continue
        ms="home" if m["home_id"]==wanted else "away";ps,_=lineup_players(side_lineup(d,ms))
        ids={player_id(p) for p in ps if player_id(p)}
        if len(ps)==11 and len(ids)==11:
            covered+=1;count.update(ids)
    return count,covered
def snapshot_for(s,e,side):
    snap=(s.get("details",{}).get(e["id"],{}).get("player_season") or {}).get(side,{})
    stamp=date(snap.get("asof"));kick=date(e["date"])
    if not stamp or not kick or stamp>=kick or snap.get("season")!=e.get("season") or snap.get("code")!=e.get("code"):return {}
    return snap
def missing_for(line,s,e,side):
    raw=line.get("unavailable_players")
    rows=[]
    if isinstance(raw,dict):rows+=records(raw.get(side) or raw.get(side+"_team"))
    elif isinstance(raw,list):
        rows += [p for p in records(raw) if str(p.get("side") or "")==side or str(p.get("team_id") or (p.get("team") or {}).get("id","") if isinstance(p.get("team"),dict) else p.get("team_id") or "")==str(e[side+"_id"]) or (p.get("is_home") is not None and bool(p["is_home"])==(side=="home"))]
    if e["status"]=="upcoming":
        rows+=records(s.get("teams",{}).get(e[side+"_id"],{}).get("missing"))
    out={}
    for p in rows:
        key=player_id(p) or player_name(p)
        out.setdefault(key,p)
    return list(out.values())
def lineup_html(s,e,det,season_rows,time_str):
    line=det.get("lineups") or {};status={"confirmed":"Kesinle\u015fmi\u015f kadro","predicted":"Bzzoiro tahmini kadrosu","unavailable":"Kadro yay\u0131mlanmad\u0131"}.get(line.get("lineup_status"),"Kadro hen\u00fcz al\u0131nmad\u0131")
    out=f'<p class="lineup-status">{esc(status)} \u00b7 {esc(time_str(line.get("updated_at")))}</p><p class="muted">Dizili\u015fler temsili saha yerle\u015fimidir; \u00f6l\u00e7\u00fclm\u00fc\u015f konum de\u011fildir. \u0130lk 11, gol ve asist verileri ayn\u0131 sezon ve organizasyondaki ma\u00e7 \u00f6ncesi kay\u0131tlard\u0131r. Bilinmeyen de\u011ferler bo\u015f g\u00f6sterilir.</p>'
    rendered=[]
    for side in ("home","away"):
        data=side_lineup(line,side); ps,bench=lineup_players(data); formation=data.get("formation") if isinstance(data,dict) else None
        snap=snapshot_for(s,e,side); sums=snap.get("players",{}); count,covered=starts_before(s,e,side,season_rows.get(side,[])); total=len(season_rows.get(side,[]))
        def metrics(p):
            pid=player_id(p); a=sums.get(pid,{}) if pid else {}
            n=a.get("starts")
            if n is not None:starts=str(n)
            elif covered and pid:starts=f"{count.get(pid,0)} / {covered} kadro" + ("" if covered==total else " (k\u0131smi)")
            else:starts="\u2014"
            g=a.get("goals");b=a.get("assists")
            impact=str(g+b) if g is not None and b is not None else "\u2014"
            return starts,g if g is not None else "\u2014",b if b is not None else "\u2014",impact
        def player_table(title,rows,miss=False):
            if not rows:return f'<h4>{esc(title)}</h4><p class="muted">Veri hen\u00fcz yok.</p>'
            parts=[]
            for p in rows:
                a,g,b,impact=metrics(p);pos=POS.get(player_pos(p),POS.get(player_pos(p).upper(),"Mevki yok"))
                status=""
                if miss:
                    raw_status=str(p.get("availability") or p.get("status") or p.get("reason") or "")
                    st=value(raw_status);st=st if st!=raw_status else "Eksik"
                    injury=p.get("injury_type")
                    cause=value(injury)
                    status=f'<span class="player-missing">{esc(st)}</span>'+ (f'<small>{esc(cause if cause!=injury else "Sakatl\u0131k ayr\u0131nt\u0131s\u0131 kaynakta")}</small>' if injury else "")
                parts.append(f'<tr><td><strong>{esc(player_name(p))}</strong><small>{esc(pos)}</small>{status}</td><td>{esc(a)}</td><td>{esc(g)}</td><td>{esc(b)}</td><td><b>{esc(impact)}</b></td></tr>')
            return f'<h4>{esc(title)}</h4><div class="scroll"><table class="player-table"><thead><tr><th>Oyuncu</th><th>\u0130lk 11*</th><th>Gol</th><th>Asist</th><th>Gol katk\u0131s\u0131</th></tr></thead><tbody>{"".join(parts)}</tbody></table></div>'
        rows=pitch_rows(ps,formation)
        pitch=""
        if rows:
            bands=[]
            for band in rows:
                cards=[]
                for p in band:
                    a,g,b,impact=metrics(p);full=player_name(p);short=full.split()[-1] if full.split() else full
                    cards.append(f'<div class="pitch-player" title="{esc(full)}"><span>{esc(player_number(p) or "\u2022")}</span><b>{esc(short)}</b></div>')
                bands.append('<div class="pitch-row">'+"".join(cards)+'</div>')
            pitch='<div class="formation-pitch '+side+'"><div class="pitch-lines"></div><div class="pitch-bands">'+"".join(bands)+'</div></div>'
        elif ps:pitch='<p class="muted">Tam saha dizili\u015fi do\u011frulanamad\u0131; eri\u015filen oyuncular a\u015fa\u011f\u0131da listeleniyor.</p>'
        else:pitch='<p class="muted">Saha dizili\u015fi i\u00e7in veri yok.</p>'
        hdr=f'<h3>{esc(e[side])} <span class="formation-label">{esc(formation or "")}</span></h3>'
        coverage=f'<p class="muted">\u00d6nceki kesin kadro kapsam\u0131: {covered}/{total} ma\u00e7.'+(f' Oyuncu istatistikleri: {esc(time_str(snap.get("asof")))}.' if snap else ' Ma\u00e7 \u00f6ncesi gol/asist kayd\u0131 hen\u00fcz yok.')+'</p>'
        missing=missing_for(line,s,e,side)
        rendered.append(f'<div class="team-lineup">{hdr}{pitch}{coverage}{player_table("\u0130lk 11",ps)}{player_table("Yedekler",bench)}{player_table("Sakat, cezal\u0131 ve \u015f\u00fcpheli oyuncular",missing,True)}</div>')
    raw_missing=line.get("unavailable_players")
    assigned={player_id(p) or player_name(p) for side in ("home","away") for p in missing_for(line,s,e,side)}
    unassigned=[p for p in records(raw_missing) if (player_id(p) or player_name(p)) not in assigned]
    extra='<h4>Tak\u0131m\u0131 belirlenemeyen kaynak eksikleri</h4><ul class="plain">'+ "".join(f'<li>{esc(player_name(p))}</li>' for p in unassigned)+'</ul>' if unassigned else ""
    return out+'<div class="lineup-grid">'+"".join(rendered)+'</div>'+extra+'<p class="muted">* Sa\u011flay\u0131c\u0131 kesin ilk 11 toplam\u0131 vermiyorsa, do\u011frulanm\u0131\u015f eski kadrolardaki ilk 11 say\u0131s\u0131 ve kapsanan ma\u00e7 say\u0131s\u0131 g\u00f6sterilir. Gol katk\u0131s\u0131 = gol + asist. Bo\u015f liste, eksik oyuncu bulunmad\u0131\u011f\u0131n\u0131 kan\u0131tlamaz.</p>'
