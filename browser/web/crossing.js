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
    if(!chosen||!meeting(...(/** @type {[string,string]} */(chosen.split(' ')))))chosen=key;
    const total=levels.reduce((sum,[level])=>sum+order.filter(style=>beaten(style,level)).length,0), run=harbor.profile?.cup, last=harbor.profile?.lastCup;
    root.innerHTML='<div class="pageTitle"><h1>The crossing</h1><span class="purse"><b>'+berries().toLocaleString()+'</b> Berries</span></div><p class="subtle">'+total+' of 15 rivals beaten with your own cards. Every meeting has its own deck and its own problem.</p>'+
      '<div class="chartGrid"><ol class="chart">'+levels.map(([level,name])=>'<li><h2>'+name+'<small>'+icon('poster')+words[{deckhand:'UC',sailor:'R',mate:'R',fast:'SR',full:'SEC'}[level]]+' poster for all three</small></h2><div>'+order.map(style=>{
        const m=meeting(style,level), id=style+' '+level, done=beaten(style,level);
        return '<button type="button" data-meeting="'+id+'" aria-pressed="'+(id===chosen)+'" class="'+(done?'beaten':id===key?'next':'')+'"><i>'+icon(done?'check':who(style).icon)+'</i><span><b>'+esc(m.title)+'</b><small>'+who(style).name+(done?' · Beaten':id===key?' · Next':'')+'</small></span></button>';
      }).join('')+'</div></li>').join('')+'</ol><div class="chartSide"><div id="meetingBox">'+detail(chosen)+'</div>'+
      '<section class="stakes"><h2>Contracts this week</h2>'+(run?'<p>'+(run.contract?'Your contract':'Your cup')+' is still open.</p><button type="button" class="gold" data-cup>Go on</button>':
        '<p>One match under a rule. Stake Berries, get three times as many back and a choice of recruits.</p><ul>'+(harbor.profile?.week||[]).map(contractRow).join('')+'</ul><button type="button" data-cup>'+icon('coin')+'Rivals’ Cup: all three in a row</button>')+(last?'<p class="cupLast">'+outcome(last)+'</p>':'')+'</section>'+habits()+
      '<section class="spar"><h2>Sparring</h2><p>Any deck against any tournament list, without a clock. The computer plays from its own seat: it never sees your hand, your Life or the order of a deck.</p>'+
      '<table><caption>What a careless beginner won in 2,992 test matches</caption><tbody><tr><th>Deckhand</th><td>85%</td></tr><tr><th>Sailor</th><td>73%</td></tr><tr><th>Mate</th><td>19%</td></tr><tr><th>Veteran</th><td>0%</td></tr></tbody></table><button type="button" data-spar>Choose a tournament deck</button></section></div></div>';
    root.onclick=e=>{
      const b=/** @type {HTMLElement} */(e.target).closest('button');
      if(b?.dataset.meeting){
        chosen=b.dataset.meeting;
        for(const el of root.querySelectorAll('[data-meeting]'))el.setAttribute('aria-pressed',String(el===b));
        $('#meetingBox').innerHTML=detail(chosen);
        if(matchMedia('(max-width:900px)').matches)$('#meetingBox').scrollIntoView({block:'start',behavior:'smooth'});
      }
      if(b?.dataset.spar!==undefined)selection.begin({course:{mode:'bot',spar:true}});
      if(b?.dataset.meet)meet(...(/** @type {[string,string]} */(b.dataset.meet.split(' '))));
    };
  }
  // Sets sail against one meeting with the crew chosen last.
  function meet(style,level){
    try{localStorage.setItem('grandline.rival',JSON.stringify({mode:'bot',style,level}));}catch{}
    hub.start({op:'new',mode:'bot',style,level,deck:crewNow().spec,opponent:specOf(deckOf(meeting(style,level).deck)),first:'you',seed:null});
  }
  const outcome=last=>last.contract?(last.prize?'Contract kept: +'+last.prize+' Berries and a recruit.':'Contract broken: '+rules().rules[last.contract.rule].toLowerCase()+'.'):
    'Last cup: '+last.played.filter(Boolean).length+' of 3 at '+rivals.levels[last.level]+(last.prize?', '+last.prize.toLocaleString()+' Berries':'')+(last.poster?' and a '+words[last.poster]+' poster':'')+'.';
  // One sheet for both: a level, a deck of the captain's own cards, the price on the button.
  function sheet(taskId=''){
    const run=harbor.profile?.cup, task=(run?.contract)||(harbor.profile?.week||[]).find(t=>t.id===taskId), T=rules();
    if(run){
      const steps=run.against.map((a,i)=>'<li class="'+(run.played[i]===true?'beaten':run.played[i]===false?'lost':run.played.length===i?'next':'')+'">'+icon(run.played[i]===true?'check':run.played[i]===false?'close':who(a.style).icon)+who(a.style).name+'</li>').join('');
      show('<section class="rivalCup"><h2 id="title">'+(task?'Contract':'Rivals’ Cup')+' · '+rivals.levels[run.level]+'</h2>'+(task?'<p><b>'+esc(T.rules[task.rule])+'</b></p>':'')+'<ol class="cupRun">'+steps+'</ol><p>'+(run.token?'Your match is still open. Leaving it counts as a loss.':task?'One match, with the deck you chose.':'Match '+(run.played.length+1)+' of 3. The same deck all the way.')+
        '</p><footer><button type="button" data-close>Later</button><button type="button" class="gold" data-cup-play>'+(run.token&&harbor.solo?'Resume match':'Play '+who(run.against[run.played.length].style).name)+'</button></footer></section>');
      return;
    }
    const all=decksOwned(), now=trial.upcoming().level;
    show('<section class="rivalCup"><h2 id="title">'+(task?esc(T.rules[task.rule]):'Rivals’ Cup')+'</h2><p>'+(task?'A contract against '+who(task.style).name+', with one deck of cards you own. Keep the rule and win.':'Rin, Mako and Nori in a row, with one deck of cards you own and no changes between matches.')+'</p>'+
      '<label>Level<select id="cupLevel">'+Object.entries(rivals.levels).map(([k,name])=>'<option value="'+k+'"'+(k===now?' selected':'')+'>'+name+'</option>').join('')+'</select></label><ul class="cupPrizes"></ul>'+
      '<label>Deck<select id="cupDeck">'+all.map((d,i)=>'<option value="'+i+'">'+esc(d.name)+' · '+esc(catalog.cards[d.spec.leader].name)+'</option>').join('')+'</select></label><p role="status" class="cupStatus"></p>'+
      '<footer><button type="button" data-close>Not now</button><button type="button" class="gold" id="cupEnter"></button></footer></section>');
    const value=id=>/** @type {HTMLSelectElement} */($(id)).value, enter=/** @type {HTMLButtonElement} */($('#cupEnter'));
    const paint=()=>{
      const level=value('#cupLevel'), [price,prizes]=task?[stake(level),[0,stake(level)*T.pays]]:T.cup[level];
      $('.cupPrizes').innerHTML=task?'<li><b>Kept</b>'+prizes[1]+' Berries and one of three recruits</li><li><b>Broken</b>The stake is gone</li>':
        [1,2,3].map(n=>'<li><b>'+n+(n===1?' win':' wins')+'</b>'+prizes[n].toLocaleString()+(n===3?' and a poster':'')+'</li>').join('');
      $('.cupStatus').textContent=berries()<price?'You need '+(price-berries())+' more Berries.':'You have '+berries().toLocaleString()+' Berries. These matches pay nothing else.';
      enter.disabled=berries()<price;enter.textContent=(task?'Stake ':'Enter · ')+price+' Berries';
    };
    paint();
    $('#cupLevel').onchange=paint;
    enter.onclick=async()=>{
      try{await harbor.change(task?'contract':'cup',{level:value('#cupLevel'),deck:all[Number(value('#cupDeck'))].spec,...(task?{contract:task.id}:{})});sheet();trial.redraw();if(location.hash==='#crossing')page();}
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
    if(at.closest('[data-cup-play]')){play();return;}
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
  return {init,page,meeting,meet,beaten,outcome,learned,engraved,engraveOffer,words,nameOf:n=>catalog?.cards[n]?.name||n,specFor:(style,level)=>{const m=meeting(style,level);return m&&specOf(deckOf(m.deck));},kind,jobs};
})();
