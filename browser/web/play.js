'use strict';
// Only Bot Match uses named rivals. Each retains the selected deck and all normal rules.
const rivals=(()=>{
  const profiles={
    pressure:{name:'Rin',role:'Raider',icon:'sail',line:'I’m going straight for your Leader.',plan:'Pushes for Life early, even if that leaves your crew standing.',won:'You beat me to the last hit.',lost:'One opening was all I needed.'},
    control:{name:'Mako',role:'Hunter',icon:'star',line:'Rest a Character and I’ll come for it.',plan:'Hunts rested Characters and builds a wider board before closing in.',won:'I left one threat too many.',lost:'You gave me the board.'},
    guard:{name:'Nori',role:'Guardian',icon:'helm',line:'Let’s see what you have left after the first wave.',plan:'Keeps Blockers active and values Life and cards held in reserve.',won:'You found a way through.',lost:'You ran out of attacks before I ran out of answers.'}
  };
  const ordinary={rookie:'Rookie',fast:'Veteran',full:'Captain'};
  /** @type {Record<string,string>} */
  const levels={...ordinary};
  const keys=()=>Object.keys(levels);
  // The learned player. The catalog offers it only where its engine runs; it has no rival styles and no stars.
  let offered=false;
  const offer=data=>{
    offered=!!data.admiral;
    // The early test begins lower, for people who have never played, and climbs in smaller steps.
    if(data.trial&&!levels.deckhand){
      for(const k of keys())delete levels[k];
      Object.assign(levels,{deckhand:'Deckhand',sailor:'Sailor',mate:'Mate',fast:'Veteran',full:'Captain'});
    }
  };
  const learned=style=>offered&&!style?{admiral:'Admiral'}:{};
  const profile=s=>s?.mode==='bot'&&Object.hasOwn(profiles,s.style)?profiles[s.style]:null;
  function description(s){
    const p=profile(s);
    return p?p.name+' · '+(levels[s.level]||ordinary[s.level]):'';
  }
  // A win can outlive the 100-row history page. Read the original settlement records.
  function wins(style){
    const rows=harbor.profile?harbor.profile.results:Object.values(localRecords.read('grandline.voyage.v1',{}).receipts||{});
    const won=new Set(rows.filter(r=>r.mode==='bot'&&r.style===style&&!r.brought&&!r.open&&r.earned!==0&&
      (r.result?!r.result.draw&&r.result.winner===r.seat:r.won&&!r.draw)).map(r=>r.level));
    // Whoever beat a harder level has no need of the ones below it.
    const all=['deckhand','sailor','mate',...Object.keys(ordinary)], top=Math.max(...[...won].map(k=>all.indexOf(k)));
    for(const k of all.slice(0,3))if(all.indexOf(k)<top)won.add(k);
    return won;
  }
  function nextLevel(s){
    const cleared=wins(s.style);
    return keys().find(k=>!cleared.has(k));
  }
  function challenge(selected,level,apply){
    const rows=Object.entries(profiles).map(([key,p])=>{
      const won=wins(key);
      return '<button type="button" data-rival="'+key+'" aria-pressed="'+(selected===key)+'">'+icon(p.icon)+
        '<b>'+p.name+'</b><small>'+p.role+'</small><span>'+p.plan+'</span><span class="rivalMarks">'+
        keys().map(k=>'<i class="'+(won.has(k)?'cleared':'')+'" aria-label="'+levels[k]+(won.has(k)?' beaten':' unbeaten')+'">'+icon('star')+'</i>').join('')+
        '</span></button>';
    }).join('');
    show('<section class="rivalSheet"><h2 id="title">Choose your rival</h2><p>Win a star at each difficulty. Your opponent uses the deck you choose.</p>'+
      '<div class="rivalGrid">'+rows+'</div><div class="rivalLevels">'+
      Object.entries({...levels,...learned('')}).map(([k,name])=>'<button data-skill="'+k+'" aria-pressed="'+(level===k)+'">'+name+'</button>').join('')+
      '</div><p class="rivalHint" role="status"></p><footer><button id="plainAI">Classic AI</button><button class="gold" id="acceptRival">Choose rival</button></footer></section>');
    const hint=()=>{
      const earned=wins(selected);
      const next=keys().find(k=>!earned.has(k));
      const details={deckhand:'Attacks, but never blocks or counters. Made for a first match.',sailor:'Blocks, and counters now and then.',mate:'Blocks and counters most of what you send.',rookie:'Looks one move ahead.',fast:'Plans combinations with DON!!.',full:'Tests longer plans against several possible hands.',
        admiral:'Learned by playing itself. Beats Captain about four games in five. Choose Classic AI to face it.'};
      $('.rivalHint').textContent=details[level]+(selected&&level!=='admiral'?' '+(next?'Next star · '+levels[next]:'Every star earned.'):'');
      $('#acceptRival').disabled=!selected||level==='admiral';
    };
    hint();
    $('.rivalSheet').onclick=e=>{
      const button=e.target.closest('button');
      if(!button)return;
      const {rival,skill}=button.dataset;
      if(rival){
        selected=rival;
        level=keys().find(k=>!wins(selected).has(k))||'full';
      }else if(skill)level=skill;
      else if(button.id==='acceptRival'||button.id==='plainAI'){
        dialog.close();apply(button.id==='plainAI'?'':selected,level);return;
      }
      for(const el of document.querySelectorAll('[data-rival]'))el.setAttribute('aria-pressed',String(el.getAttribute('data-rival')===selected));
      for(const el of document.querySelectorAll('[data-skill]'))el.setAttribute('aria-pressed',String(el.getAttribute('data-skill')===level));
      hint();
    };
  }
  return {challenge,profile,levels,captains:()=>Object.entries(profiles),offer,learned,description,nextLevel,wins};
})();

const selection=(()=>{
  const modes={
    bot:['Bot Match','Practice with any legal deck. Choose both crews and the AI strength.','ST01-001'],
    standard:['Standard Play','Rotation applies. Only cards legal for this season can sail.','ST21-001'],
    extra:['Extra Play','Every block is available. Constructed bans and pair restrictions apply.','OP01-120'],
    guided:['Guided First Game','Learn by playing. Follow the marked moves with Luffy against Kid. No rank or rewards.','ST01-010'],
    friendly:['Friendly Battle','Meet the next player in Extra. Best of one, no rank at stake.','ST02-001'],
    standard_ranked:['Standard Ranked','Best of one. Win to advance your local Deck Rank. Standard rotation applies.','ST21-001'],
    extra_ranked:['Extra Ranked','Best of one. All blocks and constructed restrictions. Counts toward Deck Rank.','ST02-001']
  };
  let shelf='';
  let catalog,items,tab='play',mode='bot',focus='you',selected,settings,pending,back;
  const root=()=>$('#app');
  const ranked=()=>mode.endsWith('_ranked');
  const standard=()=>mode.startsWith('standard');
  const active=()=>mode==='guided';
  const pool=()=>mode==='friendly'?'extra':mode;
  const canQueue=()=>!['guided','bot'].includes(mode);
  let available=null, computer=false;
  // The guided game chosen: the id of one of the course, null for the first.
  let lesson=/** @type {string|null} */(null);
  const taught=()=>course.game(lesson);
  // The events, each with what it asks of the player. The last one looked at opens first.
  const eventKinds={
    draft:{name:'Draft',art:'OP01-120',asks:'72 picks · 30-card deck',about:'Six packs. Four seats. Build a 30-card deck from your picks.',run:()=>draftRun,
      side:'Choose a set. Each pick passes the pack to another player. The three other seats are bots.'},
    pool:{name:'Sealed',art:'EB04-061',asks:'6 packs · 40-card deck',about:'Six packs, all yours. Build a 40-card deck from them, in any colors.',run:()=>poolRun,
      side:'Choose a set. Four computer captains open packs of the same set and build decks of their own. Sealed counts toward your Draft Rank.'}
  };
  let eventKind=localStorage.getItem('grandline.event')==='pool'?'pool':'draft';
  const human=()=>canQueue()&&(mode==='friendly'||!computer);
  function discovery(){
    for(const group of ['play','ranked']){
      const button=/** @type {HTMLElement|null} */(document.querySelector('[data-group="'+group+'"]'));
      const ready=['standard','extra'].some(key=>available?.[key+(group==='ranked'?'_ranked':'')]);
      button?.classList.toggle('hasPlayer',ready);
      if(button)button.title=ready?'A player is waiting in this group':'';
    }
    /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('[data-pool]')).forEach(el=>{
      const waiting=available?.[el.dataset.pool];
      el.classList.toggle('occupied',!!waiting);
      el.textContent=waiting?'Player ready':waiting===0?'No one waiting':available===false?'Server unavailable':'Checking…';
      if(el.closest('.guestSeat')){
        el.previousElementSibling.textContent=waiting?'Player ready':'Next player';
        if(waiting)el.textContent='Ready to match';
      }
    });
  }
  async function watch(page){
    const current=await lobby.available().catch(()=>false);
    if(!page.isConnected)return;
    available=current;
    discovery();
    setTimeout(()=>{if(page.isConnected)watch(page);},document.hidden?8000:3000);
  }
  const art=n=>'<img draggable="false" src="/art/'+n+'" alt="'+esc(catalog.cards[n]?.name)+'">';
  const deck=id=>items.find(d=>d.id===id);
  function begin(draft){
    pending=draft;
    back=location.hash==='#table'&&draft?.course?'#course':location.hash||'#home';
    dialog.close();
    location.hash='play';
  }
  function problems(d){
    if(!d)return 'Choose a deck';
    if(d.problems.length)return d.problems.map(p=>p.message+' '+p.cards.slice(0,3).join(', ')).join(' ');
    if(standard()&&!d.standard)return 'Outside Standard rotation. Switch to Extra.';
    return '';
  }
  function makeItem(id,name,spec,check){
    const numbers=[spec.leader,...spec.cards.map(row=>row[0])];
    return {id,name,leader:spec.leader,spec,standard:numbers.every(n=>catalog.cards[n]?.standard),problems:check.problems};
  }
  async function render(data,friendly=false,restore=null){
    catalog=data;
    rivals.offer(data);
    course.init(data);
    // A step of the course brings its choices with it and leaves the decks as they were.
    const plan=pending?.course, draft=plan?null:pending;
    pending=null;
    const records=decks.saved();
    items=data.formats.decks.map(d=>({...d,spec:d.id==='ST-01'||d.id==='ST-02'?d.id:{leader:d.leader,cards:d.cards}}));
    if(draft && typeof draft.deck!=='string')records.unshift({...draft,id:'working'});
    const saved=await Promise.all(records.map(async d=>{
      const response=await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({op:'check',deck:d.deck})});
      const check=await response.json();
      return makeItem(d.id,d.name,d.deck,response.ok?check:{problems:[{message:check.error,cards:[]}]});
    }));
    if(location.hash!==(friendly?'#lobby':'#play'))return;
    if(catalog.trial)items.sort((a,b)=>Number(catalog.trial.decks.includes(b.id))-Number(catalog.trial.decks.includes(a.id)));
    items=[...saved,...items];
    selected={you:'ST-01',ai:'ST-02'};
    try{
      const last=JSON.parse(localStorage.getItem('grandline.matchup'));
      if(last && !draft && !match && deck(last.you) && deck(last.ai))selected=last;
    }catch{}
    if(draft)selected.you=typeof draft.deck==='string'?draft.deck:'working';
    if(selected.you==='ST-02')selected.ai='ST-01';
    settings={...hub.defaults(),seed:'',style:''};
    try{
      const pref=JSON.parse(localStorage.getItem('grandline.rival'));
      if(rivals.profile(pref)&&Object.hasOwn(rivals.levels,pref.level))
        settings={...settings,style:pref.style,level:rivals.wins(pref.style).has(pref.level)?rivals.nextLevel(pref)||pref.level:pref.level};
    }catch{}
    if(catalog.trial){
      settings={...settings,...trial.upcoming()};
    }
    focus='you';mode=friendly?'friendly':catalog.guest&&!catalog.trial?'extra':'bot';tab='play';
    computer=false;
    if(friendly){
      back='#home';
      const format=new URLSearchParams(location.search).get('format');
      if(['standard','extra','standard_ranked','extra_ranked'].includes(format)){
        mode=format;tab=ranked()?'ranked':'play';
        history.replaceState(null,'',location.pathname+location.hash);
      }
    }
    if(restore && modes[restore.mode]){
      mode=restore.mode;tab=ranked()?'ranked':'play';
      if(deck(restore.deck))selected.you=restore.deck;
    }
    lesson=null;
    if(plan&&!catalog.guest){
      mode=plan.mode;tab=ranked()?'ranked':'play';computer=!!plan.computer;lesson=plan.lesson||null;
      if(plan.style)settings={...settings,style:plan.style,level:plan.level};
      // Sparring: no rival and no star, any tournament deck in the other seat.
      if(plan.spar){settings={...settings,style:'',level:'full'};focus='ai';shelf='event';}
    }
    meet();
    root().innerHTML='<main class="sailPage"><div class="playHead"><button id="backPlay">‹ Back</button><strong>Play</strong>'+
      '<div id="playTabs"></div><a class="playRank" href="#voyage">'+icon('helm')+' '+voyage.rank('deck')+'</a></div>'+
      '<div class="playStage"><section id="courses"></section><section id="versusStage"></section>'+
      '<section id="choicesPanel"></section></div><div id="playFoot"></div></main>';
    $('#backPlay').onclick=()=>{location.hash=back&&back!=='#play'?back:'home';};
    $('.sailPage').onclick=action;
    paint();watch($('.sailPage'));
  }
  // On the crossing a rival at a level has a deck of their own. Another one can be chosen after that, for practice.
  function meet(){
    const m=catalog.trial&&mode==='bot'&&crossing.meeting(settings.style,settings.level);
    if(m&&deck(m.deck))selected.ai=m.deck;
  }
  const waits=()=>crossing.meeting(settings.style,settings.level)?.deck;
  function action(e){
    const b=e.target.closest('button');
    if(!b)return;
    const d=b.dataset;
    if(d.lists!==undefined){
      shelf=d.lists;picker();
      $('#pickList').scrollTop=0;
      /** @type {HTMLElement} */($('.pickShelf [aria-pressed=true]')).focus();
    }else if(d.opponent){
      computer=d.opponent==='computer';
      focus='you';paint();
    }else if(d.group){
      computer=false;
      tab=d.group;
      if(tab==='ranked')mode='standard_ranked';
      if(tab==='play')mode=catalog.guest?'extra':'bot';
      meet();
      paint();
    }else if(d.mode){
      computer=false;mode=d.mode;tab=ranked()?'ranked':'play';paint();
    }else if(d.game){
      lesson=d.game==='first'?null:d.game;paint();
      /** @type {HTMLElement} */($('[data-game="'+d.game+'"]')).focus();
    }else if(d.side && !active()){
      focus=d.side;picker();
      $('.sailPage').classList.add('choosing');
    }else if(d.pick){
      selected[focus]=d.pick;
      if(focus==='you' && d.pick==='ST-02' && selected.ai==='ST-02')selected.ai='ST-01';
      $('.sailPage').classList.remove('choosing');
      versus();picker();footer();
    }else if(d.kind){
      eventKind=d.kind;
      try{localStorage.setItem('grandline.event',eventKind);}catch{}
      paint();
      /** @type {HTMLElement} */($('[data-kind="'+eventKind+'"]')).focus();
    }else if(d.event){
      eventKinds[eventKind].run().open(d.event);
    }else if(d.dismiss!==undefined){
      $('.sailPage').classList.remove('choosing');
    }else if(d.swap!==undefined){
      [selected.you,selected.ai]=[selected.ai,selected.you];versus();picker();footer();
    }
  }
  function paint(){
    $('.sailPage').classList.remove('choosing');
    $('#rivalButton')?.remove();
    if(human())focus='you';
    $('#playTabs').innerHTML=Object.entries({play:'Play',ranked:'Ranked',...(catalog.guest?{}:{events:'Events'}),recent:'Recent'}).map(([id,name])=>
      '<button data-group="'+id+'" aria-pressed="'+(id===tab)+'">'+name+'</button>').join('');
    if(tab==='events'){
      const event=eventKinds[eventKind];
      $('#courses').innerHTML='<h3>Events</h3>'+Object.entries(eventKinds).map(([id,e])=>'<button data-kind="'+id+'" aria-pressed="'+(id===eventKind)+'">'+
        '<img src="/thumb/'+e.art+'" alt=""><span>'+e.name+'<small>'+e.asks+'</small></span></button>').join('')+'<p>'+event.about+'</p><p>Finish at three wins or two losses.</p>';
      $('#versusStage').innerHTML=draftRun.events(event.run().kind);
      $('#choicesPanel').innerHTML='<h3>Draft Rank</h3><p>'+voyage.rank('draft')+'</p><p>'+event.side+'</p>';
      $('#playFoot').innerHTML='<a href="#voyage">View voyage and rewards →</a>';
      return;
    }
    if(tab==='recent'){
      const recent=voyage.recent().filter(r=>!catalog.guest||!['bot','guided'].includes(r.mode));
      $('#courses').innerHTML='<h3>Recently played</h3><p>Return to a format or review your results.</p><a href="#history">Match history →</a>';
      $('#versusStage').innerHTML='<div class="recentPlays">'+(recent.map(r=>'<button data-mode="'+r.mode+'">'+art(r.you)+'<span>'+esc(r.title)+'<small>'+esc(catalog.cards[r.you]?.name)+' · '+r.turn+' turns</small></span></button>').join('')||'<h2>No recent duels yet</h2>')+'</div>';
      $('#choicesPanel').innerHTML='<h3>Logbook</h3><p>Deck Rank · '+voyage.rank('deck')+'</p><p>Draft Rank · '+voyage.rank('draft')+'</p>';
      $('#playFoot').innerHTML='<button data-group="play">Choose a match</button>';return;
    }
    const visible=Object.keys(modes).filter(id=>id.endsWith('_ranked')===ranked()&&(!catalog.guest||!['bot','guided'].includes(id)));
    $('#courses').innerHTML='<h3>'+(ranked()?'Ranked play':'Choose a format')+'</h3>'+
      visible.map(id=>'<button data-mode="'+id+'" aria-pressed="'+(mode===id)+'"><img src="/thumb/'+modes[id][2]+'" alt=""><span>'+(id==='guided'?'Guided games':modes[id][0])+(!['bot','guided'].includes(id)?'<small class="poolBadge" data-pool="'+(id==='friendly'?'extra':id)+'"></small>':'')+'</span></button>').join('')+
      '<p>'+(mode==='guided'?esc(taught().about):modes[mode][1])+'</p>';
    for(const side of ['you','ai']){
      if(mode==='guided')selected[side]=side==='you'?taught().deck:taught().opponent;
      if(problems(deck(selected[side])))selected[side]=side==='you'?(standard()?'ST-21':'ST-01'):(standard()?'ST-22':'ST-02');
    }
    versus();picker();footer();
  }
  function versus(){
    $('#rivalButton')?.remove();
    const captain=rivals.profile({mode,style:settings.style});
    if(mode==='bot'){
      $('#playTabs').insertAdjacentHTML('afterend','<button id="rivalButton" aria-haspopup="dialog">'+icon(captain?.icon||'helm')+(captain?'Rival · '+captain.name:'Choose rival')+'</button>');
      $('#rivalButton').onclick=()=>rivals.challenge(settings.style,settings.level,(style,level)=>{
        settings.style=style;settings.level=level;meet();
        try{localStorage.removeItem('grandline.rival');}catch{}
        versus();footer();$('#rivalButton').focus();
      });
    }
    function seat(side){
      const d=deck(selected[side]), c=catalog.cards[d.leader];
      if(human()&&side==='ai')return '<div class="seatCard guestSeat"><span class="flag">Opponent</span><div class="stackFace unknownCrew">'+icon('helm')+'</div><strong>Next player</strong><small aria-live="polite" data-pool="'+pool()+'"></small></div>';
      return '<button class="seatCard" data-side="'+side+'" '+(active()?'disabled':'')+'><span class="flag">'+(side==='you'?'Your crew':captain?captain.name+' · '+captain.role:'Computer')+'</span>'+
        '<div class="stackFace">'+art(d.leader)+'</div><strong>'+esc(c.name)+'</strong><small>'+decks.colors(c)+esc(d.name)+(d.event?'<br>'+esc(decks.placing(d)):'')+(catalog.trial&&mode==='bot'&&side==='you'&&trial.recruits(d.leader)?'<br>'+trial.recruits(d.leader)+(trial.recruits(d.leader)===1?' recruit':' recruits'):'')+(catalog.trial&&mode==='bot'&&side==='ai'&&captain?'<br>'+(selected.ai===waits()?esc(crossing.meeting(settings.style,settings.level).title):'Practice: another deck than '+captain.name+'’s'):'')+'</small>'+
        (!active()?'<span class="changeSide">Change deck</span>':'')+'</button>';
    }
    $('#versusStage').innerHTML='<div class="showdown">'+seat('you')+'<div class="crossing"><i>VS</i>'+
      (!active()&&!human()?'<button aria-label="Swap decks" data-swap>⇄</button>':'')+'</div>'+seat('ai')+'</div>';
  }
  function picker(){
    const box=$('#choicesPanel');
    if(active()){
      const scroll=$('#lessonList')?.scrollTop||0;
      box.innerHTML='<h3>Guided games</h3><p>One move is marked at a time, with the reason for it. No rank or rewards.</p><div id="lessonList">'+course.games().map(g=>
        '<button data-game="'+g.id+'" aria-pressed="'+(g===taught())+'"><span><b>'+esc(g.title)+'</b><small>'+esc(g.topic)+'</small></span>'+(course.learned(g.id)?'<i role="img" aria-label="Done">'+icon('check')+'</i>':'')+'</button>').join('')+
        '</div><a href="#course">The whole course →</a>';
      $('#lessonList').scrollTop=scroll;return;
    }
    const previous=$('#pickFilter')?.value||'';
    const scroll=$('#pickList')?.scrollTop||0;
    box.innerHTML='<div class="pickTeam"><button data-side="you" aria-pressed="'+(focus==='you')+'">Your decks</button><button data-side="ai" aria-pressed="'+(focus==='ai')+'">Opponent</button><button data-dismiss>Done</button></div>'+
      '<input type="search" id="pickFilter" aria-label="Filter decks" placeholder="Search decks or Leaders"><div id="pickList"></div>';
    if(human())box.querySelector('[data-side=ai]').remove();
    if(items.some(d=>d.event))$('#pickFilter').insertAdjacentHTML('afterend','<div class="pickTeam pickShelf" role="group" aria-label="Shelf">'+
      [['','All decks'],['event','Tournament']].map(([id,name])=>'<button data-lists="'+id+'" aria-pressed="'+(shelf===id)+'">'+name+'</button>').join('')+'</div>');
    function filter(){
      const query=$('#pickFilter').value.trim().toLowerCase();
      const sorted=items.filter(d=>(!shelf||d.event)&&[d.id,d.name,catalog.cards[d.leader]?.name].join(' ').toLowerCase().includes(query));
      const row=d=>{
        const why=problems(d),c=catalog.cards[d.leader];
        return '<button data-pick="'+esc(d.id)+'" aria-pressed="'+(d.id===selected[focus])+'" '+(why?'disabled':'')+'>'+
          (c?'<img loading="lazy" src="/thumb/'+d.leader+'" alt="">':icon('stack'))+'<span><b>'+esc(d.name)+'</b>'+
          '<small>'+(c?decks.colors(c)+esc(c.name):'No leader')+'</small><em>'+esc(why||(d.event?decks.placing(d):/^(ST-|deck_)/.test(d.id)?d.id.replace('deck_','List '):'Saved deck')+(catalog.trial&&mode==='bot'&&focus==='you'&&!trial.owns(d.spec)?' · Practice only: cards you do not own':' · Legal'))+'</em></span></button>';
      };
      $('#pickList').innerHTML=sorted.filter(d=>!problems(d)).map(row).join('')+sorted.filter(d=>problems(d)).map(row).join('')||'<p>No matching decks.</p>';
    }
    $('#pickFilter').value=previous;
    $('#pickFilter').oninput=filter;
    filter();
    $('#pickList').scrollTop=scroll;
  }
  function footer(){
    if(mode!=='bot'&&['deckhand','sailor','mate','rookie'].includes(settings.level))settings.level='fast';
    const styled=mode==='bot'?settings.style:'', skills={...(mode==='bot'?rivals.levels:{fast:'Fast',full:'Full'}),...rivals.learned(styled)};
    if(mode!=='guided'&&!Object.hasOwn(skills,settings.level))settings.level='full';
    const label=lobby.active()?'Resume battle':'Find match';
    const friendLink='<a href="#friends" id="friendChallenge">Play a friend</a>';
    if(human()){
      const source=mode==='friendly'||catalog.guest?friendLink:'<button data-opponent="computer">Play against AI</button>';
      const rules=mode==='friendly'?'Extra':modes[mode][0];
      $('#playFoot').innerHTML='<div class="friendlyFoot">'+source+
        '<span id="roomStatus" role="status">'+rules+' · Best of one'+(catalog.desktop?' · Wi-Fi':'')+'</span>'+
        '<button type="button" id="findMatch" class="setSail">'+label+' '+icon('people')+'</button></div>';
      lobby.remember(selected.you);
      $('#findMatch').onclick=()=>lobby.find(catalog,pool(),deck(selected.you).spec,{mode,deck:selected.you});
      discovery();return;
    }
    const switches=(field,title,values)=>'<fieldset><legend>'+title+'</legend>'+Object.entries(values).map(([k,text])=>
      '<label><input type="radio" name="'+field+'" value="'+k+'" '+(settings[field]===k?'checked':'')+'><span>'+text+'</span></label>').join('')+'</fieldset>';
    $('#playFoot').innerHTML='<form class="matchform">'+(mode==='guided'?'<p class="lessonName"><b>'+esc(taught().title)+'</b> <span>Follow the marked moves · No rewards</span></p><a href="#course">All lessons</a>':
      switches('first','First turn',{you:'You',ai:'Computer',roll:'Roll'})+switches('level','AI',skills)+
      '<label class="seedField">Seed<input type="number" name="seed" placeholder="Random" min="0" max="9007199254740991" value="'+esc(settings.seed)+'"></label>')+
      (canQueue()?'<button type="button" data-opponent="human">Find a player</button>':'')+
      '<button id="startDuel" class="setSail">'+(mode==='guided'?'Start lesson':canQueue()?'Play AI':'Set sail')+' '+icon('sail')+'</button></form>';
    if(canQueue())$('.matchform').classList.add('dualPlay');
    discovery();
    const form=$('.matchform');
    if(match && !match.view.result && !match.binding && !match.players && match.view.turn){
      $('#startDuel').textContent='Replace match';
      $('#startDuel').title='Leave your current match on turn '+match.view.turn+' and deal a new hand';
    }
    form.oninput=e=>{settings[e.target.name]=e.target.value;if(e.target.name==='level'&&catalog.trial&&mode==='bot'){meet();versus();}};
    form.onsubmit=e=>{
      e.preventDefault();
      const a=deck(selected.you),b=deck(selected.ai);
      if(problems(a)||problems(b))return;
      if(mode!=='guided')try{localStorage.setItem('grandline.matchup',JSON.stringify(selected));}catch{}
      const style=mode==='bot'?settings.style:'';
      if(style)try{localStorage.setItem('grandline.rival',JSON.stringify({mode,style,level:settings.level}));}catch{}
      hub.start({op:'new',mode,...(mode==='guided'&&lesson?{lesson}:{}),style,deck:a.spec,opponent:b.spec,level:settings.level,first:settings.first,seed:settings.seed===''?null:Number(settings.seed)});
    };
  }
  window.addEventListener('keydown',e=>{
    if(e.key==='Escape' && ['#play','#lobby'].includes(location.hash) && !dialog.open){
      if($('.sailPage')?.classList.contains('choosing'))$('.sailPage').classList.remove('choosing');
      else $('#backPlay')?.click();
    }
  });
  return {render,begin,modes};
})();
