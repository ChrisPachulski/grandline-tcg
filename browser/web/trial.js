'use strict';
// The early test: a host started with --trial lets a stranger play at once, without an account. This file has its main menu, its
// hints and the crossing: rivals beaten with cards the captain owns, the recruits they bring, and the cup. The server keeps and checks
// all of it (trial.py).
const trial=(()=>{
  const screens=new Set(['home','play','lobby','duel','table','decks','collection','store','opening','voyage','history','records','watch','guide','course','events','pool','training','settings','audio','profile','style']);
  const on=()=>document.body.dataset.trial==='on';
  const asked='grandline.trial.named';
  let named=false;
  try{named=!!localStorage.getItem(asked);}catch{}
  // Recruits: a crew's first win over a rival at a level offers one of three cards. The host draws them; the card joins what the
  // captain owns, and the deck that won takes it in for a card that leaves.
  const COPIES=2;
  const crews=()=>harbor.profile?.crews||{};
  const open=()=>Object.entries(crews()).flatMap(([lead,offers])=>Object.entries(offers).filter(([,o])=>!o.card).map(([offer,o])=>({lead,offer,...o})));
  const pending=()=>open()[0]||null;
  const recruits=lead=>Object.values(crews()[lead]||{}).filter(o=>o.card).length;
  const owned=n=>harbor.profile?.captain.owned[n]||0;
  const berries=()=>harbor.profile?.captain.berries||0;
  // Whether every card of a deck is the captain's own. Any deck plays; only such a deck takes a rival or enters the cup.
  const owns=spec=>typeof spec==='string'||!!spec&&owned(spec.leader)>0&&spec.cards.every(([n,q])=>owned(n)>=q);
  const recruitButton=(gold,words='Choose a recruit')=>'<button type="button" class="'+(gold?'gold':'')+'" data-recruit>'+icon('people')+words+'</button>';
  const plain=c=>[c.effect,c.trigger].filter(Boolean).join(' ').replace(/ ?\([^)]*\)/g,'').trim()||'No effect';
  const stat=c=>(c.category==='event'?'Event · ':c.category==='stage'?'Stage · ':'')+'Cost '+c.cost+(c.power?' · '+c.power:'');
  const jobs=c=>c.category==='event'?'Event':/^\[Blocker\]|\[Blocker\] \(After|gains \[Blocker\]/.test(c.effect||'')?'Blocker':'Attacker';
  // The deck the recruit goes into: the one just played, else the captain's newest deck with that Leader, else the ready-made one.
  function baseDeck(lead,data){
    const last=match?.settings?.deck, saved=decks.saved().filter(d=>d.deck.leader===lead&&d.legal!==false);
    const same=spec=>last&&typeof last!=='string'&&JSON.stringify([...spec.cards].sort())===JSON.stringify([...last.cards].sort());
    const mine=saved.find(d=>same(d.deck))||saved.at(-1);
    if(mine)return {id:mine.id,name:mine.name,version:mine.version,cards:mine.deck.cards};
    const ready=data.formats.decks.find(d=>d.leader===lead);
    return ready?{id:null,name:ready.name,cards:ready.cards}:null;
  }
  async function enlistCard(){
    const next=pending();
    if(!next)return;
    const {lead,offer,cards,looks=0}=next, data=await decks.load(), card=n=>data.cards[n], base=baseDeck(lead,data), [style,level]=offer.split(' ');
    const price=data.trial.looks[Math.min(looks,data.trial.looks.length-1)];
    let joins='', leaves='';
    show('<section class="recruitSheet"><h2 id="title">Choose a recruit</h2><p>You beat '+rivals.profile({mode:'bot',style}).name+' at '+rivals.levels[level]+' with '+esc(base?.name||card(lead).name)+
      '. One of these joins your collection, two copies of it.</p>'+
      '<div class="recruitOffer" role="group" aria-label="Who joins">'+cards.map(n=>'<button type="button" data-joins="'+n+'" aria-pressed="false"><img src="/art/'+n+'" alt=""><span><small>'+jobs(card(n))+' · '+stat(card(n)).replace('Event · ','')+
        '</small><b>'+esc(card(n).name)+'</b><i>'+esc(plain(card(n)))+'</i></span></button>').join('')+'</div>'+
      '<button type="button" id="recruitLook"'+(berries()<price?' disabled':'')+'>'+icon('again')+'Meet three others · '+price+' of your '+berries().toLocaleString()+' Berries</button>'+
      (base?'<h3>Who leaves '+esc(base.name)+'?</h3><div class="recruitCrew" role="group" aria-label="Who leaves">'+base.cards.filter(([,n])=>n>=COPIES).sort((a,b)=>card(a[0]).cost-card(b[0]).cost).map(([n,count])=>
        '<button type="button" data-leaves="'+n+'" aria-pressed="false"><img src="/thumb/'+n+'" alt=""><span><b>'+esc(card(n).name)+'</b><small>'+stat(card(n))+' · '+count+' in the crew</small><i>'+esc(plain(card(n)))+'</i></span></button>').join('')+'</div>':'')+
      '<p class="recruitWords" role="status"></p><footer><button type="button" id="recruitLater">Later</button><button type="button" class="gold" id="recruitDone" disabled>Recruit</button></footer></section>');
    const words=()=>{
      const done=/** @type {HTMLButtonElement} */($('#recruitDone'));
      done.disabled=!joins;
      done.textContent=!joins?'Choose who joins':leaves?'Swap 2 '+card(leaves).name+' for 2 '+card(joins).name:'Keep '+card(joins).name+' for later';
    };
    words();
    $('.recruitSheet').onclick=async e=>{
      const button=e.target.closest('button');
      if(!button)return;
      if(button.dataset.joins)joins=button.dataset.joins;
      if(button.dataset.leaves)leaves=leaves===button.dataset.leaves?'':button.dataset.leaves;
      for(const el of document.querySelectorAll('[data-joins],[data-leaves]'))el.setAttribute('aria-pressed',String([joins,leaves].includes(el.getAttribute('data-joins')||el.getAttribute('data-leaves'))));
      if(button.id==='recruitLater'){dialog.close();return;}
      if(!['recruitDone','recruitLook'].includes(button.id)){words();return;}
      button.disabled=true;
      try{
        if(button.id==='recruitLook'){await harbor.change('look',{leader:lead,offer});await enlistCard();return;}
        await harbor.change('recruit',{leader:lead,offer,card:joins});
        if(leaves&&base){
          const count=new Map(base.cards);
          count.set(leaves,count.get(leaves)-COPIES);count.set(joins,Math.min(4,(count.get(joins)||0)+COPIES));
          const spec={leader:lead,cards:[...count].filter(([,n])=>n)}, id=base.id||Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
          await harbor.change('deck',{entry:{id,name:base.id?base.name:'My '+base.name,deck:spec},version:base.version||0});
          if(match?.settings?.deck)match.settings.deck=spec;
          try{const last=JSON.parse(localStorage.getItem('grandline.matchup'))||{};localStorage.setItem('grandline.matchup',JSON.stringify({ai:'ST-02',...last,you:id}));}catch{}
        }
        dialog.close();
        if(pending())await enlistCard();
        redraw();
      }catch(error){$('.recruitWords').textContent=error.message;button.disabled=false;}
    };
  }
  function redraw(){
    if(document.querySelector('.trialMenu'))again();
    else if(match?.view?.result&&location.hash==='#table')render();
  }
  // The cup: three rivals in a row with one deck of your own cards. Entering costs Berries, and only wins bring them back.
  const cupOf=()=>harbor.profile?.cup||null;
  async function cupSheet(){
    const data=await decks.load(), {price,prizes}=data.trial.cup, run=cupOf(), last=harbor.profile?.lastCup;
    const marks=played=>'<ol class="cupRun">'+order.map((style,i)=>'<li class="'+(played[i]===true?'beaten':played[i]===false?'lost':played.length===i?'next':'')+'">'+icon(played[i]===true?'check':played[i]===false?'close':rivals.profile({mode:'bot',style}).icon)+rivals.profile({mode:'bot',style}).name+'</li>').join('')+'</ol>';
    if(run){
      show('<section class="rivalCup"><h2 id="title">Rivals’ Cup · '+rivals.levels[run.level]+'</h2>'+marks(run.played)+'<p>'+(run.token?'Your cup match is still open. Leaving it counts as a loss.':'Match '+(run.played.length+1)+' of 3. The same deck all the way.')+'</p><footer><button type="button" data-close>Later</button><button type="button" class="gold" data-cup-play>'+(run.token&&harbor.solo?'Resume match':'Play '+rivals.profile({mode:'bot',style:order[run.played.length]}).name)+'</button></footer></section>');
      return;
    }
    const all=[...decks.saved().filter(d=>d.legal!==false).map(d=>({name:d.name,spec:d.deck})),...data.trial.decks.map(id=>data.formats.decks.find(d=>d.id===id)).map(d=>({name:d.name,spec:{leader:d.leader,cards:d.cards}}))].filter(d=>owns(d.spec));
    const now=upcoming().level;
    show('<section class="rivalCup"><h2 id="title">Rivals’ Cup</h2><p>Rin, Mako and Nori in a row, with one deck of cards you own and no changes between matches.</p>'+(last?'<p class="cupLast">Last time: '+last.played.filter(Boolean).length+' of 3 at '+rivals.levels[last.level]+(last.prize?', '+last.prize+' Berries':'')+(last.poster?' and a '+words[last.poster]+' poster':'')+'.</p>':'')+
      '<ul class="cupPrizes"><li><b>1 win</b>'+prizes[1]+' Berries</li><li><b>2 wins</b>'+prizes[2]+' Berries</li><li><b>3 wins</b>'+prizes[3]+' Berries and a poster</li></ul>'+
      '<label>Deck<select id="cupDeck">'+all.map((d,i)=>'<option value="'+i+'">'+esc(d.name)+' · '+esc(data.cards[d.spec.leader].name)+'</option>').join('')+'</select></label>'+
      '<label>Level<select id="cupLevel">'+Object.entries(rivals.levels).map(([k,name])=>'<option value="'+k+'"'+(k===now?' selected':'')+'>'+name+'</option>').join('')+'</select></label><p role="status" class="cupStatus">'+(berries()<price?'You need '+(price-berries())+' more Berries.':'You have '+berries().toLocaleString()+' Berries.')+'</p>'+
      '<footer><button type="button" data-close>Not now</button><button type="button" class="gold" id="cupEnter"'+(berries()<price?' disabled':'')+'>Enter · '+price+' Berries</button></footer></section>');
    $('#cupEnter').onclick=async()=>{
      const pick=id=>/** @type {HTMLSelectElement} */($(id)).value;
      try{await harbor.change('cup',{level:pick('#cupLevel'),deck:all[Number(pick('#cupDeck'))].spec});await cupSheet();redraw();}
      catch(error){$('.cupStatus').textContent=error.message;}
    };
  }
  async function cupPlay(){
    const run=cupOf();
    dialog.close();
    if(!run)return;
    if(run.token&&harbor.solo){location.hash='table';return;}
    match=null;
    if(location.hash!=='#table')location.hash='table';
    await update({op:'new',cup:true,mode:'bot',level:run.level});
  }
  const words={C:'Common',UC:'Uncommon',R:'Rare',SR:'Super Rare',SEC:'Secret Rare'};
  async function turned(){
    const button=async id=>{for(let i=0;i<60;i++){const b=/** @type {HTMLButtonElement|null} */($(id));if(b&&b.offsetParent&&!b.disabled)return b;await new Promise(done=>setTimeout(done,150));}return null;};
    (await button('#studyReview'))?.click();
    (await button('#studyCoach'))?.click();
  }
  let again=()=>{}, cupToken='';
  document.addEventListener('captainsync',()=>{cupToken=cupOf()?.token||cupToken;});
  // Where a captain stands among the three rivals, from the wins the host keeps: beaten ones ticked, the next one named.
  function crossing(){
    const next=upcoming(), done=style=>rivals.wins(style).has(next.level);
    const all=order.every(done);
    return '<section class="crossingNow"><h2>'+(all?'Every rival beaten':rivals.levels[next.level]+' rivals')+'</h2><ol>'+rivals.captains().map(([style,p])=>{
      const beaten=done(style), now=!all&&style===next.style;
      return '<li class="'+(beaten?'beaten':now?'next':'')+'">'+icon(beaten?'check':p.icon)+'<b>'+p.name+'</b><small>'+(beaten?'Beaten':now?'Next':p.role)+'</small></li>';
    }).join('')+'</ol>'+'<div class="crossingActs">'+(pending()?recruitButton(false,open().length>1?open().length+' recruits are waiting':'A recruit is waiting'):'')+
      (harbor.profile?'<button type="button" data-cup>'+icon('coin')+(cupOf()?'Go on with the cup':'Rivals’ Cup')+'</button>':'')+'</div></section>';
  }
  function home(app,current,words){
    again=()=>home(app,current,words);
    const next=upcoming(), known=order.some(style=>rivals.wins(style).size), foe=rivals.profile({mode:'bot',...next});
    app.innerHTML='<div class="landing harborMenu trialMenu"><div class="utilities">'+audioDeck.button()+'</div><section class="titleMenu"><div class="crest">'+icon('helm')+'</div><h1>Grandline</h1>'+
      '<div class="destinations"><div class="sailActions">'+(current?'<a href="#table" class="continue">'+icon('sail')+'<span>Resume match<small>'+words+'</small></span></a>':
      '<button class="gold" data-solo>'+icon('sail')+(known?'<span>Play '+foe.name+'<small>'+rivals.levels[next.level]+' · '+foe.role+'</small></span>':'Play the computer')+'</button>')+'</div><div class="harborActions">'+
      (lobby.active()?'<a href="#lobby">'+icon('people')+'<span>Resume battle</span></a>':'<a href="#lobby" id="meetPlayer">'+icon('people')+'<span>Find a player</span></a>')+
      (current?'<button type="button" data-solo>'+icon('plus')+'New match</button>':'')+'</div><div role="navigation" aria-label="Destinations" class="trialLinks">'+
      [['decks','stack','My decks'],['collection','tiles','Cards'],['store','chest','Store'],['events','cards','Draft'],['voyage','sail','Bounties'],['course','book','Lessons']].map(([id,mark,label])=>'<a href="#'+id+'">'+icon(mark)+'<span>'+label+'</span>'+(id==='store'&&harbor.profile?'<b class="purse">'+berries().toLocaleString()+'</b>':'')+'</a>').join('')+'</div></div></section>'+
      '<section class="trialNote">'+crossing()+'<h2>Early test</h2><p>Beat rivals with your own cards to win recruits, Berries and wanted posters. Any deck is open against other players.</p>'+
      '<p>Something broken, or a ruling that looks wrong? Tell us from the match and we get the whole game with it.</p>'+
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
    const run=cupOf(), last=harbor.profile?.lastCup, mine=harbor.profile?.results.find(r=>r.token===match.token);
    const gains='<p class="gains">'+[mine?.bounty&&icon('coin')+'+'+mine.bounty+' Berries for beating '+rivals.profile(match.settings)?.name,mine?.poster&&icon('poster')+words[mine.poster]+' poster: every rival at '+rivals.levels[match.settings.level]+' is beaten',
      mine?.open&&'Practice deck: it holds cards you do not own, so no rival counts.'].filter(Boolean).map(s=>'<span>'+s+'</span>').join('')+'</p>';
    if(run?.played.length||last&&cupToken===match.token)return gains+(run?'<button class="gold" data-cup>Cup: match '+(run.played.length+1)+' of 3</button>':'<p class="ahead"><b>Cup over: '+last.played.filter(Boolean).length+' of 3.</b> '+(last.prize?last.prize+' Berries'+(last.poster?' and a '+words[last.poster]+' poster.':'.'):'No prize this time.')+'</p>'+(pending()?recruitButton(true):'')+'<a href="#home" class="changeCrew">Main menu</a>');
    const next=ahead(), now=rivals.profile(match.settings), waiting=won&&pending(), gold=waiting?'':'gold', change='<a href="#play" class="changeCrew">Change crew</a>';
    if(won&&next){
      const p=rivals.profile({mode:'bot',...next});
      return gains+'<p class="ahead"><b>Next: '+p.name+' · '+rivals.levels[next.level]+'</b> '+p.plan+'</p>'+(waiting?recruitButton(true):'')+'<button class="'+gold+'" data-ahead>Play '+p.name+'</button>'+change;
    }
    return gains+(waiting?recruitButton(true):'')+'<button class="'+gold+'" id="rematch">'+(now?'Play '+now.name+' again':'Play again')+'</button>'+change;
  }
  document.addEventListener('click',e=>{
    const at=/** @type {Element} */(e.target);
    // A lost match opens at its review, which marks the turns that cost most; any of them can be played again from there.
    if(at.closest('.spoils [data-watch]')&&match?.view?.result&&match.view.result.winner!==match.view.seat){turned();return;}
    if(at.closest('[data-recruit]')){enlistCard();return;}
    if(at.closest('[data-cup-play]')){cupPlay();return;}
    if(at.closest('[data-cup]')){cupSheet();return;}
    if(at.closest('.rivalCup [data-close]')){dialog.close();return;}
    const next=/** @type {Element} */(e.target).closest('[data-ahead]')&&ahead();
    if(!next)return;
    try{localStorage.setItem('grandline.rival',JSON.stringify({mode:'bot',...next}));}catch{}
    update({op:'new',...match.settings,seed:null,...next});
  });
  return {on,screens,home,aboard,asks,upcoming,recruits,owns,redraw,tip,noted,theme,onward};
})();
