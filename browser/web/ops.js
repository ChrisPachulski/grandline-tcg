'use strict';
const maintenance={
  async page(){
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
        field('Restriction snapshot',d.restrictions)+field('Source check',d.source.reason)+
        '<small>Roster SHA-256</small><p class="digest">'+esc(d.digest)+'</p></div>';
    }catch{box.innerHTML='<p>Health check failed. The engine or roster is unavailable.</p>';}
    box.insertAdjacentHTML('beforeend','<button id="againHealth">Recheck local status</button>');
    box.querySelector('button').onclick=()=>maintenance.page();
  }
};
