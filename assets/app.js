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
  // GitHub Pages refresh is snapshot-based. Reload visible live boards, not detail sections.
  if(document.querySelector(".match-row[data-state='live']"))setTimeout(()=>{if(!document.hidden)location.reload()},180000);
})();
