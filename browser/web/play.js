'use strict';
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
  let catalog,items,tab='play',mode='bot',focus='you',selected,settings,pending,back;
  const root=()=>$('#app');
  const ranked=()=>mode.endsWith('_ranked');
  const standard=()=>mode.startsWith('standard');
  const active=()=>mode==='guided';
  const pool=()=>mode==='friendly'?'extra':mode;
  const canQueue=()=>!['guided','bot'].includes(mode);
  let available=null, computer=false;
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
    back=location.hash||'#home';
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
    const draft=pending;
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
    items=[...saved,...items];
    selected={you:'ST-01',ai:'ST-02'};
    try{
      const last=JSON.parse(localStorage.getItem('grandline.matchup'));
      if(last && !draft && !match && deck(last.you) && deck(last.ai))selected=last;
    }catch{}
    if(draft)selected.you=typeof draft.deck==='string'?draft.deck:'working';
    if(selected.you==='ST-02')selected.ai='ST-01';
    settings={...hub.defaults(),seed:''};
    focus='you';mode=friendly?'friendly':catalog.guest?'extra':'bot';tab='play';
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
    root().innerHTML='<main class="sailPage"><div class="playHead"><button id="backPlay">‹ Back</button><strong>Play</strong>'+
      '<div id="playTabs"></div><a class="playRank" href="#voyage">'+icon('helm')+' '+voyage.rank('deck')+'</a></div>'+
      '<div class="playStage"><section id="courses"></section><section id="versusStage"></section>'+
      '<section id="choicesPanel"></section></div><div id="playFoot"></div></main>';
    $('#backPlay').onclick=()=>{location.hash=back&&back!=='#play'?back:'home';};
    $('.sailPage').onclick=action;
    paint();watch($('.sailPage'));
  }
  function action(e){
    const b=e.target.closest('button');
    if(!b)return;
    const d=b.dataset;
    if(d.opponent){
      computer=d.opponent==='computer';
      focus='you';paint();
    }else if(d.group){
      computer=false;
      tab=d.group;
      if(tab==='ranked')mode='standard_ranked';
      if(tab==='play')mode=catalog.guest?'extra':'bot';
      paint();
    }else if(d.mode){
      computer=false;mode=d.mode;tab=ranked()?'ranked':'play';paint();
    }else if(d.side && !active()){
      focus=d.side;picker();
      $('.sailPage').classList.add('choosing');
    }else if(d.pick){
      selected[focus]=d.pick;
      if(focus==='you' && d.pick==='ST-02' && selected.ai==='ST-02')selected.ai='ST-01';
      $('.sailPage').classList.remove('choosing');
      versus();picker();footer();
    }else if(d.event){
      draftRun.open(d.event);
    }else if(d.dismiss!==undefined){
      $('.sailPage').classList.remove('choosing');
    }else if(d.swap!==undefined){
      [selected.you,selected.ai]=[selected.ai,selected.you];versus();picker();footer();
    }
  }
  function paint(){
    $('.sailPage').classList.remove('choosing');
    if(human())focus='you';
    $('#playTabs').innerHTML=Object.entries({play:'Play',ranked:'Ranked',...(catalog.guest?{}:{events:'Events'}),recent:'Recent'}).map(([id,name])=>
      '<button data-group="'+id+'" aria-pressed="'+(id===tab)+'">'+name+'</button>').join('');
    if(tab==='events'){
      $('#courses').innerHTML='<h3>Draft events</h3><p>Six packs. Four seats. Build a 30-card deck from your picks.</p><p>Finish at three wins or two losses.</p>';
      $('#versusStage').innerHTML=draftRun.events();
      $('#choicesPanel').innerHTML='<h3>Draft Rank</h3><p>'+voyage.rank('draft')+'</p><p>Choose a set. Each pick passes the pack to another player. The three other seats are bots.</p>';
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
      visible.map(id=>'<button data-mode="'+id+'" aria-pressed="'+(mode===id)+'"><img src="/thumb/'+modes[id][2]+'" alt=""><span>'+modes[id][0]+(!['bot','guided'].includes(id)?'<small class="poolBadge" data-pool="'+(id==='friendly'?'extra':id)+'"></small>':'')+'</span></button>').join('')+
      '<p>'+modes[mode][1]+'</p>';
    for(const side of ['you','ai']){
      if(mode==='guided')selected[side]=side==='you'?'ST-01':'ST-02';
      if(problems(deck(selected[side])))selected[side]=side==='you'?(standard()?'ST-21':'ST-01'):(standard()?'ST-22':'ST-02');
    }
    versus();picker();footer();
  }
  function versus(){
    function seat(side){
      const d=deck(selected[side]), c=catalog.cards[d.leader];
      if(human()&&side==='ai')return '<div class="seatCard guestSeat"><span class="flag">Opponent</span><div class="stackFace unknownCrew">'+icon('helm')+'</div><strong>Next player</strong><small aria-live="polite" data-pool="'+pool()+'"></small></div>';
      return '<button class="seatCard" data-side="'+side+'" '+(active()?'disabled':'')+'><span class="flag">'+(side==='you'?'Your crew':'Computer')+'</span>'+
        '<div class="stackFace">'+art(d.leader)+'</div><strong>'+esc(c.name)+'</strong><small>'+decks.colors(c)+esc(d.name)+'</small>'+
        (!active()?'<span class="changeSide">Change deck</span>':'')+'</button>';
    }
    $('#versusStage').innerHTML='<div class="showdown">'+seat('you')+'<div class="crossing"><i>VS</i>'+
      (!active()&&!human()?'<button aria-label="Swap decks" data-swap>⇄</button>':'')+'</div>'+seat('ai')+'</div>';
  }
  function picker(){
    const box=$('#choicesPanel');
    if(active()){
      box.innerHTML='<h3>Captain’s log</h3><p>'+modes[mode][1]+'</p><p>Play as Luffy. The guide marks a move and explains it before you commit.</p>';return;
    }
    const previous=$('#pickFilter')?.value||'';
    const scroll=$('#pickList')?.scrollTop||0;
    box.innerHTML='<div class="pickTeam"><button data-side="you" aria-pressed="'+(focus==='you')+'">Your decks</button><button data-side="ai" aria-pressed="'+(focus==='ai')+'">Opponent</button><button data-dismiss>Done</button></div>'+
      '<input type="search" id="pickFilter" aria-label="Filter decks" placeholder="Search decks or Leaders"><div id="pickList"></div>';
    if(human())box.querySelector('[data-side=ai]').remove();
    function filter(){
      const query=$('#pickFilter').value.trim().toLowerCase();
      const sorted=items.filter(d=>[d.id,d.name,catalog.cards[d.leader]?.name].join(' ').toLowerCase().includes(query));
      const row=d=>{
        const why=problems(d),c=catalog.cards[d.leader];
        return '<button data-pick="'+esc(d.id)+'" aria-pressed="'+(d.id===selected[focus])+'" '+(why?'disabled':'')+'>'+
          (c?'<img loading="lazy" src="/thumb/'+d.leader+'" alt="">':icon('stack'))+'<span><b>'+esc(d.name)+'</b>'+
          '<small>'+(c?decks.colors(c)+esc(c.name):'No leader')+'</small><em>'+esc(why||(/^(ST-|deck_)/.test(d.id)?d.id.replace('deck_','List '):'Saved deck')+' · Legal')+'</em></span></button>';
      };
      $('#pickList').innerHTML=sorted.filter(d=>!problems(d)).map(row).join('')+sorted.filter(d=>problems(d)).map(row).join('')||'<p>No matching decks.</p>';
    }
    $('#pickFilter').value=previous;
    $('#pickFilter').oninput=filter;
    filter();
    $('#pickList').scrollTop=scroll;
  }
  function footer(){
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
    $('#playFoot').innerHTML='<form class="matchform">'+(mode==='guided'?'<p>Follow the marked moves · No rewards</p>':
      switches('first','First turn',{you:'You',ai:'Computer',roll:'Roll'})+switches('level','AI',{fast:'Fast',full:'Full'})+
      '<label class="seedField">Seed<input type="number" name="seed" placeholder="Random" min="0" max="2147483647" value="'+esc(settings.seed)+'"></label>')+
      (canQueue()?'<button type="button" data-opponent="human">Find a player</button>':'')+
      '<button id="startDuel" class="setSail">'+(mode==='guided'?'Start lesson':canQueue()?'Play AI':'Set sail')+' '+icon('sail')+'</button></form>';
    if(canQueue())$('.matchform').classList.add('dualPlay');
    discovery();
    const form=$('.matchform');
    if(match && !match.view.result && !match.players && match.view.turn){
      $('#startDuel').textContent='Replace match';
      $('#startDuel').title='Leave your current match on turn '+match.view.turn+' and deal a new hand';
    }
    form.oninput=e=>{settings[e.target.name]=e.target.value;};
    form.onsubmit=e=>{
      e.preventDefault();
      const a=deck(selected.you),b=deck(selected.ai);
      if(problems(a)||problems(b))return;
      if(mode!=='guided')try{localStorage.setItem('grandline.matchup',JSON.stringify(selected));}catch{}
      hub.start({op:'new',mode,deck:a.spec,opponent:b.spec,level:settings.level,first:settings.first,seed:settings.seed===''?null:Number(settings.seed)});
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
