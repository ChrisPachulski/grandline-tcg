'use strict';
const maintenance={
  async page(catalog){
    const root=$('#pageBody');
    root.innerHTML='<div class="pageTitle"><h1>Maintenance</h1><a href="#settings">‹ Settings</a></div><section class="roomPanel" id="health"><p>Checking the local engine…</p></section>';
    const box=$('#health');
    let changes='';
    try{
      const response=await fetch('/health',{cache:'no-store'});
      if(!response.ok) throw Error('No response');
      const d=await response.json();
      const source=d.source;
      const rows=[
        ['Needs effect work',source.trial?.held],
        ['Passed in preview',source.trial?.ready],
        ['New numbers',source.trial?.ready?[]:source.new_cards],
        ['Existing records changed',source.card_changes],
        ['Removed',source.removed_cards],
        ['Printing changes',source.printing_changes]
      ].filter(([,items])=>items?.length);
      if(rows.length)changes='<details><summary>Roster changes · '+(source.printings||0)+' printings checked</summary>'+
        rows.map(([label,items])=>'<p><small>'+label+'</small><br>'+esc(items.join(' · '))+'</p>').join('')+'</details>';
      const field=(label,value)=>'<p><small>'+label+'</small><br><strong>'+esc(value)+'</strong></p>';
      box.innerHTML='<div>'+field('Engine',d.engine+(d.restarts?' · '+d.restarts+' restored':''))+field('Multiplayer rooms',d.rooms)+field('Card faces',d.art+' / '+d.cards)+
        field('Standard season',d.season)+'</div><div>'+field('Roster',d.cards+' playable · '+d.held+' held'+(d.version?.includes('unavailable')?' · Using backup':''))+
        field('Restriction snapshot',d.restrictions)+field('Source check',d.source.reason)+(d.source.checked?'<time>'+esc(new Date(d.source.checked).toLocaleString())+'</time>':'')+
        '<small>Solo recovery · '+esc(d.checkpoint)+'</small><small>Roster SHA-256</small><p class="digest">'+esc(d.digest)+'</p></div>';
    }catch{box.innerHTML='<p>Health check failed. The engine or roster is unavailable.</p>';}
    box.insertAdjacentHTML('beforeend','<button id="againHealth">Recheck local status</button>');
    box.querySelector('button').onclick=()=>maintenance.page(catalog);
    if(!catalog.desktop){box.insertAdjacentHTML('beforeend',changes);return;}
    const post=async path=>{
      const result=await fetch('/desktop/'+path,{method:'POST',headers:{'Content-Type':'application/json'}});
      if(!result.ok)throw Error('Could not save. Retry.');
      if(box.isConnected)maintenance.page(catalog);
    };
    try{
      const state=await (await fetch('/desktop/scan',{cache:'no-store'})).json();
      if(!box.isConnected)return;
      box.insertAdjacentHTML('beforeend','<button id="sourceCheck">Check all cards &amp; restrictions</button>'+
        '<button id="autoCheck" aria-pressed="'+state.auto+'">Every 12h while open · '+(state.auto?'On':'Off')+'</button>'+
        '<small>Checks only. Your roster stays in play.</small>'+changes);
      const button=box.querySelector('#sourceCheck');
      const auto=box.querySelector('#autoCheck');
      const run=async (el,path)=>{
        el.disabled=true;
        try{await post(path);}catch(error){el.textContent=error.message;el.disabled=false;}
      };
      button.onclick=()=>run(button,'scan');
      auto.onclick=()=>run(auto,'automatic/'+(state.auto?'off':'on'));
      if(state.running){
        button.disabled=true;
        button.textContent='Checking all sets…';
        const poll=async()=>{
          if(!box.isConnected)return;
          try{
            const next=await (await fetch('/desktop/scan',{cache:'no-store'})).json();
            if(next.running)setTimeout(poll,3000);
            else if(box.isConnected)maintenance.page(catalog);
          }catch{button.textContent='Connection lost';}
        };
        setTimeout(poll,3000);
      }
    }catch{box.insertAdjacentHTML('beforeend','<p>Roster checks unavailable.</p>');}
  }
};
