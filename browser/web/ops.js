'use strict';
const maintenance={
  async page(catalog){
    const root=$('#pageBody');
    root.innerHTML='<div class="pageTitle"><h1>Maintenance</h1><a href="#settings">‹ Settings</a></div><section class="roomPanel" id="health"><p>Checking the local engine…</p></section>';
    const box=$('#health');
    try{
      const response=await fetch('/health',{cache:'no-store'});
      if(!response.ok) throw Error('No response');
      const d=await response.json();
      const field=(label,value)=>'<p><small>'+label+'</small><br><strong>'+esc(value)+'</strong></p>';
      box.innerHTML='<div>'+field('Engine',d.engine)+field('Multiplayer rooms',d.rooms)+field('Card faces',d.art+' / '+d.cards)+
        field('Standard season',d.season)+'</div><div>'+field('Roster',d.cards+' cards · '+d.held+' held back')+
        field('Restriction snapshot',d.restrictions)+field('Source check',d.source.reason)+(d.source.checked?'<time>'+esc(new Date(d.source.checked).toLocaleString())+'</time>':'')+
        '<small>Roster SHA-256</small><p class="digest">'+esc(d.digest)+'</p></div>';
    }catch{box.innerHTML='<p>Health check failed. The engine or roster is unavailable.</p>';}
    box.insertAdjacentHTML('beforeend','<button id="againHealth">Recheck local status</button>');
    box.querySelector('button').onclick=()=>maintenance.page(catalog);
    if(catalog.desktop){
      box.insertAdjacentHTML('beforeend','<button id="sourceCheck">Check official set index</button>');
      box.querySelector('#sourceCheck').onclick=async e=>{
        const button=e.currentTarget;
        button.disabled=true;
        button.textContent='Checking sets…';
        try{
          const result=await fetch('/desktop/series',{method:'POST',headers:{'Content-Type':'application/json'}});
          if(!result.ok) throw Error('Could not check. Retry.');
          if(box.isConnected)maintenance.page(catalog);
        }catch(error){button.textContent=error.message;button.disabled=false;}
      };
    }
  }
};
