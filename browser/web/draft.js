'use strict';
// Store the pick sequence, rather than a client-authored list of granted cards.
// The table regenerates the pod and verifies the deck before each duel.
const draftRun=(()=>{
  const names={'OP-01':'Romance Dawn','OP-04':'Kingdoms of Intrigue'};
  const key=id=>'grandline.draft.'+id;
  const read=id=>{if(harbor.profile)return structuredClone(harbor.profile.drafts?.[id]||null);try{return JSON.parse(localStorage.getItem(key(id)))}catch{return null}};
  const fresh=edition=>({edition,seed:crypto.getRandomValues(new Uint32Array(1))[0],picks:[],results:{},chosen:[]});
  const save=data=>{if(!harbor.profile)localStorage.setItem(key(data.edition),JSON.stringify(data));};
  let edition,run,catalog,pool,pending=false,selected=-1;
  const wins=r=>Object.values(r.results).filter(Boolean).length;
  const losses=r=>Object.values(r.results).filter(result=>result===false).length;
  const finished=r=>wins(r)>=3||losses(r)>=2;
  const title=r=>r.picks.length<72?'Resume · '+r.picks.length+' / 72':wins(r)+(wins(r)===1?' win · ':' wins · ')+losses(r)+(losses(r)===1?' loss':' losses');
  function events(){
    return '<div class="eventChoices">'+Object.entries(names).map(([id,name])=>{
      const last=read(id);
      return '<button data-event="'+id+'"><img src="/art/'+(id==='OP-01'?'OP01-120':'OP04-118')+'" alt="">'+name+'<small>'+(last?title(last):'Start draft · '+id)+'</small></button>';
    }).join('')+'</div>';
  }
  function open(id){
    if(!Object.hasOwn(names,id))return;
    edition=id;
    localStorage.setItem('grandline.draft.current',edition);
    location.hash='events';
  }
  async function refresh(){
    if(pending)return;
    pending=true;
    const record=run;
    try{
      const res=await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({op:'draft',draft:record,profileDevice:harbor.device})});
      const state=await res.json();
      if(!res.ok)throw Error(state.error);
      if(location.hash!=='#events'||record!==run)return;
      if(state.run)Object.assign(run,state.run);
      pool=state;
      selected=-1;
      draw();
    }catch(e){
      if($('#eventBody'))$('#eventBody').textContent=e.message;
    }finally{pending=false;}
  }
  function render(data){
    catalog=data;
    edition=localStorage.getItem('grandline.draft.current')||'OP-01';
    run=read(edition)||fresh(edition);
    $('#app').innerHTML='<main class="eventPage"><div class="playHead"><a href="#play">‹ Play</a><h3>'+names[edition]+' · Draft</h3>'+
      '<a href="#voyage">Draft rank · '+voyage.rank('draft')+'</a></div><div id="eventBody">Preparing packs…</div><div id="eventFoot"></div></main>';
    $('.eventPage').onclick=click;
    refresh();
  }
  const card=n=>catalog.cards[n];
  const count=(arr,n)=>arr.filter(v=>v===n).length;
  const fits=(n,l)=>card(n).colors.some(c=>card(l).colors.includes(c));
  const eligible=l=>pool.pool.filter(n=>fits(n,l));
  const picture=n=>'<img src="/thumb/'+n+'" alt="'+esc(card(n).name)+'">';
  function draw(){
    if(finished(run)){
      $('#eventBody').innerHTML='<div class="quiet"><h2>'+(wins(run)>=3?'Draft victory':'Draft complete')+'</h2><p>'+title(run)+'</p>'+
        '<button class="gold" data-next>New draft</button></div>';
      $('#eventFoot').innerHTML='<a href="#home">Return home</a>';return;
    }
    const i=run.picks.length;
    if(i<72){
      $('#eventBody').innerHTML='<div class="draftCards">'+pool.pack.map((n,j)=>'<button data-take="'+j+'" aria-pressed="'+(j===selected)+'">'+picture(n)+'</button>').join('')+'</div>'+
        '<section class="draftList"><h3>Pack '+(1+Math.floor(i/12))+' of 6</h3><p>Pick '+(1+i%12)+' / 12 · Pass '+(Math.floor(i/12)%2?'right':'left')+'</p>'+
        (selected>=0?'<h3>'+esc(card(pool.pack[selected]).name)+'</h3><p>'+esc(card(pool.pack[selected]).effect||'')+'</p>':'<p>Choose a card, then confirm. Three bot crews are drafting alongside you.</p>')+
        '<p>'+i+' cards drafted</p><div class="poolStrip">'+pool.pool.slice().reverse().map(picture).join('')+'</div></section>';
      $('#eventFoot').innerHTML='<button data-auto>Pick for me</button><button data-confirm class="setSail" '+(selected<0?'disabled':'')+'>Confirm pick</button>';
      return;
    }
    const leaders=pool.leaders.slice().sort((a,b)=>eligible(b).length-eligible(a).length);
    if(!run.leader)run.leader=leaders[0];
    const allowed=eligible(run.leader);
    $('#eventBody').innerHTML='<div class="draftCards">'+[...new Set(allowed)].map(n=>
      '<button data-include="'+n+'" aria-pressed="'+run.chosen.includes(n)+'">'+picture(n)+'<b>'+count(run.chosen,n)+' / '+count(allowed,n)+'</b></button>').join('')+'</div>'+
      '<section class="draftList"><h3>Your Leader</h3><select id="captainDraft">'+leaders.map(l=>'<option value="'+l+'" '+(l===run.leader?'selected':'')+'>'+esc(card(l).name)+' · '+eligible(l).length+'</option>').join('')+
      '</select><p>Use 30 cards in your Leader’s colors. Select a card to cycle copies.</p><p>'+title(run)+'</p>'+
      (allowed.length<30?'<p>Choose a Leader with at least 30 eligible cards.</p>':'')+'</section>';
    $('#captainDraft').onchange=e=>{run.leader=e.target.value;run.chosen=[];save(run);if(harbor.profile)refresh();else draw();};
    $('#eventFoot').innerHTML='<b>'+run.chosen.length+' / 30</b><button data-fill>Build for me</button><button id="startDuel" class="setSail" '+(run.chosen.length!==30?'disabled':'')+'>Play next crew</button>';
  }
  async function pick(idx){
    run.picks.push(idx);save(run);audioDeck.cue('play');await refresh();
  }
  function click(e){
    const b=e.target.closest('button');
    if(!b || pending || b.disabled)return;
    const d=b.dataset;
    if(d.next!==undefined){run={...fresh(edition),version:run.version};save(run);refresh();return;}
    if(d.take!==undefined){
      if(+d.take===selected)return pick(selected);
      selected=+d.take;draw();return;
    }
    if(d.confirm!==undefined && selected>=0)return pick(selected);
    if(d.auto!==undefined){
      const best=pool.leaders.slice().sort((a,b)=>eligible(b).length-eligible(a).length||card(b).colors.length-card(a).colors.length)[0];
      return pick(Math.max(0,pool.pack.findIndex(n=>fits(n,best))));
    }
    if(d.include){
      const n=d.include;
      if(count(run.chosen,n)===count(pool.pool,n)||run.chosen.length===30)run.chosen=run.chosen.filter(k=>k!==n);
      else run.chosen.push(n);
      save(run);if(harbor.profile)refresh();else draw();
    }
    if(d.fill!==undefined){
      run.chosen=eligible(run.leader).slice().sort((a,b)=>Number(card(b).category==='character')-Number(card(a).category==='character')||Math.abs(card(a).cost-3)-Math.abs(card(b).cost-3)).slice(0,30);
      save(run);if(harbor.profile)refresh();else draw();
    }
    if(b.id==='startDuel'){
      run.opponent=Object.keys(run.results).length%3;save(run);
      hub.start({op:'new',mode:'draft',draft:run,level:'fast',first:'roll'});
    }
  }
  function record(state){
    const session=state.settings.draft;
    const current=read(session.edition);
    if(!current||current.seed!==session.seed||Object.hasOwn(current.results,state.token))return;
    current.results[state.token]=state.view.result.draw?null:state.view.result.winner===state.view.seat;
    save(current);
  }
  return {events,open,render,record};
})();
