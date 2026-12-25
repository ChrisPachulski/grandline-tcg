'use strict';
// Sealed: open six packs of one set, build a deck from nothing else, then meet captains who did the same. In code a run is a
// pool, because a sealed seat is something else (HANDBOOK.md). The page keeps the seed and the player's choices; the server
// deals the packs from the seed, checks the deck and builds the captains' decks.
const poolRun=(()=>{
  const key=id=>'grandline.pool.'+id, chosen='grandline.pool.current';
  let catalog, frame=()=>{}, edition, run, dealt, starting=false, line=Promise.resolve();
  const rules=()=>catalog.formats.pool;
  const read=id=>{if(harbor.profile)return structuredClone(harbor.profile.pools?.[id]||null);return localRecords.read(key(id),null);};
  // A level this table cannot play gives way to the strongest it can.
  const playable=level=>level==='admiral'&&!catalog.admiral?'full':level;
  const fresh=id=>({edition:id,rules:rules().rules,seed:crypto.getRandomValues(new Uint32Array(1))[0],opened:0,leader:null,chosen:[],
    level:playable(hub.defaults().level),results:{}});
  const ended=r=>Object.values(r.results);
  const wins=r=>ended(r).filter(Boolean).length;
  const losses=r=>ended(r).filter(result=>result===false).length;
  const finished=r=>wins(r)>=rules().wins||losses(r)>=rules().losses;
  const score=r=>wins(r)+(wins(r)===1?' win · ':' wins · ')+losses(r)+(losses(r)===1?' loss':' losses');
  const title=r=>r.opened<rules().packs?'Pack '+(r.opened+1)+' of '+rules().packs:!ended(r).length&&r.chosen.length<rules().deck?'Deck '+r.chosen.length+' / '+rules().deck:score(r);
  const named=id=>esc(catalog.shop.names[id]||id);
  const card=n=>catalog.cards[n];
  // What the Events page shows of Sealed: its sets, its runs and its words.
  const kind={current:chosen,mine:'Your Sealed runs',read,title,
    sets:data=>data.formats.pool.sets,first:sets=>sets[0],use:data=>{catalog=data;},
    label:last=>!last?'Start Sealed':finished(last)?'Results · '+title(last):(last.opened<rules().packs?'Resume · ':'Continue · ')+title(last),
    about:(cards,leaders)=>cards+' cards in the packs. You open '+rules().packs+' packs. All '+leaders+' Leaders are yours to choose from.'};
  function open(id){
    if(!catalog?.formats.pool.sets.includes(id))return;
    localStorage.setItem(chosen,id);
    location.hash='pool';
  }
  function keep(){
    if(harbor.profile)return;
    try{localRecords.write(key(run.edition),run);}
    catch{const notice=$('#notice');notice.hidden=false;notice.textContent='Storage unavailable. This run lasts for this tab.';}
  }
  // One request at a time, each with the run as it is when it leaves, so a quick second change never meets the first one's version.
  function sync(build=false){
    const record=run;
    const asked=line.then(async()=>{
      const res=await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({op:'pool',pool:record,build,profileDevice:harbor.device})});
      const state=/** @type {Wire.PoolState & Wire.ServerError} */(await res.json());
      if(!res.ok)throw Error(state.error);
      if(state.run)Object.assign(record,{version:state.run.version,results:state.run.results});
      if(record===run)dealt=state;
      return state;
    });
    line=asked.then(()=>{},()=>{});
    return asked;
  }
  const here=()=>location.hash==='#pool';
  function failed(error){
    if(!here())return;
    const box=$('#eventBody')||$('#pageBody');
    if(box)box.innerHTML='<div class="quiet"><p>'+esc(error.message)+'</p><button data-retry>Try again</button></div>';
    if($('#eventFoot'))$('#eventFoot').innerHTML='<a href="#play">Back to Events</a>';
  }
  // holder puts the menu bar and an empty page on the screen: the packs are opened there, as bought ones are.
  function render(data,holder){
    catalog=data;frame=holder;starting=false;
    const sets=rules().sets;
    edition=sets.includes(localStorage.getItem(chosen))?localStorage.getItem(chosen):sets[0];
    run=read(edition)||fresh(edition);
    run.level=playable(run.level);
    keep();
    enter();
  }
  function enter(){
    frame();
    $('#pageBody').innerHTML='<div class="quiet">Preparing packs…</div>';
    const record=run;
    sync().then(()=>{if(here()&&record===run)draw();}).catch(failed);
  }
  function draw(){
    if(run.opened<rules().packs)unwrap();else paint();
  }
  // The pack in hand is part of the run, so a reload or a restart comes back to it. Past the last pack the deck is next.
  function unwrap(){
    frame();
    const record=run, lists=dealt.packs.map(picks=>({picks}));
    shop.unpack({set:edition,event:{next:'Build deck',
      seen:at=>{
        if(at<=record.opened)return;
        record.opened=Math.min(at,rules().packs);
        keep();
        sync().catch(failed);
      },
      done:()=>{sync().then(()=>{if(here()&&record===run)paint();}).catch(failed);}}},lists,run.opened);
  }
  const count=(list,n)=>list.filter(v=>v===n).length;
  const byCost=(a,b)=>(card(a).cost??Infinity)-(card(b).cost??Infinity)||card(a).name.localeCompare(card(b).name)||a.localeCompare(b);
  const rows=list=>/** @type {[string,number][]} */([...new Set(list)].map(n=>[n,count(list,n)]));
  const pool=()=>dealt.packs.flat();
  // The captains in the order they are met. One not met yet keeps the Leader hidden; after the last the first comes round again.
  function rivals(over=false){
    const results=ended(run), total=rules().captains, next=results.length%total;
    return '<ol class="poolCaptains">'+Array.from({length:total},(_,seat)=>{
      const met=results.filter((_,i)=>i%total===seat), last=met.at(-1), lead=dealt.met[seat];
      const word=!met.length?(over?'Not met':seat===next?'Next':'Waiting'):last?'Won':last===false?'Lost':'Draw';
      return '<li class="'+(!over&&seat===next?'next':'')+'">'+(lead?'<img src="/thumb/'+lead+'" alt="">':icon('helm'))+
        '<span>'+(lead?esc(card(lead).name):'Captain '+(seat+1))+'<small>'+word+'</small></span></li>';
    }).join('')+'</ol>';
  }
  function paint(){
    const over=finished(run), size=rules().deck, held=pool(), ready=dealt.check.legal, next=ended(run).length%rules().captains+1;
    const places=['.draftCards','.draftList'].map(s=>$('.poolPage')&&$(s)?$(s).scrollTop:0);
    $('#app').innerHTML='<main class="eventPage poolPage"><div class="playHead"><a href="#play">‹ Play</a><h3>'+named(edition)+' · Sealed</h3>'+
      '<a href="#voyage">Draft rank · '+voyage.rank('draft')+'</a></div><div id="eventBody"></div><div id="eventFoot"></div></main>';
    $('.poolPage').onclick=click;
    if(over){
      $('#eventBody').innerHTML='<div class="quiet"><h2>'+(wins(run)>=rules().wins?'Sealed victory':'Sealed run complete')+'</h2><p>'+score(run)+'</p>'+
        rivals(true)+'<button class="gold" data-next>New Sealed run</button></div>';
      $('#eventFoot').innerHTML='<a href="#home">Return home</a>';
      return;
    }
    const order=[...new Set(held)].sort((a,b)=>Number(run.chosen.includes(b))-Number(run.chosen.includes(a))||byCost(a,b));
    const levels={fast:'Fast',full:'Full search',...(catalog.admiral?{admiral:'Admiral'}:{})};
    $('#eventBody').innerHTML='<div class="draftCards">'+order.map(n=>'<button data-inspect="'+n+'" class="'+(run.chosen.length&&!count(run.chosen,n)?'spare':'')+'">'+
        '<img src="/thumb/'+n+'" alt="'+esc(card(n).name)+'"><b>'+count(run.chosen,n)+' / '+count(held,n)+'</b></button>').join('')+'</div>'+
      '<section class="draftList">'+(run.leader?'<small>Leader</small>':'')+'<h3>'+(run.leader?esc(card(run.leader).name):'Your packs')+'</h3>'+
      (ready?'<p>'+hub.terms()+'</p>':'<p>Build a deck of '+size+' cards from the '+held.length+' you opened, with any Leader of this set. Any color goes with any Leader.</p>')+
      '<div class="breakdown">'+decks.breakdown(rows(run.chosen.length?run.chosen:held))+'</div>'+
      '<h3>'+score(run)+'</h3><p>Each captain built a deck from six packs of their own. '+rules().wins+' wins or '+rules().losses+' losses end the run.</p>'+rivals()+
      '<label class="poolLevel">Captains play at<select id="poolLevel">'+Object.entries(levels).map(([id,name])=>
        '<option value="'+id+'" '+(id===run.level?'selected':'')+'>'+name+'</option>').join('')+'</select></label></section>';
    ['.draftCards','.draftList'].forEach((s,i)=>{$(s).scrollTop=places[i];});
    $('#poolLevel').onchange=e=>{run.level=e.target.value;keep();sync().catch(failed);};
    $('#eventFoot').innerHTML='<b>'+run.chosen.length+' / '+size+'</b>'+(ready?'<button data-deck>Edit deck</button>'+(hub.resumes('pool',edition)?'<button data-resume class="setSail">Resume match</button>':
      '<button id="startDuel" class="setSail">Play captain '+next+'</button>'):
      '<button data-fill>Build for me</button><button data-deck class="setSail">'+(run.chosen.length?'Finish deck':'Build deck')+'</button>');
  }
  function take(deck){
    run.leader=deck.leader;
    run.chosen=deck.cards.flatMap(([n,q])=>Array(q).fill(n));
    keep();
  }
  const suggested=async()=>{
    const {suggest}=await sync(true);
    return {leader:suggest.leader,cards:rows(suggest.chosen)};
  };
  function build(){
    const held=pool();
    decks.open(null,null,{title:'Sealed deck',play:'Play captain '+(ended(run).length%rules().captains+1),size:rules().deck,leader:run.leader,cards:rows(run.chosen),
      leaders:dealt.leaders,copies:new Map(rows(held)),
      check:async deck=>{take(deck);return (await sync()).check;},
      suggest:suggested,
      start:()=>{starting=true;dialog.close();},
      left:deck=>{
        take(deck);
        const record=run, go=starting;
        starting=false;
        sync().then(()=>{if(!here()||record!==run)return;paint();if(go&&dealt.check.legal)play();}).catch(failed);
      }});
  }
  function play(){
    hub.start({op:'new',mode:'pool',pool:{...run,opponent:ended(run).length%rules().captains},level:run.level,first:'roll'});
  }
  function click(e){
    const b=e.target.closest('button');
    if(!b||b.disabled)return;
    if(b.dataset.next!==undefined){run={...fresh(edition),version:run.version};keep();enter();}
    if(b.dataset.deck!==undefined)build();
    if(b.dataset.resume!==undefined)location.hash='table';
    if(b.id==='startDuel')play();
    if(b.dataset.fill!==undefined){
      b.disabled=true;
      suggested().then(deck=>{take(deck);return sync();}).then(()=>{if(here())paint();}).catch(failed);
    }
  }
  function record(state){
    const session=state.settings.pool, current=read(session.edition);
    if(!current||current.seed!==session.seed||Object.hasOwn(current.results,state.token))return;
    current.results[state.token]=state.view.result.draw?null:state.view.result.winner===state.view.seat;
    localRecords.write(key(current.edition),current);
  }
  return {kind,open,render,record};
})();
