'use strict';

// Match setup and the builder pass plain deck specifications to the table.
// A saved deck is a browser-local convenience, never a rules authority.
function matchMenu(draft=null){
  selection.begin(draft);
}
$('#new').onclick=()=>matchMenu();

const guides=[
  ['Play','ST01-004','Build your crew','Keep or redraw all five cards once. Drag a playable card from your hand onto your field to pay its cost. Select any card to read it or use its available moves.'],
  ['DON!!','DON','Power up','Drag your gold DON!! stack to a highlighted Leader or Character. You can also tap the stack, then the recipient. Each attached DON!! adds 1000 power during your turn.'],
  ['Attack','ST01-013','Pick a target','Drag an attacker to a highlighted enemy or select it and choose an attack target. The attacker wins ties. Land a winning attack on a Leader with no Life left to win.'],
  ['Defend','ST01-014','Protect your Leader','Drag a blocker to the attacker, or a counter from your hand to the defending card. Raise its power above the attacker. A Life card may offer a Trigger.'],
  ['Decks','ST02-001','Choose a Leader','Open Decks to edit a starter or build from scratch. Choose a Leader and 50 cards. The engine checks your list. Saved decks are kept with your captain.'],
  ['Store','EB05-061','Grow your collection','Each completed match earns 100 XP and 100 Berries; a win adds 50 of each. Spend Berries in the Store on 12-card set packs, starter decks, sleeves and playmats. A browser-only table gives free five-card packs instead. Every card of today’s sets is playable from day one; a new set is collected for its first year.'],
  ['Multiplayer','EB03-062','Invite another player','Choose a format and deck, then Find match. Two players on the same server pair automatically. Use Play a friend for a private invitation code.']
];
$('#help').onclick=()=>{
  show('<h2 id="title">How to play</h2><div class="guideTabs">'+guides.slice(0,trial.early()?4:5).map(([name],i)=>
    '<button data-guide="'+i+'">'+name+'</button>').join('')+'<button data-guide="keys" class="forKeys">Keys</button></div><div id="lesson"></div>'+
    '<p>Every legal move also appears in the move list. Release outside the highlighted area or press Escape to cancel a drag.</p>');
  const select=i=>{
    const [,art,heading,text]=guides[Number(i)]||[];
    $('#lesson').innerHTML=i==='keys'?'<section><h3>Keys</h3>'+shortcuts.help()+'</section>':'<img src="/thumb/'+art+'" alt=""><section><h3>'+heading+'</h3><p>'+text+'</p></section>';
    /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('[data-guide]')).forEach(b=>{b.setAttribute('aria-pressed',String(b.dataset.guide===String(i)));});
  };
  $('.guideTabs').onclick=e=>{const {guide}=e.target.dataset;if(guide) select(guide==='keys'?guide:+guide);};
  select(0);
};
// Only what the player chose is kept: a setting nobody touched follows the default. The move list's default depends on the
// table's view, so it has no value of its own until it is chosen.
let chosenPrefs={};
function applyPrefs(prefs){
  chosenPrefs=prefs;
  const {dataset}=document.body, before=dataset.view+' '+dataset.moves+' '+dataset.arena;
  dataset.motion=prefs.motion||'cinematic';
  document.body.classList.toggle('allCopies',!!prefs.copyNumbers);
  document.body.classList.toggle('calm',!!prefs.still);
  dataset.view=prefs.view==='flat'?'flat':'night';
  islands.assign(prefs);
  dataset.moves=['beside','tucked'].includes(prefs.moves)?prefs.moves:dataset.view==='flat'?'beside':'tucked';
  if(before!==dataset.view+' '+dataset.moves+' '+dataset.arena)tucked.redraw();
  document.dispatchEvent(new Event('waterchange'));
}
try {applyPrefs(JSON.parse(localStorage.getItem('grandline.preferences'))||{});} catch {applyPrefs({});}
$('#preferences').hidden=false;
$('#preferences').onclick=()=>{
  show('<h2 id="title">Table settings</h2><div class="soundTitle motionTitle"><h3>'+icon('wave')+' Motion</h3></div><label>Card movement<select id="pace">'+
    '<option value="cinematic">Cinematic</option><option value="quick">Quick</option><option value="off">Off</option></select></label>'+
    '<label class="toggle"><input type="checkbox" id="still"> Still water</label>'+
    '<p>Reduced motion on your device pauses both effects.</p>'+
    '<div class="soundTitle layoutTitle"><h3>'+icon('tiles')+' Layout</h3></div><label>Table view<select id="tableView">'+
    '<option value="night">Night sea</option><option value="arena">3D arena</option><option value="flat">Flat</option></select></label>'+
    '<div class="arenaSettings">'+islands.camera(chosenPrefs)+'</div>'+
    '<label class="toggle"><input type="checkbox" id="followCoach"> Live coach in Bot Match and practice</label>'+
    '<label>Move list<select id="moveListPlace">'+
    '<option value="beside">Beside the table</option><option value="tucked">Tucked away</option></select></label>'+
    '<p>Tucked away gives its width to the cards. Moves opens the list. On an upright phone it stays under the hand.</p>'+
    '<label class="toggle"><input type="checkbox" id="copyNumbers"> Always show card copy numbers</label>'+
    '<p id="stored" role="status"></p>'+audioDeck.mixer()+'<div class="soundTitle helpTitle"><button type="button" data-report>Report a problem</button></div>');
  audioDeck.wire();
  $('#pace').value=document.body.dataset.motion;
  $('#still').checked=document.body.classList.contains('calm');
  $('#copyNumbers').checked=!!chosenPrefs.copyNumbers;
  $('#followCoach').checked=liveCoach.enabled();
  $('#followCoach').onchange=()=>liveCoach.enable($('#followCoach').checked);
  const shown=()=>{$('#tableView').value=islands.selected();$('#moveListPlace').value=document.body.dataset.moves;
    $('.arenaSettings').hidden=chosenPrefs.view!=='arena';};
  shown();
  const keep=(key,value)=>()=>{
    applyPrefs({...chosenPrefs,[key]:value()});
    shown();
    try{localStorage.setItem('grandline.preferences',JSON.stringify(chosenPrefs));$('#stored').textContent='Saved on this browser.';}
    catch{$('#stored').textContent='Applied for this visit.';}
  };
  $('#pace').onchange=keep('motion',()=>$('#pace').value);
  $('#still').onchange=keep('still',()=>$('#still').checked);
  $('#copyNumbers').onchange=keep('copyNumbers',()=>$('#copyNumbers').checked);
  $('#tableView').onchange=keep('view',()=>$('#tableView').value);
  $('#arenaPort').onchange=keep('port',()=>$('#arenaPort').value);
  $('#arenaLens').onchange=keep('lens',()=>$('#arenaLens').value);
  $('#moveListPlace').onchange=keep('moves',()=>$('#moveListPlace').value);
};

// Outside the table the browser only needs the public catalog and local data.
const hub = (() => {
  const app=$('#app');
  const screens={home:'Main menu',crossing:'The crossing',practice:'Practice',arenas:'Arenas',training:'Training',cup:'Harbor Cup',decks:'My decks',collection:'Card collection',history:'Match history',records:'Records',
    play:'Play',events:'Draft',pool:'Sealed',voyage:'Voyage',health:'Maintenance',audio:'Audio',duel:'Multiplayer table',profile:'Captain profile',style:'Customize',course:'Course',packs:'Packs',store:'Store',orders:'Orders',opening:'Pack opening',lobby:'Multiplayer',friends:'Play a friend',settings:'Settings',guide:'How to play',table:'Table',watch:'Replay'};
  const routes={voyage:'sail',lobby:'people',decks:'stack',collection:'tiles',store:'chest',history:'time',guide:'book',settings:'gear'};
  // The Store link carries the balance of a captain kept on the Mac.
  const purse=()=>harbor.profile?'<b class="purse">'+shop.balance().toLocaleString()+'</b>':'';
  const spotlight=['EB02-061','EB03-062','EB05-061','OP01-120','EB04-061','OP01-001'];
  const filters={owned:'',search:'',type:'',color:'',set:'',rarity:'',favorites:false,page:0};
  let catalog,route,index=0,lesson=/** @type {number|'keys'} */(0);
  const read=(key,fallback)=>{
    return localRecords.read('grandline.'+key,fallback);
  };
  function write(key,value) {
    try {localRecords.write('grandline.'+key,value);return true;}
    catch {return false;}
  }
  const favorites=new Set(read('favorites',[]));
  const defaults=()=>read('defaults',{first:'you',level:'fast'});
  const link=(id,extra='')=>'<a href="#'+id+'" '+(route===id||id==='history'&&route==='records'||id==='guide'&&route==='course'?'aria-current="page"':'')+
    ' aria-label="'+screens[id]+'" title="'+screens[id]+'">'+icon(routes[id])+'<span>'+screens[id]+'</span>'+extra+'</a>';
  const entry=n=>catalog.cards[n]||catalog.held?.[n];
  const archive=()=>[...Object.values(catalog.cards),...Object.values(catalog.held||{})];
  const name=n=>esc(entry(n)?.name||n);
  const thumb=n=>'<img loading="lazy" src="/thumb/'+n+'" alt="'+name(n)+'">';
  const full=n=>'<img src="/art/'+n+'" alt="'+name(n)+'">';
  const option=decks.option;
  // The solo match left open, on this page or on the last visit. The page of its event leads back to it.
  const underway=()=>harbor.profile?harbor.solo:!catalog.guest&&(match ? (!match.view.result && {turn:match.view.turn,you:match.view.you.leader.number,settings:match.settings}):read('current',null));
  const resumes=(mode,edition)=>{const {settings}=underway()||{};return settings?.mode===mode&&settings[mode].edition===edition;};
  const saves=()=>!!harbor.profile||!!catalog.desktop;
  // What the page of a run says before its match is begun.
  const terms=()=>'A match stays open until it ends or you concede it.'+(saves()?'':' This table keeps no save: if its server stops meanwhile, the match counts as a loss.');
  const titled=mode=>selection.modes[mode]?.[0]||{draft:'Draft',pool:'Sealed'}[mode];
  // An event match that went with a table without a save ends as terms() says it would. The words for the player, or nothing.
  function lapse(now){
    const left=harbor.profile||now.players?null:read('current',null);
    if(!left||left.token===now.token||now.saveWarning==='incompatible'||!['draft','pool'].includes(left.settings.mode))return '';
    const {token,settings,seat,turn,first}=left;
    record({token,settings,earned:0,view:{seat,turn,...(first==null?{}:{first_seat:first?seat:3-seat}),you:{leader:{number:left.you}},opponent:{leader:{number:left.opponent}},
      result:{winner:3-seat,reason:'concession',draw:false}}});
    return 'The server stopped during your '+titled(settings.mode)+' match and kept no save of it, so it counts as a loss.';
  }
  function record(state) {
    const {view,settings,token}=state;
    const item={token,settings,seat:view.seat,turn:view.turn,you:view.you.leader.number,opponent:view.opponent.leader.number,
      ...(view.first_seat?{first:view.first_seat===view.seat}:{})};
    if(view.result&&settings.mode==='guided')course.played(state);
    if(harbor.profile&&!view.result)return;
    if(!view.result){
      if(!state.players)write('current',item);
      return;
    }
    if(harbor.profile){
      if(settings.mode==='guided'){state.receipt={mode:'guided'};return;}
      const award=harbor.profile.captain.awards[token];
      if(award)state.earned=award;
      state.receipt=harbor.voyage().receipts[token];
      return;
    }
    // A game of the course is a lesson and no match: it leaves its step done, and no line in the history.
    if(settings.lesson){
      write('current',null);
      state.receipt={mode:'guided'};
      return;
    }
    if(settings.mode!=='guided')crew.finish(state);
    voyage.record(state);
    if(settings.mode==='draft')draftRun.record(state);
    if(settings.mode==='pool')poolRun.record(state);
    if(!state.players)write('current',null);
    if(!state.players)watcher.keep(state);
    const records=read('matches',[]);
    if(records.some(r=>r.token===token)) return;
    write('matches',[{...item,result:view.result,finished:Date.now(),...(state.earned===0?{earned:0}:{}),...(state.takebacks?{takebacks:state.takebacks}:{})},...records].slice(0,100));
  }
  async function start(command){
    const button=$('#startDuel') || $('#replayMatch') || $('#practicePlay') || $('[data-meet]');
    button.disabled=true;
    try {
      if(trial.early())await trial.aboard();
      // The live server checks both fields before it will replace an existing game.
      if(harbor.solo&&!harbor.solo.binding&&!match){
        const replace=await question('Replace your synced solo game?','Replace');
        if(!replace||!button.isConnected||match)return;
      }
      // The test's server opens a match without being asked for the one before it.
      if(trial.early()&&!harbor.solo)match=null;
      else if(!match || match.players){
        const response=await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({op:'state',profileDevice:harbor.device})});
        const result=await response.json();
        if(!response.ok) throw Error(result.error);
        if(!button.isConnected) return;
        match=result;
        const lost=lapse(match);
        if(lost)await question(lost,'Continue');
      }
      // The server lets no match take the place of one that counts.
      if(match?.binding){
        const {mode}=match.settings;
        if(await question('Your '+titled(mode)+' match is still open. It counts for your '+(mode.endsWith('_ranked')?'rank':'run')+
          ', so finish it or concede it before you start another.','Resume match'))location.hash='table';
        return;
      }
      if(location.hash!=='#table') history.pushState(null,'','#table');
      enter('table');
      await update(command);
    }catch(error){
      if(button.isConnected) button.textContent=error.message;
    }finally{button.disabled=false;}
  }
  function enter(id) {
    lobby.depart();
    lobby.stop();
    dialog.close();
    watcher.shut();
    liveCoach.hide();
    harborCup.stop();
    $('#moveGuide').hidden=true;
    if(match?.players && id!=='duel')match=null;
    route=id;
    document.body.dataset.screen=id;
    document.title='Grandline · '+screens[id];
    app.hidden=id==='table'||id==='duel'||id==='watch';
    $('#new').hidden=$('#decks').hidden=id==='duel'||id==='watch';
    $('header .brand').href=id==='duel'?'#lobby':'#home';
    if(id==='watch')$('#log').hidden=true;
    $('body>header').hidden=$('#game').hidden=!app.hidden;
    $('#notice').hidden=true;
    app.innerHTML='';
    if(!app.hidden) $('#game').replaceChildren();
    window.motion?.clear();
    scrollTo(0,0);
    // A still sea is drawn only when something changes: the table's own water comes and goes with the table.
    document.dispatchEvent(new Event('waterchange'));
  }
  function mast(){
    return '<div class="mast"><a class="brand" href="#home" aria-label="Main menu">'+icon('helm')+
      'Grandline</a><div class="sections">'+Object.keys(routes).filter(k=>k!=='voyage').map(id=>link(id,id==='store'?purse():'')).join('')+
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
  let temporaryWarningShown=false;
  // The Mac app could not replay these open games after an update. count is null when their whole record was unreadable.
  function setAside({count,kept}){
    const one=count===1, some=count==null?'the':count;
    return '<h2 id="title">'+(one?'An open game was':'Open games were')+' set aside</h2><p>After the update, '+
      (one?'an unfinished game':some+' unfinished games')+' could not be replayed. '+
      (kept?'The other open games go on. ':'')+'Captains, friends and results are safe. ';
  }
  function home(){
    const current=underway();
    if(trial.on())trial.home(app,current,current?name(current.you)+' · '+(current.turn?'Turn '+current.turn:'Opening hand'):'');
    else app.innerHTML='<div class="landing harborMenu">'+crew.badge()+'<div class="utilities">'+crew.packLink()+audioDeck.button()+link('guide')+link('settings')+
      '</div><section class="titleMenu"><div class="crest">'+icon('helm')+'</div><h1>Grandline</h1>'+
      '<div class="destinations"><div class="sailActions">'+(current?'<a href="#table" class="continue">'+icon('sail')+
      '<span>Resume match<small>'+name(current.you)+' · '+(current.turn?'Turn '+current.turn:'Opening hand')+'</small></span></a>':'')+
      '<button class="'+(current?'':'gold')+'" data-solo>'+icon(current?'plus':'sail')+(current?'New match':'Set sail')+'</button>'+
      '</div><div class="harborActions"><a id="openArena" href="#arenas">'+icon('rose')+'<span>Arenas</span><small>3D</small></a>'+
      (catalog.guest?'':'<a id="homeTraining" href="#training">'+icon('book')+'<span>Training</span></a>')+
      '</div><div role="navigation" aria-label="Destinations" class="quayLinks">'+
      (lobby.active()?'<a href="#lobby">'+icon('people')+'Resume battle</a>':link('lobby'))+link('decks')+link('collection')+link('store',purse())+link('voyage',voyage.badge())+link('history')+'</div></div>'+(current?'':course.pointer())+'</section><section id="showcase"></section></div>';
    if(trial.early())return;
    if(!trial.on())carousel();
    islands.welcome($('.landing'));
    if(catalog.desktop){
      if(catalog.temporaryProfile&&!temporaryWarningShown){
        temporaryWarningShown=true;
        show('<h2 id="title">Temporary profile</h2><p>Another Grandline window holds your saved captains. This window cannot resume or save solo matches.</p><p>Return to the original window or quit it and reopen Grandline.</p>');
      }else if((catalog.storageIssue||catalog.unfinished)&&!temporaryWarningShown){
        temporaryWarningShown=true;
        show(catalog.storageIssue?'<h2 id="title">Saved captains unavailable</h2><p>'+esc(catalog.storageIssue)+'</p>':
          setAside(catalog.unfinished)+'The record is kept in '+esc(catalog.unfinished.file)+' in the Grandline folder.</p>');
      }
      // A covered WKWebView can pause animation frames indefinitely.
      const menu=/** @type {HTMLElement|null} */(document.querySelector('.destinations'));
      if(menu?.offsetWidth && menu.querySelector('[data-solo]') && menu.querySelector('a[href="#lobby"]'))
        fetch('/desktop/ready',{method:'POST',headers:{'Content-Type':'application/json'}}).catch(()=>{});
    }
  }
  function heading(text,actions=''){
    return '<div class="pageTitle"><h1>'+text+'</h1>'+actions+'</div>';
  }
  function deckPage(){
    const saved=decks.saved();
    // Redrawn after a save or a delete: the search stays as the player left it.
    const kept=['crewQuery','crewColor','crewSource'].map(id=>/** @type {HTMLInputElement|null} */($('#'+id))?.value);
    const templates=catalog.formats.decks;
    function shelf(d){
      const spec=d.deck||d, leader=spec.leader;
      const total=spec.cards.reduce((n,row)=>n+row[1],0);
      const playable=d.deck?d.legal:!d.problems.length;
      const badge=d.deck?(playable?'Saved':'Draft'):d.event?decks.placing(d):d.id.replace('deck_','List ');
      return '<article class="box"><button class="boxArt" data-build="'+esc(d.id)+'">'+
        (leader?thumb(leader):icon('helm'))+'<b>'+esc(badge)+'</b></button>'+
        '<section><small>'+(leader&&catalog.cards[leader]?decks.colors(catalog.cards[leader]):'')+total+' / 50 cards'+
        (d.deck?'':playable?d.standard?' · Standard':' · Extra':' · Needs edits')+'</small>'+
        '<h3>'+esc(d.event?catalog.cards[leader].name+', '+d.name:d.name)+'</h3><div><button data-build="'+esc(d.id)+'">'+(d.deck?'Edit':'Edit a copy')+'</button>'+
        (playable?'<button data-use="'+esc(d.id)+'">Play</button>':'')+
        (d.deck?'<button data-drop="'+esc(d.id)+'" data-version="'+esc(d.version??'')+'">Delete</button>':'')+'</div></section></article>';
    }
    $('#pageBody').innerHTML=heading('My decks','<button data-build="blank" class="gold">'+icon('plus')+'Create deck</button>')+
      (decks.dirty()?'<button data-build="">Continue unsaved edits</button>':'')+
      '<div class="crewSearch"><input id="crewQuery" type="search" placeholder="Search by deck or Leader" aria-label="Search decks">'+
      '<select id="crewColor" aria-label="Leader color">'+option('','All colors')+['Red','Green','Blue','Black','Purple','Yellow'].map(color=>option(color,color)).join('')+'</select>'+
      '<select id="crewSource" aria-label="Deck library">'+option('ST-','Starter decks')+option('event_','Tournament decks')+option('deck_','Constructed lists')+option('','All templates')+'</select></div>'+
      '<p id="deckStatus" role="status" hidden></p><div id="deckShelves"></div>';
    ['crewQuery','crewColor','crewSource'].forEach((id,i)=>{if(kept[i]!=null)/** @type {HTMLInputElement} */($('#'+id)).value=kept[i];});
    let limit=12;
    function draw(){
      const words=$('#crewQuery').value.trim().toLowerCase().split(/\s+/);
      const color=$('#crewColor').value;
      const source=$('#crewSource').value;
      const fits=d=>{
        const n=(d.deck||d).leader, leader=catalog.cards[n];
        const text=[n,d.name,d.id,leader?.name].join(' ').toLowerCase();
        return (!color||leader?.colors.includes(color))&&words.every(w=>text.includes(w));
      };
      const mine=saved.filter(fits);
      const copies=templates.filter(d=>d.id.startsWith(source)&&fits(d));
      $('#deckShelves').innerHTML=(mine.length?'<h2>Saved decks · '+mine.length+'</h2><div class="boxes savedDecks">'+mine.map(shelf).join('')+'</div>':'')+
        '<h2>'+esc($('#crewSource').selectedOptions[0].text)+' · '+copies.length+'</h2>'+
        '<div class="boxes">'+copies.slice(0,limit).map(shelf).join('')+'</div>'+
        (copies.length>limit?'<button id="moreDecks">Show more decks</button>':'')+
        (!mine.length&&!copies.length?'<p class="quiet">No matching decks. Try a different color or Leader.</p>':'');
      if($('#moreDecks'))$('#moreDecks').onclick=()=>{limit+=12;draw();};
    }
    $('.crewSearch').oninput=()=>{limit=12;draw();};
    draw();
  }
  function star(n){
    return '<button class="star" data-star="'+n+'" aria-label="Favorite '+name(n)+'" aria-pressed="'+favorites.has(n)+'">'+icon('star')+'</button>';
  }
  function inspectCard(n){
    const c=entry(n);
    const stats=['power','cost','counter','life'].filter(k=>c[k]!=null).map(k=>'<div><small>'+k+'</small><b>'+c[k]+'</b></div>').join('');
    show('<section class="inspect archive">'+full(n)+'<div><small>'+decks.colors(c)+' '+n+' · '+esc(c.rarity)+
      '</small><h2 id="title">'+name(n)+'</h2><strong>'+esc(c.category)+' · '+esc(c.types.join(' / '))+
      '</strong><div class="printed"><div><small>Owned</small><b>'+crew.count(n)+'</b></div>'+stats+'</div><p>'+esc(c.effect||'')+'</p><p>'+esc(c.trigger||'')+
      '</p><p>'+(c.held?'Collection only · Effect verification pending':c.banned?'Banned':c.category==='leader'?'Leader':c.copy_limit?'Up to '+c.copy_limit+' copies':'Unlimited copies')+
      '</p>'+(route==='collection'?shop.posterOffer(n)+crossing.engraveOffer(n):'')+'<div class="pair">'+star(n)+(!c.banned&&!c.held&&route!=='pool'?'<button class="gold" data-found="'+n+'">Start a deck</button>':'')+'</div></div></section>');
  }
  function latestPull(){
    const pack=crew.last();
    return new Set((pack?.packs||[pack]).flatMap(p=>p?.picks||[]));
  }
  function lastPull(){
    Object.assign(filters,{owned:'last',search:'',type:'',color:'',set:'',rarity:'',favorites:false,page:0});
  }
  function collection(){
    const choose=(key,title,field)=>'<select aria-label="'+title+'" data-filter="'+key+'">'+option('',title)+
      [...new Set(archive().flatMap(c=>c[field]))].filter(Boolean).sort().map(v=>option(v,v)).join('')+'</select>';
    $('#pageBody').innerHTML=heading('Card collection','<div class="collectionTools">'+crew.packLink()+'<button id="stars" aria-pressed="'+filters.favorites+'">'+
      icon('star')+'Favorites</button></div>')+'<div class="refine"><input type="search" data-filter="search" placeholder="Search cards…" aria-label="Search collection">'+
      choose('type','Type','category')+choose('color','Color','colors')+choose('set','Set','set')+choose('rarity','Rarity','rarity')+
      '<select data-filter="owned" aria-label="Ownership"><option value="">All cards</option><option value="owned">Owned</option><option value="missing">Missing</option>'+(latestPull().size?'<option value="last">Last pull</option>':'')+(Object.keys(catalog.held||{}).length?'<option value="held">Collection only</option>':'')+'</select><button id="clear">Reset</button></div><div id="setTop"></div><div class="pager"></div><div id="binder"></div>';
    for(const el of app.querySelectorAll('[data-filter]')){
      el.value=filters[el.dataset.filter];
      el.oninput=()=>{filters[el.dataset.filter]=el.value;filters.page=0;results();};
    }
    $('#stars').onclick=()=>{filters.favorites=!filters.favorites;filters.page=0;collection();};
    $('#clear').onclick=()=>{Object.assign(filters,{owned:'',search:'',type:'',color:'',set:'',rarity:'',favorites:false,page:0});collection();};
    results();
  }
  // Every set, newest first: one still being collected here, then the store's order, then any other.
  function sets(){
    const store=catalog.store, collect=catalog.collect||{};
    const all=[...new Set(archive().filter(c=>!c.held).map(c=>c.set))];
    const fresh=all.filter(s=>collect[s]).sort((a,b)=>collect[b].localeCompare(collect[a]));
    const listed=store.open.filter(s=>all.includes(s)&&!collect[s]);
    return [...fresh,...listed,...all.filter(s=>!fresh.includes(s)&&!listed.includes(s)).sort()];
  }
  function tally(code){
    const cards=archive().filter(c=>c.set===code&&!c.held);
    return [cards.filter(c=>crew.count(c.number)).length,cards.length];
  }
  const until=code=>catalog.collect?.[code]?'Collect until '+new Date(catalog.collect[code]+'T12:00:00').toLocaleDateString(undefined,{year:'numeric',month:'short',day:'numeric'}):'';
  // The host pays only for cards gained here, not for those the captain arrived with; the page shows the same number.
  const reward=code=>{const came=new Set(harbor.profile?.captain.arrived||[]);
    return catalog.store.complete*archive().filter(c=>c.set===code&&!c.held&&!came.has(c.number)).length;};
  const nothing='No reward: these cards came with you';
  const claimed=code=>!!harbor.profile?.captain.claimed['set:'+code];
  const named=code=>catalog.shop?.names?.[code]||'';
  const berries=n=>n.toLocaleString()+' Berries';
  // The first page of the binder: progress in every set. Any search or filter shows cards instead.
  let closestFirst=false;
  function overview(){
    const playable=archive().filter(c=>!c.held);
    const held=playable.filter(c=>crew.count(c.number)).length;
    // Count each printing once. Keep the original set order for ties.
    const progress=new Map();
    for(const c of playable){
      const row=progress.get(c.set)||{have:0,total:0,face:c};
      row.total++;
      if(crew.count(c.number))row.have++;
      if(c.rarity==='L'&&row.face.rarity!=='L')row.face=c;
      progress.set(c.set,row);
    }
    const codes=sets();
    const complete=codes.filter(code=>progress.get(code).have===progress.get(code).total).length;
    const left=code=>{
      const {have,total}=progress.get(code);
      if(have===total)return harbor.profile&&!claimed(code)&&reward(code)?-1:Infinity;
      return have?total-have:100000+total;
    };
    if(closestFirst)codes.sort((a,b)=>left(a)-left(b));
    $('.pager').innerHTML='<span>'+complete+' / '+codes.length+' sets complete · '+held.toLocaleString()+' / '+playable.length.toLocaleString()+' collected</span>'+
      '<button id="closeSets" aria-pressed="'+closestFirst+'">Closest first</button>'+
      (latestPull().size?'<button id="recentPull">Last pull</button>':'');
    $('#closeSets').onclick=()=>{closestFirst=!closestFirst;overview();$('#closeSets').focus();};
    if($('#recentPull'))$('#recentPull').onclick=()=>{lastPull();collection();};
    // A Collect until line only while some set is collected, then on every tile so the rows stay level.
    const collecting=Object.keys(catalog.collect||{}).length>0;
    $('#binder').className='setShelf';
    $('#binder').innerHTML=codes.map(code=>{
      const {have,total,face}=progress.get(code);
      const done=have===total;
      return '<article'+(done?' class="setComplete"':'')+'><button data-set="'+esc(code)+'">'+thumb(face.number)+'<b>'+esc(code)+'</b><span class="setName">'+(esc(named(code))||'&nbsp;')+'</span>'+
        (collecting?'<small>'+(until(code)||'')+'</small>':'')+
        '<label class="setMeter">'+(done?'Complete · ':'')+have.toLocaleString()+' / '+total.toLocaleString()+'<progress value="'+have+'" max="'+total+'"></progress></label>'+
        '<span class="setPrize">'+(!harbor.profile?'&nbsp;':claimed(code)?'Reward claimed':!reward(code)?nothing:done?'Reward ready: '+berries(reward(code)):'Reward: '+berries(reward(code)))+'</span></button></article>';
    }).join('');
  }
  function setHead(code){
    const [have,total]=tally(code), done=have===total, sells=catalog.shop.packs.includes(code);
    const prize=!harbor.profile?'':claimed(code)?'<small>Reward claimed</small>':!reward(code)?'<small>'+nothing+'. The reward is for cards gained here.</small>':
      done?'<button class="gold" data-finish="'+esc(code)+'">Claim '+berries(reward(code))+'</button>':
      '<small>Reward for one of each card: '+berries(reward(code))+'</small>';
    return '<div class="setHead"><button data-set="">'+icon('tiles')+'All sets</button><h2>'+esc(code)+(named(code)?' <span>'+esc(named(code))+'</span>':'')+'</h2>'+
      (until(code)?'<small>'+until(code)+'</small>':'')+'<label class="setMeter">'+have.toLocaleString()+' / '+total.toLocaleString()+' collected<progress value="'+have+'" max="'+total+'"></progress></label>'+
      (!done?'<button id="findMissing">'+(total-have)+' missing</button>':'')+
      prize+(harbor.profile&&sells?'<a id="setPacks" href="#store">Buy '+esc(code)+' packs →</a>':'')+'<p id="setStatus" role="status"></p></div>';
  }
  function results(){
    const {search,type,color,set,rarity}=filters;
    $('#setTop').innerHTML=set&&!search&&!type&&!color&&!rarity&&!filters.owned&&!filters.favorites?setHead(set):'';
    if($('#findMissing'))$('#findMissing').onclick=()=>{filters.owned='missing';filters.page=0;collection();};
    if($('#setPacks'))$('#setPacks').onclick=()=>shop.forSet(set);
    if(!search&&!type&&!color&&!set&&!rarity&&!filters.owned&&!filters.favorites) return overview();
    $('#binder').className=set?'binderSet':'';
    const words=search.toLowerCase().trim().split(/\s+/);
    const last=latestPull();
    const cards=archive().filter(c=>{
      if(filters.owned==='last' ? !last.has(c.number) : filters.owned==='held' ? !c.held : filters.owned && (filters.owned==='owned')!==!!crew.count(c.number)) return false;
      if(filters.favorites && !favorites.has(c.number)) return false;
      if(type && c.category!==type || color && !c.colors.includes(color) || set && c.set!==set || rarity && c.rarity!==rarity) return false;
      const text=[c.number,c.name,...c.types,c.effect,c.trigger].join(' ').toLowerCase();
      return words.every(w=>text.includes(w));
    });
    const pages=Math.max(1,Math.ceil(cards.length/36));
    filters.page=Math.max(0,Math.min(pages-1,filters.page));
    const page=filters.page;
    const inSet=set?archive().filter(c=>c.set===set&&!c.held):[];
    const collected=inSet.filter(c=>crew.count(c.number)).length;
    const meter=inSet.length&&!$('#setTop').innerHTML?'<label class="setMeter">'+esc(set)+' · '+collected+' / '+inSet.length+' owned <progress value="'+collected+'" max="'+inSet.length+'"></progress></label>':'';
    $('.pager').innerHTML='<span>'+cards.length.toLocaleString()+' cards</span>'+meter+'<button data-page="-1" '+(!page?'disabled':'')+
      '>Previous</button> '+(page+1)+' / '+pages+' <button data-page="1" '+(page+1>=pages?'disabled':'')+'>Next</button>';
    // Copies and the star sit under the card face, never over its printed cost or power. A card not owned is dimmed.
    $('#binder').innerHTML=cards.slice(page*36,(page+1)*36).map(c=>'<article class="'+(c.held||crew.count(c.number)?'':'missing')+'"><button data-inspect="'+c.number+'">'+thumb(c.number)+
      '<b>'+name(c.number)+'</b><small>'+decks.colors(c)+c.number+' · '+esc(c.rarity)+
      (c.held?' · Collection only':crew.count(c.number)?'<span class="copies">×'+crew.count(c.number)+'</span>':'')+'</small></button>'+star(c.number)+'</article>').join('')||
      '<p class="empty">No cards here yet. Reset the filters or star a card to find it here.</p>';
  }
  // Match history and Records are two views of the same matches.
  const finished=(all=false)=>harbor.profile?harbor.matches(all):read('matches',[]);
  const journal=()=>'<div class="crewTabs">'+[['history','Matches'],['records','Records']].map(([id,label])=>
    '<a href="#'+id+'"'+(route===id?' aria-current="page"':'')+'>'+label+'</a>').join('')+'</div>';
  // The matches behind one figure of Records, while Match history shows only those: label is safe in the page.
  let behind=/** @type {{label:string,tokens:Set<string>}|null} */(null);
  function standings(){
    const lost=harbor.profile?harbor.profile.results.filter(r=>r.unlisted&&r.mode!=='guided').length:0;
    tallies.page({matches:finished(true),name,tabs:journal(),
      note:(harbor.profile?'Every finished match this Mac keeps for your captain':'The newest 100 finished matches, as this browser keeps them')+
        ', without lessons and without practice matches where a move was taken back. Choose a figure or a row to see its matches.'+
        (lost?' '+lost.toLocaleString()+(lost===1?' older result was':' older results were')+' kept without an opponent and cannot be counted.':''),
      open:(label,tokens)=>{behind={label,tokens:new Set(tokens)};location.hash='history';}});
  }
  function logbook(){
    const entries=behind?finished(true).filter(r=>behind.tokens.has(r.token)):finished();
    const wins=entries.filter(r=>r.result.winner===(r.seat||1)).length;
    const title=heading('Match history',journal()+'<button data-open-report>Open a report</button>');
    const sample=!behind&&!catalog.guest;
    if(sample&&!entries.length){
      $('#pageBody').innerHTML=title+study.invite(true);
      return;
    }
    $('#pageBody').innerHTML=title+
      (behind?'<div class="behind"><a href="#records">‹ Records</a><strong>'+behind.label+'</strong><button type="button" data-everything>Show all matches</button></div>':'')+
      '<p class="subtle">Completed matches · '+wins+(wins===1?' win':' wins')+' in '+entries.length+(entries.length===1?' match':' matches')+'</p>'+
      (sample?study.invite(false):'')+
      (entries.length?entries.map(r=>'<article class="record">'+thumb(r.you)+'<div><small>'+new Date(r.finished).toLocaleDateString()+
        ' · '+r.turn+' turns · '+(r.settings.level==='human'?'Multiplayer':esc(rivals.description(r.settings)||selection.modes[r.settings.mode]?.[0]|| ({draft:'Draft',pool:'Sealed'}[r.settings.mode]||'Solo')))+(r.takebacks?' · '+takenBack(r.takebacks):'')+'</small><h3>'+name(r.you)+' vs '+name(r.opponent)+'</h3></div>'+
        '<strong>'+(r.result.draw?'Draw':r.result.winner===(r.seat||1)?'Victory':'Defeat')+'</strong><button data-revisit="'+esc(r.token)+'">Match details</button></article>').join(''):
        '<div class="quiet">'+icon('time')+'<h2>No completed matches yet</h2><p>Finish a match to see the leaders, result and seed here.</p><button class="gold" data-solo>Play solo</button></div>');
    // The recordings are asked for apart: a match that has one gets its button when the answer is there.
    const page=$('#pageBody');
    watcher.kept().then(held=>{
      recorded=held;
      for(const button of /** @type {NodeListOf<HTMLElement>} */(page.querySelectorAll('[data-revisit]')))
        if(held.get(button.dataset.revisit))button.insertAdjacentHTML('beforebegin','<button data-watch="'+esc(button.dataset.revisit)+'">Watch</button>');
    }).catch(()=>{ /* no answer: the page lists the results alone */ });
  }
  let recorded=/** @type {Map<string,boolean>} */(new Map());
  // What a match's details say about watching it.
  const watching=r=>recorded.get(r.token)?'<button class="gold" data-watch="'+esc(r.token)+'">Watch the match</button>':
    recorded.has(r.token)?'<p>This match was recorded with older rules, so it cannot be watched.</p>':
    r.settings.level==='human'?'<p>A match between two people is not recorded.</p>':'';
  // The course and its short texts are two views of How to play. A guest has the texts alone.
  const manual=()=>heading('How to play',course.offered()?'<div class="crewTabs">'+[['course','Course'],['guide','Short texts']].map(([id,label])=>
    '<a href="#'+id+'"'+(route===id?' aria-current="page"':'')+'>'+label+'</a>').join('')+'</div>':'');
  function voyagePlan(){
    if(!course.offered()){location.replace('#guide');return;}
    $('#pageBody').innerHTML=manual();
    course.page();
  }
  // Opens a text of the course by its place, also from the page of texts itself.
  function openText(i){
    lesson=i;
    if(route==='guide')guide();else location.hash='guide';
  }
  function guide(){
    const [,art,headingText,text]=guides[Number(lesson)]||[];
    if(lesson!=='keys'&&course.offered())course.mark('text:'+catalog.course.texts[lesson]);
    $('#pageBody').innerHTML=manual()+'<div class="reader"><div>'+guides.map(([name],i)=>
      '<button data-lesson="'+i+'" aria-pressed="'+(i===lesson)+'">'+name+'</button>').join('')+
      '<button data-lesson="keys" class="forKeys" aria-pressed="'+(lesson==='keys')+'">Keys</button></div>'+
      (lesson==='keys'?'<section><div><small>At the table</small><h2>Keys</h2>'+shortcuts.help()+'</div></section></div>':
      '<section>'+full(art)+'<div><small>Lesson '+(lesson+1)+' of '+guides.length+'</small><h2>'+headingText+'</h2><p>'+text+'</p>'+
      (lesson<guides.length-1?'<button class="gold" data-lesson="'+(lesson+1)+'">Next lesson</button>':course.offered()?'<a class="setSail" href="#course">Continue the course</a>':'<a href="#decks">Open my decks →</a>')+'</div></section></div>');
  }
  function settings(){
    const pref=defaults();
    const group=(key,title,values,active)=>'<fieldset><legend>'+title+'</legend><div>'+
      Object.entries(values).map(([value,label])=>'<label><input type="radio" name="'+key+'" value="'+value+'" '+
        (value===active?'checked':'')+'><span>'+label+'</span></label>').join('')+'</div></fieldset>';
    $('#pageBody').innerHTML=heading('Settings','<div class="crewTabs"><a href="#health">Maintenance</a><a href="#style">Customize</a><a href="#audio">'+icon('music')+' Audio</a></div>')+'<form class="preferences">'+
      '<section class="looks"><h2>'+icon('gear')+'Appearance<a class="arenaSettingsLink" href="#arenas">'+icon('rose')+' Arenas</a></h2>'+
      group('view','Table view',{night:'Night sea',arena:'3D arena',flat:'Flat'},islands.selected())+
      group('motion','Card movement',{cinematic:'Cinematic',quick:'Quick',off:'Off'},document.body.dataset.motion)+
      group('water','Ocean',{moving:'Animated',still:'Still'},document.body.classList.contains('calm')?'still':'moving')+
      '<p>Reduced motion on this device pauses both effects.</p></section>'+
      '<section><h2>'+icon('sail')+'New match defaults</h2>'+
      group('first','First turn',{you:'You',ai:'Computer',roll:'Roll for choice'},pref.first)+
      group('level','AI',{fast:'Fast',full:'Full search',...rivals.learned('')},pref.level==='admiral'&&!catalog.admiral?'full':pref.level)+
      '<label class="toggle coachDefault"><input type="checkbox" name="coach" '+(liveCoach.enabled()?'checked':'')+'> Live coach in Bot Match and practice</label>'+
      '<p>Change these for an individual match in Play solo.</p></section>'+
      '<p role="status" id="prefNote">Changes are stored in this browser.</p><button type="button" data-report>Report a problem</button></form>';
    $('.preferences').onchange=e=>{
      const values=new FormData(e.currentTarget);
      const style={...chosenPrefs,motion:values.get('motion'),still:values.get('water')==='still',view:values.get('view')};
      liveCoach.enable(values.has('coach'));
      applyPrefs(style);
      $('#prefNote').textContent=write('preferences',style)&&write('defaults',{first:values.get('first'),level:values.get('level')})?
        'Saved in this browser.':'Storage unavailable. Appearance applies to this visit.';
    };
  }
  async function navigate(){
    const hash=location.hash.slice(1);
    const id=Object.hasOwn(screens,hash)?hash:'home';
    // Watching one of them comes back to the same matches; any other page lets them go.
    if(!['history','watch'].includes(id))behind=null;
    enter(id);
    if(id==='duel'){
      await harbor.boot(await decks.load());
      if(route===id)return lobby.resume();
      return;
    }
    if(id==='watch'){
      await harbor.boot(await decks.load());
      if(route===id)await watcher.enter();
      return;
    }
    if(id==='table'){
      if(!busy){
        const data=await decks.load();
        await harbor.boot(data);
        course.init(data);
        if(route!==id)return;
        if(trial.early()&&!harbor.solo&&!match){location.replace('#home');return;}
        if(data.guest){location.hash='lobby';return;}
        await update({op:'state',expected:harbor.profile?harbor.solo?.token:read('current',null)?.token});
      }
      return;
    }
    app.innerHTML='<div class="quiet">Loading Grandline…</div>';
    try{
      catalog=await decks.load();
      rivals.offer(catalog);
      await harbor.boot(catalog);
      if(route!==id) return;
      crew.init(catalog);
      course.init(catalog);
      trial.init(catalog);
      shop.init(catalog);
      if(trial.early()&&!trial.screens.has(id)){location.replace('#home');return;}
      // Every other screen shows what a captain has, so a new visitor gets one here; over the limit the screens stay as for a guest.
      if(trial.early()&&!harbor.profile&&!['home','guide','settings','audio'].includes(id)){
        try{await trial.aboard();}catch{}
        if(route!==id)return;
      }
      if(id==='packs'){location.replace('#store');return;}
      if(id==='orders'){shop.show('orders');location.replace('#store');return;}
      if(id==='home') return home();
      if(id==='arenas')return islands.catalog(app,catalog.guest);
      if(id==='cup'||id==='training'){
        if(catalog.guest){location.replace('#lobby');return;}
        if(id==='training')return await training.page(app,catalog,finished());
        return await harborCup.page(app,catalog);
      }
      if(id==='play'||(id==='lobby'&&!lobby.active()))return await selection.render(catalog,id==='lobby');
      if((id==='events'||id==='pool')&&catalog.guest){location.hash='lobby';return;}
      if(id==='events')return draftRun.render(catalog);
      const frame=()=>{app.innerHTML=mast()+'<main id="pageBody"></main>';};
      if(id==='pool')return poolRun.render(catalog,frame);
      frame();
      if(['profile','style'].includes(id)) return crew.page(id);
      if(id==='crossing') return crossing.page();
      if(id==='practice') return crossing.practice();
      if(id==='store') return shop.page();
      if(id==='opening') return shop.opening();
      if(id==='voyage')return voyage.page();
      if(id==='health')return maintenance.page(catalog);
      if(id==='audio')return audioDeck.screen();
      if(id==='lobby'||id==='friends')return lobby.open(catalog);
      ({decks:deckPage,collection,history:logbook,records:standings,settings,guide,course:voyagePlan})[id]();
    }catch(e){
      if(route===id) app.innerHTML='<div class="quiet"><p>'+esc(e.message)+'</p><button data-retry>Try again</button></div>';
    }
  }
  function action(e){
    const b=e.target.closest('button');
    if(!b || !catalog) return;
    const d=b.dataset;
    if(d.solo!==undefined) matchMenu();
    if(d.everything!==undefined){behind=null;logbook();}
    if(d.retry!==undefined) navigate();
    if(d.lesson!==undefined){lesson=d.lesson==='keys'?d.lesson:+d.lesson;guide();}
    if(d.step){index=(index+ +d.step+spotlight.length)%spotlight.length;carousel();}
    if(d.page){filters.page+=+d.page;results();scrollTo(0,0);}
    if(d.set!==undefined&&route==='collection'){Object.assign(filters,{set:d.set,page:0});collection();scrollTo(0,0);}
    if(d.finish){
      b.disabled=true;
      harbor.change('claim',{claim:'set:'+d.finish}).then(({paid})=>{
        if(route!=='collection'||filters.set!==d.finish)return;
        collection();
        const status=$('#setStatus');
        if(status){
          status.classList.add('rewardPaid');
          status.textContent=d.finish+' complete · +'+berries(paid);
          audioDeck.cue('pack');
        }
      })
        .catch(error=>{const s=$('#setStatus');if(s)s.textContent=error.message;b.disabled=false;});
    }
    if(d.inspect) inspectCard(d.inspect);
    if(d.poster){
      b.disabled=true;
      shop.usePoster(d.poster).then(used=>{if(used&&dialog.open)inspectCard(d.poster);else b.disabled=false;})
        .catch(error=>{b.disabled=false;b.insertAdjacentText('afterend',' '+error.message);});
    }
    if(d.star){
      if(favorites.has(d.star)) favorites.delete(d.star); else favorites.add(d.star);
      write('favorites',[...favorites]);
      b.setAttribute('aria-pressed',favorites.has(d.star));
      if(route==='collection') results();
    }
    if(d.found) decks.open('blank',d.found);
    if(d.build!==undefined) decks.open(d.build || null);
    if(d.drop){
      if(b.dataset.busy)return;
      b.dataset.busy='1';
      decks.remove(d.drop,d.version?Number(d.version):undefined).then(outcome=>{
        delete b.dataset.busy;
        const status=$('#deckStatus');
        if(outcome.ok) $('#pageBody [data-build="blank"]')?.focus();
        else if(outcome.message&&!outcome.noticed&&status){status.hidden=false;status.textContent=outcome.message;}
      });
    }
    if(d.use){
      const saved=decks.specs().find(item=>item.id===d.use);
      matchMenu(saved || {deck:d.use});
    }
    if(d.revisit){
      const r=finished(true).find(item=>item.token===d.revisit);
      if(harbor.profile||r?.settings.level==='human' || ['draft','pool'].includes(r?.settings.mode)){
        show('<h2 id="title">Match result</h2><p>'+name(r.you)+' vs '+name(r.opponent)+' · '+r.turn+' turns · '+esc(resultWords(r.result,r.seat||1,'the opponent'))+(r.takebacks?' · '+takenBack(r.takebacks):'')+'</p>'+watching(r));
        return;
      }
      if(r) show('<h2 id="title">'+name(r.you)+' vs '+name(r.opponent)+'</h2><p>Seed '+r.settings.seed+' · '+r.turn+' turns · '+esc(resultWords(r.result,r.seat||1,'the opponent'))+(r.takebacks?' · '+takenBack(r.takebacks):'')+'</p>'+
        watching(r)+'<p>Replay the same decks and shuffle in practice. Starting replaces any current match.</p><button '+(recorded.get(r.token)?'':'class="gold" ')+'id="replayMatch">Replay setup</button>');
      if(r) $('#replayMatch').onclick=()=>start({op:'new',...r.settings,mode:'bot'});
    }
  }
  function init(){
    window.addEventListener('hashchange',navigate);
    app.addEventListener('click',action);
    dialog.addEventListener('click',action);
    navigate();
  }
  return {init,start,read:openText,reread:voyagePlan,record:state=>{const lost=lapse(state);record(state);return lost;},lapse,resumes,terms,defaults,lastPull,refreshDecks:()=>{if(route==='decks') deckPage();}};
})();
window.hub=hub;
