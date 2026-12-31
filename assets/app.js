(() => {
  const leagueButtons=[...document.querySelectorAll("[data-league]")];
  const stateButtons=[...document.querySelectorAll(".filters [data-state]")];
  const search=document.getElementById("search"), empty=document.getElementById("empty");
  let league="all", status="all";
  function carryVisible(row,now){
    if(row.dataset.carry!=="1")return true;
    const age=now-Number(row.dataset.kick);
    return row.dataset.state==="live"&&age>=0&&age<=14400000;
  }
  function filter(){
    let count=0,total=0;
    const counts=new Map(),now=Date.now();
    for(const group of document.querySelectorAll("[data-group]")){
      let visible=0,actual=0;
      for(const row of group.querySelectorAll(".match-row")){
        if(!carryVisible(row,now)){row.hidden=true;continue;}
        actual++;
        const pass=(league==="all"||group.dataset.group===league)&&(status==="all"||row.dataset.state===status)&&(!search||row.dataset.search.toLocaleLowerCase("tr").includes(search.value.toLocaleLowerCase("tr")));
        row.hidden=!pass; if(pass){visible++;count++;}
      }
      total+=actual;
      counts.set(group.dataset.group,actual);
      const n=group.querySelector("h2 small");
      if(n)n.textContent=actual+" ma\u00e7";
      group.hidden=visible===0;
    }
    if(empty)empty.hidden=count!==0;
    const desc=document.querySelector(".board-header p");
    if(desc)desc.textContent=desc.textContent.replace(/\d+ kar\u015f\u0131la\u015fma/,total+" kar\u015f\u0131la\u015fma");
    for(const b of leagueButtons){
      const n=b.querySelector("b");
      if(n)n.textContent=b.dataset.league==="all"?total:counts.get(b.dataset.league)||0;
    }
  }
  for(const b of leagueButtons)b.addEventListener("click",()=>{league=b.dataset.league;leagueButtons.forEach(x=>x.classList.toggle("active",x===b));filter();});
  for(const b of stateButtons)b.addEventListener("click",()=>{status=b.dataset.state;stateButtons.forEach(x=>x.classList.toggle("active",x===b));filter();});
  search?.addEventListener("input",filter);
  const picker=document.getElementById("date-picker");
  if(picker){
    const redirect=()=>{location.href=picker.value};
    picker.addEventListener("change",redirect);
    document.getElementById("prev-day")?.addEventListener("click",()=>{if(picker.selectedIndex>0){picker.selectedIndex--;redirect();}});
    document.getElementById("next-day")?.addEventListener("click",()=>{if(picker.selectedIndex<picker.options.length-1){picker.selectedIndex++;redirect();}});
    const d=new URLSearchParams(location.search).get("day");
    if(d&&/^\d{4}-\d{2}-\d{2}$/.test(d)){
      const opt=[...picker.options].find(x=>x.value.endsWith("/"+d+".html"));
      if(opt&&picker.value!==opt.value)location.replace(opt.value);
    }
  }

  // Liste g\u00f6r\u00fcn\u00fcm\u00fc. Ayr\u0131nt\u0131 sayfas\u0131ndaki model a\u00e7\u0131klamalar\u0131n\u0131 koru.
  const style=document.createElement("style");
  style.textContent=`
    .topbar .source{display:block;color:#c6e6e5;font-size:12px}
    @media(max-width:760px){.topbar .source{margin:0;padding:2px 0}}
    .match-row[hidden],.league-group[hidden]{display:none!important}
    .match-row .dual-picks{gap:2px;min-width:0}
    .match-row .pick-line{display:flex;flex-wrap:wrap;align-items:center;gap:1px 4px;padding:2px 3px;min-width:0}
    .match-row .pick-line .pick-label{font-size:10px}
    .match-row .pick-line .pick{padding:1px 2px;font-size:11px;line-height:1.2;min-width:0}
    .match-row .pick-line small{font-size:10px;line-height:1.2}
    .match-row .pick-line small:empty{display:none}
    .match-row .pick-line .pick-status{font-size:10px}
    .match-row .pick.pending .pick-status{display:none}
    .datebar input[type=date]{font:inherit;font-size:14px;background:white;color:#19383e;border:1px solid #cedde0;border-radius:7px;padding:5px;max-width:145px}
  `;
  document.head.append(style);
  for(const line of document.querySelectorAll(".match-row .pick-line")){
    const label=line.querySelector(".pick-label"), badge=line.querySelector(".pick");
    if(!label||!badge)continue;
    const name=label.textContent, desc=badge.textContent;
    label.title=name;
    label.setAttribute("aria-label",name);
    label.textContent=line.classList.contains("primary")?"Ana":line.classList.contains("hybrid")?"HYB*":"DC";
    badge.title=desc;
    badge.setAttribute("aria-label",desc);
    if(!badge.querySelector(".pick-status") && badge.classList.contains("unknown"))badge.textContent="\u2014";
  }
  if(picker){
    const notes=document.createElement("small");
    notes.style.cssText="display:block;margin:5px 0;color:#476168;font-size:11px";
    notes.textContent="DC Dixon\u2013Coles \u00b7 HYB* Deneysel \u00b7 \u2014 Do\u011frulanm\u0131\u015f se\u00e7im yok";
    picker.parentElement.after(notes);
    const dates=new Map([...picker.options].map(o=>[o.text.trim(),o.value]));
    if(dates.size>14){
      const input=document.createElement("input");
      input.type="date";
      if(input.type==="date"){
        const keys=[...dates.keys()].sort();
        input.min=keys[0]; input.max=keys.at(-1);
        input.value=picker.selectedOptions[0].text.trim();
        input.setAttribute("aria-label","Ma\u00e7 tarihi");
        input.onchange=()=>{
          const target=dates.get(input.value);
          if(target)location.href=target;
          else {input.value=picker.selectedOptions[0].text.trim();notes.textContent="Bu tarihte kay\u0131t yok. Oklarla kay\u0131tl\u0131 g\u00fcnlere ge\u00e7ebilirsiniz.";}
        };
        picker.style.display="none";picker.after(input);
      }
    }
  }
  const second=document.querySelector('.topbar nav a.active[href$="second.html"]');
  const source=document.querySelector(".topbar .source");
  // FM15: only public scores, no private credentials in the browser.
  function liveBoard(){
    const idOf=href=>/\/matches\/([0-9]+)\.html$/.exec(new URL(href,location.href).pathname)?.[1];
    const targets=new Map();
    for(const row of document.querySelectorAll("a.match-row")){
      if(!["upcoming","live"].includes(row.dataset.state))continue;
      const id=idOf(row.href);
      if(id)targets.set(id,{row,score:row.querySelector(".row-score"),label:row.querySelector(".kick")});
    }
    const cards=document.getElementById("fm-cards"), candidates=new Map();
    const validGoal=v=>Number.isInteger(v)&&v>=0&&v<100;
    const storeKey="FM15:last:v2";
    const lastScores=new Map();
    function node(tag,text,cls){
      const el=document.createElement(tag);
      if(text!=null)el.textContent=text;
      if(cls)el.className=cls;
      return el;
    }
    if(second&&cards){
      for(const e of JSON.parse(document.getElementById("fm-follow").textContent)){
        candidates.set(e.id,e);
        const x={e};targets.set(e.id,x);
        if(e.initial)x.item={h:e.hs,a:e.as,hh:e.hh,ah:e.ah,m:e.minute,halfNo:2,phase:"LIVE",at:0};
      }
    }
    function pending(key,r){
      const [period,market,line,out]=key.split("|");
      let h=r.h,a=r.a;
      if(period==="SH"){
        if(!validGoal(r.hh)||!validGoal(r.ah)||r.hh>h||r.ah>a)return false;
        h-=r.hh;a-=r.ah;
      }
      if(market==="ou")return h+a<=Number(line);
      if(market==="teamh")return h<=Number(line);
      if(market==="teama")return a<=Number(line);
      if(market==="btts")return !h||!a;
      return (market==="1x2"||market==="dc")&&!out.includes(h>a?"H":a>h?"A":"D");
    }
    const expanded=new Set();
    function redraw(now,failed=false){
      if(!cards)return;
      const list=[];
      for(const [id,e] of candidates){
        const r=targets.get(id).item;
        if(!r||r.phase!=="LIVE"||r.halfNo!==2||now-e.kick>14400000)continue;
        const opts=e.choices.filter(o=>o[0]>=70&&pending(o[3],r));
        if(!opts.length)continue;
        const card=node("section",null,"panel"),head=node("div",null,"section-head"),title=node("h2");
        const a=node("a",e.home+" "+r.h+" \u2013 "+r.a+" "+e.away);
        a.href="matches/"+id+".html";title.append(a);head.append(title);card.append(head);
        let msg=(r.m==null?"2. yar\u0131":r.m+"\u2032")+" \u00b7 "+(validGoal(r.hh)&&validGoal(r.ah)?"\u0130Y "+r.hh+"\u2013"+r.ah:"Devre skoru bekleniyor");
        if(failed||!r.at||now-r.at>480000)msg+=" \u00b7 Teyit bekliyor";
        msg+=r.at?" \u00b7 "+time(r.at):" \u00b7 Son yay\u0131n";
        card.append(node("p",msg));
        if(e.reds.length)card.append(node("p",e.reds.join(" \u00b7 ")+" \u00b7 Son yay\u0131n"));
        const grid=node("div",null,"fm18-grid"),boxes=new Map();
        for(const [prob,name,label,key] of opts){
          if(!boxes.has(key)){
            const box=node("article",null,"fm18-box");
            box.append(node("strong",label));boxes.set(key,box);
          }
          const line=node("div");
          line.append(node("span",name),node("b","%"+prob.toFixed(2)));
          boxes.get(key).append(line);
        }
        const items=[...boxes.values()];
        grid.append(...items.slice(0,4));card.append(grid);
        if(items.length>4){
          const more=node("details",null,"fm18-more"),rest=node("div",null,"fm18-grid");
          rest.append(...items.slice(4));
          more.append(node("summary","Diğer seçenekler ("+(items.length-4)+")"),rest);
          more.open=expanded.has(id);
          more.addEventListener("toggle",()=>{if(more.isConnected)more.open?expanded.add(id):expanded.delete(id);});
          card.append(more);
        }
        list.push([opts[0][0],card]);
      }
      if(list.length)cards.replaceChildren(...list.sort((a,b)=>b[0]-a[0]).map(x=>x[1]));
      else cards.replaceChildren(node("p",failed?"Canl\u0131 skor teyidi bekleniyor.":"Son teyitli skorlarda e\u015fle\u015fen ma\u00e7 yok.","panel"));
    }
    function odds(x,item,now){
      const o=item?.odds, g=o?.groups?.HDA, p=o?.prices;
      const valid=item?.phase==="LIVE"&&now-item.at<=480000&&g&&["explicit","filtered"].includes(g.mode)
        &&Number.isSafeInteger(g.updated)&&g.updated>item.kick&&g.updated<=now+60000&&now-g.updated<=900000
        &&"HDA".split("").every(k=>Number.isFinite(p?.[k])&&p[k]>1);
      const sum=valid?1/p.H+1/p.D+1/p.A:0;
      const show=sum>=0.995&&sum<=1.35;
      const tag=show?(g.mode==="explicit"?"Canl\u0131":"Filtreli, canl\u0131 i\u015fareti yok")+" \u00b7 "+time(g.updated):"Canl\u0131 oran teyitsiz";
      if(x.row){
        x.row.querySelectorAll(".odd").forEach((cell,i)=>{
          cell.textContent=show?p["HDA"[i]].toFixed(2):"\u2014";cell.title=tag;
        });
        x.row.querySelector(".fm-price-time")?.remove();
        if(show){
          const stamp=node("small",tag,"fm-price-time");
          stamp.style.gridColumn="1 / -1";
          x.row.querySelector(".fixture").append(stamp);
        }
      }
      if(x.hero){
        const dest=document.getElementById("odds");
        if(!dest)return;
        dest.querySelector(".fm-live")?.remove();
        if(item?.phase==="LIVE"){
          const box=node("section",null,"panel fm-live");
          box.append(node("h2","Ma\u00e7 i\u00e7i oranlar"));
          for(const [key,label] of [["HDA","1 / X / 2"],["OU","2,5 \u00dcst / Alt"],["YN","KG Var / Yok"]]){
            const group=o?.groups?.[key];
            if(!group||!["explicit","filtered"].includes(group.mode)||!Number.isSafeInteger(group.updated)||
               group.updated<=item.kick||group.updated>now+60000||now-group.updated>900000||now-item.at>480000)continue;
            const values=[...key].map(k=>p?.[k]);
            if(!values.every(v=>Number.isFinite(v)&&v>1))continue;
            const total=values.reduce((sum,v)=>sum+1/v,0);
            if(total<0.995||total>1.35)continue;
            const origin=group.mode==="explicit"?"Canl\u0131":"Filtreli, canl\u0131 i\u015fareti yok";
            box.append(node("p",label+" \u00b7 "+values.map(v=>v.toFixed(2)).join(" / ")+" \u00b7 "+origin+" \u00b7 "+time(group.updated)));
          }
          if(box.childElementCount===1)box.append(node("p","G\u00fcncel oran teyidi bekleniyor."));
          dest.prepend(box);
        }
      }
    }
    const hero=document.querySelector(".hero .scoreline .score"),id=idOf(location.href);
    if(hero&&id&&!/MS|Ertelendi|\u0130ptal/.test(hero.textContent))targets.set(id,{hero});
    if(!targets.size&&!cards)return;
    const notice=document.createElement("div");
    notice.style.cssText="padding:6px 10px;text-align:center;font-size:12px;background:#edf7f4;color:#175750";
    notice.hidden=true;
    document.querySelector(".topbar").after(notice);
    let busy=false,next=0,latest=0;
    const endpoint="https://script.google.com/macros/s/AKfycbyPsCIePBfx9nUFY76g_oVpmZXoH7IBzUQBKAPzFsNtZI8wAGTh7_htQFpqZ3jXeH7-/exec?scores=1";
    const time=at=>new Date(at).toLocaleTimeString("tr-TR",{timeZone:"Europe/Istanbul",hour:"2-digit",minute:"2-digit"});
    function apply(item,now){
      const x=targets.get(item.id);
      if(!x||!["FT","HT","LIVE"].includes(item.phase)||![item.h,item.a].every(v=>Number.isInteger(v)&&v>=0&&v<100)||
        !Number.isSafeInteger(item.at)||item.at>now+60000||item.at<(x.at||0)||x.done)return;
      if(!Number.isSafeInteger(item.kick)||now-item.kick>14400000||item.kick>now+60000||
        (x.e&&x.e.kick!==item.kick)||(x.row?.dataset.kick&&Number(x.row.dataset.kick)!==item.kick))return;
      if(x.e){
        const prev=x.item;
        if(item.phase==="LIVE"&&item.halfNo==null&&prev?.halfNo===2)item={...item,halfNo:2};
        if(item.phase==="LIVE"&&item.halfNo===2&&(!validGoal(item.hh)||!validGoal(item.ah))){
          const pair=prev?.phase==="HT"?[prev.h,prev.a]:[prev?.hh,prev?.ah];
          if(pair.every(validGoal)&&pair[0]<=item.h&&pair[1]<=item.a)item={...item,hh:pair[0],ah:pair[1]};
        }
      }
      x.item=item;lastScores.set(item.id,item);
      odds(x,item,now);
      const score=item.h+" \u2013 "+item.a;
      const phase=item.phase==="FT"?"MS":item.phase==="HT"?"Devre":Number.isInteger(item.m)?item.m+"\u2032":"CANLI";
      x.done=item.phase==="FT";x.at=item.at;
      if(x.e)return;
      if(x.row){
        x.score.textContent=score;x.label.textContent=phase;
        x.label.classList.toggle("live",!x.done);
        x.row.dataset.state=x.done?"finished":"live";
      }else if(x.hero){
        const small=document.createElement("small");small.textContent=phase;
        x.hero.replaceChildren(score,small);
      }
    }
    function display(now,failed){
      for(const x of targets.values()){
        if(x.row?.dataset.carry==="1"&&!x.at&&x.row.dataset.state==="live")x.label.textContent="Teyit bekliyor";
      }
      for(const x of targets.values()){
        if(x.item?.phase==="LIVE"||x.row?.dataset.state==="live"||(x.row?.dataset.state==="upcoming"&&Number(x.row.dataset.kick)<=now))odds(x,x.item,now);
        if(x.label&&!x.done&&x.at&&now-x.at>480000)x.label.textContent="Teyit bekliyor";
      }
      redraw(now,failed);
      if(picker)filter();
    }
    try{
      const cached=JSON.parse(localStorage.getItem(storeKey)||"[]");
      for(const r of cached)if(targets.has(r.id)&&Date.now()-r.at<14400000)apply(r,Date.now());
    }catch{}
    display(Date.now(),true);
    async function refresh(){
      const now=Date.now();
      if(busy||document.hidden||now<next)return;
      busy=true;next=now+120000;
      const ctrl=new AbortController(),timer=setTimeout(()=>ctrl.abort(),15000);
      try{
        const r=await fetch(endpoint,{credentials:"omit",cache:"no-store",referrerPolicy:"no-referrer",signal:ctrl.signal});
        if(!r.ok)throw Error();
        const data=await r.json();
        if(data.v!==1||!Array.isArray(data.rows)||!Number.isSafeInteger(data.at)||data.at<latest||data.at>now+60000||now-data.at>480000)throw Error();
        latest=data.at;
        for(const item of data.rows)if(item)apply(item,Date.now());
        try{
          const merged=new Map(JSON.parse(localStorage.getItem(storeKey)||"[]").filter(x=>now-x.at<14400000).map(x=>[x.id,x]));
          for(const [id,r] of lastScores)if(!merged.has(id)||merged.get(id).at<=r.at)merged.set(id,r);
          localStorage.setItem(storeKey,JSON.stringify([...merged.values()]));
        }catch{}
        display(now,false);
        let stale=false,visible=false;
        for(const x of targets.values()){
          if(x.done)continue;
          if(x.item||x.at||x.row?.dataset.state==="live"||x.a||x.hero){
            visible=true;
            if(!x.at||now-x.at>480000){
              stale=true;
              if(x.label)x.label.textContent="Teyit bekliyor";
            }
          }
        }
        notice.hidden=!visible&&!data.rows.some(x=>x&&targets.has(x.id));
        notice.style.color=stale?"#993c18":"#175750";
        notice.textContent=stale?"Baz\u0131 skorlar gecikiyor. Son bilinen skorlar g\u00f6steriliyor.":"Skor kontrol\u00fc "+time(latest)+" \u00b7 Di\u011fer veriler yay\u0131n saatine aittir.";
        next=Math.max(now+45000,latest+310000);
      }catch{
        display(now,true);
        notice.hidden=false;notice.style.color="#993c18";
        notice.textContent="Skor verisi gecikiyor. "+(latest?"Son kontrol "+time(latest):"Son yay\u0131n g\u00f6steriliyor.");
      }finally{clearTimeout(timer);busy=false;}
    }
    setInterval(refresh,15000);
    document.addEventListener("visibilitychange",refresh);
    refresh();
  }
  liveBoard();
  if(!source||(!picker&&!second))return;
  const stateKey="fm-board:"+location.pathname+location.search;
  try{
    const saved=JSON.parse(sessionStorage.getItem(stateKey));
    sessionStorage.removeItem(stateKey);
    if(saved && Date.now()-saved.time<60000){
      if(search)search.value=saved.q;
      leagueButtons.find(b=>b.dataset.league===saved.league)?.click();
      stateButtons.find(b=>b.dataset.state===saved.status)?.click();
      filter();
    }
  }catch{}
  // Sadece yay\u0131mlanan sayfay\u0131 kontrol et. BSD iste\u011fi olu\u015fturmaz.
  const period=180000;
  let last=Date.now(),busy=false;
  const ready=()=>!document.hidden&&!document.activeElement?.matches("input,select,textarea");
  async function check(){
    if(busy||!ready()||Date.now()-last<period)return;
    busy=true;last=Date.now();
    const controller=new AbortController();
    const timeout=setTimeout(()=>controller.abort(),15000);
    try{
      const res=await fetch(location.href,{cache:"no-store",signal:controller.signal});
      if(!res.ok)return;
      const doc=new DOMParser().parseFromString(await res.text(),"text/html");
      const stamp=doc.querySelector(".topbar .source");
      if(stamp&&stamp.textContent!==source.textContent&&ready()){
        try{sessionStorage.setItem(stateKey,JSON.stringify({time:Date.now(),league,status,q:search?.value||""}));}catch{}
        location.reload();
      }
    }catch{}finally{busy=false;clearTimeout(timeout);}
  }
  setInterval(check,15000);
  document.addEventListener("visibilitychange",check);
  window.addEventListener("pageshow",check);
})();
