"""Read BSD's *publicly displayed* strongest call, not reconstructed API guesses.
Only public pages, modest fixed polling, robots check, no token/cookies/bypass.
The listing shows the strongest call + count; the other calls are not exposed here.
"""
import re, urllib.request, urllib.error, urllib.parse, urllib.robotparser, time
from html.parser import HTMLParser
from core import date,now,norm
from odds_snapshot import snapshot
from markets import candidate,code,attach_quotes

BASE="https://sports.bzzoiro.com"
START=BASE+"/predictions/?date=week"
UA="FutbolMerkezi/2.0 (BSD public forecast display)"
class CallPage(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.anchor=None;self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag=="a":
            if self.anchor is not None:self.links.append(self.anchor)
            a=dict(attrs);self.anchor=[a.get("href",""),[]]
    def handle_data(self,data):
        if self.anchor is not None:self.anchor[1].append(data)
    def handle_endtag(self,tag):
        if tag=="a" and self.anchor is not None:self.links.append(self.anchor);self.anchor=None

def decoded(href,text,event):
    """Match only documented/public labels and exact event link ID. Unknown labels fail closed."""
    confidence=re.search(r"(?<!\d)([89]\d|100)(?:[.,]\d+)?\s*%\s*(?:confidence|sure)\b",text,re.I)
    if not confidence:return None
    pct=float(re.search(r"[\d]+(?:[.,]\d+)?",confidence.group(0)).group(0).replace(",","."))
    if not 80<=pct<=100:return None
    lead=text[:confidence.start()]
    extra=re.search(r"\+\s*(\d+)\s+more",lead,re.I)
    extra_n=int(extra.group(1)) if extra else 0
    lead=re.sub(r"[\u00b7\u2022]?\s*\+\s*\d+\s+more\b.*","",lead,flags=re.I).strip()
    lead=re.sub(r"[\u2713\u2714\u2717\u2715\u00d7\s]+$","",lead)
    key=None
    x=re.search(r"\b(Over|Under)\s+(\d+(?:\.\d+)?)\s+goals\s*$",lead,re.I)
    if x:
        l=float(x.group(2))
        if l in (.5,1.5,2.5,3.5,4.5):
            key=code("FT","ou",str(l),"O" if x.group(1).lower()=="over" else "U")
    if not key:
        x=re.search(r"\bto win or draw\s*$",lead,re.I)
        if x:
            before=norm(lead[:x.start()])
            # Full team name suffix, not fuzzy names or matching on unconnected words.
            h=norm(event.get("home"));a=norm(event.get("away"))
            clues=[(h,"HD"),(a,"DA")]
            found=[(n,o) for n,o in clues if n and before.endswith(n)]
            if len(found)==1:key=code("FT","dc","",found[0][1])
    if not key:
        x=re.search(r"\bto win\s*$",lead,re.I)
        if x:
            before=norm(lead[:x.start()])
            found=[o for n,o in [(norm(event.get("home")),"H"),(norm(event.get("away")),"A")] if n and before.endswith(n)]
            if len(found)==1:key=code("FT","1x2","",found[0])
    if not key:
        if re.search(r"\bboth teams to score(?:\s*[-\u2013:]\s*(?:yes|no))?\s*$",lead,re.I):
            key=code("FT","btts","","N" if re.search(r"\bno\s*$",lead,re.I) else "Y")
        elif re.search(r"\bboth teams (?:not to score|won't score)\s*$",lead,re.I):key=code("FT","btts","","N")
    if not key:return None
    item=candidate(key,pct)
    item.update({"additional_count":extra_n,"source":"public_page","source_url":urllib.parse.urljoin(BASE,href)})
    return item

def parse_page(html,events,url=START):
    p=CallPage();p.feed(html);calls={}; next_url=None; rows=0; unknown=0
    for href,parts in p.links:
        text=" ".join(" ".join(parts).split())
        link=urllib.parse.urlparse(urllib.parse.urljoin(url,href))
        if link.hostname!="sports.bzzoiro.com" or link.scheme!="https":continue
        if link.path.rstrip("/")=="/predictions" and re.match(r"^Next\b",text,re.I):
            next_url=link.geturl()
        m=re.fullmatch(r"/matches/(\d+)/?",link.path)
        if not m or not re.search(r"%\s*(?:confidence|sure)\b",text,re.I):continue
        rows+=1
        eid=m.group(1)
        if eid not in events:continue
        c=decoded(href,text,events[eid])
        if c:
            c["listing_url"]=url
            calls[eid]=c
        else:unknown+=1
    return calls,next_url,rows,unknown

def fetch(url,limit=4_000_000):
    req=urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"text/html,text/plain"})
    with urllib.request.urlopen(req,timeout=18) as res:
        final=urllib.parse.urlparse(res.geturl())
        if final.hostname!="sports.bzzoiro.com" or final.scheme!="https":raise ValueError("BSD sayfa y\u00f6nlendirmesi reddedildi.")
        raw=res.read(limit+1)
        if len(raw)>limit:raise ValueError("BSD sayfa boyut s\u0131n\u0131r\u0131.")
        return raw.decode(res.headers.get_content_charset() or "utf-8",errors="replace")

def update_public(state):
    """At most one weekly-list refresh/hour, up to 5 pages. Stop on 403/429/network errors."""
    t=now();last=date(state.get("public_calls_checked"))
    if last and (t-last).total_seconds()<3600:return
    state["public_calls_checked"]=t.isoformat()
    dest=state.setdefault("official_calls",{})
    try:
        # If robots.txt exists, honor it; ambiguous access/error other than 404 => do not crawl.
        robots=urllib.robotparser.RobotFileParser()
        try:
            robots.parse(fetch(BASE+"/robots.txt",150_000).splitlines())
            allowed=lambda u:robots.can_fetch(UA,u) and robots.can_fetch("*",u)
        except urllib.error.HTTPError as ex:
            if ex.code not in (404,410):raise
            allowed=lambda u:True
        url=START;visited=set();all_calls={};rows=unknown=0
        for _ in range(5):
            if not url or url in visited:break
            parsed=urllib.parse.urlparse(url)
            if parsed.hostname!="sports.bzzoiro.com" or parsed.path.rstrip("/")!="/predictions" or not allowed(url):
                raise ValueError("BSD public tahmin sayfas\u0131n\u0131n robot kural\u0131/ba\u011flant\u0131s\u0131 izin vermiyor.")
            visited.add(url)
            time.sleep(1)
            page=fetch(url)
            items,nxt,n,un= parse_page(page,state["matches"],url)
            rows+=n;unknown+=un;all_calls.update(items);url=nxt
        if rows==0 and "we only call" not in page.lower():
            raise ValueError("BSD public sayfa bi\u00e7imi beklenenden farkl\u0131.")
        observed=now()
        for eid,item in all_calls.items():
            e=state["matches"][eid];kick=date(e["date"]);old=dest.get(eid)
            if not kick:continue
            if old and old.get("kind")=="observed" and (observed>=kick or e["status"]!="upcoming"):continue
            item["kind"]="observed" if observed<kick and e["status"]=="upcoming" else "page_archive"
            item["observed"]=observed.isoformat()
            if item["kind"]=="observed":
                attach_quotes([item],{},verified=snapshot(state.get("odds",{}).get(eid,{}),kick,observed))
                if old and old.get("key")==item["key"] and item.get("price") is None:
                    for k in ("price","price_at","market_prob"):
                        if old.get(k) is not None:item[k]=old[k]
            dest[eid]=item
        state["public_calls_status"]=f"BSD halka a\u00e7\u0131k sayfa: {len(visited)} sayfa, {rows} yay\u0131mlanm\u0131\u015f sat\u0131r; se\u00e7ilen liglerde {len(all_calls)} e\u015fle\u015fme, {unknown} tan\u0131nmayan sat\u0131r."
        print(state["public_calls_status"])
    except (urllib.error.HTTPError,urllib.error.URLError,TimeoutError,ValueError) as e:
        # Never try to circumvent a denial or substitute an unverified API reconstruction.
        state["public_calls_status"]=f"BSD halka a\u00e7\u0131k se\u00e7imler \u015fu anda do\u011frulanamad\u0131 ({type(e).__name__}). \u00d6nceki kay\u0131tlar korunuyor."
        print(state["public_calls_status"])
