'use strict';
// The early test: a host started with --trial offers a few ready decks, the computer and one queue, and nothing else. The server
// refuses the rest (trial.py); this file has its main menu and asks for a name instead of an account.
const trial=(()=>{
  const screens=new Set(['home','play','lobby','duel','table']);
  const on=()=>document.body.dataset.trial==='on';
  const asked='grandline.trial.named';
  let named=false;
  try{named=!!localStorage.getItem(asked);}catch{}
  // Recruits: the first win of a crew over a rival offers one of three cards. The host draws them and keeps the deck (trial.py).
  const COPIES=2;
  const offers=(lead,open=true)=>Object.entries(harbor.profile?.crews?.[lead]||{}).filter(([,o])=>open!==!!o.card);
  function pending(){
    for(const lead of Object.keys(harbor.profile?.crews||{}))
      for(const [rival] of offers(lead))return {lead,rival};
    return null;
  }
  const recruits=lead=>offers(lead,false).length;
  function own(deck){
    const cards=new Map(deck.cards);
    for(const [,o] of offers(deck.leader,false)){
      cards.set(o.card,(cards.get(o.card)||0)+COPIES);
      cards.set(o.out,cards.get(o.out)-COPIES);
    }
    return [...cards].filter(([,n])=>n>0);
  }
  const recruitButton=(gold,words='Choose a recruit')=>'<button type="button" class="'+(gold?'gold':'')+'" data-recruit>'+icon('people')+words+'</button>';
  async function enlistCard(){
    const next=pending();
    if(!next)return;
    const {lead,rival}=next, data=await decks.load(), deck=data.formats.decks.find(d=>d.leader===lead);
    const card=n=>data.cards[n], short=n=>([card(n).effect,card(n).trigger].filter(Boolean).join(' ')||'No effect').replace(/ ?\([^)]*\)/g,'').trim();
    const job=c=>c.category==='event'?'Event':/^\[Blocker\]|gains \[Blocker\]/.test(c.effect||'')?'Blocker':'Attacker';
    const {cards}=harbor.profile.crews[lead][rival];
    let joins='', leaves='';
    show('<section class="recruitSheet"><h2 id="title">Choose a recruit</h2><p>You beat '+rivals.profile({mode:'bot',style:rival}).name+' with '+esc(deck.name)+'. Two copies join this crew and two of another card leave. Recruits play against the computer only.</p>'+
      '<div class="recruitOffer" role="group" aria-label="Who joins">'+cards.map(n=>'<button type="button" data-joins="'+n+'" aria-pressed="false"><img src="/art/'+n+'" alt=""><span><small>'+job(card(n))+' · Cost '+card(n).cost+(card(n).power?' · '+card(n).power:'')+
        '</small><b>'+esc(card(n).name)+'</b><i>'+esc(short(n))+'</i></span></button>').join('')+'</div>'+
      '<h3>Who leaves?</h3><div class="recruitCrew" role="group" aria-label="Who leaves">'+own(deck).filter(([,n])=>n>=COPIES).sort((a,b)=>card(a[0]).cost-card(b[0]).cost).map(([n,count])=>
        '<button type="button" data-leaves="'+n+'" aria-pressed="false" title="'+esc(short(n))+'"><img src="/thumb/'+n+'" alt=""><span><b>'+esc(card(n).name)+'</b><small>'+(card(n).category==='event'?'Event · ':'')+'Cost '+card(n).cost+(card(n).power?' · '+card(n).power:'')+' · '+count+' in the crew</small></span></button>').join('')+'</div>'+
      '<p class="recruitWords" role="status"></p><footer><button type="button" id="recruitLater">Later</button><button type="button" class="gold" id="recruitDone" disabled>Recruit</button></footer></section>');
    const words=()=>{
      $('.recruitWords').textContent=leaves?card(leaves).name+': '+short(leaves):'';
      const done=/** @type {HTMLButtonElement} */($('#recruitDone'));
      done.disabled=!joins||!leaves;
      done.textContent=joins&&leaves?'Swap 2 '+card(leaves).name+' for 2 '+card(joins).name:joins?'Choose who leaves':'Choose who joins';
    };
    words();
    $('.recruitSheet').onclick=async e=>{
      const button=e.target.closest('button');
      if(!button)return;
      if(button.dataset.joins)joins=button.dataset.joins;
      if(button.dataset.leaves)leaves=button.dataset.leaves;
      for(const el of document.querySelectorAll('[data-joins],[data-leaves]'))el.setAttribute('aria-pressed',String([joins,leaves].includes(el.getAttribute('data-joins')||el.getAttribute('data-leaves'))));
      if(button.id==='recruitLater'){dialog.close();return;}
      if(button.id!=='recruitDone'){words();return;}
      button.disabled=true;
      try{
        await harbor.change('recruit',{leader:lead,rival,card:joins,out:leaves});
        dialog.close();
        if(document.querySelector('.trialMenu'))again();
        else if(match?.view?.result&&location.hash==='#table')render();
      }catch(error){$('.recruitWords').textContent=error.message;button.disabled=false;}
    };
  }
  let again=()=>{};
  // Where a captain stands among the three rivals, from the wins the host keeps: beaten ones ticked, the next one named.
  function crossing(){
    const next=upcoming(), done=style=>rivals.wins(style).has(next.level);
    const all=order.every(done);
    return '<section class="crossingNow"><h2>'+(all?'Every rival beaten':rivals.levels[next.level]+' rivals')+'</h2><ol>'+rivals.captains().map(([style,p])=>{
      const beaten=done(style), now=!all&&style===next.style;
      return '<li class="'+(beaten?'beaten':now?'next':'')+'">'+icon(beaten?'check':p.icon)+'<b>'+p.name+'</b><small>'+(beaten?'Beaten':now?'Next':p.role)+'</small></li>';
    }).join('')+'</ol>'+(pending()?recruitButton(false,'A recruit is waiting'):'')+'</section>';
  }
  function home(app,current,words){
    again=()=>home(app,current,words);
    const next=upcoming(), known=order.some(style=>rivals.wins(style).size), foe=rivals.profile({mode:'bot',...next});
    app.innerHTML='<div class="landing harborMenu trialMenu"><div class="utilities">'+audioDeck.button()+'</div><section class="titleMenu"><div class="crest">'+icon('helm')+'</div><h1>Grandline</h1>'+
      '<div class="destinations"><div class="sailActions">'+(current?'<a href="#table" class="continue">'+icon('sail')+'<span>Resume match<small>'+words+'</small></span></a>':
      '<button class="gold" data-solo>'+icon('sail')+(known?'<span>Play '+foe.name+'<small>'+rivals.levels[next.level]+' · '+foe.role+'</small></span>':'Play the computer')+'</button>')+'</div><div class="harborActions">'+
      (lobby.active()?'<a href="#lobby">'+icon('people')+'<span>Resume battle</span></a>':'<a href="#lobby" id="meetPlayer">'+icon('people')+'<span>Find a player</span></a>')+
      (current?'<button type="button" data-solo>'+icon('plus')+'New match</button>':'')+'</div></div></section>'+
      '<section class="trialNote">'+crossing()+'<h2>Early test</h2><p>Six ready-made decks, one for each color. Beat the three rivals at five levels, or meet another player.</p>'+
      '<p>The first win over each rival brings your crew a new card. Building whole decks is not here yet.</p><p>Did something break, or does a ruling look wrong? Tell us from the match and we get the whole game with it.</p>'+
      '<div><button type="button" id="trialRules">'+icon('book')+'How to play</button><button type="button" data-report>'+icon('lamp')+'Report a problem</button></div>'+
      '<small>Unofficial fan project. Not made or endorsed by the owners of the One Piece Card Game.</small></section></div>';
    $('#trialRules').onclick=()=>$('#help').click();
  }
  // The first match against the computer needs no question at all.
  async function aboard(){
    if(!harbor.profile)await harbor.enlist(crew.identity());
  }
  // Other players see a name, so the first search asks for one. True while it asks.
  function asks(){
    if(harbor.profile&&named)return false;
    show('<form class="trialName signForm"><h2 id="title">What should other players call you?</h2><label>Name<input name="captain" maxlength="18" required autocomplete="off" value="'+
      esc(harbor.profile&&harbor.profile.captain.name!=='Captain'?harbor.profile.captain.name:'')+'"></label><p role="status">No account needed. This browser remembers you.</p><button class="gold">Find match</button></form>');
    const form=/** @type {HTMLFormElement} */($('.trialName')), button=form.querySelector('button'), status=form.querySelector('p');
    form.querySelector('input').focus();
    form.onsubmit=async event=>{
      event.preventDefault();
      const name=String(new FormData(form).get('captain')).trim();
      if(!name)return;
      button.disabled=true;
      try{
        if(harbor.profile)await harbor.rename(name);
        else await harbor.enlist({...crew.identity(),name});
        named=true;
        try{localStorage.setItem(asked,'1');}catch{}
        dialog.close();
        $('#findMatch')?.click();
      }catch(error){status.textContent=error.message;button.disabled=false;}
    };
    return true;
  }
  // The rival to meet next: every rival at the easiest level first, then all of them at the next one.
  const order=['pressure','control','guard'];
  function ahead(){
    for(const level of Object.keys(rivals.levels))
      for(const style of order)if(!rivals.wins(style).has(level))return {style,level};
    return null;
  }
  // The rival chosen last stays until that level is beaten.
  const rival=last=>last&&!rivals.wins(last.style).has(last.level)?last:ahead()||{style:order[0],level:'full'};
  // The same answer the match setup gives, so the main menu never names somebody else.
  function upcoming(){
    let last=null;
    try{last=JSON.parse(localStorage.getItem('grandline.rival'));}catch{}
    return rival(rivals.profile(last)&&Object.hasOwn(rivals.levels,last.level)?{style:last.style,level:last.level}:null);
  }
  // What the player has done alone so far. A hint for one thing stays until it was done three times, however many matches that takes.
  const practiced=()=>localRecords.read('grandline.trial.practiced',{}), OFTEN=3;
  const learning=skill=>(practiced()[skill]||0)<OFTEN;
  function noted(choice){
    const skill={play_card:'play',attack:'attack',give_don:'don',block:'block',counter:'counter'}[choice?.do];
    if(!on()||!skill||!match||match.players||!learning(skill))return;
    try{localRecords.write('grandline.trial.practiced',{...practiced(),[skill]:(practiced()[skill]||0)+1});}catch{}
  }
  // An attack on the player: what is at stake, and the cheapest good answer.
  function defence(ask){
    const battle=match.view.battle, a=battle&&lookup(battle.attacker), t=battle&&lookup(battle.target);
    if(!a||!t)return '';
    const name=c=>info(c)?.name, {you}=match.view, leader=t.id===you.leader.id, lives=you.life_count;
    if(a.power<t.power)return 'This attack fails: '+a.power+' against '+t.power+'. You can let it.';
    const stake=!leader?name(t)+' is K.O.’d if it hits. ':lives?'':'At 0 Life this hit loses the match. ';
    if(ask.kind==='block'){
      if(!learning('block'))return '';
      const [m]=ask.choices.filter(c=>c.do==='block').sort((x,y)=>lookup(x.card).power-lookup(y.card).power), b=m&&lookup(m.card);
      if(!b)return '';
      return stake+name(b)+' can take the hit instead'+(b.power>a.power?' and survives it.':', but is K.O.’d.')+(leader&&lives>3?' With '+lives+' Life you can also let it through.':'');
    }
    if(!learning('counter'))return '';
    const need=a.power-t.power+1000, enough=ask.choices.filter(c=>c.do==='counter'&&c.target===t.id&&c.counter>=need).sort((x,y)=>x.counter-y.counter)[0];
    if(leader&&lives>3)return 'You can take this one: the Life card goes to your hand. '+(enough?'Or trash '+name(lookup(enough.card))+' for +'+enough.counter+' to stop it.':'');
    if(enough)return stake+'Trash '+name(lookup(enough.card))+' for +'+enough.counter+': '+(t.power+enough.counter)+' beats '+a.power+'.';
    return stake+(ask.choices.some(c=>c.do==='counter')?'You need +'+need+', so it takes more than one card.':'');
  }
  // One good next move, in words, from the moves the engine offers. Empty when there is nothing sure to say.
  function tip(ask){
    if(!on()||ask.lesson||match.players||match.replay)return '';
    if(['block','counter'].includes(ask.kind))return defence(ask);
    if(ask.kind!=='main'||!['play','attack','don'].some(learning))return '';
    const touch=matchMedia('(pointer:coarse)').matches, named=id=>info(lookup(id))?.name;
    const early=match.view.turn<=2, {you,opponent}=match.view, foe=opponent.leader;
    const crew=ask.choices.filter(m=>m.do==='play_card'&&m.category==='character').sort((a,b)=>b.cost-a.cost)[0];
    if(crew&&you.character_area.length<5&&learning('play'))
      return (early?'No attacks on the first turn. ':'')+(touch?'Tap '+named(crew.card)+', then Play':'Drag '+named(crew.card)+' onto the sea')+'. It costs '+crew.cost+' DON!!.';
    const power=id=>lookup(id)?.power||0;
    const hit=ask.choices.filter(m=>m.do==='attack'&&m.target===foe.id&&power(m.card)>=foe.power).sort((a,b)=>power(b.card)-power(a.card))[0];
    if(hit&&learning('attack'))return (touch?'Tap '+named(hit.card)+' and attack ':'Attack: drag '+named(hit.card)+' onto ')+named(foe.id)+'. '+
      (power(hit.card)===foe.power?'A tie hits.':power(hit.card)+' beats '+foe.power+'.');
    // A card that falls just short: DON!! makes up the difference.
    const lacks=c=>Math.max(1,(foe.power-c.power)/1000), ready=[you.leader,...you.character_area].filter(c=>ask.choices.some(m=>m.do==='attack'&&m.card===c.id&&m.target===foe.id));
    const short=!hit&&ready.filter(c=>lacks(c)<=you.don_active).sort((a,b)=>lacks(a)-lacks(b))[0];
    if(short&&learning('don'))return 'Give '+named(short.id)+' '+lacks(short)+' DON!! first: '+(short.power+1000*lacks(short))+(lacks(short)*1000+short.power===foe.power?' ties ':' beats ')+foe.power+(short.power+1000*lacks(short)===foe.power?', and a tie hits.':'.');
    if(hit||short)return '';
    if(early)return 'No good play yet. End your turn: more DON!! comes next time.';
    return ask.choices.some(m=>m.do==='attack')?'':'No attacks left. End your turn.';
  }
  // What each rival is good practice for, said before the first cards of the easier levels.
  const practice={pressure:'Practice attacking: equal or higher power hits.',control:'Practice protecting your crew: a rested Character can be attacked.',guard:'Practice getting past Blockers: attack twice, or with more power than they can stop.'};
  const theme=()=>on()&&!match.players&&['deckhand','sailor'].includes(match.settings.level)&&practice[match.settings.style]||'';
  // How a finished match against the computer goes on: who is next after a win, the same rival again after a loss.
  function onward(won){
    const next=ahead(), now=rivals.profile(match.settings), waiting=won&&pending(), gold=waiting?'':'gold', change='<a href="#play" class="changeCrew">Change crew</a>';
    if(won&&next){
      const p=rivals.profile({mode:'bot',...next});
      return '<p class="ahead"><b>Next: '+p.name+' · '+rivals.levels[next.level]+'</b> '+p.plan+'</p>'+(waiting?recruitButton(true):'')+'<button class="'+gold+'" data-ahead>Play '+p.name+'</button>'+change;
    }
    return (waiting?recruitButton(true):'')+'<button class="'+gold+'" id="rematch">'+(now?'Play '+now.name+' again':'Play again')+'</button>'+change;
  }
  document.addEventListener('click',e=>{
    if(/** @type {Element} */(e.target).closest('[data-recruit]')){enlistCard();return;}
    const next=/** @type {Element} */(e.target).closest('[data-ahead]')&&ahead();
    if(!next)return;
    try{localStorage.setItem('grandline.rival',JSON.stringify({mode:'bot',...next}));}catch{}
    update({op:'new',...match.settings,seed:null,...next});
  });
  return {on,screens,home,aboard,asks,upcoming,recruits,tip,noted,theme,onward};
})();
