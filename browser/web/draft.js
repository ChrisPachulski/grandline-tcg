'use strict';
// Store the pick sequence, rather than a client-authored list of granted cards.
// The table regenerates the pod and verifies the deck before each duel.
const draftRun=(()=>{
  const key=id=>'grandline.draft.'+id;
  const read=id=>{if(harbor.profile)return structuredClone(harbor.profile.drafts?.[id]||null);return localRecords.read(key(id),null);};
  // rules says how packs are dealt and bots pick. A run saved without it replays the first way, so it is never added later.
  const fresh=edition=>({edition,rules:catalog.formats.draftRules,seed:crypto.getRandomValues(new Uint32Array(1))[0],picks:[],results:{},chosen:[]});
  const save=data=>{if(!harbor.profile)localRecords.write(key(data.edition),data);};
  let edition,run,catalog,pool,pending=false,selected=-1,shelf='';
  const named=id=>esc(catalog.shop.names[id]||id);
  const wins=r=>Object.values(r.results).filter(Boolean).length;
  const losses=r=>Object.values(r.results).filter(result=>result===false).length;
  const finished=r=>wins(r)>=3||losses(r)>=2;
  const title=r=>r.picks.length<72?'Resume · '+r.picks.length+' / 72':wins(r)+(wins(r)===1?' win · ':' wins · ')+losses(r)+(losses(r)===1?' loss':' losses');
  // A set's rarest cards; the first stands for the set wherever it is listed.
  const rarity=['SEC','SR','R'];
  const best=id=>Object.values(catalog.cards).filter(c=>c.set===id&&rarity.includes(c.rarity))
    .sort((a,b)=>rarity.indexOf(a.rarity)-rarity.indexOf(b.rarity)||a.number.localeCompare(b.number)).slice(0,3).map(c=>c.number);
  // What the Events page shows of the draft. Sealed gives the same in pool.js.
  const kind={current:'grandline.draft.current',mine:'Your drafts',read,title,
    sets:data=>data.formats.events,first:sets=>sets.at(-1),use:data=>{catalog=data;},
    label:last=>!last?'Start draft':last.picks.length<72?title(last):(finished(last)?'Results · ':'Continue · ')+title(last),
    about:(cards,leaders)=>cards+' cards in the packs. All '+leaders+' Leaders are yours to choose from.'};
  let listed=kind;
  // The set in the window: the one pressed last, or the one of the run played last.
  const chosenSet=which=>{const sets=which.sets(catalog);return [shelf,localStorage.getItem(which.current)].find(id=>sets.includes(id))||which.first(sets);};
  // The chosen set, large, with the page's one gold button.
  function eventWindow(id){
    const last=listed.read(id), all=Object.values(catalog.cards).filter(c=>c.set===id), leaders=all.filter(c=>c.category==='leader').length;
    return '<div class="eventFaces" aria-hidden="true">'+best(id).map(n=>'<img src="/art/'+n+'" alt="">').join('')+'</div><div class="eventInfo"><small>'+id+'</small><h2>'+named(id)+'</h2>'+
      '<p>'+listed.about(all.length-leaders,leaders)+'</p>'+
      '<button class="setSail" data-event="'+id+'">'+listed.label(last)+'</button></div>';
  }
  // Play asks for this page's markup before it holds the catalog, so the sets are drawn as soon as decks.load() answers.
  function events(which=kind){
    listed=which;shelf='';
    decks.load().then(data=>{
      which.use(data);catalog=data;
      const box=$('.draftEvents');
      if(!box||listed!==which)return;
      const id=chosenSet(which), sets=which.sets(data), started=sets.filter(set=>which.read(set)).reverse();
      box.innerHTML='<section class="eventWindow" aria-live="polite">'+eventWindow(id)+'</section>'+
        (started.length?'<h3>'+which.mine+'</h3><div class="eventChoices">'+started.map(set=>'<button data-event="'+set+'"><img src="/thumb/'+best(set)[0]+'" alt="">'+
          named(set)+'<small>'+which.title(which.read(set))+'</small></button>').join('')+'</div>':'')+
        '<h3>Sets</h3><div class="eventShelf" role="group" aria-label="Sets">'+sets.map(set=>'<button data-shelf="'+set+'" aria-pressed="'+(set===id)+'">'+
          '<img loading="lazy" src="/thumb/'+best(set)[0]+'" alt=""><span><small>'+set+'</small>'+named(set)+'</span></button>').join('')+'</div>';
    });
    return '<div class="draftEvents"></div>';
  }
  document.addEventListener('click',e=>{
    const b=e.target instanceof Element?/** @type {HTMLElement|null} */(e.target.closest('[data-shelf]')):null;
    if(!b)return;
    shelf=b.dataset.shelf;
    for(const other of document.querySelectorAll('[data-shelf]'))other.setAttribute('aria-pressed',String(other===b));
    $('.eventWindow').innerHTML=eventWindow(shelf);
    $('.eventWindow').scrollIntoView({block:'nearest'});
  });
  function open(id){
    if(!catalog?.formats.events.includes(id))return;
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
    shelf='';edition=chosenSet(kind);
    run=read(edition)||fresh(edition);
    $('#app').innerHTML='<main class="eventPage"><div class="playHead"><a href="#play">‹ Play</a><h3>'+named(edition)+' · Draft</h3>'+
      '<a href="#voyage">Draft rank · '+voyage.rank('draft')+'</a></div><div id="eventBody">Preparing packs…</div><div id="eventFoot"></div></main>';
    $('.eventPage').onclick=click;
    refresh();
  }
  const card=n=>catalog.cards[n];
  const count=(arr,n)=>arr.filter(v=>v===n).length;
  // The host lists what each Leader may play.
  const eligible=l=>pool.pool.filter(n=>pool.playable[l].includes(n));
  const byCost=(a,b)=>(card(a).cost??Infinity)-(card(b).cost??Infinity)||card(a).name.localeCompare(card(b).name)||a.localeCompare(b);
  const rows=list=>[...new Set(list)].map(n=>[n,count(list,n)]);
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
    if(eligible(leaders[0]).length<30){
      $('#eventBody').innerHTML='<div class="quiet"><h2>No full deck</h2><p>No Leader has 30 cards among your picks. Staying in two colors leaves more to build with.</p>'+
        '<button class="gold" data-next>New draft</button></div>';
      $('#eventFoot').innerHTML='<a href="#home">Return home</a>';return;
    }
    if(!run.leader)run.leader=leaders[0];
    const allowed=eligible(run.leader);
    // Adding a copy redraws the page; both lists stay where they were scrolled.
    const scrolled=['.draftCards','.draftList'].map(s=>$('#captainDraft')?$(s).scrollTop:0);
    $('#eventBody').innerHTML='<div class="draftCards">'+[...new Set(allowed)].sort(byCost).map(n=>
      '<button data-include="'+n+'" aria-pressed="'+run.chosen.includes(n)+'">'+picture(n)+'<b>'+count(run.chosen,n)+' / '+count(allowed,n)+'</b></button>').join('')+'</div>'+
      '<section class="draftList"><h3>Your Leader</h3><select id="captainDraft">'+leaders.map(l=>'<option value="'+l+'" '+(l===run.leader?'selected':'')+'>'+esc(card(l).name)+' · '+eligible(l).length+'</option>').join('')+
      '</select><p>'+(run.chosen.length===30?hub.terms():'Choose 30 cards. Select a card to add a copy; past the last copy it starts again at none.')+'</p>'+
      (allowed.length<30?'<p class="short">Choose a Leader with at least 30 cards.</p>':'')+
      '<h3>'+(run.chosen.length?'Your deck':'Cards you can use')+'</h3><div class="breakdown">'+decks.breakdown(rows(run.chosen.length?run.chosen:allowed))+'</div><p>'+title(run)+'</p></section>';
    ['.draftCards','.draftList'].forEach((s,i)=>{$(s).scrollTop=scrolled[i];});
    $('#captainDraft').onchange=e=>{run.leader=e.target.value;run.chosen=[];save(run);if(harbor.profile)refresh();else draw();};
    $('#eventFoot').innerHTML='<b>'+run.chosen.length+' / 30</b><button data-fill>Build for me</button>'+(hub.resumes('draft',edition)?'<button data-resume class="setSail">Resume match</button>':
      '<button id="startDuel" class="setSail" '+(run.chosen.length!==30?'disabled':'')+'>Play next crew</button>');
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
    if(d.auto!==undefined)return pick(pool.suggest);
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
    if(d.resume!==undefined)location.hash='table';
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
  return {kind,events,open,render,record};
})();
