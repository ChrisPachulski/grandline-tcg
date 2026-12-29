'use strict';
// The crossing of the early test: fifteen meetings, three rivals at five levels, each with a deck of its own and a problem to solve;
// the contracts of the week and the cup, which cost Berries; and what the player's own matches say about how they play. The rules and
// every number are the host's (trial.py). This file only shows them.
const crossing=(()=>{
  const order=['pressure','control','guard'];
  const words={C:'Common',UC:'Uncommon',R:'Rare',SR:'Super Rare',SEC:'Secret Rare',L:'Leader',P:'Promo'};
  const jobs=['Blocker','attacker','Event'];
  let catalog=/** @type {any} */(null), chosen='';
  const init=data=>{catalog=data;};
  const rules=()=>catalog?.trial;
  const captain=()=>harbor.profile?.captain;
  const berries=()=>captain()?.berries||0;
  const meeting=(style,level)=>rules()?.meetings[style+' '+level]||null;
  const deckOf=id=>catalog.formats.decks.find(d=>d.id===id);
  const specOf=d=>d.id==='ST-01'||d.id==='ST-02'?d.id:{leader:d.leader,cards:d.cards};
  const beaten=(style,level)=>!!captain()?.beaten?.[style+' '+level]||rivals.wins(style).has(level);
  const who=style=>rivals.profile({mode:'bot',style});
  const kind=c=>c.category==='event'?2:/^\[Blocker\]|\[Blocker\] \(After|gains \[Blocker\]/.test(c.effect||'')?0:c.category==='character'?1:3;
  const decksOwned=()=>[...decks.saved().filter(d=>d.legal!==false).map(d=>({name:d.name,spec:d.deck})),...rules().decks.map(deckOf).map(d=>({name:d.name,spec:{leader:d.leader,cards:d.cards}}))].filter(d=>trial.owns(d.spec));
  // The deck the captain set sail with last, else the first one of their own.
  function crewNow(){
    let last=null;
    try{last=JSON.parse(localStorage.getItem('grandline.matchup'));}catch{}
    const saved=decks.saved().find(d=>d.id===last?.you), ready=rules().decks.includes(last?.you)?deckOf(last.you):null;
    return saved?{id:saved.id,name:saved.name,spec:saved.deck}:ready?{id:ready.id,name:ready.name,spec:{leader:ready.leader,cards:ready.cards}}:(d=>({id:d.id,name:d.name,spec:{leader:d.leader,cards:d.cards}}))(deckOf('ST-01'));
  }
  // How the last match at this meeting ended, in words, or nothing.
  function lastTime(style,level){
    const r=harbor.profile?.results.findLast(x=>x.mode==='bot'&&x.style===style&&x.level===level&&!x.open);
    if(!r)return '';
    return (r.result.draw?'Last time: a draw':r.result.winner===r.seat?'Last time: won':'Last time: lost')+' on turn '+r.turn+(r.result.winner!==r.seat&&r.result.reason==='deck_out'?', out of cards':'')+'.';
  }
  // Cards the captain owns that do this meeting's job and suit the crew, but are not in it.
  function helpers(spec,bring){
    const held=new Map(spec.cards), colors=catalog.cards[spec.leader].colors;
    return Object.entries(captain()?.owned||{}).filter(([n,q])=>{const c=catalog.cards[n];return c&&q>1&&!held.has(n)&&c.category!=='leader'&&kind(c)===bring&&c.colors.every(x=>colors.includes(x));})
      .map(([n])=>catalog.cards[n]).sort((a,b)=>(b.power||0)-(a.power||0)).slice(0,3);
  }
  function detail(key){
    const [style,level]=key.split(' '), m=meeting(style,level), p=who(style), d=deckOf(m.deck), mine=crewNow(), help=helpers(mine.spec,m.bring), done=beaten(style,level);
    const count=mine.spec.cards.filter(([n])=>kind(catalog.cards[n])===m.bring).reduce((sum,[,q])=>sum+q,0);
    return '<section class="encounter" aria-labelledby="meetingName"><img src="/art/'+d.leader+'" alt="'+esc(catalog.cards[d.leader].name)+'"><div><small>'+p.name+' · '+rivals.levels[level]+' · '+esc(d.name)+'</small><h2 id="meetingName">'+esc(m.title)+'</h2>'+
      '<p><b>'+esc(m.problem)+'</b> '+esc(m.counsel)+'</p><p class="meetingLast">'+[lastTime(style,level),m.bring!==1&&mine.name+' has '+count+' '+jobs[m.bring]+(count===1?'':'s')+' for this.'].filter(Boolean).map(esc).join(' ')+'</p>'+
      (help.length?'<div class="helpers"><span>You own, but left ashore:</span>'+help.map(c=>'<button type="button" data-inspect="'+c.number+'"><img src="/thumb/'+c.number+'" alt="">'+esc(c.name)+'</button>').join('')+'</div>':'')+
      '<div class="meetingActs"><button type="button" class="gold" data-meet="'+key+'">'+icon('sail')+(done?'Play again':'Meet '+p.name)+'</button><a class="button" href="#decks">Change my crew</a></div></div></section>';
  }
  // The card this captain owns and left ashore that a lost meeting asks for, and the one of the crew that does least against it.
  function remedy(style,level,base=crewNow()){
    const m=meeting(style,level), joins=m&&helpers(base.spec,m.bring)[0];
    if(!joins)return null;
    const leaves=base.spec.cards.map(([n,q])=>({c:catalog.cards[n],q})).filter(({c,q})=>q>1&&c.category==='character'&&(!c.effect||kind(c)!==m.bring&&(c.power||0)<=(joins.power||9e4)))
      .sort((x,y)=>(x.c.effect?1:0)-(y.c.effect?1:0)||(x.c.power||0)-(y.c.power||0))[0]?.c;
    return leaves?{base,joins,leaves,why:['Another Blocker for '+who(style).name+'’s attacks.','More power on the attack: '+joins.power+' for '+joins.cost+' DON!!.','Another answer to hold in hand.'][m.bring]}:null;
  }
  // Two losses at one meeting, compared: how much longer the second one held.
  function progress(style,level){
    const all=(harbor.profile?.results||[]).filter(r=>r.mode==='bot'&&r.style===style&&r.level===level&&!r.open).slice(-2);
    return all.length<2?'':all[1].turn>all[0].turn?'You held until turn '+all[1].turn+', '+(all[1].turn-all[0].turn)+' longer than last time.':'Turn '+all[1].turn+'; last time it was turn '+all[0].turn+'.';
  }
  // Practice for a tournament: how the captain stands against each Leader, counted from the matches the host keeps.
  const score=leader=>{const all=(harbor.profile?.results||[]).filter(r=>r.mode==='bot'&&!r.style&&r.opponent===leader&&!r.result.draw), won=all.filter(r=>r.result.winner===r.seat).length;return {won,lost:all.length-won};};
  const against=leader=>{const {won,lost}=score(leader);return won+lost?'Against '+esc(catalog.cards[leader].name)+': '+won+' won, '+lost+' lost.':'';};
  let target='', strength='full';
  function practice(){
    const root=$('#pageBody'), lists=catalog.formats.decks.filter(d=>d.event), mine=[...decks.saved().filter(d=>d.legal!==false).map(d=>({id:d.id,name:d.name,spec:d.deck})),...rules().decks.map(deckOf).map(d=>({id:d.id,name:d.name,spec:specOf(d),leader:d.leader}))];
    const now=crewNow().id;
    if(!lists.some(d=>d.id===target))target=(lists.find(d=>score(d.leader).lost>score(d.leader).won)||lists[0])?.id||'';
    const last=(harbor.profile?.results||[]).findLast(r=>r.mode==='bot'&&!r.style&&!r.result.draw&&r.result.winner!==r.seat);
    root.innerHTML='<div class="pageTitle"><h1>Practice for a tournament</h1></div><p class="subtle">Your deck against lists that placed at real events. Lose, see which turn cost it, play that turn again, then the whole match.</p>'+
      '<div class="practiceGrid"><section class="lists" aria-label="Tournament decks">'+lists.map(d=>{const {won,lost}=score(d.leader);return '<button type="button" data-list="'+d.id+'" aria-pressed="'+(d.id===target)+'"><img src="/thumb/'+d.leader+'" alt="" loading="lazy"><span><b>'+esc(catalog.cards[d.leader].name)+'</b><small>'+esc(decks.placing(d))+'</small>'+(won+lost?'<em class="'+(won<lost?'behind':'')+'">'+won+' won · '+lost+' lost</em>':'')+'</span></button>';}).join('')+'</section>'+
      '<div class="chartSide"><section class="setup"><h2>Next match</h2><label>Your deck<select id="practiceDeck">'+mine.map(d=>'<option value="'+d.id+'"'+(d.id===now?' selected':'')+'>'+esc(d.name)+' · '+esc(catalog.cards[d.leader||d.spec.leader].name)+'</option>').join('')+'</select></label><a href="#decks">Paste or build another deck '+icon('forward')+'</a>'+
      '<label>The computer plays at<select id="practiceLevel">'+Object.entries(rivals.levels).map(([k,name])=>'<option value="'+k+'"'+(k===strength?' selected':'')+'>'+name+'</option>').join('')+'</select></label><p class="targetLine"></p><button type="button" class="gold" id="practicePlay">'+icon('sail')+'Play</button><small>It plays from its own seat: it never sees your hand, your Life or the order of a deck.</small></section>'+
      (last?'<section class="lastLoss"><h2>Your last loss</h2><p>Against '+esc(catalog.cards[last.opponent]?.name||'')+', turn '+last.turn+'.</p><button type="button" data-watch="'+last.token+'" data-turned>See where it turned</button></section>':'')+habits()+'</div></div>';
    const paint=()=>{const d=deckOf(target);$('.targetLine').innerHTML=d?'Against <b>'+esc(catalog.cards[d.leader].name)+'</b>, '+esc(d.name)+'.':'';};
    paint();
    root.onclick=e=>{
      const b=/** @type {HTMLElement} */(e.target).closest('button');
      if(b?.dataset.list){
        target=b.dataset.list;
        for(const el of root.querySelectorAll('[data-list]'))el.setAttribute('aria-pressed',String(el===b));
        paint();
        if(matchMedia('(max-width:900px)').matches)$('.setup').scrollIntoView({block:'start',behavior:'smooth'});
      }
      if(b?.id==='practicePlay'){
        const id=/** @type {HTMLSelectElement} */($('#practiceDeck')).value, deck=mine.find(d=>d.id===id);
        strength=/** @type {HTMLSelectElement} */($('#practiceLevel')).value;
        try{const last=JSON.parse(localStorage.getItem('grandline.matchup'))||{};localStorage.setItem('grandline.matchup',JSON.stringify({ai:'ST-02',...last,you:id}));}catch{}
        hub.start({op:'new',mode:'bot',style:'',level:strength,deck:deck.spec,opponent:specOf(deckOf(target)),first:'roll',seed:null});
      }
    };
  }
  // One Leader against all fifteen: what comes after the last rival is the same road with another crew.
  function mastery(){
    const all=harbor.profile?.mastery||{}, lead=crewNow().spec.leader, marks=Object.entries(rules().mastery);
    const row=n=>{const have=(all[n]||[]).length, next=marks.find(([at])=>Number(at)>have);return '<li><img src="/thumb/'+n+'" alt=""><span><b>'+esc(catalog.cards[n].name)+'</b><progress max="15" value="'+have+'"></progress><small>'+have+' of 15'+(next?' · '+words[next[1]]+' poster at '+next[0]:' · Mastered')+'</small></span></li>';};
    return '<section class="mastery"><h2>Leaders</h2><p>Every Leader sails this road on their own. Beaten rivals count again for a new one.</p><ul>'+[...new Set([lead,...Object.keys(all).sort((a,b)=>all[b].length-all[a].length)])].slice(0,4).map(row).join('')+'</ul></section>';
  }
  const stake=level=>rules().stakes[level];
  function contractRow(task){
    const done=(harbor.profile?.contracts||[]).includes(task.id), p=who(task.style);
    return '<li class="'+(done?'beaten':'')+'"><b>'+esc(rules().rules[task.rule])+'</b><span>'+p.name+(done?' · Kept':'')+'</span>'+(done?icon('check'):'<button type="button" data-contract="'+task.id+'">Take it</button>')+'</li>';
  }
  // What the reviews after lost matches found, added up.
  const read=()=>localRecords.read('grandline.trial.reviews',{});
  function learned(token,moves){
    if(!trial.on()||!token)return;
    const all=read();
    all[token]=moves.map(m=>/^end/i.test(m)?'Ending the turn with something left to do':/counter/i.test(m)?'Counters':/block/i.test(m)?'Blocks':/^attack|attacks? /i.test(m)?'Choosing what to attack':/DON!!/.test(m)?'Where the DON!! go':/^play/i.test(m)?'Which card to play first':'Other choices');
    const keep=Object.entries(all).slice(-40);
    try{localRecords.write('grandline.trial.reviews',Object.fromEntries(keep));}catch{}
  }
  function habits(){
    const all=Object.values(read()), sum=new Map();
    for(const name of all.flat())sum.set(name,(sum.get(name)||0)+1);
    const top=[...sum].sort((a,b)=>b[1]-a[1]).slice(0,3);
    const half=Math.floor(all.length/2), rate=list=>list.length?list.flat().length/list.length:0, before=rate(all.slice(0,half)), now=rate(all.slice(half));
    return '<section class="habits"><h2>What costs you matches</h2>'+(top.length?'<ol>'+top.map(([name,n])=>'<li><b>'+esc(name)+'</b><span>'+n+(n===1?' time':' times')+'</span></li>').join('')+'</ol><p>From '+all.length+(all.length===1?' review':' reviews')+(all.length>3?'. Costly turns a match: '+before.toFixed(1)+' before, '+now.toFixed(1)+' lately':'')+'.</p>':
      '<p>After a lost match, “See where it turned” marks the turns that cost most. They are added up here.</p>')+'<a href="#training">Training drills '+icon('forward')+'</a></section>';
  }
  function page(){
    const root=$('#pageBody'), levels=Object.entries(rivals.levels), next=trial.upcoming(), key=next.style+' '+next.level;
    chosen=key;
    const total=levels.reduce((sum,[level])=>sum+order.filter(style=>beaten(style,level)).length,0), run=harbor.profile?.cup, last=harbor.profile?.lastCup;
    root.innerHTML='<div class="pageTitle"><h1>The crossing</h1><span class="purse"><b>'+berries().toLocaleString()+'</b> Berries</span></div><p class="subtle">'+total+' of 15 rivals beaten with your own cards. Every meeting has its own deck and its own problem.</p>'+
      '<div class="chartGrid"><ol class="chart">'+levels.map(([level,name])=>'<li><h2>'+name+'<small>'+icon('poster')+words[{deckhand:'UC',sailor:'R',mate:'R',fast:'SR',full:'SEC'}[level]]+' poster for all three</small></h2><div>'+order.map(style=>{
        const m=meeting(style,level), id=style+' '+level, done=beaten(style,level);
        return '<button type="button" data-rival="'+style+'" data-meeting="'+id+'" aria-pressed="'+(id===chosen)+'" class="'+(done?'beaten':id===key?'next':'')+'"><i>'+icon(done?'check':who(style).icon)+'</i><span><b>'+esc(m.title)+'</b><small>'+who(style).name+(done?' · Beaten':id===key?' · Next':'')+'</small></span></button>';
      }).join('')+'</div></li>').join('')+'</ol><div class="chartSide"><div id="meetingBox">'+detail(chosen)+'</div>'+
      '<section class="stakes"><h2>Contracts this week</h2>'+(run?'<p>'+(run.contract?'Your contract':run.route?'Your expedition':'Your cup')+' is still open.</p><button type="button" class="gold" data-cup>Go on</button>':
        '<p>One match under a rule. Stake Berries, get three times as many back and a choice of recruits.</p><ul>'+(harbor.profile?.week||[]).map(contractRow).join('')+'</ul><button type="button" data-cup>'+icon('coin')+'Rivals’ Cup: all three in a row</button><button type="button" data-far>'+icon('wave')+'Expedition: four stages, your way</button>')+(last?'<p class="cupLast">'+outcome(last)+'</p>':'')+'</section>'+mastery()+habits()+
      '<section class="spar"><h2>Sparring</h2><p>Any deck against any tournament list, without a clock. The computer plays from its own seat: it never sees your hand, your Life or the order of a deck.</p>'+
      '<table><caption>What a careless beginner wins in simulated matches</caption><tbody><tr><th>Deckhand</th><td>85%</td></tr><tr><th>Sailor</th><td>73%</td></tr><tr><th>Mate</th><td>45%</td></tr><tr><th>Veteran</th><td>0%</td></tr></tbody></table><a class="button" href="#practice">Practice for a tournament</a></section></div></div>';
    root.onclick=e=>{
      const b=/** @type {HTMLElement} */(e.target).closest('button');
      if(b?.dataset.meeting){
        chosen=b.dataset.meeting;
        for(const el of root.querySelectorAll('[data-meeting]'))el.setAttribute('aria-pressed',String(el===b));
        $('#meetingBox').innerHTML=detail(chosen);
        if(matchMedia('(max-width:900px)').matches)$('#meetingBox').scrollIntoView({block:'start',behavior:'smooth'});
      }
      if(b?.dataset.meet)meet(...(/** @type {[string,string]} */(b.dataset.meet.split(' '))));
    };
  }
  // Sets sail against one meeting with the crew chosen last.
  function meet(style,level){
    try{localStorage.setItem('grandline.rival',JSON.stringify({mode:'bot',style,level}));}catch{}
    hub.start({op:'new',mode:'bot',style,level,deck:crewNow().spec,opponent:specOf(deckOf(meeting(style,level).deck)),first:'you',seed:null});
  }
  const outcome=last=>last.contract?(last.prize?'Contract kept: +'+last.prize+' Berries and a recruit.':'Contract broken: '+rules().rules[last.contract.rule].toLowerCase()+'.'):
    (last.marks!==undefined?'Last expedition: '+last.marks+(last.marks===1?' mark':' marks'):'Last cup: '+last.played.filter(Boolean).length+' of 3')+' at '+rivals.levels[last.level]+(last.prize?', '+last.prize.toLocaleString()+' Berries':'')+(last.poster?' and a '+words[last.poster]+' poster':'')+'.';
  // Between two matches of a cup cards can change, for Berries: the captain's other decks with this Leader, and what each costs.
  function refits(run){
    if(run.contract||run.token||!run.played.length||run.against.length<=run.played.length)return '';
    const full=s=>typeof s==='string'?{leader:deckOf(s).leader,cards:deckOf(s).cards}:s, now=full(run.deck), have=new Map(now.cards), each=Math.floor(rules().cup[run.level][0]/rules().refit);
    const rows=decksOwned().filter(d=>d.spec.leader===now.leader).map(d=>({...d,fresh:d.spec.cards.reduce((n,[c,q])=>n+Math.max(0,q-(have.get(c)||0)),0)})).filter(d=>d.fresh);
    const foe=run.against[run.played.length];
    // One swap made for this rival needs no second deck.
    const fix=remedy(foe.style,foe.level||run.level,{id:'',name:'',spec:now});
    if(fix){
      const count=new Map(now.cards);
      count.set(fix.leaves.number,count.get(fix.leaves.number)-2);count.set(fix.joins.number,2);
      rows.unshift({name:'2 '+fix.joins.name+' for 2 '+fix.leaves.name,spec:{leader:now.leader,cards:[...count].filter(([,n])=>n)},fresh:2});
    }
    return '<div class="refits"><b>Change cards before '+who(foe.style).name+'? '+each+' Berries for each new card.</b>'+(rows.length?rows.slice(0,4).map(d=>'<button type="button" data-refit="'+esc(JSON.stringify(d.spec))+'"'+(berries()<d.fresh*each?' disabled':'')+'>'+esc(d.name)+'<span>'+d.fresh+' new · '+d.fresh*each+' Berries</span></button>').join(''):'<p>Save a second deck with this Leader and it can be chosen here.</p>')+'</div>';
  }
  // An expedition: the stages behind and ahead, the two ways here, and what the hard one is worth.
  function expedition(run){
    const T=rules(), stage=run.played.length, picked=run.against[stage], marks=run.against.reduce((n,a,i)=>n+(run.played[i]?a.marks:0),0), fee=T.cup[run.level][0];
    show('<section class="rivalCup"><h2 id="title">Expedition · '+rivals.levels[run.level]+'</h2><ol class="wayStages">'+run.route.map((two,i)=>'<li class="'+(run.played[i]===true?'beaten':i===stage?'next':'')+'">'+icon(run.played[i]===true?'check':run.played[i]===false?'close':'wave')+(i<stage?who(run.against[i].style).name:i===stage?'Now':two.map(w=>who(w.style).name).join(' or '))+'</li>').join('')+'</ol>'+
      '<p>'+marks+(marks===1?' mark':' marks')+' so far, worth '+Math.floor(fee*marks/T.per)+' Berries. '+(run.played.includes(false)?'One more loss ends it.':'Two losses end it.')+'</p>'+
      (run.token?'<p>Your match is still open. Leaving it counts as a loss.</p>':'<div class="ways" role="group" aria-label="Choose a way">'+run.route[stage].map((w,i)=>{const m=meeting(w.style,w.level);return '<button type="button" data-way="'+i+'" data-rival="'+w.style+'" aria-pressed="'+(picked?.marks===i+1)+'"><em>'+(i?'Two marks':'One mark')+'</em><b>'+esc(m.title)+'</b><small>'+who(w.style).name+' · '+rivals.levels[w.level]+'</small><small>'+esc(m.problem)+'</small></button>';}).join('')+'</div><p role="status" class="cupStatus"></p>')+
      (picked?refits(run):'')+'<footer><button type="button" data-close>Later</button><button type="button" class="gold" data-cup-play'+(picked?'':' disabled')+'>'+(run.token&&harbor.solo?'Resume match':picked?'Play '+who(picked.style).name:'Choose a way')+'</button></footer></section>');
  }
  // One sheet for both: a level, a deck of the captain's own cards, the price on the button.
  function sheet(taskId='',far=false){
    const run=harbor.profile?.cup;
    if(run?.route){expedition(run);return;}
    const task=(run?.contract)||(harbor.profile?.week||[]).find(t=>t.id===taskId), T=rules();
    if(run){
      const steps=run.against.map((a,i)=>'<li class="'+(run.played[i]===true?'beaten':run.played[i]===false?'lost':run.played.length===i?'next':'')+'">'+icon(run.played[i]===true?'check':run.played[i]===false?'close':who(a.style).icon)+who(a.style).name+'</li>').join('');
      show('<section class="rivalCup"><h2 id="title">'+(task?'Contract':'Rivals’ Cup')+' · '+rivals.levels[run.level]+'</h2>'+(task?'<p><b>'+esc(T.rules[task.rule])+'</b></p>':'')+'<ol class="cupRun">'+steps+'</ol><p>'+(run.token?'Your match is still open. Leaving it counts as a loss.':task?'One match, with the deck you chose.':'Match '+(run.played.length+1)+' of 3.')+
        '</p>'+refits(run)+'<footer><button type="button" data-close>Later</button><button type="button" class="gold" data-cup-play>'+(run.token&&harbor.solo?'Resume match':'Play '+who(run.against[run.played.length].style).name)+'</button></footer></section>');
      return;
    }
    const all=decksOwned(), now=trial.upcoming().level;
    show('<section class="rivalCup"><h2 id="title">'+(task?esc(T.rules[task.rule]):far?'Expedition':'Rivals’ Cup')+'</h2><p>'+(far?'Four stages, two ways at each: a rival of this level for one mark, or one of the next level for two. You see every way from the start and change cards between stages.':task?'A contract against '+who(task.style).name+', with one deck of cards you own. Keep the rule and win.':'Rin, Mako and Nori in a row, with one deck of cards you own. Between matches a changed card costs Berries.')+'</p>'+
      '<label>Level<select id="cupLevel">'+Object.entries(rivals.levels).filter(([k])=>!far||k!=='full').map(([k,name])=>'<option value="'+k+'"'+(k===now?' selected':'')+'>'+name+'</option>').join('')+'</select></label><ul class="cupPrizes"></ul>'+
      '<label>Deck<select id="cupDeck">'+all.map((d,i)=>'<option value="'+i+'">'+esc(d.name)+' · '+esc(catalog.cards[d.spec.leader].name)+'</option>').join('')+'</select></label><p role="status" class="cupStatus"></p>'+
      '<footer><button type="button" data-close>Not now</button><button type="button" class="gold" id="cupEnter"></button></footer></section>');
    const value=id=>/** @type {HTMLSelectElement} */($(id)).value, enter=/** @type {HTMLButtonElement} */($('#cupEnter'));
    const paint=()=>{
      const level=value('#cupLevel'), [price,prizes]=task?[stake(level),[0,stake(level)*T.pays]]:T.cup[level];
      $('.cupPrizes').innerHTML=far?[2,4,8].map(n=>'<li><b>'+n+' marks</b>'+Math.floor(price*n/T.per).toLocaleString()+(n>=T.proud?' and a poster':'')+'</li>').join(''):task?'<li><b>Kept</b>'+prizes[1]+' Berries and one of three recruits</li><li><b>Broken</b>The stake is gone</li>':
        [1,2,3].map(n=>'<li><b>'+n+(n===1?' win':' wins')+'</b>'+prizes[n].toLocaleString()+(n===3?' and a poster':'')+'</li>').join('');
      const again=!task&&(harbor.profile?.sweptNow||[]).includes(far?'expedition '+level:level);
      if(again&&!far)$('.cupPrizes').innerHTML=[1,2,3].map(n=>'<li><b>'+n+(n===1?' win':' wins')+'</b>'+Math.floor(prizes[n]/T.again).toLocaleString()+'</li>').join('');
      $('.cupStatus').textContent=(again?'You did this well at this level this week, so it pays a third until Monday. ':'')+(berries()<price?'You need '+(price-berries())+' more Berries.':'You have '+berries().toLocaleString()+' Berries. These matches pay nothing else.');
      enter.disabled=berries()<price;enter.textContent=(task?'Stake ':'Enter · ')+price+' Berries';
    };
    paint();
    $('#cupLevel').onchange=paint;
    enter.onclick=async()=>{
      try{await harbor.change(task?'contract':far?'expedition':'cup',{level:value('#cupLevel'),deck:all[Number(value('#cupDeck'))].spec,...(task?{contract:task.id}:{})});sheet();trial.redraw();if(location.hash==='#crossing')page();}
      catch(error){$('.cupStatus').textContent=error.message;}
    };
  }
  async function play(){
    const run=harbor.profile?.cup;
    dialog.close();
    if(!run)return;
    if(run.token&&harbor.solo){location.hash='table';return;}
    match=null;
    if(location.hash!=='#table')location.hash='table';
    await update({op:'new',cup:true,mode:'bot',level:run.level});
  }
  // Berries for a gold face: the card plays the same.
  const engraved=n=>!!captain()?.engraved?.includes(n);
  const engraveOffer=n=>!trial.on()||!crew.count(n)?'':engraved(n)?'<p class="posterLine">'+icon('star')+' Engraved in gold</p>':'<button type="button" data-engrave="'+n+'"'+(berries()<price(n)?' disabled':'')+'>'+icon('star')+' Engrave in gold · '+price(n)+' Berries</button>';
  const price=n=>rules().engrave[catalog.cards[n].rarity]||rules().engrave.C;
  document.addEventListener('click',async e=>{
    const at=/** @type {Element} */(e.target), gild=/** @type {HTMLButtonElement|null} */(at.closest('[data-engrave]')), task=/** @type {HTMLElement|null} */(at.closest('[data-contract]'));
    if(task){sheet(task.dataset.contract);return;}
    const other=/** @type {HTMLButtonElement|null} */(at.closest('[data-refit]'));
    if(other){
      other.disabled=true;
      try{await harbor.change('refit',{deck:JSON.parse(other.dataset.refit)});sheet();}catch(error){other.textContent=error.message;}
      return;
    }
    if(at.closest('[data-cup-play]')){play();return;}
    const way=/** @type {HTMLElement|null} */(at.closest('[data-way]'));
    if(way){
      try{await harbor.change('route',{way:Number(way.dataset.way)});sheet();}catch(error){$('.cupStatus').textContent=error.message;}
      return;
    }
    if(at.closest('[data-far]')){sheet('',true);return;}
    if(at.closest('[data-cup]')){sheet();return;}
    if(at.closest('.rivalCup [data-close]')){dialog.close();return;}
    if(!gild)return;
    const n=gild.dataset.engrave;
    gild.disabled=true;
    try{
      await harbor.change('engrave',{card:n});
      const face=/** @type {HTMLImageElement|null} */(document.querySelector('.inspect img'));
      if(face)face.src='/gold/'+n;
      gild.outerHTML=engraveOffer(n);
    }catch(error){gild.textContent=error.message;}
  });
  return {init,page,practice,remedy,progress,against,meeting,meet,beaten,outcome,learned,engraved,engraveOffer,words,nameOf:n=>catalog?.cards[n]?.name||n,specFor:(style,level)=>{const m=meeting(style,level);return m&&specOf(deckOf(m.deck));},kind,jobs};
})();
