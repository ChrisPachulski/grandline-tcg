'use strict';
// The crossing, on the website and in the Mac app, and the early test: a host started with --trial lets a stranger play at once,
// without an account. This file has the main menu, the hints and the crossing: rivals beaten with cards the captain owns, the recruits they bring, and the cup. The server keeps and checks
// all of it (trial.py).
const trial=(()=>{
  const screens=new Set(['home','crossing','practice','friends','play','lobby','duel','table','decks','collection','store','opening','voyage','history','records','watch','guide','course','events','pool','training','settings','audio','profile','style']);
  const on=()=>document.body.dataset.trial==='on';
  // The website's test for strangers, which leaves out what the Mac app has beside the crossing.
  const early=()=>document.body.dataset.early==='on';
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
  async function enlistCard(first=''){
    const next=pending();
    if(!next)return;
    const {lead,offer,cards,looks=0}=next, data=await decks.load(), card=n=>data.cards[n], base=baseDeck(lead,data), [style,level]=offer.split(' '), kept=!rivals.profile({mode:'bot',style});
    const price=data.trial.looks[Math.min(looks,data.trial.looks.length-1)];
    let joins='', leaves='';
    const quiet=[...Object.values(crews()).flatMap(o=>Object.values(o))].filter(o=>o.card).length<3;
    const next4=upcoming(), foe=rivals.profile({mode:'bot',...next4}), wants=crossing.meeting(next4.style,next4.level);
    const helps=n=>wants&&crossing.kind(card(n))===wants.bring?'<em>Helps against '+foe.name+' next</em>':'';
    // The card that does least: no effect first, then the least power for its cost.
    const least=base?[...base.cards].filter(([n,q])=>q>=COPIES&&card(n).category==='character').sort(([a],[b])=>(card(a).effect?1:0)-(card(b).effect?1:0)||(card(a).power||0)-card(a).cost*1000-((card(b).power||0)-card(b).cost*1000))[0]?.[0]:'';
    leaves=least;
    show('<section class="recruitSheet"><h2 id="title">Choose a recruit</h2><p>'+(kept?'You kept a contract':'You beat '+rivals.profile({mode:'bot',style}).name)+' at '+rivals.levels[level]+' with '+esc(base?.name||card(lead).name)+
      '. One of these joins your collection, two copies of it.</p>'+
      '<div class="recruitOffer" role="group" aria-label="Who joins">'+cards.map(n=>'<button type="button" data-joins="'+n+'" aria-pressed="false"><img src="/art/'+n+'" alt=""><span><small>'+jobs(card(n))+' · '+stat(card(n)).replace('Event · ','')+
        '</small><b>'+esc(card(n).name)+'</b><i>'+esc(plain(card(n)))+'</i>'+helps(n)+'</span></button>').join('')+'</div>'+
      '<button type="button" id="recruitLook"'+(berries()<price?' disabled':'')+'>'+icon('again')+'Meet three others · '+price+' of your '+berries().toLocaleString()+' Berries</button>'+
      (base?(least?'<p class="leaving"><img src="/thumb/'+least+'" alt=""><span></span></p>':'')+'<details class="crewChange"'+(quiet&&least?'':' open')+'><summary>'+(least?'Choose who leaves yourself':'Who leaves '+esc(base.name)+'?')+'</summary><div class="recruitCrew" role="group" aria-label="Who leaves">'+base.cards.filter(([,n])=>n>=COPIES).sort((a,b)=>card(a[0]).cost-card(b[0]).cost).map(([n,count])=>
        '<button type="button" data-leaves="'+n+'" aria-pressed="false"><img src="/thumb/'+n+'" alt=""><span><b>'+esc(card(n).name)+'</b><small>'+stat(card(n))+' · '+count+' in the crew</small>'+(n===least?'<em>Does the least here</em>':'')+'<i>'+esc(plain(card(n)))+'</i></span></button>').join('')+'</div></details>':'')+
      '<p class="recruitWords" role="status"></p><footer><button type="button" id="recruitLater">Later</button><button type="button" class="gold" id="recruitDone" disabled>Recruit</button></footer></section>');
    const words=()=>{
      const done=/** @type {HTMLButtonElement} */($('#recruitDone'));
      done.disabled=!joins;
      const line=$('.leaving');
      if(line){
        const c=leaves&&card(leaves);
        line.querySelector('img').hidden=!c;
        if(c)line.querySelector('img').src='/thumb/'+leaves;
        line.querySelector('span').innerHTML=c?'<b>Two '+esc(c.name)+' leave.</b> '+(leaves===least?(c.effect?'They do the least for their cost.':'They have no effect.'):'Your choice.')+(joins?' '+esc(card(joins).name)+' '+(card(joins).category==='event'?'answers an attack or clears the way.':jobs(card(joins))==='Blocker'?'can take a hit for your Leader.':'attacks with '+(card(joins).power||0)+'.'):''):'Your deck stays as it is. The recruit waits in your collection.';
      }
      done.textContent=!joins?'Choose who joins':leaves?'Swap 2 '+card(leaves).name+' for 2 '+card(joins).name:'Keep '+card(joins).name+' for later';
    };
    if(cards.includes(first)){joins=first;document.querySelector('[data-joins="'+first+'"]').setAttribute('aria-pressed','true');}
    words();
    $('.recruitSheet').onclick=async e=>{
      const button=e.target.closest('button');
      if(!button)return;
      if(button.dataset.joins)joins=button.dataset.joins;
      if(button.dataset.leaves)leaves=leaves===button.dataset.leaves?'':button.dataset.leaves;
      for(const el of document.querySelectorAll('[data-joins],[data-leaves]'))el.setAttribute('aria-pressed',String([joins,leaves].filter(Boolean).includes(el.getAttribute('data-joins')||el.getAttribute('data-leaves'))));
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
  const cupOf=()=>harbor.profile?.cup||null;
  const words={C:'Common',UC:'Uncommon',R:'Rare',SR:'Super Rare',SEC:'Secret Rare'};
  async function turned(){
    const button=async id=>{for(let i=0;i<60;i++){const b=/** @type {HTMLButtonElement|null} */($(id));if(b&&b.offsetParent&&!b.disabled)return b;await new Promise(done=>setTimeout(done,150));}return null;};
    (await button('#studyReview'))?.click();
    (await button('#studyCoach'))?.click();
  }
  let again=()=>{}, cupToken='', drawn='';
  document.addEventListener('captainsync',()=>{
    cupToken=cupOf()?.token||cupToken;
    // The record of a match can come after its last move: the prize and the way on are drawn once more with it.
    if(on()&&match?.view?.result&&!match.players&&!match.replay&&location.hash==='#table'&&!document.querySelector('dialog[open]')&&drawn!==match.token&&harbor.profile?.results.some(r=>r.token===match.token)){drawn=match.token;render();}
  });
  // Where a captain stands among the three rivals, from the wins the host keeps: beaten ones ticked, the next one named.
  function voyageNow(){
    const {level}=upcoming(), known=!!(harbor.profile&&harbor.profile.results.length), total=Object.keys(rivals.levels).reduce((n,k)=>n+order.filter(style=>crossing.beaten(style,k)).length,0);
    return '<section class="crossingNow"><h2>'+(total===15?'Every rival beaten':rivals.levels[level]+' rivals')+'</h2><ol>'+order.map(style=>{
      const done=crossing.beaten(style,level), next=upcoming().style===style&&!done, p=rivals.profile({mode:'bot',style});
      return '<li data-rival="'+style+'" class="'+(done?'beaten':next?'next':'')+'">'+icon(done?'check':p.icon)+'<b>'+p.name+'</b><small>'+(done?'Beaten':next?'Next':p.role)+'</small></li>';
    }).join('')+'</ol>'+(known?'<div class="crossingActs">'+(pending()?recruitButton(false,open().length>1?open().length+' recruits are waiting':'A recruit is waiting'):'')+
      '<a class="button" href="#crossing">'+icon('wave')+'The crossing · '+total+' of 15</a></div>':firstPrize())+'</section>';
  }
  // What the very first win brings: these three cards, and no others (trial.py).
  function firstPrize(){
    const cards=firstCards;
    return cards.length?'<div class="firstPrize"><p>Beat Rin and choose your first recruit:</p><div>'+cards.map(c=>'<figure><img src="/thumb/'+c.number+'" alt=""><figcaption>'+esc(c.name)+'<small>'+jobs(c)+'</small></figcaption></figure>').join('')+'</div></div>':'';
  }
  let firstCards=/** @type {any[]} */([]);
  function init(data){
    if(!data.trial)return;
    crossing.init(data);
    firstCards=(data.trial.first['ST01-001']||[]).map(n=>data.cards[n]).filter(Boolean);
  }
  function home(app,current,words){
    again=()=>home(app,current,words);
    const next=upcoming(), known=order.some(style=>rivals.wins(style).size), foe=rivals.profile({mode:'bot',...next});
    app.innerHTML='<div class="landing harborMenu trialMenu">'+(early()?'':crew.badge())+'<div class="utilities">'+(early()?'':crew.packLink())+audioDeck.button()+(early()?'':'<a href="#guide">'+icon('book')+'How to play</a><a href="#settings">'+icon('gear')+'Settings</a>')+'</div><section class="titleMenu"><div class="crest">'+icon('helm')+'</div><h1>Grandline</h1>'+
      '<div class="destinations"><div class="sailActions">'+(current?'<a href="#table" class="continue">'+icon('sail')+'<span>Resume match<small>'+words+'</small></span></a>':
      '<button class="gold" data-solo>'+icon('sail')+(known?'<span>Play '+foe.name+'<small>'+rivals.levels[next.level]+' · '+foe.role+'</small></span>':'<span>Play your first match<small>Against Rin'+(early()?' · No sign-up':'')+'</small></span>')+'</button>'+(known?'':'<button type="button" data-lesson-first>'+icon('book')+'<span>Learn it move by move</span></button>'))+'</div><div class="harborActions">'+
      (lobby.active()?'<a href="#lobby">'+icon('people')+'<span>Resume battle</span></a>':'<a href="#lobby" id="meetPlayer">'+icon('people')+'<span>Find a player</span></a><a href="#friends">'+icon('plus')+'<span>Play a friend</span></a>')+(current&&!early()?'':'<a href="#practice">'+icon('lamp')+'<span>Practice</span></a>')+
      (current?'<button type="button" data-solo>'+icon('plus')+'New match</button>':'')+'</div><div role="navigation" aria-label="Destinations" class="trialLinks'+(early()?'':' whole')+'">'+
      [...(early()?[]:[['crossing','wave','Crossing']]),['decks','stack','My decks'],['collection','tiles','Cards'],['store','chest','Store'],['events','cards','Draft'],['voyage','sail','Bounties'],['course','book','Lessons'],...(early()?[]:[['arenas','rose','Arenas'],['training','lamp','Training'],['history','time','History']])].map(([id,mark,label])=>'<a href="#'+id+'">'+icon(mark)+'<span>'+label+'</span>'+(id==='store'&&harbor.profile?'<b class="purse">'+berries().toLocaleString()+'</b>':'')+'</a>').join('')+'</div></div></section>'+
      '<section class="trialNote">'+voyageNow()+(!early()?'</section></div>':'<h2>Early test</h2>'+
      '<p>Something broken, or a ruling that looks wrong? Tell us from the match and we get the whole game with it.</p>'+
      '<div><button type="button" id="trialRules">'+icon('book')+'How to play</button><button type="button" data-report>'+icon('lamp')+'Report a problem</button></div>'+
      '<small>Unofficial fan project. Not made or endorsed by the owners of the One Piece Card Game.</small></section></div>');
    const lesson=/** @type {HTMLElement|null} */($('[data-lesson-first]'));
    if(lesson)lesson.onclick=()=>selection.begin({course:{mode:'guided',lesson:null}});
    if(early())$('#trialRules').onclick=()=>$('#help').click();
  }
  // The first match against the computer needs no question at all.
  async function aboard(){
    if(!harbor.profile)await harbor.enlist(crew.identity());
  }
  // Other players see a name, so the first search asks for one. True while it asks.
  function asks(){
    if(harbor.profile&&named)return false;
    show('<form class="trialName signForm"><h2 id="title">What should other players call you?</h2><label>Name<input name="captain" maxlength="18" required autocomplete="off" value="'+
      esc(harbor.profile&&harbor.profile.captain.name!=='Captain'?harbor.profile.captain.name:'')+'"></label><p role="status">No account needed. This browser remembers you.</p><button class="gold">'+(location.hash==='#friends'?'Go on':'Find match')+'</button></form>');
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
        ($('#findMatch')||$(/[?&]code=/.test(location.search)?'#joinRoom':'#hostRoom'))?.click();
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
  // The very first match has one small goal, and says so when it is met.
  let praise='', praised='', hunted=null;
  const rookie=()=>on()&&match&&!match.players&&!match.replay&&match.settings.mode==='bot'&&!(harbor.profile?.results||[]).some(r=>r.token!==match.token);
  function noted(choice){
    if(choice?.do==='attack'&&praised!==match?.token&&rookie()&&choice.target!==match.view.opponent.leader.id)hunted={id:choice.target,name:info(lookup(choice.target))?.name};
    if(on()&&choice?.do==='attack'&&match&&!match.players&&choice.target!==match.view.opponent.leader.id&&learning('hunt'))
      try{localRecords.write('grandline.trial.practiced',{...practiced(),hunt:(practiced().hunt||0)+1});}catch{}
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
    if(ask.kind==='block'){
      if(!learning('block'))return '';
      const [m]=ask.choices.filter(c=>c.do==='block').sort((x,y)=>lookup(x.card).power-lookup(y.card).power), b=m&&lookup(m.card);
      if(!b)return '';
      return name(b)+' can take the hit instead'+(b.power>a.power?' and survives it.':', but is K.O.’d.')+(leader&&lives>3?' With '+lives+' Life you can also let it through.':'');
    }
    if(!learning('counter'))return '';
    const need=a.power-t.power+1000, enough=ask.choices.filter(c=>helps(c,t)&&lift(c)>=need).sort((x,y)=>lift(x)-lift(y))[0], use=enough&&(enough.target==null?'play ':'trash ')+name(lookup(enough.card))+' for +'+lift(enough);
    if(leader&&lives>3)return 'You can take this one: the Life card goes to your hand. '+(enough?'Or '+use+' to stop it.':'');
    if(enough)return use[0].toUpperCase()+use.slice(1)+': '+(t.power+lift(enough))+' beats '+a.power+'.';
    return rally(ask,a,t).reaches?'Counters add up: play them one after another.':'';
  }
  // Whether five cards make a start: a Character for two of the first three turns' DON!!.
  function opening(){
    if(!learning('play'))return '';
    const you=match.view.you, first=match.view.first_seat===match.view.seat, turns=first?[1,3,5]:[2,4,6], costs=you.hand.map(c=>info(c)).filter(c=>c?.category==='character').map(c=>c.cost);
    const left=[...costs], met=turns.filter(d=>{const i=left.findIndex(c=>c<=d&&c>=d-1);if(i<0)return false;left.splice(i,1);return true;}).length;
    return 'You have '+turns.join(', ')+' DON!! on your first three turns. '+(met>1?'This hand has a Character for '+met+' of them: keep it.':'This hand has a Character for '+(met||'none')+' of them: a redraw is worth it.');
  }
  // The drag a hint has just asked for, shown on the table once a match for each kind of move, until the player has done it.
  let way=/** @type {[number,number|null,string]|null} */(null);
  const shown=new Set();
  function demonstrate(){
    const next=way, key=match?.token+' '+next?.[2];
    if(!next||shown.has(key)||matchMedia('(pointer:coarse)').matches||match.ask?.kind!=='main'||!learning(next[2]))return null;
    shown.add(key);
    return /** @type {[number,number|null]} */([next[0],next[1]]);
  }
  // One good next move, in words, from the moves the engine offers. Empty when there is nothing sure to say.
  function tip(ask){
    way=null;
    if(!on()||ask.lesson||match.players||match.replay)return '';
    if(['block','counter'].includes(ask.kind))return defence(ask);
    if(ask.kind==='main'&&hunted){
      if(!match.view.opponent.character_area.some(c=>c.id===hunted.id)){praised=match.token;praise='Goal met: '+hunted.name+' is off the table and cannot attack you. The side with more Characters has more attacks.';}
      hunted=null;
    }
    if(ask.kind==='main'&&praise&&praised===match.token){const words=praise;if(match.view.active===match.view.seat||ask.choices.length)setTimeout(()=>{praise='';},4000);return words;}
    if(ask.kind==='mulligan')return opening();
    if(ask.kind!=='main'||!['play','attack','don','hunt'].some(learning))return '';
    const touch=matchMedia('(pointer:coarse)').matches, named=id=>info(lookup(id))?.name;
    const early=match.view.turn<=2, {you,opponent}=match.view, foe=opponent.leader;
    const crew=ask.choices.filter(m=>m.do==='play_card'&&m.category==='character').sort((a,b)=>b.cost-a.cost)[0];
    // Attacks come before new cards: a Trigger can only take what is on the table, and unused DON!! keeps the other side guessing.
    const power=id=>lookup(id)?.power||0, swings=ask.choices.filter(m=>m.do==='attack'&&power(m.card)>=power(m.target)).sort((a,b)=>power(a.card)-power(b.card));
    const prey=swings.filter(m=>m.target!==foe.id).sort((a,b)=>power(b.target)-power(a.target)||power(a.card)-power(b.card))[0];
    if(prey&&foe&&opponent.life_count>1&&learning('hunt')){way=[prey.card,prey.target,'hunt'];return (touch?'Tap '+named(prey.card)+' and attack ':'Drag '+named(prey.card)+' onto ')+named(prey.target)+'. It is rested, so it can be hit, and it will not attack you again. A lost Life card would go to their hand.';}
    if(crew&&you.character_area.length<5&&learning('play')&&!(swings.length&&learning('attack'))){
      way=[crew.card,null,'play'];
      return (early?'No attacks on the first turn. ':'')+(touch?'Tap '+named(crew.card)+', then Play':'Drag '+named(crew.card)+' onto the sea')+'. It costs '+crew.cost+' DON!!.';
    }
    const leaders=swings.filter(m=>m.target===foe.id), hit=leaders[0];
    if(hit&&learning('attack')){way=[hit.card,foe.id,'attack'];return (touch?'Tap '+named(hit.card)+' and attack ':'Attack: drag '+named(hit.card)+' onto ')+named(foe.id)+'. '+
      (power(hit.card)===foe.power?'A tie hits.':power(hit.card)+' beats '+foe.power+'.')+(leaders.length>1?' Weakest first: each hit gives them a card to defend with.':'');}
    // A card that falls just short: DON!! makes up the difference.
    const lacks=c=>Math.max(1,(foe.power-c.power)/1000), ready=[you.leader,...you.character_area].filter(c=>ask.choices.some(m=>m.do==='attack'&&m.card===c.id&&m.target===foe.id));
    const short=!hit&&ready.filter(c=>lacks(c)<=you.don_active).sort((a,b)=>lacks(a)-lacks(b))[0];
    if(short&&learning('don'))return 'Give '+named(short.id)+' '+lacks(short)+' DON!! first: '+(short.power+1000*lacks(short))+(lacks(short)*1000+short.power===foe.power?' ties ':' beats ')+foe.power+(short.power+1000*lacks(short)===foe.power?', and a tie hits.':'.');
    if(hit||short)return '';
    if(!['play','attack','don'].some(learning))return '';
    if(early)return 'No good play yet. End your turn: more DON!! comes next time.';
    return ask.choices.some(m=>m.do==='attack')?'':'No attacks left. End your turn.';
  }
  // What each rival is good practice for, said before the first cards of the easier levels.
  const practice={pressure:'Practice attacking: equal or higher power hits.',control:'Practice protecting your crew: a rested Character can be attacked.',guard:'Practice getting past Blockers: attack twice, or with more power than they can stop.'};
  const theme=()=>rookie()?'Your first goal: K.O. one of their Characters. Only a rested one can be attacked, and a Character rests when it attacks.':on()&&!match.players&&['deckhand','sailor'].includes(match.settings.level)&&practice[match.settings.style]||'';
  // How a finished match against the computer goes on: who is next after a win, the same rival again after a loss.
  function onward(won){
    const run=cupOf(), last=harbor.profile?.lastCup, mine=harbor.profile?.results.find(r=>r.token===match.token), paid=harbor.profile?.captain.paid?.[match.token]||0;
    const staked=mine?.staked||last&&last.token===match.token||run&&cupToken===match.token;
    const gains='<p class="gains">'+[paid&&icon('coin')+'+'+paid+' Berries'+(mine?.bounty?' and '+mine.bounty+' for beating '+rivals.profile(match.settings)?.name:''),...(mine?.posters||[]).map(r=>icon('poster')+words[r]+' poster: choose any '+words[r]+' card'),
      mine?.open&&rivals.profile(match.settings)&&!staked&&'Practice: a rival counts with your own cards, against the deck that waits there.'].filter(Boolean).map(s=>'<span>'+s+'</span>').join('')+'</p>';
    const offer=pending(), prize=offer&&won?'<div class="wonCards"><p>Choose who joins your crew</p><div>'+offer.cards.map(n=>'<button type="button" data-recruit="'+n+'"><img src="/art/'+n+'" alt="'+esc(crossing.nameOf(n))+'"></button>').join('')+'</div></div>':'';
    if(staked)return gains+(run?'<button class="gold" data-cup>'+(run.route?'Expedition: stage '+(run.played.length+1)+' of '+run.route.length:'Cup: match '+(run.played.length+1)+' of 3')+'</button>':'<p class="ahead"><b>'+crossing.outcome(last)+'</b></p>'+prize+'<a href="#crossing" class="button '+(prize?'':'gold')+'">The crossing</a>');
    const next=ahead(), now=rivals.profile(match.settings), waiting=won&&offer, gold=waiting?'':'gold', change='<a href="#crossing" class="changeCrew">The crossing</a>';
    if(won&&next){
      const p=rivals.profile({mode:'bot',...next}), m=crossing.meeting(next.style,next.level);
      return gains+prize+'<p class="ahead"><b>Next: '+p.name+' · '+rivals.levels[next.level]+(m?' · '+esc(m.title):'')+'</b> '+esc(m?m.problem:p.plan)+'</p><button class="'+gold+'" data-ahead>Play '+p.name+'</button>'+change;
    }
    const met=crossing.meeting(match.settings.style,match.settings.level);
    if(!now)return gains+'<p class="ahead">'+crossing.against(match.view.opponent.leader.number)+'</p><button class="gold" id="rematch">Play this deck again</button><a href="#practice" class="changeCrew">Another tournament deck</a>';
    const fix=!won&&met&&!mine?.open?crossing.remedy(match.settings.style,match.settings.level):null;
    return gains+prize+(!won&&met?'<p class="ahead"><b>'+esc(met.title)+'</b> '+esc(met.counsel)+' '+crossing.progress(match.settings.style,match.settings.level)+'</p>'+(fix?'<button type="button" class="remedy" data-remedy><img src="/thumb/'+fix.joins.number+'" alt=""><span><b>Swap 2 '+esc(fix.leaves.name)+' for 2 '+esc(fix.joins.name)+' and play again</b><small>'+esc(fix.why)+'</small></span></button>':'<a href="#store" class="changeCrew">Find a card for this: crew crates</a>'):'')+'<button class="'+gold+'" id="rematch">'+(now?'Play '+now.name+' again':'Play again')+'</button>'+change;
  }
  // Takes the card that helps here into the deck that lost, saves that deck, and meets the same rival again.
  async function repair(button){
    const {style,level}=match.settings, fix=crossing.remedy(style,level);
    if(!fix)return;
    button.disabled=true;
    try{
      const count=new Map(fix.base.spec.cards);
      count.set(fix.leaves.number,count.get(fix.leaves.number)-COPIES);count.set(fix.joins.number,COPIES);
      const spec={leader:fix.base.spec.leader,cards:[...count].filter(([,n])=>n)}, saved=decks.saved().find(d=>d.id===fix.base.id);
      const id=saved?saved.id:Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
      await harbor.change('deck',{entry:{id,name:saved?saved.name:'My '+fix.base.name,deck:spec},version:saved?saved.version:0});
      try{const last=JSON.parse(localStorage.getItem('grandline.matchup'))||{};localStorage.setItem('grandline.matchup',JSON.stringify({ai:'ST-02',...last,you:id}));}catch{}
      match.settings.deck=spec;
      update({op:'new',...match.settings,deck:spec,seed:null});
    }catch(error){button.querySelector('small').textContent=error.message;button.disabled=false;}
  }
  // What a card means in the battle or the turn at hand, said again where the card is read large.
  function facts(id){
    if(!on()||!match?.view||match.view.result)return '';
    const ask=match.ask, c=lookup(id);
    if(ask&&['block','counter'].includes(ask.kind)){
      const line=answers(ask).match(/^<p class="stake">.*?<\/p>/)?.[0]||'', m=ask.choices.find(x=>x.card===id&&x.do===ask.kind), battle=match.view.battle, a=battle&&lookup(battle.attacker), t=battle&&lookup(battle.target);
      const now=m&&a&&t&&(ask.kind==='block'?c.power:t.power+(m.counter||0));
      return line+(now?'<p class="stake">With this card: '+now+' against '+a.power+(now>a.power?', and it holds.':', not enough on its own.')+'</p>':'');
    }
    const foe=match.view.opponent.leader, mine=[match.view.you.leader,...match.view.you.character_area].some(x=>x.id===id);
    return mine&&c?.power&&foe?.power?'<p class="stake">'+c.power+' against '+esc(info(foe).name)+'’s '+foe.power+': '+(c.power>=foe.power?'an attack hits.':'needs '+Math.ceil((foe.power-c.power)/1000)+' DON!! to hit.')+'</p>':'';
  }
  // Every helpful answer stands in answers() already, unless there are more than it shows.
  const answered=(ask,m)=>['block','counter'].includes(ask.kind)&&m.do===ask.kind&&answers(ask).includes('data-move="'+m.n+'"');
  // The fewest Characters whose counters save the target together, or how far all of them reach. It is sure of the rest only when no Event
  // is among the answers, since what an Event does is not in its number.
  function rally(ask,a,t){
    if(ask.kind!=='counter')return null;
    const mine=ask.choices.filter(m=>helps(m,t)), seen=new Set(), cards=[], event=m=>m.target==null;
    let power=t.power;
    for(const m of mine.filter(lift).sort((x,y)=>lift(y)-lift(x))){
      // One Event at most: the DON!! for a second may be missing.
      if(power>a.power||seen.has(m.card)||event(m)&&cards.some(event))continue;
      seen.add(m.card);cards.push(m);power+=lift(m);
    }
    return {cards,power,reaches:power>a.power,sure:mine.every(m=>!event(m))};
  }
  // An answer to an attack that nothing in hand can stop.
  function hopeless(ask,m){
    const battle=match.view.battle, a=battle&&lookup(battle.attacker), t=battle&&lookup(battle.target);
    if(!on()||ask.kind!=='counter'||m.do!=='counter'||!a||!t||a.power<t.power)return false;
    const all=rally(ask,a,t);
    return all.sure&&!all.reaches;
  }
  // What a counter adds: the number on a Character, or what the text of a counter Event gives one card. 0 where the text does something else.
  const lift=m=>m.counter||Number(/\[Counter\] Up to 1 of your Leader or Character cards gains \+(\d+) power during this battle/.exec(info(lookup(m.card))?.effect||'')?.[1])||0;
  // An Event names no target: which card it helps is asked once it is played.
  const helps=(m,t)=>m.do==='counter'&&(m.target===t.id||m.target==null);
  // The answers to an attack, small enough to stand beside the hand: what each does, in numbers, and what letting it through costs.
  function answers(ask){
    if(!on()||!['block','counter'].includes(ask.kind)||match.replay)return '';
    const battle=match.view.battle, a=battle&&lookup(battle.attacker), t=battle&&lookup(battle.target);
    if(!a||!t)return '';
    const leader=t.id===match.view.you.leader.id, lives=match.view.you.life_count, hits=a.power>=t.power, seen=new Set();
    // The cheapest answer that saves the target comes first; when none does, the strongest.
    const worth=m=>ask.kind==='block'?lookup(m.card).power:lift(m), saves=m=>(ask.kind==='block'?worth(m):t.power+worth(m))>a.power?1:0;
    const list=ask.choices.filter(m=>m.do===ask.kind&&(ask.kind==='block'||helps(m,t)&&lift(m))).sort((x,y)=>(saves(y)-saves(x))||(saves(x)?worth(x)-worth(y):worth(y)-worth(x))).filter(m=>{const k=info(lookup(m.card))?.name+lift(m);return !seen.has(k)&&seen.add(k);}).slice(0,3);
    const all=hits&&!list.some(saves)?rally(ask,a,t):null, lost=all&&!all.reaches&&all.sure;
    return '<p class="stake">'+(!hits?'It fails: '+a.power+' against '+t.power+'.':leader?lives?'If it hits: '+lives+' Life becomes '+(lives-1)+', and the card is yours.':'If it hits, the match is lost.':'If it hits: '+title(t)+' is K.O.’d.')+(!all?'':all.reaches?' Together '+all.cards.map(m=>title(lookup(m.card))).join(', ').replace(/, ([^,]*)$/,' and $1')+' stop it: '+t.power+' → '+all.power+'.':lost?' Nothing in hand stops it'+(all.cards.length?' ('+all.power+' of '+(a.power+1000)+'). Keep your counters.':'.'):all.cards.length?' Your counters reach '+all.power+' together. An Event may do more.':' An Event in your hand may stop it.')+'</p>'+
      (list.length&&!lost?'<div class="quick">'+list.map(m=>{
        const c=lookup(m.card), now=ask.kind==='block'?c.power:t.power+lift(m), holds=now>a.power;
        return '<button type="button" data-move="'+m.n+'" data-refs="'+m.card+'" class="move'+(holds?' holds':'')+'"><b>'+title(c)+'</b><span>'+(ask.kind==='block'?holds?'Blocks and lives':'Blocks, is K.O.’d':(holds?t.power+' → '+now+' holds':t.power+' → '+now+', not enough'))+'</span></button>';
      }).join('')+'</div>':'');
  }
  document.addEventListener('click',e=>{
    const at=/** @type {Element} */(e.target);
    // This button opens a lost match at its review, which marks the turns that cost most; any of them can be played again from there.
    if(at.closest('[data-turned]')){turned();return;}
    if(at.closest('[data-remedy]')){repair(/** @type {HTMLButtonElement} */(at.closest('[data-remedy]')));return;}
    const pick=/** @type {HTMLElement|null} */(at.closest('[data-recruit]'));
    if(pick){enlistCard(pick.dataset.recruit);return;}
    const next=/** @type {Element} */(e.target).closest('[data-ahead]')&&ahead();
    if(!next)return;
    try{localStorage.setItem('grandline.rival',JSON.stringify({mode:'bot',...next}));}catch{}
    update({op:'new',...match.settings,opponent:crossing.specFor(next.style,next.level)||match.settings.opponent,seed:null,...next});
  });
  return {on,early,demonstrate,screens,home,aboard,asks,upcoming,recruits,owns,redraw,init,answers,answered,tip,noted,theme,onward,facts,hopeless};
})();
