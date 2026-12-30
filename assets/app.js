(() => {
  const leagueButtons=[...document.querySelectorAll("[data-league]")];
  const stateButtons=[...document.querySelectorAll(".filters [data-state]")];
  const search=document.getElementById("search"), empty=document.getElementById("empty");
  let league="all", status="all";
  function filter(){
    let count=0;
    for(const group of document.querySelectorAll("[data-group]")){
      let visible=0;
      for(const row of group.querySelectorAll(".match-row")){
        const pass=(league==="all"||group.dataset.group===league)&&(status==="all"||row.dataset.state===status)&&(!search||row.dataset.search.toLocaleLowerCase("tr").includes(search.value.toLocaleLowerCase("tr")));
        row.hidden=!pass; if(pass){visible++;count++;}
      }
      group.hidden=visible===0;
    }
    if(empty)empty.hidden=count!==0;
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

