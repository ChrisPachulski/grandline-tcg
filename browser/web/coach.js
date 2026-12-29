'use strict';
// Live guidance is opt-in and isolated. The only executable value is an index the engine just offered.
// Never turn the contents of an estimate, a printed card description or a delayed response into a play.
const liveCoach=(()=>{
 const key='grandline.liveCoach',stored=localRecords.read(key,{});
 let on=stored.on===true,active=null,job=null;
 const enabled=()=>on;
 const chance=n=>n>.99?'>99%':n<.01?'<1%':Math.round(n*100)+'%';
 const format=n=>n.toLocaleString('en-US');
 const short=text=>String(text||'').replace(/ #\d+/g,'').replace(/\s*\(cost \d+\)$/,'').replace(/^Pick: /,'Choose ');
 const offer=(game,n)=>game.ask.choices.find(c=>c.n===n);
 const valid=s=>s&&s===active&&s.game===match&&on&&s.node.isConnected&&location.hash===s.route;
 function label(m){
  if(m.do==='give_don'&&m.card===match.view.you.leader.id)return 'Give 1 DON!! to your Leader';
  const text=short(said(m));
  if(m.card&&match.ask.choices.some(c=>c.card&&m.card!==c.card&&short(said(c))===text))return text+' #'+m.card;
  return text;
 }
 function unmark(){
  for(const n of document.querySelectorAll('[data-advised]'))n.removeAttribute('data-advised');
  for(const n of document.querySelectorAll('.coachPin'))n.remove();
 }
 function hide(){
  active=null;
  $('#liveTip')?.remove();
  delete document.body.dataset.tutor;
  unmark();
 }
 function enable(value){
  on=!!value;
  try{localRecords.write(key,{on});}catch{ /* Session only. */ }
  if(!on)hide();
  else if(match?.view&&['#watch','#table'].includes(location.hash))study.remountCoach();
 }
 function mark(m){
  const paint=(id,mode)=>{
   if(!id)return;
   for(const el of /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('main [data-card="'+id+'"]'))){
    if(el.closest('.miss,.source'))continue;
    el.dataset.advised=mode;
    if(mode==='move'&&!el.querySelector('.coachPin'))el.insertAdjacentHTML('beforeend','<i class="coachPin" aria-hidden="true">'+icon('rose')+'</i>');
   }
  };
  paint(m.card,'move');
  for(const id of m.cards||[])paint(id,'move');
  paint(m.target,'target');
  for(const el of /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('main [data-move="'+m.n+'"]')))el.dataset.advised='move';
 }
 const objectFor=m=>lookup(m.card)||lookup(m.cards?.[0])||match.ask.source||match.ask.card;
 const dataFor=m=>{const c=objectFor(m);return c?.number?info(c):null;};
 function facts(m){
  const {you,opponent}=match.view,c=objectFor(m),r=dataFor(m),target=lookup(m.target);
  const active=you.don_active;
  const reserves=you.hand.filter(n=>n.id!==m.card).reduce((a,n)=>a+(Number(info(n)?.counter)||0),0);
  const bank=()=>reserves?'The other cards in hand show +'+format(reserves)+' Counter in total.':'No other printed Counter power remains in hand.';
  switch(m.do){
   case 'play_card':{
    const free=active-m.cost;
    return ['Spend '+m.cost+' DON!! and keep '+free+' active.',
     r?.counter?'Playing this card gives up its +'+format(r.counter)+' Counter. '+bank():
     m.category==='character'&&full()?'Choose a Character to trash to make room.':bank()];
   }
   case 'give_don':{
    const gain=c?.power+1000,versus=gain-opponent.leader.power;
    const canAttack=match.ask.choices.some(n=>n.do==='attack'&&n.card===m.card&&n.target===opponent.leader.id);
    const pressure=canAttack&&versus>=0?'Into their '+format(opponent.leader.power)+' Leader, they would need more than +'+format(versus)+' power to hold without a block.':
     'Check whether that card can attack this turn.';
    return [c?.power!=null?format(c.power)+' → '+format(gain)+' power. Keep '+(active-1)+' DON!! active.':'Keep '+(active-1)+' DON!! active.',
     pressure+' Card effects can change these totals.'];
   }
   case 'attack':{
    const delta=c&&target?c.power-target.power:null;
    const blockers=opponent.character_area.filter(o=>!o.rested&&o.keywords?.some(s=>s.toLowerCase()==='blocker')).length;
    return [delta==null?'Compare the two printed powers.':format(c.power)+' into '+format(target.power)+'. '+
      (delta>=0?'They need +'+format(Math.floor(delta/1000+1)*1000)+' to hold in 1,000-point steps.':'You are '+format(-delta)+' short before effects.'),
     (blockers?blockers+' active '+(blockers===1?'Blocker is':'Blockers are')+' visible. ':'')+'The attack rests '+(r?.name||'your card')+'. Effects can change the result.'];
   }
   case 'block':return ['Redirect the attack and rest this Blocker.',bank()];
   case 'no_block':return ['Leave the attack on its current target.','Your Blockers stay available for another attack. Review the incoming power before committing a Counter.'];
   case 'no_counter':return ['Finish countering and keep your cards.',bank()];
   case 'counter':return [astray(m)?'This Counter targets a different card.':m.counter?'Add +'+format(m.counter)+' power for this battle.':'Check the Event cost before committing.',bank()];
   case 'end_turn':return ['Pass with '+active+' DON!! active.',bank()];
   case 'keep_hand':case 'redraw_hand':{
    const early=you.hand.filter(c=>{const face=info(c);return face?.category==='character'&&Number(face.cost)<=2;});
    return ['Your hand has '+early.length+(early.length===1?' Character':' Characters')+' costing 2 or less.',m.do==='keep_hand'?'You give up the redraw.':'You return the entire hand and keep the next five.'];
   }
   case 'pick_cards':return [m.cards.length?'Take '+m.cards.length+' of '+match.ask.options.length+' eligible cards.':'Choose no cards for this effect.',
    r?.counter?'This printing has +'+format(r.counter)+' Counter.':match.ask.text||'Only the cards with a Choose control can be taken.'];
   case 'go_first':return ['Start with 1 DON!! and no opening draw.','Your opponent will have two DON!! on their first turn.'];
   case 'go_second':return ['Start with 2 DON!! and an opening draw.','Your opponent gets the first turn.'];
   case 'skip_trigger':return ['Take the Life card into your hand.','You keep the card instead of using its Trigger.'];
   default:return [m.text||match.ask.text||'Review the available answers.',r?.effect||'The table checks every choice.'];
  }
 }
 function status(s,chosen){
  const rows=s.report?.forecast?.rows||[],row=rows.find(r=>r.choice===chosen.n);
  if(!row)return 'Legal move';
  if(rows.length===1)return 'One move scored';
  if(rows[0].chance<.01)return 'No safe line found';
  if(row===rows[0])return rows[1]?.close?'Close call':'Admiral’s pick';
  if(row.close)return 'Close to the lead';
  return Math.round((rows[0].chance-row.chance)*100)+' points below the lead';
 }
 function consequence(s,m){
  const rows=s.report?.forecast?.rows||[],r=rows.find(r=>r.choice===m.n);
  if(!r||rows.length<2)return '';
  const alternative=r===rows[0]?rows.find(row=>offer(s.game,row.choice)?.do==='end_turn'&&row!==r)||rows[1]:rows[0];
  const delta=[['life','Life',1],['rivalLife','opponent Life',-1],['board','Characters',1],['hand','cards in hand',1],
   ['rivalBoard','opposing Characters',-1],['rivalHand','cards in their hand',-1]].map(([key,name,sign])=>({name,v:r[key]-alternative[key],sign:Number(sign)}));
  const changes=delta.filter(x=>Math.abs(x.v)>=.15).sort((a,b)=>Math.abs(b.v)-Math.abs(a.v));
  const gain=changes.find(x=>x.sign*x.v>0),cost=changes.find(x=>x.sign*x.v<0);
  const other=offer(s.game,alternative.choice);
  const against=other.do==='end_turn'?'passing':'“'+label(other)+'”';
  if(!changes.length)return 'The projected resources are similar to '+against+'.';
  const amount=x=>{
   const count=Math.abs(x.v).toFixed(1),name=count==='1.0'?String(x.name).replace('Characters','Character').replace('cards','card'):x.name;
   return (count==='1.0'?'1':count)+(x.v>0?' more ':x.name.includes('Life')?' less ':' fewer ')+name;
  };
  return 'Compared with '+against+', this line averages '+[gain,cost].filter(Boolean).map(amount).join(' and ')+'.';
 }
 // Totals come from sampled games. No simulated draw, looked-at face or hidden answer can appear here.
 function patterns(s,m,row){
  const result=row?.outcomes;
  if(!result)return [];
  const lines=[],n=s.report.forecast.samples;
  if(result.searches)lines.push(['A choice from your deck',result.searches+' of '+n+' deals included an eligible pick.']);
  if(m.do==='attack'){
   const events=[result.blocks+' blocks',result.counters+' with a Counter',result.lifeHits+' with Life lost'];
   lines.push(['This attack in '+n+' deals',events.join(' · ')]);
  }else if(['block','counter','no_block','no_counter'].includes(m.do)){
   lines.push(['This battle in '+n+' deals','Your Life fell in '+result.lifeHits+'. You lost the game within two turns in '+result.losses+'.']);
  }
  if(result.next!=null&&result.frequency>=n/4){
   const follow=offer(s.game,result.next);
   if(follow)lines.push(['Next main action · '+result.frequency+' of '+n,label(follow)]);
  }
  if(result.wins||result.losses){
   const unresolved=n-result.wins-result.losses;
   lines.push(['Two-turn results',result.wins+' won · '+result.losses+' lost'+(unresolved?' · '+unresolved+' other':'')]);
  }
  return lines;
 }
 function compose(s){
  if(!valid(s))return;
  const box=s.node,report=s.report,c=offer(s.game,report?.choice),rows=report?.forecast?.rows;
  box.dataset.ready=rows?'model':c?'hint':'guide';
  const first=c?facts(c)[0]:'Compare legal moves for this decision.';
  const observed=c&&rows?patterns(s,c,rows[0])[0]:null;
  const name=c?label(c):'Move guide';
  const tag=c&&rows?status(s,c):c?'Admiral':'Your options';
  const cta=rows?'Compare moves':'Open guide';
  box.innerHTML='<span class="tipTitle">'+icon('rose')+esc(tag)+(rows?'<b title="Estimated win chance">'+esc(chance(rows[0].chance))+'</b>':'')+'</span>'+
    '<strong>'+esc(name)+'</strong><span class="tipReason">'+esc(first)+'</span>'+
    (observed?'<span class="tipForecast">'+esc(observed[0].startsWith('Next')?'Next main action · '+observed[1]:observed[1])+'</span>':'')+
    '<span class="tipMore">'+cta+icon('forward')+'</span>';
  box.title=(c?'Admiral · '+name+' · ':'')+first+' '+cta;
  box.setAttribute('aria-label',box.title);
  unmark();
  if(c)mark(c);
 }
 function mount(eligible,ticket){
  // Rotating the screen rebuilds the table, even with a comparison open. The dialog and its in-flight
  // probes belong to the decision, not to the old dock. Keep them only across a layout change.
  const previous=active&&active.game===match&&active.ticket===ticket&&active.route===location.hash&&
   active.node.dataset.step===String(match.ask.decision)?active:null;
  hide();
  if(!previous&&dialog.open&&dialog.classList.contains('forecastDialog'))dialog.close();
  if(!on||!eligible||!match?.ask?.yours||match.players||match.replay||!match.ask.choices?.length)return;
  const game=match;
  if((game.cup&&!game.cup.assisted)||(!game.practice&&game.settings.mode!=='bot'))return;
  const area=$('.tray')||$('.opening')||$('.tucked>.mat')||$('.table>aside .moves');
  if(!area)return;
  const node=document.createElement('button');
  node.id='liveTip';node.type='button';node.dataset.step=String(game.ask.decision);
  node.innerHTML='<span class="tipTitle">'+icon('rose')+' Admiral</span><strong>Reading the table…</strong>';
  node.setAttribute('aria-live','polite');
  if(area.matches('.tray'))area.querySelector('footer').prepend(node);
  else if(area.matches('.moves'))area.prepend(node);
  else area.append(node);
  document.body.dataset.tutor='on';
  const s=previous||{node,game,ticket,route:location.hash,report:null};
  s.node=node;active=s;
  node.onclick=()=>open();
  if(s.report){compose(s);return;}
  // Reuse the answer for redraws of exactly this decision. A changed token after Undo always starts fresh.
  const id=[game.token,game.ask.decision,ticket].join('/');
  if(job?.id!==id)job={id,promise:watcher.hint(game.token,game.ask.decision,ticket,{forecast:true}).catch(()=>null)};
  job.promise.then(report=>{
   if(!valid(s))return;
   if(report&&report.decision===game.ask.decision&&offer(game,report.choice))s.report=report;
   compose(s);
  });
 }
 function open(){
  const s=active;
  if(!valid(s)||busy)return;
  if(!s.report?.forecast)return study.openGuide();
  closeup.hide();
  const {game}=s,choices=game.ask.choices;
  const move=n=>offer(game,n);
  let selected=s.report.choice,probe=0;
  show('<section class="studySheet coachSheet"><div class="studyHeading">'+icon('rose')+'<div><h2 id="title">Compare moves</h2>'+
   '<p>'+(game.view.turn?'Turn '+game.view.turn:'Opening')+' · '+esc(heading(game.ask)||'Your decision')+' · '+game.view.you.don_active+' active DON!!</p></div></div>'+
   '<div class="studyBody"><div class="coachColumns"><div><h3>Estimated win chance</h3><div id="coachRows"></div>'+
   '<label for="probeMove">Check another legal move</label><select id="probeMove">'+
   choices.map(m=>'<option value="'+m.n+'">'+esc(said(m))+'</option>').join('')+'</select></div>'+
   '<div id="coachReason" aria-live="polite"></div></div>'+
   '<p class="forecastMethod">Admiral models both sides for up to two turns using the same '+s.report.forecast.samples+' sampled deals for each move. Hidden cards are randomized. These are estimates. Close calls can go either way.</p></div>'+
   '<div class="studyFoot"><button id="disableCoach">Coach off</button><button id="closeCoach">Back to table</button>'+
   '<button id="commitCoach" class="gold">Play selected move</button></div></section>','studyDialog forecastDialog');
  const panel=$('#coachReason'),rowsBox=$('#coachRows'),control=$('#probeMove'),go=$('#commitCoach');
  const present=()=>valid(s)&&panel.isConnected&&dialog.open;
  function fill(){
   const m=move(selected),data=s.report.forecast,rows=data.rows;
   const row=rows.find(r=>r.choice===selected),c=objectFor(m),face=dataFor(m),details=facts(m);
   control.value=String(selected);
   const list=rows.slice(0,4);
   if(row&&!list.includes(row))list.push(row);
   rowsBox.innerHTML=list.map(r=>{
    const a=move(r.choice);
    return '<button type="button" class="forecastRow" aria-pressed="'+(r.choice===selected)+'" data-option="'+r.choice+'">'+
     '<span>'+esc(label(a))+'</span> <strong>'+esc(chance(r.chance))+'</strong>'+
     '<i><b style="width:'+Math.max(1,r.chance*100)+'%"></b></i></button>';
   }).join('');
   const projection=row?'<div class="expected"><small>Two-turn average · You vs opponent</small><dl>'+[
    ['Life',row.life,row.rivalLife],['Hand',row.hand,row.rivalHand],['Characters',row.board,row.rivalBoard]
   ].map(([key,x,y])=>'<div><dt>'+key+'</dt><dd>'+x.toFixed(1)+' <span>vs '+y.toFixed(1)+'</span></dd></div>').join('')+'</dl><p>'+esc(consequence(s,m))+'</p></div>':'';
   const text=m.text||face?.effect||game.ask.text;
   const effects=text&&!details.includes(text);
   const pattern=patterns(s,m,row).slice(0,2).map(([title,text])=>
    '<div class="coachPattern"><small>'+esc(title)+'</small><p>'+esc(text)+'</p></div>').join('');
   panel.innerHTML='<button id="coachList" type="button">'+icon('back')+' All moves</button><div class="coachFace">'+(face?'<img alt="'+esc(face.name)+'" src="/art/'+esc(c.number)+'">':'')+
    '<div><small>'+esc(status(s,m))+(face?' · '+esc(c.number):'')+'</small><h3>'+esc(label(m))+'</h3><p>'+esc(details[0])+'</p></div></div>'+
    (effects&&m.do==='play_card'?'<p class="coachWords">'+esc(text)+'</p>':'')+
    '<p class="tacticCost">'+esc(details[1])+'</p>'+pattern+projection+
    (effects&&m.do!=='play_card'?'<details class="coachText"><summary>Read the effect</summary><p>'+esc(text)+'</p></details>':'')+
    '<p role="status" id="probeStatus"></p>';
   $('#coachList').onclick=()=>$('.forecastDialog .studyBody').scrollTo(0,0);
   go.textContent=label(m).length<29?label(m):'Play selected move';
  }
  const inspectChoice=async n=>{
   if(!present()||!move(n))return;
   const request=++probe;selected=n;fill();
   if($('#coachList').offsetWidth)panel.scrollIntoView({block:'start'});
   if(s.report.forecast.rows.some(r=>r.choice===n))return;
   $('#probeStatus').textContent='Comparing this move on the same deals…';
   try{
    const answer=await watcher.hint(game.token,game.ask.decision,s.ticket,{forecast:true,focus:n});
    if(!present()||request!==probe)return;
    if(answer.decision===game.ask.decision&&answer.forecast?.rows.some(r=>r.choice===n)){s.report=answer;compose(s);fill();return;}
   }catch{ /* The selected move stays available on its own. */ }
   if(present()&&request===probe)$('#probeStatus').textContent='No estimate for this choice.';
  };
  rowsBox.onclick=e=>{const b=/** @type {HTMLElement} */(e.target).closest('.forecastRow');if(b)inspectChoice(Number(b.getAttribute("data-option")));};
  control.onchange=()=>inspectChoice(Number(control.value));
  $('#closeCoach').onclick=()=>dialog.close();
  $('#disableCoach').onclick=()=>{dialog.close();enable(false);};
  go.onclick=()=>{
   if(!present()||busy||!move(selected))return;
   dialog.close();
   press(selected);
  };
  fill();
 }
 return {mount,hide,enable,enabled,open,label,facts,chance,consequence};
})();
