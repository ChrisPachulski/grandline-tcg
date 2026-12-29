'use strict';
// A practice schedule on this device. Only identifiers and the first result of each day are kept.
// A pinned position still needs its original, verifiable solo recording and that captain's access.
const training=(()=>{
 const examples=[
  ['search','Turn 1','Opening play','You have one active DON!!. How would you use it?','OP13-004','OP09-042'],
  ['defend','Turn 10','Defend your Leader','What would you do with the incoming attack?','ST01-001','ST02-001'],
  ['pressure','Turn 9','Set up an attack','How would you spend seven active DON!!?','ST01-001','ST02-001'],
  ['pick','Turn 1','Choose a card','Which card, if any, would you take?','OP13-004','OP09-042'],
  ['finish','Turn 13','Find the win','How would you start your final push?','ST01-001','ST02-001'],
  ['attack','Turn 9','Play from behind','Can you put pressure on the other Leader?','OP13-004','OP09-042'],
  ['order','Setup','Turn order','You won the roll. Which player should start?','OP13-004','EB05-010'],
  ['mulligan','Setup','Keep or redraw','Would you keep this hand against Buggy?','OP13-004','OP09-042'],
  ['curve','Turn 2','Build a board','Which play makes the most of two DON!!?','OP13-004','EB05-010'],
  ['counter','Turn 6','Spend a Counter','How much of your hand is this battle worth?','ST01-001','ST02-001'],
  ['cost','Turn 6','Pay the cost','Would you trash three cards for this effect?','OP13-004','OP18-079'],
  ['rescue','Turn 6','Back from the Trash','Which Character would you bring back?','OP13-004','OP18-079']
 ].map(([id,turn,title,prompt,you,foe])=>({id,turn,title,prompt,you,foe}));
 const dayMs=86400000;
 const today=()=>{
  const now=new Date();
  return Math.floor(Date.UTC(now.getFullYear(),now.getMonth(),now.getDate())/dayMs);
 };
 const iso=n=>new Date(n*dayMs).toISOString().slice(0,10);
 const dateLabel=n=>new Date(n*dayMs).toLocaleDateString(undefined,{month:'short',day:'numeric',timeZone:'UTC'});
 const dayOf=text=>Math.floor(Date.parse(text+'T00:00:00Z')/dayMs);
 const key=(token,step)=>token+'/'+step;
 const visits=new Map();
 function load(){
  const id=harbor.trainingKey,raw=visits.get(id)||localRecords.read(id,{});
  const pins=Array.isArray(raw.pins)?raw.pins.filter(p=>typeof p?.token==='string'&&Number.isInteger(p.step)&&p.step>=0):[];
  const scores=Object.fromEntries(Object.entries(raw.scores||{}).filter(([,v])=>v&&Number.isInteger(v.day)&&Number.isInteger(v.due)&&v.due>=v.day));
  return {pins,scores,deck:typeof raw.deck==='string'?raw.deck:'',
   date:typeof raw.date==='string'&&/^\d{4}-\d\d-\d\d$/.test(raw.date)&&Number.isFinite(dayOf(raw.date))?raw.date:''};
 }
 function save(record){
  const id=harbor.trainingKey;
  try{localRecords.write(id,record);visits.delete(id);return true;}
  catch{visits.set(id,record);return false;}
 }
 function addSteps(token,steps){
  const state=load();
  const fresh=[...new Set(steps)].filter(i=>Number.isInteger(i)&&i>=0&&
   !state.pins.some(p=>p.token===token&&p.step===i));
  if(!fresh.length)return 'Already saved to training';
  if(state.pins.length+fresh.length>30)return '30 drill limit · Remove a saved drill first';
  state.pins.unshift(...fresh.map(step=>({token,step})));
  return save(state)?'Saved to training':'Saved for this visit';
 }
 function pin(button,token,step){
  const has=p=>p.token===token&&step===p.step;
  const chosen=load().pins.some(has);
  button.textContent=chosen?'Saved to training':'Save as drill';
  button.setAttribute('aria-pressed',String(chosen));
  button.title=chosen?'Remove from training':'Practice this decision without seeing the answer first';
  button.onclick=()=>{
   const state=load();
   if(chosen){
    state.pins=state.pins.filter(p=>!has(p));
    delete state.scores[key(token,step)];
    save(state);
   }else{
    const message=addSteps(token,[step]);
    if(!load().pins.some(has)){button.textContent=message;return;}
   }
   pin(button,token,step);
  };
 }
 function record(id,grade){
  const state=load(),day=today(),last=state.scores[id];
  if(last?.day===day)return 'Your first answer today sets the next review.';
  const interval=grade==='best'?Math.min(7,last?.grade==='best'?7:3):grade==='close'?2:1;
  state.scores[id]={grade,day,due:day+interval};
  return save(state)?'Revisit '+(interval===1?'tomorrow':dateLabel(day+interval))+'.':'Progress lasts for this visit only.';
 }
 // Count the player's own losses, excluding lessons and take-backs exactly as the Records page does.
 // Each selection names a different Leader, where there are enough, and uses an existing tournament list.
 function opponents(history,library,leader='',day=null){
  const events=library.formats.decks.filter(d=>d.event&&!d.problems?.length);
  const played=history.filter(r=>r?.settings&&r.result&&(!leader||r.you===leader)).map(r=>tallies.entry(r)).filter(Boolean).slice(0,20);
  const all=[...new Set(events.map(d=>d.leader))].map(leader=>{
   const games=played.filter(r=>r.opponent===leader);
   return {leader,deck:events.find(d=>d.leader===leader).id,count:games.length,losses:games.filter(g=>g.lost).length};
  });
  all.sort((a,b)=>b.losses-a.losses||b.count-a.count);
  if(day==null||all.length<=3)return all.slice(0,3);
  // Keep one matchup with the most losses. Rotate the rest so a new captain sees different decks each day.
  const hard=all[0].losses?[all[0]]:[];
  const field=all.slice(hard.length),count=3-hard.length;
  return [...hard,...Array.from({length:count},(_,i)=>field[(day*count+i)%field.length])];
 }
 function plan(items,state,day,leader=''){
  const score=item=>state.scores[item.id];
  const done=items.filter(t=>score(t)?.day===day);
  const waiting=items.filter(t=>score(t)?.day!==day);
  const priority=t=>{
   const old=score(t);
   if(old?.due<=day)return old.grade==='again'?0:2;
   if(!old)return t.token?1:3;
   return 4+old.due-day;
  };
  const order=t=>priority(t)*2+(leader&&t.you!==leader?1:0);
  waiting.sort((a,b)=>order(a)-order(b));
  const active=state.date&&dayOf(state.date)>=day,days=active?dayOf(state.date)-day:null;
  const target=days===0?1:days===1?2:3;
  return {target,days,done,waiting,task:waiting[0]||items[0]};
 }
 function calendar(days,today,history,library,leader,start=0){
  if(days==null)return [];
  const offsets=Array.from({length:Math.min(days+1-start,14)},(_,n)=>n+start);
  return offsets.map(n=>{
   const left=days-n,coach=left>3,clock=left<2?null:coach?0:25;
   const rivals=opponents(history,library,leader,today+n);
   const title=left===0?'Event day':left===1?'Review':coach?'Coached cup':'Timed cup';
   const detail=left===0?'One warm-up decision':left===1?'Two practice decisions':coach?'Untimed · Live advice':'25 min per round · No coach';
   return {day:today+n,clock,coach,rivals,title,detail};
  });
 }
 async function page(app,library,history){
  app.innerHTML='<div class="cupFrame" id="practicePlan"><div class="cupHeading"><a class="brand" href="#arenas">'+icon('back')+' Arenas</a>'+
   '<a href="#home" aria-label="Main menu">'+icon('helm')+'</a></div><div id="trainingSheet" class="cupSheet" aria-live="polite">Opening training…</div></div>';
  const sheet=$('#trainingSheet'),state=load(),day=today();
  let held=new Map();
  if(state.pins.length){
   try{held=await watcher.kept();}catch{/* Keep unavailable pins for when the host returns. */}
   if(!sheet.isConnected)return;
  }
  const personal=state.pins.flatMap(({token,step})=>{
   const r=history.find(m=>m.token===token);
   if(!r||!held.get(token))return [];
   return [{token,step,id:key(token,step),turn:'Step '+(step+1),title:'Your match',you:r.you,foe:r.opponent,
    prompt:'How would you play this position now?'}];
  });
  const items=[...personal,...examples];
  const name=id=>library.cards[id]?.name||id;
  const picture=n=>'<img alt="" src="/art/'+esc(n)+'">';
  const lists=harborCup.roster(library);
  const start=item=>{
   if(item.token)watcher.retry(item.token,item.step,item);
   else watcher.start({quiz:item,example:true,drill:item.id});
  };
  function draw(offset=0){
   const deck=lists.find(d=>d.id===state.deck),leader=deck?.leader||'';
   const {target,days,done,task}=plan(items,state,day,leader);
   const opened=$('#practiceWeek')?.open||false;
   const schedule=calendar(days,day,history,library,leader,offset);
   const first=offset?calendar(days,day,history,library,leader)[0]:schedule[0];
   const rivals=first?.rivals||opponents(history,library,leader);
   const paired=rivals.filter(r=>r.losses);
   const full=done.length>=target;
   const phase=days==null?'Daily practice':days===0?'Event day':days+' day'+(days===1?'':'s')+' until your event';
   const book=task.turn;
   const guide=days==null?'Set an event date for a lighter final session.':days===0?'One warm-up today. Keep the rest of your time for the event.':
    days===1?'Two decisions today. Revisit difficult positions before the event.':
    days<=3?'Finish three decisions, then try a timed cup without advice.':'Build a daily habit. Revisit misses tomorrow and strong moves after three days.';
   const item=(m,i)=>{
    const note=state.scores[m.id],attempted=note?.day===day,due=note&&note.due<=day;
    const status=attempted?'Today · '+({best:'Top choice',again:'Revisit',close:'Close call',played:'Practiced'}[note.grade]||'Practiced'):
     due?'Due today':note?'Next · '+dateLabel(note.due):m.token?'Saved':m.turn;
    return '<button type="button" class="lessonLine" '+(m.token?'data-personal="'+i+'"':'data-drill="'+m.id+'"')+'>'+
     '<i class="lessonCards">'+picture(m.you)+picture(m.foe)+'</i><span><strong>'+esc(m.token?name(m.you)+' vs '+name(m.foe):m.title)+'</strong>'+
     '<span>'+esc(m.token?m.turn+' · '+status:status)+'</span></span>'+(attempted?icon('check'):icon('forward'))+'</button>';
   };
   const next=state.scores[task.id];
   const why=next?.due<=day?'Ready to revisit':task.token?'From your replay':full?'Extra practice':leader&&task.you!==leader?'General practice':'Up next';
   const prepare=row=>harborCup.prepare((row?.rivals||rivals).map(r=>r.deck),deck?.id,row?.clock,row?.coach);
   const range=days>=14?'<label class="scheduleRange">Show dates<select id="planDates">'+
    Array.from({length:Math.min(53,Math.floor(days/14)+1)},(_,i)=>{
     const start=14*i,end=Math.min(days,start+13);
     return '<option value="'+start+'"'+(start===offset?' selected':'')+'>'+dateLabel(day+start)+(start===end?'':' – '+dateLabel(day+end))+'</option>';
    }).join('')+'</select></label>':'';
   const week=schedule.length?'<details id="practiceWeek"'+(opened?' open':'')+'><summary>Practice schedule · '+dateLabel(day)+' to '+dateLabel(day+days)+'</summary>'+range+
    '<ol>'+schedule.map((d,i)=>'<li data-plan-day="'+d.day+'"><time datetime="'+iso(d.day)+'">'+(d.day===day?'Today':dateLabel(d.day))+'</time>'+
    '<div><strong>'+d.title+'</strong><small>'+d.detail+'</small></div>'+
    '<p>'+(d.clock==null?'':d.rivals.map(r=>esc(name(r.leader))).join(' · '))+'</p>'+
    (d.clock==null||harborCup.saved()?'':'<button type="button" data-set-day="'+i+'">Set up</button>')+'</li>').join('')+'</ol>'+
    '<p>Suggestions update from your results. Each cup opens in setup. You decide when to deal.</p></details>':'';
   const detail=harborCup.saved()?'Your cup is already in progress.':paired.length?
    'Includes opponents you lost to in your last 20 counted games'+(leader?' as '+name(leader):'')+'.':
    'Face three tournament lists'+(leader?' as '+name(leader):'')+'. You can change any choice before the deal.';
   sheet.innerHTML='<div class="planHead"><div><small>'+esc(phase)+'</small><h1>Training</h1></div>'+
    '<div class="planFields"><label>Practice deck<select id="planDeck"><option value="">All my Leaders</option>'+
    lists.map(d=>'<option value="'+esc(d.id)+'"'+(d===deck?' selected':'')+'>'+esc(name(d.leader)+' · '+d.name)+'</option>').join('')+
    '</select></label><label>Event date<input type="date" id="eventDate" value="'+esc(state.date)+'" min="'+iso(day)+'" max="'+iso(day+730)+'"></label></div></div>'+
    '<p id="dateResult">'+esc(guide)+'</p>'+week+
    '<div class="dailyLayout"><section class="dailyPick"><div class="dailyTally"><strong>'+(full?'Session complete':'Today')+'</strong><span>'+
    (done.length>target?done.length+' practiced':done.length+' of '+target+(target===1?' decision':' decisions'))+'</span></div><div class="drillMeter" aria-hidden="true">'+
    Array.from({length:target},(_,n)=>'<i'+(n<done.length?' class="filled"':'')+'></i>').join('')+'</div>'+
    '<div class="nextDrill"><div>'+picture(task.you)+'</div><div><small>'+why+' · '+book+'</small><h2>'+esc(task.title)+'</h2><p>'+esc(task.prompt)+'</p></div></div>'+
    '<button type="button" class="gold" id="startDrill">'+(full?'Play another decision':'Start challenge')+icon('forward')+'</button>'+
    '<p>Pick your move first. See the coach’s comparison before you play it.</p></section>'+
    '<section class="planCup"><small>Three rounds · '+(first?.clock!=null&&!harborCup.saved()?first.detail:'Practice only')+'</small><h2>Harbor Cup</h2>'+
    '<p>'+esc(detail)+'</p>'+
    '<div class="goals"'+(harborCup.saved()?' hidden':'')+'>'+rivals.map(r=>'<div data-opponent="'+esc(r.deck)+'">'+picture(r.leader)+'<div><strong>'+esc(name(r.leader))+'</strong><small>'+
     (r.count?r.losses+' lost in '+r.count:'Tournament list')+'</small></div></div>').join('')+'</div>'+
    '<button type="button" id="planCup">'+icon('star')+(harborCup.saved()?'Resume cup':'Set up cup')+'</button></section></div>'+
    (personal.length?'<h2>From your matches</h2><div class="drillLibrary">'+personal.map(item).join('')+'</div>':'')+
    '<h2>Practice positions</h2><div class="drillLibrary">'+examples.map(item).join('')+'</div>'+
    '<p class="trainingHelp"><a href="#history">Match history '+icon('forward')+'</a> Choose a finished solo match, open Review and save a decision as a drill. Progress stays on this device.</p>';
   $('#startDrill').onclick=()=>start(task);
   if($('#planDates'))$('#planDates').onchange=e=>{draw(Number(e.target.value));$('#planDates').focus();};
   $('#planDeck').onchange=e=>{
    state.deck=e.target.value;
    const kept=save(state);draw();
    if(!kept)$('#dateResult').textContent='Storage unavailable. The deck choice applies to this visit only.';
   };
   $('#eventDate').onchange=e=>{
    const value=e.target.value;
    if(!e.target.validity.valid||value&&dayOf(value)<day)return;
    state.date=value;
    const kept=save(state);draw();
    if(!kept)$('#dateResult').textContent='Storage unavailable. The date applies to this visit only.';
   };
   $('#planCup').onclick=()=>prepare(first);
   for(const button of /** @type {NodeListOf<HTMLButtonElement>} */(sheet.querySelectorAll('[data-set-day]'))){
    button.onclick=()=>prepare(schedule[Number(button.dataset.setDay)]);
   }
   for(const button of /** @type {NodeListOf<HTMLButtonElement>} */(sheet.querySelectorAll('[data-drill],[data-personal]'))){
    button.onclick=()=>start(button.dataset.drill?examples.find(m=>m.id===button.dataset.drill):personal[Number(button.dataset.personal)]);
   }
  }
  draw();
 }
 function panel(title,heading,body,foot){
  closeup.hide();
  show('<section class="studySheet"><div class="studyHeading">'+icon('book')+'<div><h2 id="title">'+esc(title)+'</h2><p>'+esc(heading)+'</p></div></div>'+
   '<div class="studyBody" id="answerPanel">'+body+'</div><div class="studyFoot">'+foot+'</div></section>','studyDialog challengeSheet');
 }
 const done='<button id="answerDone">Back to training</button>';
 const leave=()=>{dialog.close();location.hash='training';};
 function pick(quiz,submit){
  panel(quiz.title,quiz.prompt,'<label for="myAnswer">Your move</label><select id="myAnswer"><option value="" selected disabled>Choose a move…</option>'+
   match.ask.choices.map(m=>'<option value="'+m.n+'">'+esc(said(m))+'</option>').join('')+'</select>'+
   '<p>Use the table or choose one of the legal moves here. You can still change your mind.</p>',
   '<button id="quizTable">View table</button><button class="gold" id="sendAnswer" disabled>Check my move</button>');
  $('#quizTable').onclick=()=>dialog.close();
  const moves=$('#myAnswer'),send=$('#sendAnswer');
  moves.onchange=()=>{send.disabled=!moves.value;};
  send.onclick=()=>{if(moves.value)submit({op:'move',choice:Number(moves.value)});};
 }
 async function answer(quiz,game,ticket,move,commit){
  const listed=game.ask.choices;
  const selected=listed.find(c=>c.n===move.choice)||listed.find(c=>move.answer&&Object.entries(move.answer).every(([k,v])=>JSON.stringify(c[k])===JSON.stringify(v)));
  const caption=selected?liveCoach.label(selected):'Your chosen answer';
  panel('Your answer',quiz.prompt,'<h3>'+esc(caption)+'</h3><p>Checking this move…</p>',done);
  const box=$('#answerPanel'),id=harbor.trainingKey;
  $('#answerDone').onclick=leave;
  let report;
  try{if(selected)report=await watcher.hint(game.token,game.ask.decision,ticket,{forecast:true,focus:selected.n});}
  catch{/* The player can still continue with their own move. */}
  if(match!==game||location.hash!=='#watch'||id!==harbor.trainingKey||!box.isConnected||!dialog.open)return;
  const result=report?.decision===game.ask.decision?report.forecast:null;
  const row=selected&&result?.rows.find(r=>r.choice===selected.n);
  const first=row&&result.rows[0],best=first&&listed.find(m=>m.n===first.choice);
  const same=best&&row.choice===first.choice;
  const unclear=best&&(first.chance<.01||result.rows.length<2);
  const grade=!best||unclear?'played':same?'best':row.close?'close':'again';
  const title={best:'Top choice',close:'Close call',again:'A move to revisit',played:'Decision recorded'}[grade];
  const other=same?(result.rows.find(r=>r!==first&&listed.find(c=>c.n===r.choice)?.do==='end_turn')||result.rows[1]):first;
  const alternative=other&&listed.find(m=>m.n===other.choice);
  const resultLine=(who,m,r)=>{
   const card=m&&(lookup(m.card)||lookup(m.cards?.[0]));
   return '<div class="answerRow">'+(card?'<img src="/art/'+esc(card.number)+'" alt="">':'')+
    '<div><small>'+who+(card?' · '+esc(card.number):'')+'</small><h3>'+esc(m?liveCoach.label(m):caption)+'</h3></div>'+
    (r?'<b>'+esc(liveCoach.chance(r.chance))+'</b>':'')+'</div>';
  };
  const status=selected?record(quiz.id,grade):'Only a listed answer can be compared.';
  const reason=best?liveCoach.consequence({game,report},selected):'';
  const focus=best||selected,card=focus?.do==='play_card'&&lookup(focus.card);
  const takeaway=focus?liveCoach.facts(focus)[0]:'';
  const text=card&&info(card)?.effect;
  panel(selected?title:'Practice this answer',quiz.prompt,
   resultLine('Your move',selected,row)+(alternative?resultLine(same?'Another option':'Highest estimate',alternative,other):'')+
   (reason?'<p class="answerTrade">'+esc(reason)+'</p>':'')+'<p>'+esc(takeaway)+'</p>'+
   (text?'<p class="answerRule">'+esc(text)+'</p>':'')+
   '<p class="studyCaveat">'+(best?'Estimated win chances on '+result.samples+' sampled deals, up to two turns. '+(unclear?'No clear winning line. ':''):
    'No estimate for this choice. ')+esc(status)+'</p>',done+'<button id="tryAnswer" class="gold">Play my move</button>');
  $('#answerDone').onclick=leave;
  $('#tryAnswer').onclick=()=>{dialog.close();commit();};
 }
 return {page,pin,pick,answer,plan,opponents,addSteps};
})();
