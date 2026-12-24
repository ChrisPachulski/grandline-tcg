'use strict';
const maintenance={
  // Only the Mac window lists its captains and hands out a code to put a phone back on one.
  async captains(box){
    const post=async(path,body={})=>{
      const result=await fetch('/desktop/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
      const data=await result.json();
      if(!result.ok)throw Error(data.error||'Unavailable');
      return data;
    };
    const section=document.createElement('section');
    section.setAttribute('aria-label','Captains on this Mac');
    box.after(section);
    try{
      const {captains}=await post('captains');
      section.innerHTML='<h2>Captains on this Mac</h2>'+captains.map(c=>'<p><strong>'+esc(c.name)+'</strong> <small>'+
        (c.used?'Last used '+esc(new Date(c.used*1000).toLocaleString()):'Not used yet')+' · '+c.devices+(c.devices===1?' device':' devices')+'</small> '+
        '<button data-reconnect="'+esc(c.id)+'">Reconnect a device</button> <output data-code="'+esc(c.id)+'" aria-live="polite"></output></p>').join('')+
        '<p><small>Type the code in Captain sync on the phone within two minutes. It works once.</small></p>';
      section.onclick=async e=>{
        const id=/** @type {HTMLElement} */(e.target).closest('[data-reconnect]')?.getAttribute('data-reconnect');
        if(!id)return;
        const out=section.querySelector('[data-code="'+id+'"]');
        try{
          const {code}=await post('reconnect',{captain:id});
          out.textContent=code;
          setTimeout(()=>{if(out.textContent===code)out.textContent='Expired';},120000);
        }catch(error){out.textContent=error.message;}
      };
    }catch(error){section.innerHTML='<p>'+esc(error.message)+'</p>';}
  },
  async page(catalog){
    const root=$('#pageBody');
    root.innerHTML='<div class="pageTitle"><h1>Maintenance</h1><a href="#settings">‹ Settings</a></div><section class="roomPanel" id="health"><p>Checking the local engine…</p></section>';
    const box=$('#health');
    let changes='',dates='';
    try{
      const response=await fetch('/health',{cache:'no-store'});
      if(!response.ok) throw Error('No response');
      const d=await response.json();
      const source=d.source;dates=d.deployment;
      const rows=[
        ['Needs effect work',source.trial?.held],
        ['Passed in preview',source.trial?.ready],
        ['New numbers',source.trial?.ready?[]:source.new_cards],
        ['Existing records changed',source.card_changes],
        ['Official corrections missing here',Object.keys(source.corrections||{})],
        ['Removed',source.removed_cards],
        ['Printing changes',source.printing_changes]
      ].filter(([,items])=>items?.length);
      if(rows.length)changes='<details><summary>Roster changes · '+(source.printings||0)+' printings checked</summary>'+
        rows.map(([label,items])=>'<p><small>'+label+'</small><br>'+esc(items.join(' · '))+'</p>').join('')+'</details>';
      const host=d.host;
      if(host)changes+='<section class="hostStats" aria-label="Private host"><b>Private host · '+esc(host.mode)+'</b><span>'+
        host.active+' live · '+host.solos+' solo · '+host.restored+' restored · '+host.settled+(host.settled===1?' result':' results')+'</span><small>Rules '+esc(host.version)+'</small><small>'+
        (host.backupAttention?'Backup needs attention':host.backupAt?'Backup '+esc(new Date(host.backupAt*1000).toLocaleString()):'No automatic backup this session')+
        '</small></section>';
      const field=(label,value)=>'<p><small>'+label+'</small><br><strong>'+esc(value)+'</strong></p>';
      box.innerHTML='<div>'+field('Engine',d.engine+(d.restarts?' · '+d.restarts+' restored':''))+field('Multiplayer rooms',d.rooms)+field('Card faces',d.art+' scans · '+(d.cards-d.art)+' illustrations')+
        field('Standard season',d.season)+'</div><div>'+field('Roster',d.cards+' playable · '+d.held+' held'+(d.version?.includes('unavailable')?' · Using backup':''))+
        field('Restrictions',d.restrictions)+field('Source check',d.source.reason)+(d.source.checked?'<time>'+esc(new Date(d.source.checked).toLocaleString())+'</time>':'')+
        field('Solo recovery',d.checkpoint)+'<small>Roster SHA-256</small><p class="digest">'+esc(d.digest)+'</p></div>';
    }catch{box.innerHTML='<p>Health check failed. The engine or roster is unavailable.</p>';}
    box.insertAdjacentHTML('beforeend','<button id="againHealth">Recheck local status</button>');
    box.querySelector('button').onclick=()=>maintenance.page(catalog);
    if(!catalog.desktop){box.insertAdjacentHTML('beforeend',changes);return;}
    if(catalog.privateHost)maintenance.captains(box);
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
        '<small>Scans are read-only. '+esc(dates)+'</small>'+changes);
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
