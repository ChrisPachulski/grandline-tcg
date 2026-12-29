'use strict';
// A short practice event. Only an opaque, tab-local ticket survives navigation. Pairings, the round
// deadline, accepted decisions and completed tapes belong to the separate practice workspace.
const harborCup=(()=>{
 const storage='grandline.cup.v1';
 let ticket='',timer,clockEnd=0,stamp='',prepared=null;
 try{ticket=sessionStorage.getItem(storage)||'';}catch{/* In-memory session only. */}
 const saved=()=>ticket;
 function remember(n){
  ticket=n;
  try{if(n)sessionStorage.setItem(storage,n);else sessionStorage.removeItem(storage);}catch{/* The server still verifies the ticket. */}
 }
 const ask=(action,data={})=>watcher.request({op:'cup',action,ticket,...data});
 const pad=n=>String(n).padStart(2,'0');
 const duration=seconds=>pad(Math.floor(seconds/60))+':'+pad(seconds%60);
 const options=(items,selected)=>items.map(([k,text])=>'<option value="'+esc(k)+'"'+(k===selected?' selected':'')+'>'+esc(text)+'</option>').join('');
 const levels={fast:'Veteran',full:'Captain',admiral:'Admiral'};
 const stop=()=>{clearInterval(timer);timer=null;stamp='';};
 function clock(cup,display,expired,id){
  clearInterval(timer);
  if(cup.remaining==null){display.textContent=cup.minutes?'Round over':'Untimed';return;}
  const due=performance.now()+cup.remaining*1000;
  clockEnd=id===stamp?Math.min(due,clockEnd):due;stamp=id;
  const tick=()=>{
   if(!display.isConnected){stop();return;}
   const remain=Math.max(0,Math.ceil((clockEnd-performance.now())/1000));
   display.textContent=duration(remain);
   display.classList.toggle('lastMinute',remain<=60);
   if(!remain&&!busy){
    stop();expired();
   }
  };
  timer=setInterval(tick,400);tick();
 }
 const face=(leader,cls='')=>'<img class="'+cls+'" alt="" src="/art/'+esc(leader)+'">';
 const name=(data,n)=>data.cards[n]?.name||n;
 const result=r=>!r?'':r.draw?'Draw':r.winner===1?'Win':r.reason==='time'?'Time expired':'Loss';
 const points=c=>c.results.reduce((sum,r)=>sum+(r.draw?1:r.winner===1?3:0),0);
 const score=c=>points(c)+(points(c)===1?' point':' points');
 function layout(app,title,detail){
  app.innerHTML='<div class="cupFrame"><div class="cupHeading"><a class="brand" href="#arenas">'+icon('back')+' Arenas</a>'+
   '<a href="#home" aria-label="Main menu">'+icon('helm')+'</a></div><div class="cupSheet">'+
   '<small>Local practice · Three rounds</small><h1>Harbor Cup</h1><p class="cupLead">'+esc(detail)+'</p>'+
   '<div id="cupInner" aria-label="'+esc(title)+'"></div><p id="cupMessage" role="status"></p></div></div>';
  return $('#cupInner');
 }
 function preview(node,data,n){
  node.innerHTML=face(n)+'<div><strong>'+esc(name(data,n))+'</strong><small>'+esc(n)+'</small></div>';
 }
 function note(msg){
  if($('#cupMessage'))$('#cupMessage').textContent=msg;
 }
 function roster(data){
  const list=data.formats.decks.filter(d=>!d.problems?.length).map(d=>({id:d.id,name:d.name,leader:d.leader,
    spec:['ST-01','ST-02'].includes(d.id)?d.id:{leader:d.leader,cards:d.cards}}));
  for(const d of decks.saved()){
   if(d.deck?.leader&&data.cards[d.deck.leader])list.push({id:'saved/'+d.id,name:d.name,leader:d.deck.leader,spec:d.deck});
  }
  return list;
 }
 function setup(app,data){
  const body=layout(app,'Select the decks','Bring one deck. Face three tournament lists. Each win earns 3 points, a draw earns 1.');
  const rivals=data.formats.decks.filter(d=>d.event&&!d.problems?.length);
  if(rivals.length<3){note('This roster needs at least three tournament lists for the cup.');return;}
  const list=roster(data);
  const choices=list.map((d,i)=>[String(i),name(data,d.leader)+' · '+d.name]);
  const foes=rivals.map(d=>[d.id,name(data,d.leader)+' · '+d.name]);
  const ai=Object.entries(levels).filter(([k])=>data.admiral||k!=='admiral');
  body.innerHTML='<div class="cupColumns"><section class="cupYou"><div class="cupFace"></div>'+
   '<label>Your deck<select id="cupDeck">'+options(choices,'0')+'</select></label>'+
   '<div class="cupFields"><label>Opponent<select id="cupLevel">'+options(ai,'fast')+'</select></label>'+
   '<label>Round clock<select id="cupMinutes">'+options([['0','Untimed'],['10','10 min'],['25','25 min'],['35','35 min']],'25')+'</select></label></div>'+
   '<label class="cupAssist"><input type="checkbox" id="cupAssist"> Allow live coaching</label></section>'+
   '<section class="cupOpposition"><div class="cupOppTitle"><h2>Opponents</h2><button type="button" id="cupShuffle">'+icon('again')+' Shuffle</button></div>'+
   [0,1,2].map(i=>'<div class="cupFoe"><div id="foe'+i+'"></div><label>Round '+(i+1)+'<select id="cupRival'+i+'">'+options(foes,rivals[i].id)+'</select></label></div>').join('')+
   '</section></div><div class="cupBottom"><p id="cupRules"></p><button class="gold" id="cupBegin">Start round 1 '+icon('forward')+'</button></div>';
  const ids=()=>[0,1,2].map(i=>$('#cupRival'+i).value);
  if(prepared){
   const {opponents,deck,clock,coach}=prepared;
   prepared=null;
   const player=list.findIndex(d=>d.id===deck);
   if(player>=0)$('#cupDeck').value=String(player);
   if(clock!=null){
    $('#cupMinutes').value=String(clock);
    $('#cupAssist').checked=!!coach;
    $('#cupLevel').value=data.admiral?'admiral':'full';
   }
   const pool=[...new Set([...opponents.filter(id=>rivals.some(d=>d.id===id)),...rivals.map(d=>d.id)])];
   for(let i=0;i<3;i++)$('#cupRival'+i).value=pool[i];
  }
  const draw=()=>{
   preview($('.cupFace'),data,list[Number($('#cupDeck').value)].leader);
   const opponents=ids();
   opponents.forEach((k,i)=>{$('#foe'+i).innerHTML=face(rivals.find(v=>v.id===k).leader);});
   $('#cupBegin').disabled=new Set(opponents).size!==3;
   note($('#cupBegin').disabled?'Each round needs a different opponent.':'');
   $('#cupRules').textContent=(+$('#cupMinutes').value?'The clock keeps running for both players, even away. Timeout means a loss. ':'')+
    'No undo, rank or rewards. Keep this tab open.';
  };
  body.onchange=draw;
  $('#cupShuffle').onclick=()=>{
   const pool=rivals.slice();
   for(let i=0;i<3;i++)$('#cupRival'+i).value=pool.splice(Math.floor(Math.random()*pool.length),1)[0].id;
   draw();
  };
  $('#cupBegin').onclick=async e=>{
   const b=e.currentTarget;b.disabled=true;note('Dealing your first match…');
   const assisted=$('#cupAssist').checked;
   try{
    const response=await ask('begin',{deck:list[Number($('#cupDeck').value)].spec,opponents:ids(),minutes:+$('#cupMinutes').value,level:$('#cupLevel').value,assisted});
    remember(response.ticket);
    if(!body.isConnected)return;
    if(assisted)liveCoach.enable(true);
    watcher.start({cup:ticket});
   }catch(error){if(b.isConnected){b.disabled=false;note(error.message);}}
  };
  draw();
 }
 function standings(app,data,cup){
  const finished=cup.results.length===3,underway=cup.results.length<cup.round;
  const title=finished?'Cup complete · '+score(cup)+' of 9':'Round '+cup.round+' of 3 · '+score(cup);
  const body=layout(app,'Round results',title+' · '+levels[cup.level]+(cup.assisted?' · Coaching allowed':' · Unassisted'));
  body.innerHTML='<div class="cupColumns"><section class="cupYou"><div class="cupFace"></div><div class="cupScore">'+
   cup.opponents.map((_,i)=>'<b class="'+(cup.results[i]?.winner===1?'won':'')+'">'+(!cup.results[i]?'–':cup.results[i].draw?'D':cup.results[i].winner===1?'W':'L')+'</b>').join('')+'</div>'+
   (underway?'<time id="cupLobbyClock"></time>':'<h2>'+esc(finished?'Final score':'Round complete')+'</h2>')+
   '<p>'+esc(finished?'Review any round and practice the decisions again.':'The timer starts when you deal a round.')+'</p></section>'+
   '<section class="cupOpposition"><h2>Round results</h2>'+cup.opponents.map((id,i)=>{
    const r=cup.results[i];
    return '<div class="cupFoe">'+face(id)+'<div><small>Round '+(i+1)+' · '+(r?result(r):i<cup.round?'In play':'Next')+'</small>'+
     '<strong>'+esc(name(data,id))+'</strong>'+(r?'<span>Turn '+r.turn+' · '+duration(r.seconds)+'</span>':'')+'</div>'+
     (r?.replay?'<button data-cup-replay="'+(i+1)+'">Review</button>':'')+'</div>';
   }).join('')+'</section></div>'+
   '<div class="cupBottom"><p>Rounds and replays stay in this session. The host clears them after two idle hours or a restart.</p>'+
   '<button id="cupExit">'+(finished?'New cup':'Leave cup')+'</button>'+
   (finished?'':'<button id="cupContinue" class="gold">'+(underway?'Resume round '+cup.round:'Start round '+(cup.round+1))+'</button>')+'</div>';
  preview($('.cupFace'),data,cup.leader);
  if(underway)clock(cup,$('#cupLobbyClock'),()=>page(app,data),ticket+'-'+cup.round);
  body.onclick=async e=>{
   const btn=/** @type {HTMLButtonElement|null} */(e.target.closest('button'));
   if(!btn||btn.disabled)return;
   const saved=ticket;
   const here=()=>saved===ticket&&body.isConnected;
   btn.disabled=true;
   try{
    if(btn.id==='cupContinue'){
     if(!underway)await ask('next',{after:cup.round});
     if(here())watcher.start({cup:ticket});
    }else if(btn.hasAttribute('data-cup-replay')){
     const record=await ask('record',{number:Number(btn.dataset.cupReplay)});
     if(here())watcher.start({record:record.record});
    }else if(btn.id==='cupExit'){
     if(!await question('Clear this practice cup and its three round slots? Other matches and your captain stay as they are.','Clear cup')||!here())return;
     await watcher.request({op:'practice',ticket,action:'release'});
     if(here()){stop();remember('');setup(app,data);}
    }
   }catch(error){if(here())note(error.message);}
   finally{if(btn.isConnected)btn.disabled=false;}
  };
 }
 async function page(app,data){
  stop();
  if(!ticket)return setup(app,data);
  const version=layout(app,'Resuming','Checking this session…');
  try{
   const cup=await ask('status');
   if(version.isConnected)standings(app,data,cup);
  }catch(error){
   if(!version.isConnected)return;
   note(error.message);
   version.innerHTML='<button id="retryCup">Retry</button> <button id="localCup">Start a separate cup</button>';
   $('#retryCup').onclick=()=>page(app,data);
   $('#localCup').onclick=()=>{remember('');setup(app,data);};
  }
 }
 function mount(game,send){
  const cup=game.cup,controls=$('#cupControls');
  document.body.dataset.study='playing';
  document.title='Grandline · Harbor Cup';
  controls.hidden=false;
  controls.innerHTML='<strong>Round '+cup.round+'/3</strong><time id="cupTime" aria-label="Time remaining"></time>'+
   '<button type="button" id="cupHome">Cup</button>'+
   (game.view.result?'':'<button type="button" id="cupResign">Concede</button>');
  $('#cupHome').onclick=()=>{location.hash='cup';};
  if($('#cupResign'))$('#cupResign').onclick=async()=>{
   if(busy||!await question('Concede round '+cup.round+'? This counts as a loss in this practice cup.','Concede')||match!==game||busy)return;
   send('concede');
  };
  clock(cup,$('#cupTime'),()=>{if(match===game)send('state');},ticket+'-'+cup.round);
 }
 function finish(){
  const cup=match.cup,r=cup.results[cup.round-1];
  return '<div class="verdict"><h2>'+outcomeWord(match.view.result,match.view.seat)+'</h2><p>'+
   (r?.reason==='time'?'Time expired':'Round '+cup.round+' of 3')+' · '+score(cup)+'</p></div>'+
   '<div class="spoils"><button class="gold" data-cup-standings>Cup results</button></div>';
 }
 document.addEventListener('click',e=>{if(/** @type {Element} */(e.target).closest('[data-cup-standings]'))location.hash='cup';});
 function prepare(opponents,deck,clock,coach){
  if(!ticket)prepared={opponents,deck,clock,coach};
  location.hash='cup';
 }
 return {page,mount,finish,stop,saved,prepare,roster};
})();
