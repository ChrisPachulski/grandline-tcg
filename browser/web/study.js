'use strict';
// A replay owns its source frames. The player can move on a different table without replacing a game, writing
// history, or carrying the computer's revealed hand onto the board. The server owns every choice on that table.
const study=(()=>{
  let session=null, flight=null, current=0;
  const bar=$('#studyBar');
  const on=which=>!!which && session===which && location.hash==='#watch';
  const number=n=>n.toLocaleString('en-US');
  // A sample of possible hands cannot guarantee an outcome. Keep the endpoints visibly approximate.
  const pct=n=>n>.99?'&gt;99%':n<.01?'&lt;1%':Math.round(n*100)+'%';
  const turn=f=>f.view.turn?'Turn '+f.view.turn:'Opening';
  const clean=s=>String(s||'').replace(/ #\d+/g,'');
  const label=(s,i)=>s.frames[i+1]?.did||'Concede';
  const option=(id,text,mark='')=>'<button type="button" id="'+id+'">'+(mark?icon(mark):'')+'<span>'+text+'</span></button>';
  const field=(seat,id)=>[seat.leader,...seat.character_area,...seat.stage_area].find(c=>c.id===id);
  const decision=(s,i)=>s.picks.includes(i)?i:s.picks.findLast(n=>n<i)??s.picks[0];
  // The two Leaders on the cover are the ones in study-example.json. A full history leaves the space to its matches.
  const invite=empty=>empty?
    '<section class="studyIntro"><div><small>'+icon('rose')+' Example match · Veteran</small><h2>Sabo vs Buggy</h2>'+
    '<p>You have 9 active DON!! How many does Zoro need to take a Life from Buggy?</p>'+
    '<button type="button" id="studyExample" class="gold">Practice turn 9 '+icon('forward')+'</button></div>'+
    '<div class="studyPair" aria-hidden="true"><img src="/art/OP13-004" alt=""><i>vs</i><img src="/art/OP09-042" alt=""></div></section>'+
    '<div class="studyEmpty"><div><strong>No completed matches yet</strong><p>Finish a solo match to review it here and try different moves.</p></div>'+
    '<button type="button" data-solo>Play solo</button></div>':
    '<button type="button" id="studyExample" class="studyLink"><i>'+icon('rose')+'</i><span><strong>Practice turn 9</strong>'+
    '<span>Sabo vs Buggy · Test the same attack with different amounts of DON!!</span></span><b>Try an example '+icon('forward')+'</b></button>';
  bar.innerHTML='<span class="studyReplay">'+option('studyReview','Review','rose')+option('studyTry','Try here','play')+'</span>'+
    '<span class="studyPlaying"><strong>Practice</strong>'+
    '<button type="button" id="studyUndo" aria-label="Undo practice move" aria-keyshortcuts="Z" title="Undo practice move (Z)">'+icon('back')+'<span>Undo</span></button>'+
    '<button type="button" id="studyReset" aria-label="Restart practice" title="Restart from this decision">'+icon('again')+'<span>Restart</span></button>'+
    option('studyCompare','Compare','tiles')+option('studyReturn','Replay','time')+'</span><span id="cupControls" hidden></span>'+
    '<span id="quizControls" hidden><strong>Challenge</strong><button type="button" id="quizMoves">Choose move</button>'+
    '<button type="button" id="quizExit">Training</button></span>';

  function round(state,reply,ticket){
    session={ticket,reply,cup:true,attacks:[],pause:()=>{}};
    match=state;
    render();
    if(state.ask.kind==='waiting')run('advance');
  }

  function load(data,reply,pause,seek,recordToken){
    if(!data.study)return;
    const picks=data.frames.flatMap((f,i)=>f.ask.yours&&!f.view.result?[i]:[]);
    if(!picks.length)return;
    session={...data.study,frames:data.frames,cards:data.cards,picks,reply,pause,seek,report:null,trials:new Map(),selected:0,chosen:0,
      level:data.settings.level,example:data.example,recordToken};
  }
  function mount(at){
    islands.mounted();
    guideButton.hidden=!match?.ask?.yours||!match.ask.choices?.length||!!match.replay||!!match.players||
      session?.quiz||(match.cup&&!match.cup.assisted)||!(match.practice||(location.hash==='#table'&&match.settings.mode==='bot'));
    liveCoach.mount(!guideButton.hidden,match.practice?session?.ticket:undefined);
    if(!session)return;
    if(match.replay)current=at;
    const practicing=!!match.practice;
    bar.hidden=false;
    $('#cupControls').hidden=!match.cup;
    $('#quizControls').hidden=!session.quiz;
    if(match.cup){
      bar.querySelector('.studyPlaying').hidden=true;
      bar.querySelector('.studyReplay').hidden=true;
      harborCup.mount(match,run);
      return;
    }
    bar.querySelector('.studyPlaying').hidden=!practicing||!!session.quiz;
    bar.querySelector('.studyReplay').hidden=practicing;
    $('#studyReturn span').textContent=session.training?'Training':'Replay';
    document.body.dataset.study=practicing?'playing':'replay';
    const entry=decision(session,current);
    $('#studyTry').title='Practice from step '+(entry+1);
    $('#studyTry span').textContent=entry===current?'Try here':entry<current?'Retry move':'First move';
    $('#studyUndo').disabled=!match.practice?.count;
    $('#studyCompare').disabled=!match.practice?.count;
    if(practicing){
      document.title=session.quiz?'Grandline · Challenge':'Grandline · Practice';
      $('#status').textContent=session.quiz?'Choose a move before seeing advice':'Practice · No rewards';
    }
  }
  function shut(){
    liveCoach.hide();
    const old=session;
    session=null;
    bar.hidden=true;
    delete document.body.dataset.study;
    if(!old)return;
    if(flight)finishFlight(flight);
    if(old.cup){harborCup.stop();return;}
    old.reply({op:'practice',ticket:old.ticket,action:'release'}).catch(()=>{});
  }
  const finished=()=>match.cup?harborCup.finish():'<div class="verdict"><h2>'+outcomeWord(match.view.result,match.view.seat)+'</h2><p>Practice only · No rewards</p></div>'+
    '<div class="spoils"><button type="button" class="gold" data-study="compare">Compare</button><button type="button" data-study="restart">Try again</button></div>';

  // One dialog at a time. Text updates never replace an inspection, another turn or a page the player has gone on to.
  function sheet(title,detail,body,foot=''){
    closeup.hide();
    show('<section class="studySheet"><div class="studyHeading">'+icon('rose')+'<div><h2 id="title">'+esc(title)+'</h2>'+
      '<p>'+esc(detail)+'</p></div></div><div class="studyBody">'+body+'</div>'+(foot?'<div class="studyFoot">'+foot+'</div>':'')+'</section>','studyDialog');
  }
  const footer=(extra='',action='Practice here')=>extra+'<button type="button" data-study="view">View replay</button>'+
    '<button id="studyStart" type="button" class="gold">'+esc(action)+'</button>';
  const row=(name,value)=>'<div><dt>'+esc(name)+'</dt><dd>'+esc(value)+'</dd></div>';
  function face(s,c){
    if(!c?.number)return '';
    return '<img class="studyCard" alt="'+esc(s.cards[c.number]?.name||c.number)+'" src="/art/'+esc(c.number)+'">';
  }
  function chooseStep(s,n){
    s.chosen=n;
    s.selected=0;
    if(n!==s.focusStep)s.focusStep=null;
  }
  // Carry the text the player picked to that decision. A review description is never a playable answer.
  function advice(i){
    if(session?.focusStep!==i)return '';
    const best=session?.report?.turns.find(t=>t.worst?.step===i)?.worst;
    return best?'Admiral suggests '+best.better:'';
  }
  // Only use Life counts already shown in the replay. One pair per turn, with a link back to the
  // first decision the player could make that turn. A turn without a choice still belongs on the chart.
  function timeline(s){
    const turns=new Map();
    for(const f of s.frames){
      const {turn,you,opponent}=f.view;
      if(!turn)continue;
      turns.set(turn,{turn,you:you.life_count,other:opponent.life_count});
    }
    if(turns.size<2)return '';
    for(const i of s.picks){
      const row=turns.get(s.frames[i].view.turn);
      if(row&&row.step==null)row.step=i;
    }
    const rows=[...turns.values()];
    const high=Math.max(1,...rows.map(r=>Math.max(r.you,r.other)));
    const height=v=>Math.round(v*100/high)+'%';
    const plot=rows.map(r=>{
      const name='Turn '+r.turn+' · You '+r.you+' Life · Opponent '+r.other+' Life'+(r.step==null?' · No decision':'');
      return '<button type="button" data-life-turn="'+r.turn+'" '+(r.step==null?'disabled':'data-decision="'+r.step+'"')+
        ' aria-label="'+name+'" title="'+name+'"><span aria-hidden="true"><i style="height:'+height(r.you)+'"></i>'+
        '<i style="height:'+height(r.other)+'"></i></span>'+r.turn+'</button>';
    }).join('');
    return '<section class="lifePlot"><div><strong>Life by turn</strong><span>You</span><span>Opponent</span></div>'+
      '<div class="lifeTurns" role="group" aria-label="Choose a turn">'+plot+'</div>'+
      '<p>Life at the end of each turn. Select a turn to revisit your first decision.</p></section>';
  }
  function review(at){
    const s=session;
    if(!on(s) || flight || match.practice)return;
    s.pause();
    chooseStep(s,decision(s,at));
    const groups=new Map();
    for(const i of s.picks){
      const f=s.frames[i], key=turn(f)+(f.view.turn?(f.view.active_seat===1?' · You':' · Opponent'):'');
      if(!groups.has(key))groups.set(key,[]);
      groups.get(key).push('<option value="'+i+'">'+(i+1)+' · '+esc(clean(label(s,i)))+'</option>');
    }
    sheet('Review your decisions',s.picks.length+' choices in this match. Practice keeps the original result.',
      '<div id="studyDecisions"><div class="studyJump"><button data-study="previous" aria-label="Previous decision">'+icon('back')+'</button>'+
      '<select id="studyPick" aria-label="Your decision">'+[...groups].map(([key,opts])=>'<optgroup label="'+esc(key)+'">'+opts.join('')+'</optgroup>').join('')+
      '</select><button data-study="next" aria-label="Next decision">'+icon('forward')+'</button></div><div id="studyChoice"></div></div>'+
      (s.recordToken?'<div class="pinDrill"><button type="button" id="studyPin"></button><a href="#training">Training '+icon('forward')+'</a></div>':'')+
      timeline(s)+(s.review?'<div id="studyAssessment"></div>':''),footer('<button id="studyBoost">Compare DON!!</button>'));
    paintChoice(s);
    if(s.review)assessment(s);
    $('#studyPick').onchange=e=>{chooseStep(s,Number(e.target.value));paintChoice(s);};
    $('#studyPick').focus({preventScroll:true});
  }
  function paintChoice(s){
    const i=s.chosen, f=s.frames[i], pos=s.picks.indexOf(i), lead=f.view.you.leader, foe=f.view.opponent.leader;
    $('#studyPick').value=String(i);
    if(s.recordToken)training.pin($('#studyPin'),s.recordToken,i);
    $('[data-study=previous]').disabled=pos===0;
    $('[data-study=next]').disabled=pos===s.picks.length-1;
    $('#studyBoost').hidden=!s.attacks.includes(i);
    const worst=s.report?.turns.find(t=>t.worst?.step===i)?.worst;
    const position=f.view.turn?f.view.you.life_count+' Life against '+foeLife(f)+' · '+f.view.you.don_active+' active DON!!':
      !f.view.first_seat?'Choose who goes first':f.view.you.hand_count+' cards · '+
        (f.view.first_seat===f.view.seat?'You go first':'Your opponent goes first');
    $('#studyChoice').innerHTML='<div class="studySpot">'+face(s,lead)+'<div><small>'+turn(f)+' · Step '+(i+1)+'</small>'+
      '<h3>'+esc(clean(label(s,i)))+'</h3><p>'+position+'</p></div>'+face(s,foe)+'</div>'+
      (worst?'<p class="studySuggestion"><b>Admiral suggests</b> '+esc(worst.better)+'</p>':'');
    for(const button of document.querySelectorAll('[data-mark]'))button.setAttribute('aria-pressed',String(Number(button.getAttribute('data-mark'))===i));
    for(const button of document.querySelectorAll('[data-life-turn]'))button.setAttribute('aria-pressed',String(Number(button.getAttribute('data-life-turn'))===f.view.turn));
  }
  const foeLife=f=>f.view.opponent.life_count;
  function assessment(s){
    const box=$('#studyAssessment');
    if(!box||!on(s))return;
    if(!s.report){
      box.innerHTML='<p>Find up to three turns to revisit. Admiral estimates the chances using what you could see.</p>'+
        '<button id="studyCoach" type="button">'+icon('rose')+' Ask Admiral</button><p role="status" class="studyMessage"></p>';
      return;
    }
    const data=s.report;
    const marks=data.marked.map(t=>data.turns.find(row=>row.turn===t)).filter(t=>t?.worst);
    box.innerHTML='<section class="studyAdvice"><h3>Admiral’s review</h3>'+
      (marks.length?'<p>Estimated chance of winning with your move (top) and Admiral’s suggestion (bottom). Choose a turn to see the position.</p>'+
        marks.map(t=>{
          const w=t.worst;
          return '<button type="button" data-mark="'+w.step+'"><strong>Turn '+t.turn+'</strong>'+
            '<span>'+esc(clean(label(s,w.step)))+'<b>'+esc(w.better)+'</b></span><span class="studyChances">'+pct(w.chance_played)+'<b>'+pct(w.chance_best)+'</b></span>'+icon('forward')+'</button>';
        }).join(''):'<p>No clear improvement stood out. You can still try any decision above.</p>')+
        (marks.length&&s.recordToken?'<button id="saveMarks" type="button">Save marked turns as drills</button>':'')+'</section>';
    if($('#saveMarks'))$('#saveMarks').onclick=()=>{
      if(!on(s))return;
      $('#saveMarks').textContent=training.addSteps(s.recordToken,marks.map(t=>t.worst.step).filter(n=>s.picks.includes(n)));
      paintChoice(s);
    };
    paintChoice(s);
  }
  async function coach(){
    const s=session, button=$('#studyCoach');
    if(!on(s)||!button||button.disabled)return;
    const note=$('#studyAssessment .studyMessage');
    button.disabled=true;
    note.textContent='Admiral is reviewing the match…';
    try{
      s.report=await s.reply({op:'coach',ticket:s.ticket});
      crossing.learned(s.recordToken,s.report.marked.map(t=>s.report.turns.find(row=>row.turn===t)?.worst).filter(Boolean).map(w=>clean(label(s,w.step))));
      if(button.isConnected&&on(s)){
        assessment(s);
        $('.studyAdvice')?.scrollIntoView({block:'nearest'});
      }
    }catch(error){
      if(button.isConnected){button.disabled=false;note.textContent=error.message;}
    }
  }
  function jump(i,marked=false){
    const s=session;
    if(!on(s))return;
    s.focusStep=marked?i:null;
    dialog.close();
    s.seek(i);
    $('#studyTry').focus({preventScroll:true});
  }
  function resultTag(r,life){
    if(r.result)return outcomeWord(r.result,1);
    if(life>r.life)return '−'+(life-r.life)+' Life';
    if(r.ko)return 'K.O.';
    if(r.landed==null)return 'Choice';
    if(r.blocked)return 'Block';
    return r.landed?'Hit':'Miss';
  }
  function attackSheet(s){
    const i=s.chosen, f=s.frames[i];
    if(!on(s)||!s.attacks.includes(i))return;
    s.pause();
    const e=s.frames[i+1].events.find(e=>e.kind==='attack_declared'&&e.seat===1);
    const attacker=field(f.view.you,e.attacker),target=field(f.view.opponent,e.target);
    if(!attacker||!target)return review(i);
    const name=c=>s.cards[c.number]?.name||c.number;
    s.selected=0;
    sheet('Plan the attack',turn(f)+' · '+name(attacker)+' attacks '+name(target),
      '<div class="studyDuel"><div>'+face(s,attacker)+'<div><small>Attacker</small><h3>'+esc(name(attacker))+'</h3><strong id="studyPower">'+number(attacker.power)+'</strong></div></div>'+
      '<span>vs</span><div>'+face(s,target)+'<div><small>Target</small><h3>'+esc(name(target))+'</h3><strong>'+number(target.power)+'</strong></div></div></div>'+
      '<div id="studyAmounts"><p role="status">Playing out the attack against Veteran…</p></div><div id="studyOutcome" role="status"></div>'+
      '<p class="studyCaveat"></p>',
      footer('<button id="studyBoost" data-study="decisions">All decisions</button>','Try the attack'));
    const box=$('#studyAmounts');
    const paint=()=>{
      if(!on(s)||!box.isConnected||i!==s.chosen)return;
      const trial=s.trials.get(i);
      box.innerHTML='<strong>Add DON!! before attacking</strong><span>Veteran’s response</span><div role="group" aria-label="Additional DON!!">'+
        trial.lines.map(r=>{
          const tag=resultTag(r,foeLife(f));
          return '<button type="button" data-boost="'+r.don+'" aria-label="'+r.don+' more DON!! · '+esc(tag)+'">'+
            r.don+'<small>'+esc(tag)+'</small></button>';
        }).join('')+'</div>';
      boost(s,0);
    };
    if(s.trials.has(i))return paint();
    s.reply({op:'explore',ticket:s.ticket,step:i}).then(trial=>{
      s.trials.set(i,trial);
      paint();
    }).catch(error=>{
      if(on(s)&&box.isConnected)box.textContent=error.message;
    });
  }
  function boost(s,count){
    const trial=s.trials.get(s.chosen), r=trial.lines.find(row=>row.don===count);
    s.selected=count;
    $('#studyPower').textContent=number(r.power);
    for(const b of document.querySelectorAll('[data-boost]'))b.setAttribute('aria-pressed',String(Number(b.getAttribute('data-boost'))===count));
    const loss=foeLife(s.frames[s.chosen])-r.life;
    const title=r.result?outcomeWord(r.result,1):loss>0?'The opponent loses '+loss+' Life':r.ko?'Character K.O.’d':
      r.blocked?r.blocker+' blocks':r.landed==null?'Another decision comes first':r.landed?'The attack lands':'The attack falls short';
    const detail=[r.landed==null?'Try the position to continue.':number(r.power)+' against '+number(r.defense),
      r.counters?r.counters+(r.counters===1?' counter':' counters'):'',r.blocked&&r.ko?'Blocked by '+r.blocker:''].filter(Boolean).join(' · ');
    $('#studyOutcome').innerHTML='<div><h3>'+esc(title)+'</h3><p>'+esc(detail)+'</p></div><dl>'+
      row('DON!! left',r.left)+row('Their Life',r.life)+row('Their hand',r.hand)+'</dl>';
    const first=trial.lines.find(line=>line.life<foeLife(s.frames[s.chosen]));
    const block=trial.lines.find(line=>line.blocked);
    const lesson=first&&trial.lines.some(line=>line.don<first.don&&line.landed==null)?'Some amounts need another decision.':
      first&&first.don>0?'+'+first.don+' DON!! is the lowest amount that takes a Life here.':
      first?'This attack takes a Life without adding DON!!.':block?'Veteran blocks at +'+block.don+' DON!!.':'';
    $('.studyCaveat').textContent=[lesson,'Other opponents may respond differently.'].filter(Boolean).join(' ');
    $('#studyStart').textContent=count?'Practice with +'+count+' DON!!':'Try the attack';
  }

  function reminder(){
    const p=match.practice;
    if(session?.quiz)return session.quiz.prompt;
    return p&&!p.count?advice(p.step):'';
  }
  // This shortcut uses the offered attack with the same two card IDs, never a name or the recording's choice index.
  function planned(){
    const s=session,p=match.practice;
    if(!s||s.quiz||!p||match.ask.kind!=='main'||!s.attacks.includes(p.step)||p.count>s.selected||reminder())return;
    const e=s.frames[p.step+1].events.find(event=>event.kind==='attack_declared'&&event.seat===1);
    return e&&match.ask.choices.find(m=>m.do==='attack'&&m.card===e.attacker&&m.target===e.target);
  }
  function attackButton(m){
    const attacker=lookup(m.card),target=lookup(m.target);
    const label=attacker&&target?title(attacker)+' → '+title(target):esc(said(m));
    return '<button type="button" class="move plannedAttack" data-refs="'+m.card+' '+m.target+
      '" data-move="'+m.n+'" data-action="attack" title="'+esc(said(m))+'" aria-label="'+esc(said(m))+'">'+
      '<span>Attack · '+label+'</span></button>';
  }
  // Use the actual selected instance. A printed effect is shown as card text, never as a guess about why the AI chose it.
  const guideButton=$('#moveGuide');
  function explanation(m,c,printed){
    const {view,ask}=match, left=view.you.don_active;
    const target=lookup(m.target), fee=left+' active DON!!';
    switch(m.do){
      case 'attack':
        return c&&target?number(c.power)+' attacking '+number(target.power)+' before effects, blocks or counters. The attacker wins a tie.':'Check the target and the current power totals.';
      case 'give_don':
        return 'Attach 1 of your '+fee+'. The card gains 1,000 power during your turn.';
      case 'play_card':
        return 'Costs '+m.cost+' DON!! with '+left+' active.'+(m.category==='character'&&full()?' Choose a Character to trash to make room.':'');
      case 'counter':
        return astray(m)?'This targets a different card. It will not help the defender in this battle.':
          m.counter?'Add '+number(m.counter)+' power to '+(target?info(target)?.name:'your defender')+' for this battle. You need more power than the attacker.':'Check the counter effect and its cost.';
      case 'no_counter':
        return 'Resolve the current battle without adding another counter. Equal power favors the attacker.';
      case 'no_block':return 'Keep your Blockers available. The original target remains under attack.';
      case 'block':return 'Rest this Blocker to redirect the attack to it. You can still counter.';
      case 'end_turn':return 'Pass with '+fee+'. Check the cost of any counter Events you plan to use.';
      case 'redraw_hand':return 'Exchange all five cards. You must keep the next hand.';
      case 'keep_hand':return 'Start with these five cards. You give up your redraw.';
      case 'go_first':return 'Take the first turn with one DON!! and no opening draw.';
      case 'go_second':return 'Let your opponent start. Your first turn begins with two DON!! and a draw.';
      case 'skip_trigger':return 'Keep the Life card in your hand instead of using its Trigger.';
      case 'pick_cards':return m.cards.length?'Choose '+m.cards.length+(m.cards.length===1?' card':' cards')+' for this effect.':'Resolve without taking a card.';
      default:return ask.text||m.text||printed?.effect||'Use the highlighted legal choice.';
    }
  }
  function explain(m){
    const {ask}=match;
    const c=lookup(m.card)||ask.source||ask.card||lookup(m.cards?.[0]);
    const record=c?.number?info(c):null;
    const words=explanation(m,c,record);
    const text=m.text||(['play_card','counter'].includes(m.do)?record?.effect:ask.text);
    const title=clean(said(m)).replace(/ \(cost \d+\)$/,'');
    $('#guideMove').innerHTML=(record?face(match,c):'')+'<div>'+
      (record?'<small>'+esc(c.number)+' · '+esc(record.name)+'</small>':'')+
      '<h3>'+esc(title)+'</h3><p>'+esc(words)+'</p>'+
      (text&&text!==words?'<p class="guideRule">'+esc(text)+'</p>':'')+'</div>';
    $('#guideUse').textContent=title.length<=30?title:'Make this move';
    $('#guideUse').disabled=false;
  }
  async function guide(){
    const source=match, {ask,view}=source;
    if(busy||guideButton.hidden||!ask.yours||!ask.choices?.length)return;
    const choices=ask.choices;
    sheet('Move guide',turn(source)+' · '+(heading(ask)||'Your decision')+' · '+view.you.don_active+' active DON!!',
      '<label for="guideChoice">Compare legal moves</label><select id="guideChoice"><option value="" disabled selected>Choose a move…</option>'+
      choices.map(m=>'<option value="'+m.n+'">'+esc(said(m))+'</option>').join('')+'</select>'+
      '<div id="guideMove"><p>Select a move to see its cost and effect.</p></div><div id="guideNote" role="status">Checking this position…</div>'+
      '<label class="toggle pinCoach"><input id="pinCoach" type="checkbox" '+(liveCoach.enabled()?'checked':'')+'>Show live advice on the table</label>',
      '<button data-guide-dismiss>Back to table</button><button class="gold" id="guideUse" disabled>Make this move</button>');
    const list=/** @type {HTMLSelectElement} */($('#guideChoice')), note=$('#guideNote');
    $('#pinCoach').onchange=()=>liveCoach.enable($('#pinCoach').checked);
    const chosen=()=>choices.find(m=>String(m.n)===list.value);
    let touched=false;
    // Do not substitute a different move while the player is choosing, even with the native select still open.
    list.onpointerdown=list.onkeydown=()=>{touched=true;};
    list.onchange=()=>{touched=true;explain(chosen());};
    $('[data-guide-dismiss]').onclick=()=>dialog.close();
    $('#guideUse').onclick=()=>{
      if(match!==source||busy||!chosen())return dialog.close();
      dialog.close();
      press(chosen().n);
    };
    const current=()=>match===source&&list.isConnected&&dialog.open;
    try{
      const suggestion=await watcher.hint(source.token,ask.decision,source.practice?session?.ticket:undefined);
      if(!current())return;
      const m=choices.find(choice=>choice.n===suggestion.choice);
      if(m&&suggestion.decision===ask.decision){
        const pick=()=>{list.value=String(m.n);explain(m);};
        if(!touched)pick();
        note.innerHTML='<span>'+icon('rose')+' Admiral suggests</span><button type="button">'+esc(said(m))+'</button>';
        note.querySelector('button').onclick=pick;
      }else note.textContent='No Admiral suggestion here. Select a legal move to see what it does.';
    }catch{
      if(current())note.textContent='Admiral is unavailable. You can still compare legal moves.';
    }
    if(current())note.setAttribute('data-guide-ready','');
  }
  guideButton.onclick=guide;

  function compare(){
    const s=session, live=match;
    if(!on(s)||!live?.practice||flight)return;
    const i=live.practice.step, base=s.frames[i], end=s.picks.find(n=>n>i)??s.frames.length-1, then=s.frames[end];
    const lines=s.frames.slice(i+1,end+1).flatMap(f=>f.log);
    const head=(side,text,outcome)=>'<div><small>'+side+'</small><h3>'+esc(clean(text))+'</h3><p>'+esc(clean(outcome))+'</p></div>';
    const cells=(key,fn)=>{
      const before=fn(then.view),now=fn(live.view);
      const diff=key==='Turn'?0:now-before;
      const change=diff?'<span class="difference" title="Change from the original">'+(diff<0?'−':'+')+Math.abs(diff)+'</span>':'';
      const spoken=diff?' aria-label="'+now+', '+Math.abs(diff)+(diff<0?' fewer':' more')+' than the original"':'';
      return '<tr><th scope="row">'+key+'</th><td>'+fn(base.view)+'</td><td>'+before+'</td><td'+spoken+'>'+change+now+'</td></tr>';
    };
    const measure=(side,who)=>'<tr class="sideName"><th colspan="4">'+who+'</th></tr>'+
      cells('Life',v=>v[side].life_count)+cells('Hand',v=>v[side].hand_count)+
      cells('Characters',v=>v[side].character_area.length)+cells('Active DON!!',v=>v[side].don_active);
    const tried=live.practice.moves, outcome=live.view.result;
    sheet('Compare moves',turn(base)+' · Step '+(i+1)+' · Your original match is unchanged.',
      '<div class="studyCompare"><div class="studyLines">'+
      head('Original move',label(s,i),lines.at(-1)||'Your next choice')+
      head('Latest practice move',tried.at(-1),outcome?resultWords(outcome,live.view.seat,playerName(false)):live.history.at(-1))+
      '</div><p>Original shows the next decision you faced. Practice shows where you are now.</p>'+
      '<table><thead><tr><th scope="col">Position</th><th scope="col">Start</th><th scope="col">Original</th><th scope="col">Practice</th></tr></thead><tbody>'+
      cells('Turn',v=>v.turn||'–')+measure('you','You')+measure('opponent','Opponent')+'</tbody></table>'+
      (tried.length>1?'<details><summary>'+live.practice.count+' practice moves'+(live.practice.count>tried.length?' · last '+tried.length+' shown':'')+'</summary>'+
        '<ol start="'+(live.practice.count-tried.length+1)+'">'+tried.map(line=>'<li>'+esc(line)+'</li>').join('')+'</ol></details>':'')+'</div>',
      '<button data-study="restart">Restart</button><button data-study="return">Back to replay</button><button class="gold" data-study="dismiss">Back to practice</button>');
  }

  // Practice accepts the ordinary move controls. The request path, result handling and lifetime are independent.
  function finishFlight(run){
    if(flight!==run)return;
    flight=null;
    clearTimeout(run.timer);
    busy=false;
    hold(false);
    run.release();
  }
  function back(){
    const s=session;
    if(!on(s))return;
    if(s.cup){location.hash='cup';return;}
    if(s.training){location.hash='training';return;}
    dialog.close();
    if(flight)finishFlight(flight);
    $('#notice').hidden=true;
    if(match?.practice)s.reply({op:'practice',ticket:s.ticket,action:'leave',token:match.token,decision:match.ask.decision}).catch(()=>{});
    document.title='Grandline · Replay';
    s.seek(s.resume??current);
    $('#studyTry').focus({preventScroll:true});
  }
  async function run(action,move={},origin=undefined){
    const s=session;
    if(!on(s)||busy||flight||!match || (action!=='start'&&!match.practice))return;
    s.pause();
    dialog.close();
    closeup.hide();
    if(action==='start'){s.anchor=s.chosen;s.resume=current;}
    const notice=$('#notice');
    const job={release:()=>{},timer:0};
    busy=true;
    idle=new Promise(resolve=>{job.release=resolve;});
    flight=job;
    hold(true);
    $('#studyReturn').inert=false;
    notice.hidden=true;
    const active=()=>on(s)&&flight===job;
    const notify=text=>{
      clearTimeout(job.timer);
      job.timer=setTimeout(()=>{
        if(active()){notice.textContent=text;notice.hidden=false;}
      },500);
    };
    try{
      do{
        const was=match, moving=action==='move'||action==='advance';
        const cmd=action==='move'?move:{op:action==='advance'?'advance':'takeback'};
        gifts.chosen(cmd);
        tucked.chosen(cmd);
        shortcuts.chosen(cmd);
        const position=moving?window.motion?.snapshot():null;
        notify(action==='advance'?'The computer is thinking…':moving?'Resolving moves…':'Restoring the position…');
        const data=action==='start'?{step:s.anchor,boost:s.selected}:{token:was.token,decision:was.ask.decision};
        const next=await s.reply({op:'practice',ticket:s.ticket,action,...data,
          ...(action==='move'?{choice:move.choice,answer:move.answer}:{})});
        if(!active())return;
        clearTimeout(job.timer);
        notice.hidden=true;
        if(moving)await window.motion?.combat(next.events||[],next.cards);
        if(!active())return;
        match=next;
        if(moving)window.audioDeck?.events(match);
        render();
        $('#studyReturn').inert=false;
        if(moving){
          duelFX.resolve(match.events);
          await window.motion?.settle(position,was,origin);
          if(!active())return;
        }
        if(next.ask.kind!=='waiting'||next.view.result)break;
        await window.motion?.pause(250);
        origin=undefined;
        action='advance';
      }while(active());
    }catch(error){
      if(!active())return;
      notice.hidden=false;
      notice.innerHTML=esc(error.message)+' '+(match.practice?'<button id="studyRecover">Refresh</button> <button data-study="return">Back to replay</button>':'<button data-study="hide">Dismiss</button>');
    }finally{
      finishFlight(job);
    }
  }
  document.addEventListener('click',event=>{
    const button=/** @type {HTMLElement|null} */(/** @type {Element} */(event.target).closest('button'));
    if(!button)return;
    if(button.id==='studyExample'){watcher.start({example:true});return;}
    const s=session;
    if(!on(s))return;
    const {study:act,mark,boost:amount}=button.dataset;
    const id=button.id;
    if(id==='studyReturn'||act==='return'){back();return;}
    if(flight)return;
    if(act==='dismiss')dialog.close();
    if(act==='hide')$('#notice').hidden=true;
    if(id==='studyReview')review(current);
    if(act==='decisions')review(s.chosen);
    else if(id==='studyBoost')attackSheet(s);
    if(id==='studyCoach')coach();
    if(id==='studyCompare'||act==='compare')compare();
    if(id==='studyReset'||act==='restart')run('reset');
    if(id==='studyRecover')run('state');
    if(id==='studyUndo')run('undo');
    if(id==='studyTry'){
      chooseStep(s,decision(s,current));
      run('start');
    }
    if(id==='studyStart')run('start');
    if(amount!=null)boost(s,Number(amount));
    if(mark!=null)jump(Number(mark),true);
    if(button.dataset.lifeTurn&&button.dataset.decision){
      chooseStep(s,Number(button.dataset.decision));
      paintChoice(s);
      $('#studyChoice').scrollIntoView({block:'nearest'});
    }
    if(act==='view')jump(s.chosen);
    if(act==='next'||act==='previous'){
      chooseStep(s,s.picks[s.picks.indexOf(s.chosen)+(act==='next'?1:-1)]);
      paintChoice(s);
    }
  });
  function example(drill=false){
    if(!session)return;
    chooseStep(session,session.example);
    if(drill)return run('start');
    attackSheet(session);
  }
  function challenge(quiz,i){
    if(!session?.picks?.includes(i))throw Error('This decision is no longer available.');
    chooseStep(session,i);
    session.training=true;
    session.quiz=quiz;
    return run('start');
  }
  function play(move,origin){
    const s=session;
    if(!s?.quiz)return run('move',move,origin);
    if(!on(s)||flight||busy)return;
    const game=match;
    return training.answer(s.quiz,game,s.ticket,move,()=>{
      if(!on(s)||game!==match||busy)return;
      s.quiz=null;
      mount(current);
      return run('move',move,origin);
    });
  }
  $('#quizExit').onclick=()=>{location.hash='training';};
  $('#quizMoves').onclick=()=>{
    if(session?.quiz&&on(session)&&!busy)training.pick(session.quiz,play);
  };
  function remountCoach(){
    liveCoach.mount(!guideButton.hidden,match.practice?session?.ticket:undefined);
  }
  return {invite,load,mount,shut,example,round,challenge,finished,advice,reminder,planned,attackButton,openGuide:guide,remountCoach,play};
})();
