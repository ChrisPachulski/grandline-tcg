'use strict';

// Match setup and the builder pass plain deck specifications to the table.
// A saved deck is a browser-local convenience, never a rules authority.
async function matchMenu(draft=null) {
  show('<h2 id="title">Preparing match…</h2>');
  let catalog;
  try {catalog=await decks.load();}
  catch(error){if(dialog.open) $('#title').textContent=error.message;return;}
  crew.init(catalog);
  if(!dialog.open || !$('#title') || $('#title').textContent!=='Preparing match…') return;
  const options=new Map(catalog.starters.map(d=>[d.id,{name:d.id+' · '+catalog.cards[d.leader].name,deck:d.id,leader:d.leader}]));
  for(const d of decks.specs()) options.set(d.id,{...d,leader:d.deck.leader});
  function resolve(deck,key,name) {
    if(typeof deck==='string') return deck;
    for(const [id,d] of options) if(JSON.stringify(d.deck)===JSON.stringify(deck)) return id;
    options.set(key,{name,deck,leader:deck.leader});
    return key;
  }
  const settings={deck:'ST-01',opponent:'ST-02',...(match?.players?{}:match?.settings),...(location.hash==='#table'?{}:hub.defaults())};
  const player=draft ? resolve(draft.deck,'working',draft.name||'Working deck') :
    resolve(settings.deck,'current','Current deck');
  const rival=resolve(settings.opponent,'rival','Current opponent');
  const choices=Array.from(options,([id,d])=>decks.option(id,d.name)).join('');
  show('<small>Solo play</small><h2 id="title">New match</h2><form class="matchform">'+
    '<div class="versus"><label>You<div id="playerArt"></div><select name="deck">'+choices+'</select></label>'+
    '<i>VS</i><label>Computer<div id="rivalArt"></div><select name="opponent">'+
    decks.option('auto','Other starter')+choices+'</select></label></div>'+
    '<label>First turn<select name="first"><option value="you">You</option><option value="ai">Computer</option>'+
    '<option value="roll">Roll for choice</option></select></label>'+
    '<label>AI<select name="level"><option value="fast">Fast</option><option value="full">Full search</option></select></label>'+
    '<label>Seed<input type="number" name="seed" min="0" max="2147483647" placeholder="Random"></label>'+
    '<p>'+(match?.view.result?'Previous match · seed '+settings.seed:
      'Starting replaces any match on this local table.')+'</p><button class="gold">Start match</button></form>');
  dialog.className='newgame';
  const form=$('.matchform'), f=form.elements;
  f.deck.value=player;
  const other=()=>f.deck.value==='ST-02'?'ST-01':'ST-02';
  f.opponent.value=rival===other() || draft ? 'auto':rival;
  f.first.value=settings.first;
  f.level.value=settings.level;
  const opponent=()=>f.opponent.value==='auto'?other():f.opponent.value;
  function draw(){
    for(const [id,key] of [['playerArt',f.deck.value],['rivalArt',opponent()]]){
      const n=options.get(key).leader;
      $('#'+id).innerHTML='<img src="/art/'+n+'" alt=""><strong>'+esc(catalog.cards[n].name)+'</strong>';
    }
  }
  draw();
  form.onchange=draw;
  form.onsubmit=e=>{
    e.preventDefault();
    hub.start({op:'new',deck:options.get(f.deck.value).deck,opponent:options.get(opponent()).deck,
      seed:f.seed.value===''?null:Number(f.seed.value),level:f.level.value,first:f.first.value});
  };
}
$('#new').onclick=()=>matchMenu();

const guides=[
  ['Play','ST01-004','Build your crew','Keep or redraw all five cards once. Drag a playable card from your hand onto your field to pay its cost. Select any card to read it or use its available moves.'],
  ['DON!!','DON','Power up','Drag your gold DON!! stack to a highlighted Leader or Character. You can also tap the stack, then the recipient. Each attached DON!! adds 1000 power during your turn.'],
  ['Attack','ST01-013','Pick a target','Drag an attacker to a highlighted enemy or select it and choose an attack target. The attacker wins ties. Land a winning attack on a Leader with no Life left to win.'],
  ['Defend','ST01-014','Protect your Leader','Drag a blocker to the attacker, or a counter from your hand to the defending card. Raise its power above the attacker. A Life card may offer a Trigger.'],
  ['Decks','ST02-001','Choose a Leader','Open Decks to edit a starter or build from scratch. Choose a Leader and 50 cards. The engine checks your list. Saved decks stay in this browser.'],
  ['Packs','EB05-061','Grow your collection','Open a free welcome pack, then earn a pack and 100 XP per completed match. Wins add 50 XP. Each pack contains five cards. All legal cards are playable from day one.'],
  ['Multiplayer','EB03-062','Invite another player','Choose Multiplayer and create a room. Have a friend open the same server in a separate browser and enter the six-character code. Both players choose decks. The host starts the match.']
];
$('#help').onclick=()=>{
  show('<h2 id="title">How to play</h2><div class="guideTabs">'+guides.slice(0,5).map(([name],i)=>
    '<button data-guide="'+i+'">'+name+'</button>').join('')+'</div><div id="lesson"></div>'+
    '<p>Every legal move also appears in the move list. Release outside the highlighted area or press Escape to cancel a drag.</p>');
  const select=i=>{
    const [,art,heading,text]=guides[i];
    $('#lesson').innerHTML='<img src="/thumb/'+art+'" alt=""><section><h3>'+heading+'</h3><p>'+text+'</p></section>';
    document.querySelectorAll('[data-guide]').forEach(b=>b.setAttribute('aria-pressed',Number(b.dataset.guide)===i));
  };
  $('.guideTabs').onclick=e=>{if(e.target.dataset.guide) select(+e.target.dataset.guide);};
  select(0);
};
function applyPrefs(prefs){
  document.body.dataset.motion=prefs.motion||'cinematic';
  document.body.classList.toggle('calm',!!prefs.still);
  document.dispatchEvent(new Event('waterchange'));
}
try {applyPrefs(JSON.parse(localStorage.getItem('grandline.preferences'))||{});} catch {applyPrefs({});}
$('#preferences').hidden=false;
$('#preferences').onclick=()=>{
  show('<small>Table settings</small><h2 id="title">Motion</h2><label>Card movement<select id="pace">'+
    '<option value="cinematic">Cinematic</option><option value="quick">Quick</option><option value="off">Off</option></select></label>'+
    '<label class="toggle"><input type="checkbox" id="still"> Still water</label>'+
    '<p><a href="#audio" id="audioRoute">Audio settings →</a></p><p>Reduced motion on your device pauses both effects.</p><p id="stored" role="status"></p>');
  $('#audioRoute').onclick=()=>dialog.close();
  $('#pace').value=document.body.dataset.motion;
  $('#still').checked=document.body.classList.contains('calm');
  $('#pace').onchange=$('#still').onchange=()=>{
    const prefs={still:$('#still').checked,motion:$('#pace').value};
    applyPrefs(prefs);
    try{localStorage.setItem('grandline.preferences',JSON.stringify(prefs));$('#stored').textContent='Saved on this browser.';}
    catch{$('#stored').textContent='Applied for this visit.';}
  };
};

// Outside the table the browser only needs the public catalog and local data.
window.hub = (() => {
  const app=$('#app');
  const screens={home:'Main menu',decks:'My decks',collection:'Card collection',history:'Match history',
    audio:'Audio',duel:'Multiplayer table',profile:'Captain profile',style:'Customize',packs:'Packs',lobby:'Multiplayer',settings:'Settings',guide:'How to play',table:'Table'};
  const routes={lobby:'people',decks:'stack',collection:'tiles',history:'time',guide:'book',settings:'gear'};
  const spotlight=['EB02-061','EB03-062','EB05-061','OP01-120','EB04-061','OP01-001'];
  const filters={owned:'',search:'',type:'',color:'',set:'',rarity:'',favorites:false,page:0};
  let catalog,route,index=0,lesson=0;
  const read=(key,fallback)=>{
    try{return JSON.parse(localStorage.getItem('grandline.'+key))??fallback;}catch{return fallback;}
  };
  function write(key,value) {
    try {localStorage.setItem('grandline.'+key,JSON.stringify(value));return true;}
    catch {return false;}
  }
  const favorites=new Set(read('favorites',[]));
  const defaults=()=>read('defaults',{first:'you',level:'fast'});
  const link=(id,extra='')=>'<a href="#'+id+'" '+(route===id?'aria-current="page"':'')+
    ' aria-label="'+screens[id]+'" title="'+screens[id]+'">'+icon(routes[id])+'<span>'+screens[id]+'</span>'+extra+'</a>';
  const name=n=>esc(catalog.cards[n]?.name||n);
  const thumb=n=>'<img loading="lazy" src="/thumb/'+n+'" alt="'+name(n)+'">';
  const full=n=>'<img src="/art/'+n+'" alt="'+name(n)+'">';
  const option=decks.option;
  function record(state) {
    const {view,settings,token}=state;
    const item={token,settings,seat:view.seat,turn:view.turn,you:view.you.leader.number,opponent:view.opponent.leader.number};
    if(!view.result){
      if(!state.players)write('current',item);
      return;
    }
    crew.finish(state);
    if(!state.players)write('current',null);
    const records=read('matches',[]);
    if(records.some(r=>r.token===token)) return;
    write('matches',[{...item,result:view.result,finished:Date.now()},...records].slice(0,100));
  }
  async function start(command){
    const button=$('.matchform button') || $('#replayMatch');
    button.disabled=true;
    try {
      // The live server checks both fields before it will replace an existing game.
      if(!match || match.players){
        const response=await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({op:'state'})});
        const result=await response.json();
        if(!response.ok) throw Error(result.error);
        if(!dialog.open || !button.isConnected) return;
        match=result;
      }
      if(location.hash!=='#table') history.pushState(null,'','#table');
      enter('table');
      await update(command);
    }catch(error){
      if(button.isConnected) button.textContent=error.message;
    }finally{button.disabled=false;}
  }
  function enter(id) {
    lobby.stop();
    dialog.close();
    if(match?.players && id!=='duel')match=null;
    route=id;
    document.body.dataset.screen=id;
    document.title='Grandline · '+screens[id];
    app.hidden=id==='table'||id==='duel';
    $('#new').hidden=id==='duel';
    $('#decks').hidden=id==='duel';
    $('header .brand').href=id==='duel'?'#lobby':'#home';
    $('body>header').hidden=$('#game').hidden=!app.hidden;
    $('#notice').hidden=true;
    app.innerHTML='';
    if(!app.hidden) $('#game').replaceChildren();
    scrollTo(0,0);
  }
  function mast(){
    return '<div class="mast"><a class="brand" href="#home" aria-label="Main menu">'+icon('helm')+
      'Grandline</a><div class="sections">'+Object.keys(routes).map(id=>link(id)).join('')+
      '</div>'+crew.badge()+'<button data-solo class="gold">'+icon('sail')+' Play</button></div>';
  }
  function carousel(){
    const n=spotlight[index], len=spotlight.length;
    $('#showcase').innerHTML='<div class="orbit"><button data-step="-1" aria-label="Previous featured card">'+
      full(spotlight[(index+len-1)%len])+'</button><button data-inspect="'+n+'">'+full(n)+
      '</button><button data-step="1" aria-label="Next featured card">'+full(spotlight[(index+1)%len])+
      '</button></div><div class="caption"><button data-step="-1" aria-label="Previous">‹</button>'+
      '<button data-inspect="'+n+'"><small>Featured card · '+n+'</small>'+name(n)+'</button>'+
      '<button data-step="1" aria-label="Next">›</button></div>';
  }
  function home(){
    const current=match ? (!match.view.result && {turn:match.view.turn,you:match.view.you.leader.number}):read('current',null);
    app.innerHTML='<div class="landing">'+crew.badge()+'<div class="utilities">'+crew.packLink()+audioDeck.button()+link('guide')+link('settings')+
      '</div><section class="titleMenu"><div class="crest">'+icon('helm')+'</div><h1>Grandline</h1>'+
      '<div class="destinations">'+(current?'<a href="#table" class="continue">'+icon('sail')+
      '<span>Resume match<small>'+name(current.you)+' · '+(current.turn?'Turn '+current.turn:'Opening hand')+'</small></a>':'')+
      '<button class="'+(current?'':'gold')+'" data-solo>'+icon(current?'plus':'sail')+(current?'New match':'Play solo')+'</button>'+
      (lobby.active()?'<a href="#lobby">'+icon('people')+'Return to room</a>':link('lobby'))+link('decks')+link('collection')+link('history')+'</div></section><section id="showcase"></section></div>';
    carousel();
    if(catalog.desktop){
      // A covered WKWebView can pause animation frames indefinitely.
      const menu=document.querySelector('.destinations');
      if(menu?.offsetWidth && menu.querySelector('[data-solo]') && menu.querySelector('a[href="#lobby"]'))
        fetch('/desktop/ready',{method:'POST',headers:{'Content-Type':'application/json'}}).catch(()=>{});
    }
  }
  function heading(text,actions=''){
    return '<div class="pageTitle"><h1>'+text+'</h1>'+actions+'</div>';
  }
  function deckPage(){
    const saved=decks.saved();
    function shelf(d,starter){
      const spec=starter?d:d.deck, leader=spec.leader;
      const total=spec.cards.reduce((n,row)=>n+row[1],0);
      const playable=starter||d.legal;
      return '<article class="box"><button class="boxArt" data-build="'+esc(d.id)+'">'+
        (leader?full(leader):icon('helm'))+'<b>'+(starter?d.id:playable?'Ready':'Draft')+'</b></button>'+
        '<section><small>'+(leader?decks.colors(catalog.cards[leader]):'')+total+' / 50 cards</small>'+
        '<h3>'+ (starter?name(leader):esc(d.name))+'</h3>'+
        '<div><button data-build="'+esc(d.id)+'">'+(starter?'Edit a copy':'Edit')+'</button>'+
        (playable?'<button data-use="'+esc(d.id)+'">Play</button>':'')+'</div></section></article>';
    }
    $('#pageBody').innerHTML=heading('My decks','<button data-build="blank" class="gold">'+icon('plus')+'Create deck</button>')+
      (decks.dirty()?'<button data-build="">Continue unsaved edits</button>':'')+
      (saved.length?'<h2>Saved in this browser</h2><div class="boxes">'+saved.map(d=>shelf(d,false)).join('')+'</div>':
      '<p class="subtle">Build from scratch or edit a starter. Your saved decks and drafts will appear here.</p>')+
      '<h2>Starter decks</h2><div class="boxes">'+catalog.starters.map(d=>shelf(d,true)).join('')+'</div>';
  }
  function star(n){
    return '<button class="star" data-star="'+n+'" aria-label="Favorite '+name(n)+'" aria-pressed="'+favorites.has(n)+'">'+icon('star')+'</button>';
  }
  function inspectCard(n){
    const c=catalog.cards[n];
    const stats=['power','cost','counter','life'].filter(k=>c[k]!=null).map(k=>'<div><small>'+k+'</small><b>'+c[k]+'</b></div>').join('');
    show('<section class="inspect archive">'+full(n)+'<div><small>'+decks.colors(c)+' '+n+' · '+c.rarity+
      '</small><h2 id="title">'+name(n)+'</h2><strong>'+esc(c.category)+' · '+esc(c.types.join(' / '))+
      '</strong><div class="printed"><div><small>Owned</small><b>'+crew.count(n)+'</b></div>'+stats+'</div><p>'+esc(c.effect||'')+'</p><p>'+esc(c.trigger||'')+
      '</p><p>'+(c.banned?'Banned':c.category==='leader'?'Leader':c.copy_limit?'Up to '+c.copy_limit+' copies':'Unlimited copies')+
      '</p><div class="pair">'+star(n)+(!c.banned?'<button class="gold" data-found="'+n+'">Start a deck</button>':'')+'</div></div></section>');
  }
  function collection(){
    const choose=(key,title,field)=>'<select aria-label="'+title+'" data-filter="'+key+'">'+option('',title)+
      [...new Set(Object.values(catalog.cards).flatMap(c=>c[field]))].filter(Boolean).sort().map(v=>option(v,v)).join('')+'</select>';
    $('#pageBody').innerHTML=heading('Card collection','<div class="collectionTools">'+crew.packLink()+'<button id="stars" aria-pressed="'+filters.favorites+'">'+
      icon('star')+'Favorites</button></div>')+'<div class="refine"><input type="search" data-filter="search" placeholder="Search cards…" aria-label="Search collection">'+
      choose('type','Type','category')+choose('color','Color','colors')+choose('set','Set','set')+choose('rarity','Rarity','rarity')+
      '<select data-filter="owned" aria-label="Ownership"><option value="">All cards</option><option value="owned">Owned</option><option value="missing">Missing</option></select><button id="clear">Reset</button></div><div class="pager"></div><div id="binder"></div>';
    for(const el of app.querySelectorAll('[data-filter]')){
      el.value=filters[el.dataset.filter];
      el.oninput=()=>{filters[el.dataset.filter]=el.value;filters.page=0;results();};
    }
    $('#stars').onclick=()=>{filters.favorites=!filters.favorites;filters.page=0;collection();};
    $('#clear').onclick=()=>{Object.assign(filters,{owned:'',search:'',type:'',color:'',set:'',rarity:'',favorites:false,page:0});collection();};
    results();
  }
  function results(){
    const {search,type,color,set,rarity}=filters;
    const words=search.toLowerCase().trim().split(/\s+/);
    const cards=Object.values(catalog.cards).filter(c=>{
      if(filters.owned && (filters.owned==='owned')!==!!crew.count(c.number)) return false;
      if(filters.favorites && !favorites.has(c.number)) return false;
      if(type && c.category!==type || color && !c.colors.includes(color) || set && c.set!==set || rarity && c.rarity!==rarity) return false;
      const text=[c.number,c.name,...c.types,c.effect,c.trigger].join(' ').toLowerCase();
      return words.every(w=>text.includes(w));
    });
    const pages=Math.max(1,Math.ceil(cards.length/36));
    filters.page=Math.max(0,Math.min(pages-1,filters.page));
    const page=filters.page;
    $('.pager').innerHTML='<span>'+cards.length.toLocaleString()+' cards</span><button data-page="-1" '+(!page?'disabled':'')+
      '>Previous</button> '+(page+1)+' / '+pages+' <button data-page="1" '+(page+1>=pages?'disabled':'')+'>Next</button>';
    $('#binder').innerHTML=cards.slice(page*36,(page+1)*36).map(c=>'<article><button data-inspect="'+c.number+'">'+thumb(c.number)+
      (crew.count(c.number)?'<span class="copies">×'+crew.count(c.number)+'</span>':'')+'<b>'+name(c.number)+'</b><small>'+decks.colors(c)+c.number+' · '+esc(c.rarity)+'</small></button>'+star(c.number)+'</article>').join('')||
      '<p class="empty">No cards here yet. Reset the filters or star a card to find it here.</p>';
  }
  function logbook(){
    const entries=read('matches',[]);
    const wins=entries.filter(r=>r.result.winner===(r.seat||1)).length;
    $('#pageBody').innerHTML=heading('Match history')+
      '<p class="subtle">Completed matches in this browser · '+wins+(wins===1?' win':' wins')+' in '+entries.length+(entries.length===1?' match':' matches')+'</p>'+
      (entries.length?entries.map(r=>'<article class="record">'+thumb(r.you)+'<div><small>'+new Date(r.finished).toLocaleDateString()+
        ' · '+r.turn+' turns · '+(r.settings.level==='human'?'Multiplayer':esc(r.settings.level)+' AI')+'</small><h3>'+name(r.you)+' vs '+name(r.opponent)+'</h3></div>'+
        '<strong>'+(r.result.draw?'Draw':r.result.winner===(r.seat||1)?'Victory':'Defeat')+'</strong><button data-revisit="'+esc(r.token)+'">Match details</button></article>').join(''):
        '<div class="quiet">'+icon('time')+'<h2>No completed matches yet</h2><p>Finish a match to see the leaders, result and seed here.</p><button class="gold" data-solo>Play solo</button></div>');
  }
  function guide(){
    const [,art,headingText,text]=guides[lesson];
    $('#pageBody').innerHTML=heading('How to play')+'<div class="reader"><div>'+guides.map(([name],i)=>
      '<button data-lesson="'+i+'" aria-pressed="'+(i===lesson)+'">'+name+'</button>').join('')+'</div>'+
      '<section>'+full(art)+'<div><small>Lesson '+(lesson+1)+' of '+guides.length+'</small><h2>'+headingText+'</h2><p>'+text+'</p>'+
      (lesson<guides.length-1?'<button class="gold" data-lesson="'+(lesson+1)+'">Next lesson</button>':'<a href="#decks">Open my decks →</a>')+'</div></section></div>';
  }
  function settings(){
    const pref=defaults();
    const group=(key,title,values,active)=>'<fieldset><legend>'+title+'</legend><div>'+
      Object.entries(values).map(([value,label])=>'<label><input type="radio" name="'+key+'" value="'+value+'" '+
        (value===active?'checked':'')+'><span>'+label+'</span></label>').join('')+'</div></fieldset>';
    $('#pageBody').innerHTML=heading('Settings','<div class="crewTabs"><a href="#style">Customize</a><a href="#audio">'+icon('music')+' Audio</a></div>')+'<form class="preferences">'+
      '<section><h2>'+icon('gear')+'Appearance</h2>'+
      group('motion','Card movement',{cinematic:'Cinematic',quick:'Quick',off:'Off'},document.body.dataset.motion)+
      group('water','Ocean',{moving:'Animated',still:'Still'},document.body.classList.contains('calm')?'still':'moving')+
      '<p>Reduced motion on this device pauses both effects.</p></section>'+
      '<section><h2>'+icon('sail')+'New match defaults</h2>'+
      group('first','First turn',{you:'You',ai:'Computer',roll:'Roll for choice'},pref.first)+
      group('level','AI',{fast:'Fast',full:'Full search'},pref.level)+
      '<p>Change these for an individual match in Play solo.</p></section>'+
      '<p role="status" id="prefNote">Changes are stored in this browser.</p></form>';
    $('.preferences').onchange=e=>{
      const values=new FormData(e.currentTarget);
      const style={motion:values.get('motion'),still:values.get('water')==='still'};
      applyPrefs(style);
      $('#prefNote').textContent=write('preferences',style)&&write('defaults',{first:values.get('first'),level:values.get('level')})?
        'Saved in this browser.':'Storage unavailable. Appearance applies to this visit.';
    };
  }
  async function navigate(){
    const hash=location.hash.slice(1);
    const id=Object.hasOwn(screens,hash)?hash:'home';
    enter(id);
    if(id==='duel') return lobby.resume();
    if(id==='table'){
      if(!busy) await update({op:'state'});
      return;
    }
    app.innerHTML='<div class="quiet">Loading Grandline…</div>';
    try{
      catalog=await decks.load();
      if(route!==id) return;
      crew.init(catalog);
      if(id==='home') return home();
      app.innerHTML=mast()+'<main id="pageBody"></main>';
      if(['profile','style','packs'].includes(id)) return crew.page(id);
      if(id==='audio')return audioDeck.screen();
      if(id==='lobby')return lobby.open(catalog);
      ({decks:deckPage,collection,history:logbook,settings,guide})[id]();
    }catch(e){
      if(route===id) app.innerHTML='<div class="quiet"><p>'+esc(e.message)+'</p><button data-retry>Try again</button></div>';
    }
  }
  function action(e){
    const b=e.target.closest('button');
    if(!b || !catalog) return;
    const d=b.dataset;
    if(d.solo!==undefined) matchMenu();
    if(d.retry!==undefined) navigate();
    if(d.lesson!==undefined){lesson=+d.lesson;guide();}
    if(d.step){index=(index+ +d.step+spotlight.length)%spotlight.length;carousel();}
    if(d.page){filters.page+=+d.page;results();scrollTo(0,0);}
    if(d.inspect) inspectCard(d.inspect);
    if(d.star){
      if(favorites.has(d.star)) favorites.delete(d.star); else favorites.add(d.star);
      write('favorites',[...favorites]);
      b.setAttribute('aria-pressed',favorites.has(d.star));
      if(route==='collection') results();
    }
    if(d.found) decks.open('blank',d.found);
    if(d.build!==undefined) decks.open(d.build || null);
    if(d.use){
      const saved=decks.specs().find(item=>item.id===d.use);
      matchMenu(saved || {deck:d.use});
    }
    if(d.revisit){
      const r=read('matches',[]).find(item=>item.token===d.revisit);
      if(r?.settings.level==='human'){
        show('<h2 id="title">Multiplayer</h2><p>'+name(r.you)+' vs '+name(r.opponent)+' · '+r.turn+' turns · '+esc(r.result.reason)+'</p>');
        return;
      }
      if(r) show('<h2 id="title">'+name(r.you)+' vs '+name(r.opponent)+'</h2><p>Seed '+r.settings.seed+' · '+r.turn+' turns · '+esc(r.result.reason)+'</p>'+
        '<p>Replay the same setup and shuffle. Starting replaces any current match.</p><button class="gold" id="replayMatch">Replay setup</button>');
      if(r) $('#replayMatch').onclick=()=>start({op:'new',...r.settings});
    }
  }
  function init(){
    window.addEventListener('hashchange',navigate);
    app.addEventListener('click',action);
    dialog.addEventListener('click',action);
    navigate();
  }
  return {init,start,record,defaults,refreshDecks:()=>{if(route==='decks') deckPage();}};
})();
