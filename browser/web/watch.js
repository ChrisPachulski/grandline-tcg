'use strict';
// A recorded match watched again. The server replays the match and sends every step; the page only shows
// the one asked for, on the table the player uses, so it never works out a rule.
const watcher=(()=>{
  const store='grandline.replays';
  const reply=async body=>{
    const response=await fetch('/replay',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({...body,profileDevice:harbor.device})});
    const data=await response.json();
    if(!response.ok)throw Error(data.error);
    return data;
  };
  // A browser that keeps its own history keeps its own recordings too, for the matches that history still lists.
  const own=()=>localRecords.read(store,{});
  async function keep({token}){
    if(own()[token])return;
    try{
      const made=await reply({op:'record',token});
      const listed=new Set([token,...localRecords.read('grandline.matches',[]).map(r=>r.token)]);
      localRecords.write(store,Object.fromEntries(Object.entries({...own(),[token]:made}).filter(([id])=>listed.has(id))));
    }catch{ /* no recording: the match keeps its place in the history, and Replay setup */ }
  }
  // token -> whether it was recorded with the rules in play now.
  async function kept(){
    const {rules,kept:held}=await reply({op:'list'});
    return new Map([...Object.entries(own()).map(([token,made])=>/** @type {[string,boolean]} */([token,made.rules===rules])),...Object.entries(held)]);
  }

  // ---- The replay ----
  let source=null, frames=[], cards={}, settings={}, lines=[], ends=[], turns=[];
  // at: the step on the table. aim: the one asked for, which an animation may still be on its way to.
  let at=0, aim=0, version=0, playing=false, fast=false, open=false;
  const last=()=>frames.length-1;
  const panel=document.createElement('section');
  panel.className='watch';
  panel.setAttribute('aria-label','Replay');
  panel.innerHTML='<header><h2>Replay</h2><span id="watchStep"></span><button type="button" data-tape="close" aria-label="Close the replay" title="Close the replay">'+icon('close')+'</button></header>'+
    '<p id="watchLine" role="status"></p><div class="rivalHand" hidden><small></small><div></div></div>'+
    '<input type="range" id="watchSlide" min="0" step="1" aria-label="Step of the match">'+
    '<div class="tape">'+[['turnBack','first','Start of this turn'],['back','back','One step back'],['play','play','Play'],['forward','forward','One step forward'],['turnOn','last','Start of the next turn']]
      .map(([act,mark,label])=>'<button type="button" data-tape="'+act+'" aria-label="'+label+'" title="'+label+'">'+icon(mark)+'</button>').join('')+
    '<button type="button" data-tape="speed" aria-pressed="false" aria-label="Double speed" title="Double speed">2×</button></div>'+
    '<div class="watchFoot"><select id="watchTurn" aria-label="Go to a turn"></select><button type="button" data-tape="hand" aria-pressed="false"></button></div>';
  const part=selector=>/** @type {any} */(panel.querySelector(selector));

  function state(n,events){
    const {view,ask}=frames[n];
    // A recorded decision has nothing left to press or to choose from.
    return {token:source.key,settings,view,ask:{...ask,choices:[],options:[],cards:[]},cards,events,history:lines.slice(0,ends[n]),replay:true};
  }
  // Puts one step on the table. The next one in order is played as it was seen; any other is simply there.
  async function go(n,moving=false){
    const step=Math.max(0,Math.min(last(),n)), mine=++version, previous=match;
    const lively=moving && step===at+1 && aim===at && !!match?.replay;
    const positions=lively?motion.snapshot():null;
    aim=step;
    if(lively){
      await motion.combat(frames[step].events,cards);
      if(mine!==version)return;
    }else motion.clear();
    at=step;
    match=state(step,lively?frames[step].events:[]);
    render();
    if(!lively)return;
    audioDeck.events(match);
    duelFX.resolve(match.events);
    await motion.settle(positions,previous);
  }
  const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  async function play(){
    if(aim>=last())await go(0);
    playing=true;
    paint();
    while(playing && aim<last()){
      await go(aim+1,true);
      const mine=version;
      await wait(fast?350:700);
      if(mine!==version)return;
    }
    playing=false;
    paint();
  }
  function halt(){playing=false;}
  // The first step of the turn on the table, or of the one before when that is where it stands; and of the next one.
  const turnBack=()=>[...turns].reverse().find(t=>t.at<aim)?.at??0;
  const turnOn=()=>turns.find(t=>t.at>aim)?.at??last();
  function press(act){
    if(act==='play'){
      if(playing){halt();paint();}else play();
      return;
    }
    if(act==='close')return leave();
    if(act==='speed'){fast=!fast;document.body.dataset.rate=fast?'2':'1';}
    else if(act==='hand')shown=!shown;
    else{
      halt();
      go(act==='forward'?aim+1:act==='back'?aim-1:act==='turnBack'?turnBack():turnOn(),act==='forward');
      return;
    }
    paint();
  }
  let shown=false;
  // The computer's hand, once nothing is at stake. It stands in the controls, not on the table: the player never saw it there.
  function rivalHand(){
    const hand=frames[at].rival, box=part('.rivalHand'), name=playerName(false);
    const toggle=part('[data-tape=hand]'), label=shown?'Hide '+name+'’s hand':'Show '+name+'’s hand';
    toggle.innerHTML='<span>'+label+'</span><span aria-hidden="true">Hand</span>';
    toggle.setAttribute('aria-label',label);
    toggle.setAttribute('aria-pressed',String(shown&&!!hand));
    toggle.hidden=!hand;
    box.hidden=!hand||!shown;
    if(box.hidden)return;
    part('.rivalHand small').textContent=name+'’s hand · hidden in the match';
    part('.rivalHand div').innerHTML=hand.map(n=>'<button type="button" data-face="'+esc(n)+'" aria-label="'+esc(cards[n]?.name||n)+'"><img src="/thumb/'+esc(n)+'" alt=""></button>').join('')||'No cards in hand';
  }
  function paint(){
    if(!open || !frames.length)return;
    const {did,view}=frames[at], line=lines[ends[at]-1], r=view.result;
    part('#watchStep').textContent=(at+1)+' / '+frames.length;
    part('#watchLine').textContent=r?(r.draw?'Draw':r.winner===view.seat?'Victory':'Defeat')+' · '+resultWords(r,view.seat,playerName(false)):
      did?'You chose: '+did:line||'The match begins.';
    const slide=part('#watchSlide');
    slide.max=String(last());
    slide.value=String(at);
    slide.setAttribute('aria-valuetext','Step '+(at+1)+' of '+frames.length+(view.turn?', turn '+view.turn:''));
    const toggle=part('[data-tape=play]');
    toggle.innerHTML=icon(playing?'pause':'play');
    toggle.title=playing?'Pause':'Play';
    toggle.setAttribute('aria-label',toggle.title);
    for(const act of ['turnBack','back'])part('[data-tape='+act+']').disabled=!aim;
    for(const act of ['turnOn','forward'])part('[data-tape='+act+']').disabled=aim>=last();
    part('[data-tape=speed]').setAttribute('aria-pressed',String(fast));
    part('#watchTurn').value=String(turns.findLast(t=>t.at<=at)?.at??0);
    rivalHand();
  }
  // render() draws the table anew each time; the controls are one element that moves into it and keeps the focus.
  function mount(){
    const place=$('.watchPlace');
    if(!place)return;
    const focus=panel.contains(document.activeElement)?/** @type {HTMLElement} */(document.activeElement):held;
    place.append(panel);
    paint();
    if(focus && !dialog.open)focus.focus({preventScroll:true});
    held=null;
  }
  // Called before the table is drawn away under the controls, which would drop the focus.
  let held=null;
  function lift(){
    if(!panel.isConnected)return;
    held=panel.contains(document.activeElement)?/** @type {HTMLElement} */(document.activeElement):null;
    panel.remove();
  }
  panel.addEventListener('click',e=>{
    const button=/** @type {HTMLElement|null} */(/** @type {Element} */(e.target).closest('button'));
    if(button?.dataset.tape)press(button.dataset.tape);
    if(button?.dataset.face)face(button.dataset.face);
  });
  panel.addEventListener('input',e=>{
    if(/** @type {HTMLElement} */(e.target).id!=='watchSlide')return;
    // While it is dragged only the count follows: the table is drawn when it is let go, because drawing moves the slider.
    halt();
    const n=Number(part('#watchSlide').value), {view}=frames[n];
    part('#watchStep').textContent=(n+1)+' / '+frames.length;
    part('#watchLine').textContent=view.turn?'Turn '+view.turn+' · '+(view.active_seat===view.seat?'your turn':playerName(false)+'’s turn'):'Opening hands';
  });
  panel.addEventListener('change',e=>{
    const field=/** @type {HTMLInputElement|HTMLSelectElement} */(e.target);
    halt();
    go(Number(field.value));
  });
  document.addEventListener('keydown',e=>{
    if(!open || !frames.length || dialog.open || e.altKey || e.ctrlKey || e.metaKey)return;
    const field=/** @type {Element} */(e.target).closest('input,select,textarea');
    if(field)return;
    if(e.key==='ArrowLeft' || e.key==='ArrowRight'){e.preventDefault();press(e.key==='ArrowLeft'?'back':'forward');}
    if(e.key===' ' && !/** @type {Element} */(e.target).closest('button,a')){e.preventDefault();press('play');}
  });
  document.addEventListener('visibilitychange',()=>{if(document.hidden && playing){halt();paint();}});
  function face(n){
    const c=cards[n];
    if(c)show('<section class="inspect"><img src="/art/'+esc(n)+'" alt="'+esc(c.name)+'"><div><small>'+esc(n)+' · '+esc(c.category)+'</small><h2 id="title">'+esc(c.name)+
      '</h2><p>'+esc(c.effect||'')+'</p><p>'+esc(c.trigger||'')+'</p></div></section>');
  }
  function start(from){
    source={...from,key:'replay '+(from.token||'report'),back:['#table','#history'].includes(location.hash)?location.hash:'#history'};
    dialog.close();
    location.hash='watch';
  }
  const leave=()=>{location.hash=source?.back||'#history';};
  // The page of the replay: menus.js opens it once the catalog is there, and shuts it when another page takes its place.
  async function enter(){
    if(!source){location.replace('#history');return;}
    open=true;
    playing=shown=false;
    frames=[];
    const mine=++version;
    $('#game').innerHTML='<div class="quiet" role="status">Preparing the replay…</div>';
    try{
      const data=await reply({op:'watch',token:source.token,record:source.record});
      if(mine!==version)return;
      ({frames,cards,settings}=data);
      lines=frames.flatMap(f=>f.log);
      let count=0;
      ends=frames.map(f=>count+=f.log.length);
      turns=frames.flatMap(({view},n)=>!n||view.turn!==frames[n-1].view.turn?[{at:n,view}]:[]);
      const name=rivals.profile(settings)?.name||'Computer';
      part('#watchTurn').innerHTML=turns.map(({at:n,view})=>'<option value="'+n+'">'+
        (view.turn?'Turn '+view.turn+' · '+(view.active_seat===view.seat?'You':esc(name)):'Opening hands')+'</option>').join('');
      at=aim=0;
      await go(source.step??0);
      part('[data-tape=play]').focus({preventScroll:true});
    }catch(error){
      if(mine!==version)return;
      $('#game').innerHTML='<div class="quiet"><h2>This match cannot be watched</h2><p>'+esc(error.message)+'</p><a href="'+source.back+'">'+(source.back==='#table'?'Back to the table':'Match history')+'</a></div>';
    }
  }
  function shut(){
    if(!open)return;
    open=playing=fast=false;
    document.body.dataset.rate='1';
    version++;
    frames=[];
    panel.remove();
    if(match?.replay)match=null;
  }
  document.addEventListener('click',e=>{
    const button=/** @type {HTMLElement|null} */(/** @type {Element} */(e.target).closest('[data-watch]'));
    if(!button)return;
    start({token:button.dataset.watch,record:own()[button.dataset.watch]?.record});
  });
  return {keep,kept,enter,shut,mount,lift,start,rate:()=>fast?.5:1};
})();
window.watcher=watcher;
