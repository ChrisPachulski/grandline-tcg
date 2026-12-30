'use strict';
const $ = selector => document.querySelector(selector);
const dialog = $('dialog');
const icon = id => '<svg aria-hidden="true"><use href="#'+id+'"/></svg>';
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
}[c]));
// A failed read must never turn into permission to replace the only copy of a save.
const localRecords=(()=>{
  function decode(key,raw){
    const value=JSON.parse(raw);
    const list=['grandline.decks.v1','grandline.matches','grandline.favorites'].includes(key);
    if(value===null&&key==='grandline.current')return null;
    if(!value||typeof value!=='object'||Array.isArray(value)!==list)throw Error('Unexpected save format');
    if(key.startsWith('grandline.draft.')&&(!Array.isArray(value.picks)||!value.results||!Array.isArray(value.chosen)))
      throw Error('Incomplete draft');
    if(key.startsWith('grandline.pool.')&&(!Number.isInteger(value.seed)||!Number.isInteger(value.opened)||!value.results||!Array.isArray(value.chosen)))
      throw Error('Incomplete Sealed run');
    return value;
  }
  function read(key,fallback){
    try{
      const raw=localStorage.getItem(key);
      return raw===null?fallback:decode(key,raw);
    }catch{return fallback;}
  }
  function write(key,value){
    const next=JSON.stringify(value);
    const previous=localStorage.getItem(key);
    if(previous!==null){
      try{decode(key,previous);}
      catch{
        // Keep every damaged generation. If storage is full, leave the original in place.
        const prefix=key+'.unreadable.';
        let i=1;
        while(localStorage.getItem(prefix+i)!==null&&localStorage.getItem(prefix+i)!==previous)i++;
        localStorage.setItem(prefix+i,previous);
        if(localStorage.getItem(prefix+i)!==previous)throw Error('Backup failed');
        const notice=$('#notice');
        notice.textContent='An unreadable save was backed up on this device.';
        notice.hidden=false;
        setTimeout(()=>{if(notice.textContent==='An unreadable save was backed up on this device.')notice.hidden=true;},6000);
      }
    }
    if(localStorage.getItem(key)!==previous)throw Error('Save changed in another window');
    localStorage.setItem(key,next);
  }
  // A key that will not parse, or one whose damaged copy was set aside, is damaged until the player decides.
  function inspect(key){
    let raw;
    try{raw=localStorage.getItem(key);}catch{return {damaged:true};}
    const aside=Object.keys(localStorage).some(k=>k.startsWith(key+'.unreadable.'));
    if(raw===null)return {damaged:aside,value:undefined};
    try{return {damaged:aside,value:decode(key,raw)};}catch{return {damaged:true};}
  }
  const broken=key=>{
    try{const raw=localStorage.getItem(key);if(raw!==null)decode(key,raw);return false;}catch{return true;}
  };
  return {read,write,inspect,broken};
})();
let match, busy = false, idle = Promise.resolve();
const info = c => match.cards[c.number] || (c.number==='DON' ? {name:'DON!!',category:'DON!!'} : null);
const image = c => '<img draggable="false" src="/'+(crossing.engraved(c.number)&&cardsOf(match.view.you).some(x=>x.id===c.id)?'gold':'art')+'/'+c.number+'" alt="'+esc(info(c).name)+'">';
const title = c => esc(info(c).name);
const field = s => [s.leader, ...s.character_area, ...s.stage_area];
const cardsOf = s => [...field(s), ...(s.hand || []), ...s.trash, ...s.resolving, ...s.life];
function lookup(id) {
  if(id==null)return undefined;
  const {view,ask} = match;
  return [...cardsOf(view.you), ...cardsOf(view.opponent), ...(ask.options||[]), ...(ask.cards||[]),
    ...(ask.effects||[]).map(e=>e.card), ask.source, ask.target, ask.card, ...(match.looked||[])].find(c => c?.id === id && c.number);
}

// The computer's turn arrives one decision at a time, so each of its actions is drawn on the board it happened on.
const computerTurn = () => match?.ask.kind==='waiting' && !match.view.result && !match.players &&
  (!window.hub || location.hash==='#table');

// The learned player can take a second over one decision: its table says so, and stays open to look around meanwhile.
const admirals = () => match?.settings?.level==='admiral' && !match.players;
let pondering = false;
// The computer's step being asked for: a concession does not wait for its answer.
let awaited = null;
// How often in a row a step came too late.
let caughtUp = 0;
// While the table is busy only Concede can still be pressed.
function hold(on){
  $('#game').inert=on;
  for(const button of /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('nav button')))button.inert=on&&button.id!=='concede';
}

async function update(data, origin) {
  // A rehearsal has its own engine and token. No replay action can enter the live request, save or reward paths.
  if (match?.practice || match?.replay || location.hash==='#watch'){
    if (match?.practice && data.op==='move')return study.play(data,origin);
    return;
  }
  if(location.hash==='#duel' && data.op==='move'){
    gifts.chosen(data);
    tucked.chosen(data);
    shortcuts.chosen(data);
    return lobby.move(data.answer??data.choice,origin);
  }
  // A new match waits for a computer step still in flight instead of being dropped.
  if (busy && data.op==='new') await idle;
  if (busy) return;
  if(data.op==='move')trial.noted(match?.ask.choices?.find(c=>c.n===data.choice));
  gifts.chosen(data);
  tucked.chosen(data);
  shortcuts.chosen(data);
  busy = true;
  let release;
  idle = new Promise(resolve=>{release=resolve;});
  const advance = data.op==='advance';
  // An inspected card stays open while the computer plays.
  if(!advance) dialog.close();
  const notice = $('#notice');
  const previous=match;
  const positions=window.motion?.snapshot();
  const pending=advance?0:setTimeout(()=>{notice.hidden=false;},420);
  if(!advance) notice.textContent = data.op === 'move' ? 'Resolving moves…' : data.op === 'concede' ? 'Ending the match…' : data.op === 'takeback' ? 'Taking your move back…' : 'Dealing cards…';
  pondering = advance && admirals();
  hold(!pondering);
  const step = advance ? new AbortController() : null;
  awaited = step;
  let next=false, behind=false;
  try {
    const response = await fetch('/table', {method:'POST', headers:{'Content-Type':'application/json'}, signal:step?.signal,
      body:JSON.stringify({...data, profileDevice:harbor.device,token:match?.token, decision:match?.ask.decision})});
    const result = await response.json();
    pondering = false;
    hold(true);
    if (!response.ok) throw Error(result.error);
    if(data.expected && data.expected!==result.token){
      clearTimeout(pending);
      notice.hidden=false;
      notice.innerHTML=(esc(window.hub?.lapse(result))||'This session ended or the table changed.')+' <button id="reload">Open current table</button>';
      $('#reload').onclick=()=>update({op:'state'});
      return;
    }
    clearTimeout(pending);
    notice.hidden=true;
    if (previous && (data.op==='move' || advance)) await window.motion?.combat(result.events || [],result.cards);
    if(harbor.device&&result.view.result)await harbor.refresh();
    match = result;
    const lost=window.hub?.record(match);
    // A new match opens with its two Leaders, and the deal is heard after them. Reopening the table never asks for a new one.
    const opens=data.op==='new';
    if(!opens)window.audioDeck?.events(match);
    if(window.hub && location.hash!=='#table') return;
    render();
    if(opens){
      await window.effects?.faceoff();
      window.audioDeck?.events(match);
    }
    if(previous && (advance || data.op==='move'))duelFX.resolve(match.events);
    // An earlier question is simply there, like a step back in a replay.
    if(data.op!=='takeback')await window.motion?.settle(positions,previous,origin);
    notice.hidden = !result.saveWarning && !lost;
    if(lost)notice.textContent=lost;
    if(result.saveWarning)notice.textContent=result.saveWarning==='incompatible'
      ?'The saved game could not be replayed. A backup was kept.':'Could not save this turn. Keep this window open.';
    next=computerTurn();
  } catch (error) {
    if(step?.signal.aborted) return;
    // A page reloaded during the computer's turn can ask for a step the page before it already got. It reads the table and goes on.
    behind=advance && /changed in another tab/.test(error.message) && caughtUp++<3;
    if(behind) return;
    notice.hidden=false;
    if(advance && admirals())for(const place of ['.actions h2','#status'])
      if($(place))$(place).textContent=$(place).textContent.replace(heading(match.ask),prompts.waiting);
    notice.innerHTML = esc(error.message)+' <button id="reload">Refresh table</button>';
    $('#reload').onclick = () => update({op:'state'});
  } finally {
    clearTimeout(pending);
    busy = pondering = false;
    hold(false);
    release();
    if(behind)queueMicrotask(()=>update({op:'state'}));
  }
  if(advance)caughtUp=0;
  if(!next) return;
  // Leaving the table, or another command replacing this state, ends this loop. Reopening the table restarts it.
  const shown=match;
  await window.motion?.pause(380);
  if(match===shown && !busy && computerTurn()) return update({op:'advance'});
}

// Giving up a solo match, whoever is deciding. The server ends it; the page only asks.
async function concede(){
  const {token}=match;
  const cost=match.binding?' It counts as a loss for your '+(match.settings.mode.endsWith('_ranked')?'rank.':'run.'):'';
  if(!await question('Concede this match? '+(rivals.profile(match.settings)?.name||'The computer')+' will win.'+cost,'Concede'))return;
  const open=()=>location.hash==='#table'&&match?.token===token&&!match.view.result;
  // The match can have ended, or another begun, behind the question.
  if(!open())return;
  awaited?.abort();
  while(busy)await idle;
  if(open())await update({op:'concede'});
}

// Back to the question the player answered last. The server plays the match again up to it; the page only asks, the first time in a match.
async function takeBack(){
  const {token,takeback,takebacks}=match;
  const open=()=>location.hash==='#table'&&match?.token===token&&!busy;
  if(!takeback||!open())return;
  if(!takebacks&&!await question(trial.on()?'Take back your last move? This becomes a practice match and earns no rival star.':'Take back your last move? It shows you nothing new, but you can act on what you have seen since. So this becomes a practice match: it pays no '+
    (harbor.profile?'Berries or XP':'XP or pack')+', earns no rival star and counts toward no bounty or achievement.','Take back'))return;
  if(open())await update({op:'takeback'});
}

// The name each seat goes by everywhere on the table. The battle log is written with the same one (gui.py, rooms.py).
function playerName(you){
  if(!match.players)return you?'You':rivals.profile(match.settings)?.name||'Computer';
  const {seat}=match.view, [own,other]=[seat,3-seat].map(n=>match.players[n-1].name);
  // "You" is what the log calls this player, so a friend by that name is the opponent.
  if(own===other||other.toLowerCase()==='you')return you?'You':'Opponent';
  return you?own:other;
}
const playerLabel=you=>esc(playerName(you));

function portrait(side) {
  const you = side === 'you', c = match.view[side].leader;
  return '<div class="captain '+side+'"><span class="avatar">'+image(c)+'</span><div><small>'+
    playerLabel(you)+' &nbsp; / &nbsp; '+esc(info(c).set || c.number.split('-')[0])+
    '</small><strong>'+title(c)+'</strong></div></div>';
}

// The engine's current keywords, granted ones included. A keyword with no icon keeps its first letters.
const keywordIcons={Blocker:'blocker',Rush:'rush','Double Attack':'double',Banish:'banish',Unblockable:'unblockable'};
const keywordTags=c=>c.keywords?.length?'<b class="keywords">'+c.keywords.map(word=>{
  // Rush: Character attacks Characters only, so it keeps a letter beside the Rush mark.
  const partial=word==='Rush: Character', mark=keywordIcons[partial?'Rush':word];
  return '<i role="img" title="'+esc(word)+'" aria-label="'+esc(word)+'">'+(mark?icon('kw-'+mark):esc(word.slice(0,7)))+(partial?'C':'')+'</i>';
}).join('')+'</b>':'';

// On the test two alike cards on one side are the first and the second of them, by the order they came.
const copyOf=c=>{const row=[match.view.you,match.view.opponent].map(field).find(cards=>cards.some(x=>x.id===c.id))||[];return row.filter(x=>x.number===c.number).map(x=>x.id).sort((a,b)=>a-b).indexOf(c.id)+1||'';};
function card(c, zone='') {
  const {ask,view} = match;
  // DON!! comes to a card from the stack, so being able to receive it is no move of the card's own. A lesson offers only
  // the move it asks for, so there the card that is to receive it is marked too.
  const active = ask.choices?.some(m => m.do !== 'give_don' && !idleGift(m) && (m.card === c.id || m.cards?.includes(c.id)));
  const receives = !active && !!ask.lesson && ask.choices?.some(m => m.card === c.id);
  const battle = view.battle;
  const state = c.id === battle?.attacker ? 'attacking' : c.id === battle?.target ? 'defending' : '';
  // Two printings can share the name on a button, so compare the displayed names.
  // On the test only two of the same card on one side of the table need telling apart: in a hand they are alike.
  const duplicate = view.turn && (trial.on()?[view.you,view.opponent].some(s=>{const row=field(s);return row.some(x=>x.id===c.id) && row.some(x=>x.id!==c.id && x.number===c.number);}):
    [...field(view.you),...field(view.opponent),...view.you.hand].some(other=>other.id!==c.id && info(other)?.name===info(c)?.name));
  let badges = view.turn && zone !== 'source' ? '<b class="identity'+(duplicate?'':' uniqueCopy')+'">'+(trial.on()?copyOf(c):'#'+c.id)+'</b>' : '';
  const printed = info(c);
  if (c.power != null) {
    const shift = printed?.power == null ? 0 : c.power-printed.power;
    badges += '<b class="power'+(shift>0?' raised':shift<0?' lowered':'')+'">'+c.power+'</b>';
  }
  // Only a card on the board has a rested state; its live cost differs from a hand card's price to play.
  if (c.rested != null && c.cost != null && printed?.cost != null && c.cost !== printed.cost)
    badges += '<b class="cost" title="Cost '+c.cost+', printed '+printed.cost+'">'+c.cost+'</b>';
  badges += keywordTags(c);
  if (c.rested) badges += '<b class="rest">Rested</b>';
  if (c.don?.length) badges += '<i class="underlay"></i><b class="given">+'+c.don.length+' DON!!</b>';
  return '<button data-card="'+c.id+'" class="card '+zone+' '+state+(active?' legal':receives?' legal receives':'')+
    '" aria-label="Inspect '+title(c)+' #'+c.id+(c.keywords||[]).map(k=>', '+esc(k)).join('')+'">'+image(c)+badges+'</button>';
}

// What a listed answer says on its button. The number alone, or "Do not use", would leave out what it does; the label
// itself is part of a saved decision, so the words are put together here.
const some=(n,thing)=>(n||'no')+' '+thing+(n===1||thing.endsWith('!!')?'':'s');
const counts={
  don_give:['DON!! to give',n=>'Give '+some(n,'DON!!')], don_add:['DON!! to add',n=>'Add '+some(n,'DON!!')],
  don_return:['DON!! to return',n=>'Return '+some(n,'DON!!')], draw:['Cards to draw',n=>'Draw '+some(n,'card')],
  mill:['Cards to trash',n=>'Trash '+some(n,'card')+' from the deck'], to_life:['Cards to Life',n=>'Add '+some(n,'card')+' to Life'],
  look:['Cards to look at',n=>'Look at '+some(n,'card')], reveal:['Cards to reveal',n=>'Reveal '+some(n,'card')],
  cost:['Cost to name',n=>'Cost '+n], life:['Life cards to take',n=>'Take '+some(n,'Life card')],
  life_trash:['Life to trash',n=>'Trash '+some(n,'Life card')]
};
// Life cards go to a hand or to the Trash with the same purpose; the printed line says which.
const counted=ask=>counts[ask.purpose==='life'&&/trash (up to )?\d+ cards? from the top of [^.]*Life/i.test(ask.text||'')?'life_trash':ask.purpose];
function said(m,ask=match.ask){
  if(m.do==='pick_number' && m.value!=null)return counted(ask)?.[1](m.value)||'Choose '+m.value;
  // Between two people every Life card is shown to its owner, so a card with no Trigger to use has one answer.
  return m.do==='skip_trigger'?(ask.ability?'Do not use: add it to your hand':'Add it to your hand'):m.label;
}

// A counter for a card that is not under attack is legal but changes nothing in this battle. The engine names both cards.
const astray=m=>m.do==='counter' && match.ask.kind==='counter' && match.ask.target!=null && m.target!=null && m.target!==match.ask.target;
// An ability that only gives rested DON!! does nothing while none is rested. The rules allow it, so it stays in the list and says so.
const idleGift=m=>!match.ask.lesson && m.do==='activate_effect' && !match.view.you.don_rested && /^(\[[^\]]+\][ /]*)+Give [^.:]*rested DON!! cards?[^.:]*\.?$/.test((m.text||'').trim());
const noHelp=m=>astray(m)?'Does not help in this battle':idleGift(m)?'No rested DON!! to give yet':'';
// Counters for the card under attack first, then those that name no card yet, then the rest.
const ranked=moves=>match.ask.kind==='counter'?[...moves].sort((a,b)=>{
  const place=m=>m.target===match.ask.target?0:astray(m)?2:1;
  return place(a)-place(b);
}):[...moves];

// The number of a copy, where another copy on the same side of the table makes it worth reading.
const tag=c=>!trial.on() || [match.view.you,match.view.opponent].some(s=>{const row=field(s);return row.some(x=>x.id===c.id) && row.some(x=>x.id!==c.id && x.number===c.number);})?(trial.on()?' '+copyOf(c):' #'+c.id):'';
function move(m, label, style='') {
  if(m.do==='counter' && match.ask.kind==='counter' && m.target!=null)style+=astray(m)?' astray':' helps';
  // Short labels on small screens keep the target and copy IDs visible.
  // The inspection dialog always retains the full description.
  const short = {
    play_card: 'Play · '+m.cost+' DON!!',
    activate_effect: 'Activate',
    give_don: '+1 DON!!',
    attack: 'Attack',
    block: 'Block',
    counter: m.counter ? '+'+m.counter : 'Counter'
  }[m.do];
  if (short && m.card && lookup(m.card) && info(lookup(m.card))) {
    const c=lookup(m.card);
    const target=m.target && lookup(m.target);
    // What the ability does: the printed line without the tags before it, which the dialog keeps.
    const ability=m.do==='activate_effect' && m.text ? '<span class="ability">'+esc(m.text.replace(/^(\[[^\]]+\][ /]*)+/,''))+'</span>' : '';
    // On the test every counter that helps is for the card under attack, which the line above already names.
    const line=trial.on() && m.do==='counter' && match.ask.kind==='counter' && !astray(m) ? '' : target && info(target) ? ' <span class="aimed">→ '+title(target)+tag(target)+'</span>' : '';
    const aside=noHelp(m);
    label = '<span class="long">'+esc(said(m))+(aside?' · '+aside:'')+'</span><span class="short">'+image(c)+
      '<span><strong>'+short+'</strong><br>'+title(c)+tag(c)+line+ability+(aside?'<span class="noHelp">'+aside+'</span>':'')+'</span></span>';
  }
  const refs = [m.card,m.target,...(m.cards||[])].filter(Boolean).join(' ');
  return '<button data-refs="'+refs+'" class="move '+style+'" data-move="'+m.n+'" data-action="'+m.do+'">'+
    (label || esc(said(m)))+'</button>';
}

function opening() {
  const {ask,view} = match;
  const hand = ask.kind === 'mulligan';
  const first = view.first_seat === view.seat;
  const rival=rivals.profile(match.settings);
  return '<section class="opening"><div class="duel">'+portrait('you')+
    '<i>VS</i>'+portrait('opponent')+'</div><div class="intro"><h1>'+
    (hand?'Opening hand':'Turn order')+'</h1><p>'+
    (ask.lesson?lessonHint(ask):hand?(first?'You go first.':playerLabel(false)+' goes first.')+'<span class="extra"> Keep these cards or redraw all five once.</span>':
    'You won the roll. Choose who takes the first turn.')+'</p></div>'+
    (hand?'<div class="fan">'+view.you.hand.map(c=>card(c)).join('')+'</div>':'')+
    '<div class="'+(match.replay?'watchPlace':'openingActions')+'">'+ask.choices.map((m,i)=> move(m,
      hand ? (m.do==='redraw_hand'?icon('again')+'Redraw hand':icon('check')+'Keep hand') : esc(m.label),i?'':'gold')).join('')+
    '</div>'+(rival?'<p class="rivalLine"><b>'+rivals.description(match.settings)+'</b> “'+rival.line+'”'+(trial.theme()?'<span class="extra"> '+trial.theme()+'</span>':'')+'</p>':hand?'<p class="hint">Select a card to inspect it</p>':'')+'</section>';
}

function side(key) {
  const s = match.view[key], leader = s.leader;
  const drawn=(c,zone='')=>{
    const html=chooser.seat(c,card(c,zone));
    return key==='you'?gifts.seat(c,html):html;
  };
  const slots = s.character_area.map(c=>drawn(c)).join('') +
    '<div class="slot"></div>'.repeat(Math.max(0,5-s.character_area.length));
  const active=!match.view.result && match.view.active_seat===(key==='you'?match.view.seat:3-match.view.seat);
  const capacity=Math.max(s.life_count,info(leader)?.life||0);
  // The hand emblem uses only the public count and the captain's selected sleeve.
  const held=document.body.dataset.arena&&s.hand_count?'<i class="stackHand" aria-hidden="true">'+
    Array.from({length:Math.min(s.hand_count,3)},()=>'<i class="cardBack">'+icon(crew.back())+'</i>').join('')+'</i>':'';
  // Cards this seat saw go into the rival's hand and that are certainly still there: the server keeps that list.
  const known=key==='opponent'?match.seen_hand||[]:[];
  const count='Hand <b>'+s.hand_count+'</b>'+held;
  const hand=known.length?'<button type="button" class="held knows" data-seen aria-label="Hand '+s.hand_count+', '+known.length+
    ' seen. Show the cards you have seen">'+count+'<i class="seenFan" aria-hidden="true">'+known.slice(-3).map(number=>
      '<i class="heapFace" data-face>'+image({number})+'</i>').join('')+'</i><small>'+known.length+' seen</small></button>':
    '<span class="held">'+count+'</span>';
  const track='<i class="lifeTrack" aria-hidden="true">'+Array.from({length:capacity},(_,i)=>
    '<i'+(i>=s.life_count?' class="spent"':s.life[i]?.face_up?' class="shown"':'')+'>'+icon('lamp')+'</i>').join('')+'</i>';
  // Top card first, as the engine lists them. A face-down Life card has no number here and never gets a picture.
  const shown=s.life.flatMap((c,i)=>c.face_up?['<i><button data-card="'+c.id+'" class="card lifeFace" aria-label="Inspect '+title(c)+
    ' #'+c.id+', face-up Life card '+(i+1)+' from the top">'+image(c)+'</button></i>']:[]).join('');
  return '<section class="side '+key+(active?' inTurn':'')+'"><div class="stats"><strong>'+
    playerLabel(key==='you')+'</strong><span class="life'+(!s.life_count?' empty':'')+'"><svg aria-hidden="true" style="width:1em;height:1em;fill:currentColor;align-self:center" viewBox="0 0 24 24"><path d="M12 21 3 12C-3 4 7 0 12 6C17 0 27 4 21 12Z"/></svg>'+track+' '+s.life_count+' Life</span>'+(shown?'<div class="lifeFaces">'+shown+'</div>':'')+
    hand+'<span class="deckHeap">'+
    (s.deck_count?'<i class="heapFace"><i class="cardBack">'+icon(crew.back())+'</i></i>':'')+'Deck <b>'+s.deck_count+'</b></span>'+
    '<button data-trash="'+key+'">'+(s.trash.length&&info(s.trash.at(-1))?'<i class="heapFace">'+image(s.trash.at(-1))+'</i>':'')+'Trash <b>'+s.trash.length+'</b></button></div>'+
    '<div class="board">'+drawn(leader,'leader')+slots+
    (s.stage_area.length?drawn(s.stage_area[0]):'<div class="slot stage">Stage</div>')+'</div>'+
    '<div class="resources">'+(key==='you' && match.ask.choices?.some(m=>m.do==='give_don')
      ? '<button id="don" aria-label="Attach DON!!" title="Drag to a Leader or Character" aria-pressed="false">DON!!</button>'
      : '<b>DON!!</b>')+'<strong>'+s.don_active+' active</strong><span>'+s.don_rested+
    ' rested</span><div class="pips">'+Array.from({length:10},(_,i)=>'<i class="'+
      (i<s.don_active?'ready':i<s.cost_area.length?'used':i<10-s.don_deck_count?'attached':'')+'"></i>').join('')+
    '</div><small>'+s.don_deck_count+' in reserve</small></div></section>';
}

const prompts = {waiting:'Waiting',main:'Main phase', block:'Block attack', counter:'Counter step', pick_cards:'Choose cards',
  order:'Choose order', top_or_bottom:'Arrange cards', pick_number:'Choose a number', pick_modes:'Choose an effect',
  yes_no:'Use effect?',trigger:'Life trigger'};
function lessonHint(ask){
  // A game of the course brings its own words for every step.
  const {course:told}=match;
  if(told?.say)return '<b class="lessonStep">Step '+told.step+' of '+told.steps+'</b> · '+esc(told.say);
  const instruction={
    keep_hand:'Keep these five cards. Your Leader starts with five Life.',
    redraw_hand:'Take a fresh opening hand. You may redraw only once.',
    play_card:'Spend active DON!! to play a card. Its cost is in the upper left.',
    give_don:'Attach a DON!! for 1000 more power during your turn.',
    activate_effect:'Activate this ability before ending your main phase.',
    attack:'Attack the highlighted target. Equal power favors the attacker.',
    block:'Rest a Blocker to redirect this attack.',
    no_block:'Let this attack through to the counter step.',
    counter:'Use a counter from your hand. Your defender needs more power than the attacker.',
    no_counter:'Stop countering to resolve the battle. A Leader hit at zero Life loses.',
    use_trigger:'Activate the Trigger from your Life card.',
    skip_trigger:'Keep this Life card in hand instead of using the Trigger.',
    end_turn:'Pass the turn. Your rested cards refresh at the start of your next turn.',
    pick_cards:'Choose the marked cards to resolve this effect.'
  };
  return 'Lesson '+ask.lesson+' · '+(instruction[ask.choices[0].do]||'Follow the marked action.');
}
// The protocol bounds the example list. Compose any remaining order/selection by ID.
function composeAnswer(ask){
  const split=ask.kind==='top_or_bottom', pick=ask.kind==='pick_cards';
  const items=ask.effects?.map(e=>({id:e.effect,label:e.text||e.ability}))||
    (ask.options||ask.cards).map(c=>({id:c.id,label:c.number?info(c)?.name||c.number:'Face-down card'}));
  const parts=split?['top','bottom']:[pick?'cards':'order'];
  let target=parts[0];
  const selected=new Map();
  show('<h2 id="title">'+(pick?'Choose cards':'Arrange cards or effects')+'</h2>'+
    '<p>'+(pick?amount(ask)+'.':'Choose in order, first to last.')+' Select again to remove.</p>'+
    (split?'<div id="answerSide"><button data-side="top">Top</button> <button data-side="bottom">Bottom</button></div>':'')+
    '<div id="answerItems">'+items.map(item=>'<button data-option="'+item.id+'"><b></b> '+esc(item.label)+' · #'+item.id+'</button>').join('')+
    '</div><p role="status" id="answerCount"></p><button id="clearAnswer">Reset</button> <button class="gold" id="confirmAnswer">Confirm</button>');
  const group=part=>[...selected].filter(([,side])=>part===side).map(([id])=>id);
  function paint(){
    for(const b of dialog.querySelectorAll('#answerSide button')){
      b.setAttribute('aria-pressed',b.dataset.side===target);
      b.disabled=ask.one_end_for_all&&selected.size>0&&b.dataset.side!==target;
    }
    for(const b of dialog.querySelectorAll('#answerItems button')){
      const id=Number(b.dataset.option),side=selected.get(id);
      b.setAttribute('aria-pressed',!!side);
      b.firstChild.textContent=side?(split?side+' ':'')+(group(side).indexOf(id)+1):'';
      b.disabled=pick&&!side&&selected.size>=ask.max;
    }
    $('#answerCount').textContent=selected.size+' of '+items.length+' selected';
    $('#confirmAnswer').disabled=pick?selected.size<ask.min:selected.size!==items.length;
  }
  for(const b of dialog.querySelectorAll('#answerSide button'))b.onclick=()=>{target=b.dataset.side;paint();};
  $('#answerItems').onclick=e=>{
    const b=e.target.closest('[data-option]');
    if(!b)return;
    const id=Number(b.dataset.option);
    if(!selected.delete(id))selected.set(id,target);
    paint();
  };
  $('#clearAnswer').onclick=()=>{selected.clear();paint();};
  $('#confirmAnswer').onclick=()=>{
    if(match.ask!==ask)return dialog.close();
    const answer={do:ask.kind};
    for(const part of parts)answer[part]=group(part);
    update({op:'move',answer});
  };
  paint();
}

const full=()=>match.view.you.character_area.length>=5;
// A sixth Character needs a place: this decision names the one that goes, whatever effect or card plays the new one.
const makesRoom=ask=>ask.kind==='pick_cards' && ask.purpose==='trash_for_sixth';
const heading=ask=>ask.kind==='waiting'&&admirals()?'Admiral is thinking…':makesRoom(ask)?'Trash one':ask.kind==='pick_number'&&counted(ask)?.[0]||prompts[ask.kind];
// What using a Trigger will cost while the Character area is full, read from the printed line.
function crowds(ask){
  if(ask.kind!=='trigger' || !full())return '';
  const card=info(ask.card), text=ask.text+(/activate this card/i.test(ask.text)?' '+(card?.effect||''):'');
  const own=/play this card/i.test(text);
  if(own?card?.category!=='character':!/\bplay (up to )?\d/i.test(text))return '';
  return ' <b class="crowd">Your Character area is full: to play '+(own?title(ask.card):'a Character')+' you must trash one of yours.</b>';
}
// "Choose 4" or "Choose 0–1", never broken over two lines.
const amount=ask=>'<span class="amount">Choose '+(ask.min===ask.max?ask.max:ask.min+'–'+ask.max)+'</span>';

// The sentence with the count: "Choose 0–1 to pay the cost."
const quota=ask=>ask.kind==='pick_cards' && !makesRoom(ask)?amount(ask)+(ask.paying_cost?' to pay the cost.':'.'):'';

// What the decision asks, above its choices in the side panel. The dock cuts a long text short, so it puts the count first.
function brief(ask,end=quota(ask)){
  if(makesRoom(ask))return 'Your Character area is full. Choose 1 Character to trash'+
    (ask.source?.number&&info(ask.source)?' to make room for '+title(ask.source):'')+'.';
  let text=esc(ask.text)+crowds(ask);
  if(ask.kind==='main') text=esc(study.reminder())||esc(firstTurn(ask))||'<span class="extra">Drag to play, attack or attach DON!!</span>';
  else if(trial.tip(ask))text='<b class="trialTip">'+esc(trial.tip(ask))+'</b>'+crowds(ask);
  if(end) text += ' '+end;
  if(ask.target?.number && info(ask.target)) text += ' Target: '+title(ask.target)+' #'+ask.target.id;
  return text;
}

function firstTurn(ask){
  return trial.tip(ask) || (match.view.turn<=2 && match.untouched && ask.kind==='main' && !ask.lesson &&
    ask.choices.every(m=>m.do!=='attack')?'First turn · No attacks yet.':'');
}

// The list the engine sends is cut at these lengths. Only then may an answer be put together that it does not hold.
const listCaps={order:24,pick_cards:256,top_or_bottom:256};
const cutShort=ask=>ask.choices?.length>=listCaps[ask.kind] && !ask.lesson;

// A second way to give the same answers: a Choose control on every card a decision offers, and a tray for cards that are not
// on the table. It sends the choice the engine listed for that card, or for the cards picked so far.
const chooser=(()=>{
  let decision='', picked=[], low=[], shut=false, met='';
  // The picks belong to one decision. Drawing the same one again keeps them.
  function current(){
    const now=match.token+' '+match.ask.decision;
    if(now!==decision){
      decision=now;picked=[];low=[];shut=false;
      // A guided game lays an order out as it marks it: only Confirm is left to press.
      if(fixed(match.ask)){
        const [c]=match.ask.choices;
        picked=[...c.order||c.top||[]];low=[...c.bottom||[]];
      }
    }
    return match.ask;
  }
  const fixed=ask=>!!ask.lesson && sorting(ask) && ask.choices?.length===1;
  const several=ask=>ask.kind==='pick_cards' && ask.max>1;
  const split=ask=>ask.kind==='top_or_bottom';
  const sorting=ask=>split(ask) || ask.kind==='order';
  const confirms=ask=>several(ask) || sorting(ask);
  // Every card the decision offers. Simultaneous effects are ordered by their own numbers, so each keeps its card in face.
  function offers(ask){
    if(ask.kind==='pick_cards')return ask.options;
    if(ask.kind==='order' && ask.effects)return ask.effects.map(e=>({...e.card,id:e.effect,face:e.card?.id,text:e.text||e.ability}));
    if(sorting(ask))return ask.cards||[];
    if(ask.kind==='yes_no' && ask.target)return [ask.target];
    if(ask.kind==='trigger' && ask.card)return [ask.card];
    return [];
  }
  const single=(ask,id)=>ask.choices.find(c=>ask.kind==='pick_cards'?c.cards.length===1&&c.cards[0]===id:['yes','use_trigger'].includes(c.do));
  // Whether this card can join the picks: a listed set holds them all, or the list was cut and there is room for one more.
  function open(ask,id,end){
    if(split(ask))return !ask.one_end_for_all || !(end==='bottom'?picked:low).some(i=>i!==id);
    if(sorting(ask))return true;
    return cutShort(ask)?picked.length<ask.max:ask.choices.some(c=>[...picked,id].every(i=>c.cards.includes(i)));
  }
  // The answer so far: a choice the engine listed, or put together by ID when it cut its list short. Null until it is whole.
  function answer(ask){
    const taken=picked.length+low.length;
    if(!taken || sorting(ask)&&taken<offers(ask).length)return null;
    const parts=split(ask)?{top:picked,bottom:low}:sorting(ask)?{order:picked}:{cards:picked};
    const listed=ask.choices.find(c=>Object.entries(parts).every(([part,ids])=>
      c[part].length===ids.length&&ids.every((id,i)=>sorting(ask)?c[part][i]===id:c[part].includes(id))));
    if(listed)return {choice:listed.n};
    if(ask.lesson || several(ask)&&(!cutShort(ask)||taken<ask.min||taken>ask.max))return null;
    return {answer:{do:ask.kind,...Object.fromEntries(Object.entries(parts).map(([part,ids])=>[part,[...ids]]))}};
  }
  const called=c=>c.number&&info(c)?.name||c.number||'face-down card';
  // The card as drawn, with its control beside it: a button cannot hold another button.
  function seat(c,html,zone=''){
    const ask=current(), offer=!sorting(ask)&&offers(ask).some(o=>o.id===c.id);
    return offer?'<span class="pick '+zone+'" data-pick="'+c.id+'">'+html+control(ask,c)+'</span>':html;
  }
  // Taking a Life card's Trigger uses it: that is not a pick among cards.
  function control(ask,c,name=esc(called(c))+' #'+c.id){
    const use=ask.kind==='trigger';
    return '<button type="button" class="choose" data-choose="'+c.id+'" aria-label="'+(use?'Use the Trigger of '+esc(called(c)):'Choose '+name)+
      '"><span>'+(use?'Use':'Choose')+'</span></button>';
  }
  // The engine lists the largest sets first, so a list it cut short has lost its empty set. Taking none is still allowed.
  const none=ask=>ask.kind==='pick_cards' && ask.min===0 && cutShort(ask) && !ask.choices.some(c=>!c.cards.length);
  // Answers that belong to no single card.
  const cardless=c=>c.cards?.length===0||['no','skip_trigger'].includes(c.do);
  // Whether the controls on the cards, in the tray and beside them can give this answer.
  function gives(ask,c){
    const offer=offers(ask), whole=ids=>ids?.length===offer.length&&offer.every(o=>ids.includes(o.id));
    if(!offer.length)return false;
    if(cardless(c))return true;
    if(split(ask))return whole([...c.top||[],...c.bottom||[]])&&!(ask.one_end_for_all&&c.top.length&&c.bottom.length);
    if(sorting(ask))return whole(c.order);
    return several(ask)?!!c.cards?.every(id=>offer.some(o=>o.id===id)):offer.some(o=>single(ask,o.id)===c);
  }
  function controls(ask){
    const pass=ask.choices.filter(cardless)
      .map(c=>'<button type="button" data-answer="'+c.n+'">'+(c.cards?'Choose none':esc(said(c,ask)))+'</button>').join('')+
      (none(ask)?'<button type="button" data-picks="none">Choose none</button>':'');
    return (confirms(ask)?'<span class="count" role="status"></span>':'')+pass+(sorting(ask)&&!fixed(ask)?'<button type="button" data-picks="reset">Reset</button>':'')+
      (confirms(ask)?'<button type="button" class="gold" data-picks="confirm">Confirm</button>':'');
  }
  // DON!! cards all look alike: what tells them apart is where they are.
  function place(c){
    for(const side of [match.view.you,match.view.opponent]){
      const own=side.cost_area.find(d=>d.id===c.id), holder=field(side).find(f=>f.don?.includes(c.id));
      if(own)return own.rested?'Rested':'Active';
      if(holder)return 'Given to '+title(holder);
    }
    return '';
  }
  // A card in the tray. One this seat may not see has no number: it is a sleeve, named by its place in the row.
  function laid(ask,c,i){
    const seen=c.number && info(c), id=c.face||c.id;
    const end=ask.purpose==='life_top_or_bottom'?(i?'Bottom':'Top')+' Life card':'';
    const name=seen?title(c)+' #'+id:end||'face-down card '+(i+1);
    const face=seen?card({id,number:c.number},'laid'):
      '<span class="card laid sleeved" role="img" aria-label="Face-down card '+(i+1)+'"><span class="cardBack">'+icon(crew.back())+'</span></span>';
    const note=c.text?esc(c.text):c.number==='DON'?place(c):end;
    const ends=split(ask)?'<span class="ends">'+['Top','Bottom'].map(end=>'<button type="button" class="choose" data-choose="'+c.id+'" data-end="'+end.toLowerCase()+
      '" aria-label="'+end+': '+name+'"><span>'+end+'</span></button>').join('')+'</span>':control(ask,c,name);
    return '<div class="pick" data-pick="'+c.id+'">'+face+(sorting(ask)?'<span class="rank" hidden></span>':'')+(note?'<p class="note">'+note+'</p>':'')+ends+'</div>';
  }
  // Show the rest of this seat's look, in order. Misses can be read but never become choice controls.
  function choicesOnTray(ask){
    const cards=offers(ask);
    if(ask.kind!=='pick_cards'||!match.looked?.length)return cards.map((c,i)=>laid(ask,c,i)).join('');
    const options=new Map(cards.map(c=>[c.id,c]));
    return match.looked.map((c,i)=>options.has(c.id)?laid(ask,options.get(c.id),i):
      '<div class="miss">'+card(c,'laid')+'<span>Not eligible</span></div>').join('');
  }
  function tray(ask){
    const how=split(ask)?(ask.one_end_for_all?'All the cards go to one end, the top or the bottom.':'Send each card to the top or the bottom.')+' 1 is nearest the top.':
      ask.effects?'Choose them in order: 1 happens first.':sorting(ask)?'Choose them in order: 1 ends up nearest the top.':'';
    return '<section class="tray" tabindex="-1" aria-labelledby="trayTitle"><header><div><h2 id="trayTitle">'+heading(ask)+'</h2><p>'+
      (match.course?.say?lessonHint(ask):(ask.lesson?lessonHint(ask)+' ':'')+brief(ask))+(how&&!fixed(ask)?' <b>'+how+'</b>':'')+'</p></div><button type="button" data-tray="hide">Show table</button></header>'+
      '<div class="trayCards">'+choicesOnTray(ask)+'</div>'+
      (split(ask)?'<div class="lanes">'+['Top','Bottom'].map(end=>'<div><h3>'+end+'</h3><ol data-lane="'+end.toLowerCase()+'"></ol></div>').join('')+'</div>':'')+
      '<footer>'+controls(ask)+'</footer></section>';
  }
  function paint(){
    const ask=current(), offer=offers(ask);
    for(const node of /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('main .pick'))){
      const id=Number(node.dataset.pick), taken=picked.includes(id)||low.includes(id), rank=/** @type {HTMLElement|null} */(node.querySelector('.rank'));
      node.classList.toggle('chosen',taken);
      if(rank){
        rank.hidden=!taken;
        rank.textContent=String((low.includes(id)?low:picked).indexOf(id)+1);
      }
      for(const button of /** @type {NodeListOf<HTMLButtonElement>} */(node.querySelectorAll('.choose'))){
        const {end}=button.dataset, on=(end==='bottom'?low:picked).includes(id);
        button.disabled=confirms(ask)?!on&&!open(ask,id,end):!single(ask,id);
        if(!confirms(ask))continue;
        button.setAttribute('aria-pressed',String(on));
        if(!end)button.firstElementChild.innerHTML=on?icon('check')+'Chosen':'Choose';
      }
    }
    const count=$('main .count'), confirm=/** @type {HTMLButtonElement|null} */($('main [data-picks=confirm]'));
    const reset=/** @type {HTMLButtonElement|null} */($('main [data-picks=reset]'));
    if(count)count.textContent=picked.length+low.length+' of '+(sorting(ask)?offer.length:ask.max);
    if(confirm)confirm.disabled=!answer(ask);
    if(reset)reset.disabled=!picked.length&&!low.length;
    for(const lane of /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('main [data-lane]')))
      lane.innerHTML=(lane.dataset.lane==='bottom'?low:picked).map(id=>{
        const at=offer.findIndex(c=>c.id===id), c=offer[at];
        return '<li>'+(c.number?'<img src="/thumb/'+c.number+'" alt="'+esc(called(c))+'">':'<span class="cardBack" role="img" aria-label="Face-down card '+(at+1)+'">'+icon(crew.back())+'</span>')+'</li>';
      }).join('')||'<li class="none">No cards yet</li>';
  }
  // Between the tags of its card, as near the middle as they leave room for. A card too crowded for that first moves its
  // Rested stamp up under the top tags, then takes a lower label, and at last wears the label on its top edge.
  function arrange(){
    for(const node of /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('main span.pick'))){
      const face=/** @type {HTMLElement} */(node.firstElementChild), button=/** @type {HTMLElement} */(node.querySelector('.choose'));
      const label=/** @type {HTMLElement} */(button.firstElementChild), stamp=/** @type {HTMLElement|null} */(face.querySelector('.rest'));
      const tall=face.offsetHeight, middle=tall/2;
      const span=(/** @type {HTMLElement} */ tag,pad=0)=>[tag.offsetTop-pad,tag.offsetTop+tag.offsetHeight+pad];
      const tags=/** @type {HTMLElement[]} */([...face.querySelectorAll('b:not(.rest)')]).map(tag=>span(tag));
      const rooms=(/** @type {number[][]} */ taken)=>{
        const free=[];
        let from=2;
        for(const [a,b] of [...taken].sort((x,y)=>x[0]-y[0])){
          if(a>from)free.push([from,a]);
          from=Math.max(from,b);
        }
        return from<tall-2?[...free,[from,tall-2]]:free;
      };
      if(stamp){stamp.classList.remove('level');stamp.style.top='';}
      let at=null;
      for(const tight of [false,true]){
        button.classList.toggle('tight',tight);
        const need=label.offsetHeight+2;
        // The stamp is tilted, so its corners reach past its own height.
        const spots=rooms(stamp?[...tags,span(stamp,5)]:tags).filter(([a,b])=>b-a>=need).map(([a,b])=>Math.max(a+need/2,Math.min(b-need/2,middle)));
        if(spots.length)at=spots.reduce((a,b)=>Math.abs(b-middle)<Math.abs(a-middle)?b:a);
        else if(stamp){
          const both=stamp.offsetHeight+1+need, room=rooms(tags).find(([a,b])=>b-a>=both);
          if(room){
            stamp.classList.add('level');
            stamp.style.top=room[0]+'px';
            at=Math.max(room[0]+stamp.offsetHeight+1+need/2,Math.min(room[1]-need/2,middle));
          }
        }
        if(at!==null)break;
      }
      button.classList.toggle('above',at===null);
      button.style.top=(at??-label.offsetHeight/2-1)-button.offsetHeight/2+'px';
    }
  }
  // A new window size reaches the cards and their tags a frame later, so their own sizes are what is watched.
  const fitted=new ResizeObserver(()=>{arrange();size();shade();});
  // What the tray covers cannot be reached with Tab until the table shows again.
  function shade(){
    const cover=$('.tray')?.getBoundingClientRect();
    for(const part of /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('.mat>:is(.side,.divide,.hand,.dock)'))){
      const r=part.getBoundingClientRect(), middle=r.top+r.height/2;
      part.inert=!!cover && middle<cover.bottom && middle>cover.top;
    }
  }
  // The largest faces that show every card at once, up to 260px or the hand's own size. They stop shrinking at the hand's size,
  // or at 166px (the hand at 1512 x 982) where the window is larger: then the tray scrolls.
  function size(){
    const area=/** @type {HTMLElement|null} */($('.trayCards'));
    if(!area)return;
    const nodes=/** @type {HTMLElement[]} */([...area.children]), style=getComputedStyle(area), gap=parseFloat(style.columnGap)||0;
    const wide=area.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight);
    const high=area.clientHeight-parseFloat(style.paddingTop)-parseFloat(style.paddingBottom);
    const face=node=>/** @type {HTMLElement} */(node.firstElementChild), under=Math.max(...nodes.map(n=>n.offsetHeight-face(n).offsetHeight));
    // A pair of controls can be wider than the face above it.
    const column=parseFloat(getComputedStyle(nodes[0]).minWidth)||0;
    const like=/** @type {HTMLElement|null} */($('.hand .card')||$('.board .card'))?.offsetWidth||66;
    let best=0;
    for(let across=1;across<=nodes.length;across++){
      const rows=Math.ceil(nodes.length/across);
      if(column && column*across+gap*(across-1)>wide)break;
      best=Math.max(best,Math.min((wide-gap*(across-1))/across,((high-gap*(rows-1))/rows-under)*.737));
    }
    area.style.setProperty('--face',Math.floor(Math.max(Math.min(166,like),Math.min(Math.max(260,like),best)))+'px');
  }
  // After each drawing of the table: the tray over the mat, or the bar on the centre line, then what is picked and where
  // each control fits.
  function mount(){
    const ask=current(), mat=$('.mat');
    if(!mat || !ask.choices)return;
    for(const old of mat.querySelectorAll('.tray,.pickBar'))old.remove();
    const offer=offers(ask), {you,opponent}=match.view, held=new Set([...field(you),...field(opponent),...(you.hand||[])].map(c=>c.id));
    const away=offer.length>0 && (sorting(ask) || offer.some(c=>!held.has(c.id))), over=away && !shut;
    const bar=over||!offer.length?'':(away?'<button type="button" data-tray="show">Show cards</button>':'')+controls(ask);
    // With the move list tucked away the bar stands in the dock, so the centre line and the rows of cards keep their size.
    const dock=mat.querySelector('.dock');
    mat.classList.toggle('picking',!!bar&&!dock);
    if(over)mat.insertAdjacentHTML('beforeend',tray(ask));
    if(bar)(dock||mat).insertAdjacentHTML('beforeend','<div class="pickBar">'+bar+'</div>');
    shade();
    paint();
    arrange();
    size();
    fitted.disconnect();
    // In the tray the container determines card size. Watching the cards that size() just changed
    // feeds its own result back into the observer. Only cards with overlaid controls need individual tracking.
    for(const node of document.querySelectorAll('main span.pick>.card,main span.pick>.card b,main .trayCards'))fitted.observe(node);
    greet();
  }
  // Each new tray takes the focus once, when the table takes input, unless the player is already somewhere else.
  function greet(){
    const node=/** @type {HTMLElement|null} */($('.tray'));
    if(!node || met===decision || $('#game').inert || dialog.open || document.activeElement!==document.body)return;
    met=decision;
    node.focus({preventScroll:true});
  }
  new MutationObserver(greet).observe($('#game'),{attributes:true,attributeFilter:['inert']});
  function show(open){
    shut=!open;
    mount();
    if(liveCoach.enabled())study.remountCoach();
    window.motion?.battle();
    /** @type {HTMLElement|null} */($(open?'.tray':'[data-tray=show]'))?.focus({preventScroll:true});
  }
  // The move list lies over the tray, so Escape closes that first.
  document.addEventListener('keydown',e=>{if(e.key==='Escape' && $('.tray') && !tucked.open() && !dialog.open && !$('#game').inert)show(false);});
  function press(id,end){
    const ask=current();
    if(!confirms(ask)){
      const choice=single(ask,id);
      if(choice)update({op:'move',choice:choice.n});
      return;
    }
    const off=(end==='bottom'?low:picked).includes(id);
    if(fixed(ask) || !off && !open(ask,id,end))return;
    picked=picked.filter(i=>i!==id);
    low=low.filter(i=>i!==id);
    if(!off)(end==='bottom'?low:picked).push(id);
    paint();
    arrange();
  }
  function reset(){picked=[];low=[];paint();}
  function send(){
    const reply=answer(current());
    if(reply)update({op:'move',...reply});
  }
  function skip(){if(none(current()))update({op:'move',answer:{do:'pick_cards',cards:[]}});}
  // The one move that picks this card, where a pick is the whole answer: the card can then be dragged as well as pressed.
  const only=id=>{const ask=current();return ask.choices&&offers(ask).some(c=>c.id===id)&&!confirms(ask)&&single(ask,id)||null;};
  const aims=()=>{const ask=current();return ask.choices&&!confirms(ask)?offers(ask).map(c=>[c.id,single(ask,c.id)]).filter(([,m])=>m):[];};
  return {seat,mount,press,reset,send,skip,show,confirms,gives,only,aims};
})();

// More DON!! for the card that just got one. Each press sends the engine's own give_don for that card again, and All repeats
// it one reply at a time for as long as the engine offers it.
const gifts=(()=>{
  let card=0, giving=false;
  const offer=()=>card && match.ask.kind==='main' && match.ask.choices.find(c=>c.do==='give_don'&&c.card===card);
  // Called with every command on its way to the table: anything but another DON!! ends the offer.
  function chosen(data){
    const made=data.op==='move' && match?.ask.choices?.find(c=>c.n===data.choice);
    card=made && made.do==='give_don'?made.card:0;
  }
  function seat(c,html){
    if(c.id!==card || !offer())return html;
    const left=match.view.you.don_active;
    return '<span class="gifted">'+html+'<span class="moreDon"><button type="button" data-give="one" aria-label="+1 DON!! to '+title(c)+'">+1 DON!!</button>'+
      (left>1?'<button type="button" data-give="all" aria-label="All '+left+' DON!! to '+title(c)+'">All</button>':'')+'</span></span>';
  }
  // Centred under its card, but never past the edge of the mat.
  function place(){
    const node=/** @type {HTMLElement|null} */($('.moreDon')), mat=$('.mat');
    if(!node || !mat)return;
    node.style.translate='';
    const r=node.getBoundingClientRect(), edge=mat.getBoundingClientRect();
    node.style.translate=Math.max(0,edge.left+4-r.left)-Math.max(0,r.right-edge.right+4)+'px';
  }
  async function give(all){
    if(giving || busy)return;
    giving=true;
    const table=location.hash;
    try{
      do{
        const choice=offer(), asked=match.ask.decision;
        if(!choice)break;
        await update({op:'move',choice:choice.n},{don:true,box:($('#don')||$('.you .resources')).getBoundingClientRect(),quick:true});
        if(!match || match.replay || match.ask.decision===asked)break; // refused or the practice table was closed
      }while(all && location.hash===table);
    }finally{giving=false;}
    /** @type {HTMLElement|null} */($('.moreDon button'))?.focus({preventScroll:true});
  }
  document.addEventListener('click',e=>{
    // The click that ends a drag comes after the gift is already on its way.
    if(!card || busy || giving || /** @type {Element} */(e.target).closest('.moreDon'))return;
    card=0;
    $('.moreDon')?.remove();
  },true);
  window.addEventListener('resize',()=>requestAnimationFrame(place));
  return {chosen,seat,place,give};
})();

// The computer's most recent action, in the words of the battle log.
function latest(){
  const line=!match.players&&match.history.at(-1);
  return line?esc(line):playerLabel(false)+' is choosing…';
}

// The one answer that ends a decision. It is the gold button wherever it stands.
const closing = m => ['end_turn','no_block','no_counter'].includes(m.do);
function actions() {
  const {ask,view} = match;
  if(view.result && match.practice)return study.finished();
  if (view.result) {
    const r = view.result;
    const rival=rivals.profile(match.settings);
    const next=rival&&r.winner===view.seat?rivals.nextLevel(match.settings):null;
    const earnedStar=rival&&!match.takebacks&&r.winner===view.seat&&rivals.wins(match.settings.style).has(match.settings.level);
    const medal=earnedStar?'<div class="rivalMedal">'+icon('star')+
      (next?rivals.levels[match.settings.level]+' cleared':'Every star')+'</div>':'';
    const practice=match.takebacks?'<p class="practiceNote">Practice · '+takenBack(match.takebacks)+(trial.on()?'':' · no rewards')+'</p>':'';
    const verdict=rival&&!r.draw?'<p class="rivalLine"><b>'+rival.name+'</b> “'+(r.winner===view.seat?rival.won:rival.lost)+'”</p>':'';
    // A guided game leads on to the next step of the course; one of the course ends with what it was about.
    const taught=match.settings.mode==='guided'&&r.winner===view.seat;
    return '<div class="verdict"><div class="laurel">'+icon('helm')+'</div><h2'+(!r.draw&&r.winner===view.seat?' class="victory"':'')+'>'+outcomeWord(r,view.seat)+'</h2><p'+(match.course?.end?' class="lessonEnd">'+esc(match.course.end):'>Turn '+view.turn+' · '+
      esc(resultWords(r,view.seat,playerName(false))))+'</p>'+verdict+'</div><div class="spoils">'+medal+practice+(match.earned&&!(trial.on()&&!match.players&&match.settings.mode==='bot')?'<a class="earned" href="#store">+'+match.earned+' XP · '+(harbor.profile?(harbor.profile.captain.paid?.[match.token]||0).toLocaleString()+' Berries':'1 pack')+' →</a>':'')+voyage.receipt()+(match.players?'<a class="roomReturn" href="#lobby">'+(match.settings.mode?'Play again':'Back to friends')+'</a>':['draft','pool'].includes(match.settings.mode)?'':taught?course.onward():trial.on()&&!match.players?trial.onward(r.winner===view.seat&&!r.draw):(medal&&next?'<button class="gold" id="nextRival">Play '+rivals.levels[next]+'</button><button id="rematch">Rematch</button>':'<button class="gold" id="rematch">Play again</button>'))+(match.players?'':'<button data-watch="'+esc(match.token)+'"'+(trial.on()&&!r.draw&&r.winner!==view.seat?' data-turned>See where it turned':'>Watch the match')+'</button>')+'</div>';
  }
  if(ask.kind==='waiting') return '<h2>'+heading(ask)+'</h2><p role="status">'+latest()+'</p>';
  const source = ask.source?.number && info(ask.source) ? chooser.seat(ask.source,card(ask.source,'source'),'source') : '';
  let detail = brief(ask);
  for(const e of ask.effects||[]) detail += '<br>Effect '+e.effect+' · '+esc(e.text);
  if(ask.lesson) detail=lessonHint(ask)+(ask.text&&!match.course?' '+esc(ask.text):'');
  // The Confirm beside the cards is the gold button when there is one.
  const custom=cutShort(ask)?
    '<button id="composeAnswer"'+(chooser.confirms(ask)?'':' class="gold"')+'>'+(ask.kind==='pick_cards'?'Choose a different set':'Choose a different order')+'</button>':'';
  const planned=study.planned();
  const moves = ranked(ask.choices).filter(m=>m!==planned);
  // DON!! comes from the stack, so its rows for every card stand after the moves that have no other place.
  if(ask.kind==='main')moves.sort((a,b)=>(a.do==='give_don'?1:0)-(b.do==='give_don'?1:0));
  return '<h2>'+heading(ask)+'</h2><div class="moves">'+source+
    (planned?study.attackButton(planned):detail?'<p>'+detail+'</p>':'')+(trial.on()?trial.answers(ask):'')+
    (ask.kind!=='main'&&study.reminder()?'<p>'+esc(study.reminder())+'</p>':'')+
    custom+choiceGallery(ask)+moves.filter(m=>!closing(m)&&!(trial.on()&&(astray(m)||trial.hopeless(ask,m)||trial.answered(ask,m)))).map(m=>move(m)).join('')+
    (trial.on()&&moves.some(m=>astray(m)||trial.hopeless(ask,m))?'<details class="strays"><summary>'+moves.filter(m=>astray(m)||trial.hopeless(ask,m)).length+' that do not help in this battle</summary>'+moves.filter(m=>astray(m)||trial.hopeless(ask,m)).map(m=>move(m)).join('')+'</details>':'')+
    '</div>'+ask.choices.filter(closing).map(m=>move(m,null,'gold')).join('');
}

function choiceGallery(ask) {
  const options=(ask.options||ask.cards||[]).filter(c=>c.number && info(c));
  if (!options.length) return '';
  return '<div class="choices">'+options.map(c=>chooser.seat(c,card(c,'option'))).join('')+'</div>';
}

// Beside the table the log is folded until it is asked for; the choice lasts as long as the page.
let logOpen=false;
document.addEventListener('toggle',e=>{const node=/** @type {HTMLElement} */(e.target);if(node.matches?.('details.history'))logOpen=/** @type {HTMLDetailsElement} */(node).open;},true);
// The move list tucked away, a setting of this device for players who no longer need it. The panel's width goes to the cards,
// a dock beside the hand keeps the phase, the newest log line and the answers no card can give, and the panel itself waits
// behind Moves. Only where the panel stands beside the mat; the guided game always shows it. A finished match on the night
// sea keeps the table as it was and has its result where the dock stood; in the flat view the panel comes back for it.
const tucked=(()=>{
  const beside=matchMedia('(min-width:801px),(orientation:landscape) and (max-height:620px)');
  const low=matchMedia('(orientation:landscape) and (max-height:620px)');
  let decision='', shown=false, returning=false;
  const chosenHere=()=>document.body.dataset.moves==='tucked';
  const on=()=>chosenHere() && beside.matches && (night() || !match.view.result || !!match.replay) && !match.ask.lesson && match.settings?.mode!=='guided';
  const sheet=()=>/** @type {HTMLElement|null} */($('.tucked>aside'));
  // Compared as play.py writes the line: without the tags before the text or how a DON!! cost is paid.
  const plain=text=>text.replace(/\s+/g,' ').replace(/^(?:\[[^\]]+\][ /]*)+/,'').replace(/\s*\(You may re(?:turn|st) the specified[^)]*\)/g,'').trim().toLowerCase();
  const restates=(line,ask)=>!!ask.text && !makesRoom(ask) && !!plain(ask.text) && line.toLowerCase().endsWith(': '+plain(ask.text));
  const words=(ask,source)=>!ask.choices||ask.kind==='main'?'':(quota(ask)+' '+(source?'<b>'+title(ask.source)+'</b> ':'')+brief(ask,'')).trim();
  function dock(){
    const {ask}=match, source=!makesRoom(ask) && ask.source?.number && info(ask.source), count=ask.choices?.length||0;
    // The rule text of a decision. A main phase has none, and its hint is for players who are still learning.
    const asked=words(ask,source);
    // The line an effect starts with is the rule text again: what was logged before it says more.
    const planned=study.planned(), line=study.reminder()||!asked&&firstTurn(ask)||match.history.findLast(l=>!asked || !restates(l,ask));
    return '<section class="dock" aria-label="Your decision"><header><h2>'+(heading(ask)||'')+'</h2><button type="button" data-list="show" aria-expanded="false" aria-controls="moveList">Moves <b>'+
      count+(cutShort(ask)?'+':'')+'</b></button><button type="button" class="logButton" data-list="log" aria-label="Battle log" title="Battle log">'+icon('time')+'</button></header>'+(asked?'<p class="asked">'+asked+'</p>':'')+trial.answers(ask)+
      (planned?study.attackButton(planned):line?'<p class="newest" title="'+esc(line)+'">'+esc(line)+'</p>':'')+'<div class="answers"></div></section>';
  }
  const outcome=()=>'<section class="dock" aria-label="Result">'+finish()+'</section>';
  const close='<button type="button" class="closeList" data-list="hide" aria-label="Close the move list">'+icon('close')+'</button>';
  const panel=()=>'<aside id="moveList" role="dialog" aria-label="Moves and battle log" tabindex="-1" hidden>'+close;
  // The controls through which a choice's cards open their dialogs: the cards on the table, and the Trash button of a pile
  // that holds one. A card without a record has no dialog.
  const doors=m=>[m.card,m.target,...(m.cards||[])].flatMap(id=>{
    const c=id&&lookup(id), pile=['you','opponent'].find(key=>match.view[key].trash.some(t=>t.id===id));
    if(!c || !info(c))return [];
    return [...document.querySelectorAll('.mat .card[data-card="'+id+'"]'+(pile?',[data-trash='+pile+']':''))];
  });
  // Whether an answer can be given without the list: by a control on the cards, or from such a dialog (or by dragging).
  const reached=(ask,m)=>chooser.gives(ask,m) || doors(m).length>0;
  // With no list in view, a Trash or a face-up Life card that holds a choice is marked like a card that can be played.
  function mark(ask){
    const open=new Set((ask.choices||[]).filter(m=>!chooser.gives(ask,m)).flatMap(doors));
    for(const button of /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('.tucked .stats :is([data-trash],.lifeFace)'))){
      button.classList.toggle('legal',open.has(button));
      button.title=open.has(button)?'You can use a card here':'';
    }
  }
  // Up to four answers without a card stand in the dock, two on a phone, and only while every label fits.
  function fits(node,rest){
    // Sentences get a row each, short answers stand in pairs.
    node.querySelector('.answers').classList.toggle('long',rest.some(m=>said(m).length>22));
    return rest.length<=(low.matches?2:4) && node.scrollHeight<=node.clientHeight+1 &&
      [...node.querySelectorAll('.answers button')].every(b=>b.scrollWidth<=b.clientWidth+1);
  }
  // A new window size reaches the dock a frame later, so its own size is what is watched.
  let size='';
  const measure=()=>{const node=$('.dock');return node?node.clientWidth+' '+node.clientHeight:'';};
  const resized=new ResizeObserver(()=>{if(measure() && measure()!==size){mount(true);window.motion?.battle(true);}});
  // The dock keeps its width over long ranges of the window's, so what the open list covers follows the list and the mat.
  const covered=new ResizeObserver(cover);
  // So do the cards of a hand that scrolls beside it. A scroll event does not bubble.
  document.addEventListener('scroll',e=>{if(shown && e.target===$('.hand>div'))cover();},{capture:true,passive:true});
  // What a card asks stands on the table beside that card, with the answers no other card can give. The list stays shut.
  function question(rest,last,compose){
    const {ask}=match, mat=$('.mat'), source=!makesRoom(ask) && ask.source?.number && info(ask.source), text=words(ask,source).replace(/\s*\(You may re(?:turn|st) the specified[^)]*\)/g,'');  // the cards say how a DON!! cost is paid
    const node=document.createElement('section');
    node.className='question';
    node.setAttribute('aria-label',heading(ask)||'Your decision');
    node.innerHTML='<h2>'+(heading(ask)||'')+'</h2>'+(text?'<p>'+text+'</p>':'')+'<div class="answers">'+(compose?'<button type="button" class="gold" data-compose>'+(ask.kind==='pick_cards'?'Choose the cards':'Choose the order')+'</button>':'')+
      rest.map(m=>move(m)).join('')+last+'</div>';
    mat.append(node);
    const from=source && mat.querySelector('.board [data-card="'+ask.source.id+'"]'), edge=mat.getBoundingClientRect(), w=node.offsetWidth, h=node.offsetHeight;
    const r=from?.getBoundingClientRect(), gap=14;
    // Right of its card and clear of your DON!!, else left of it; without a card on the table, in the middle of the sea.
    const clear=mat.querySelector('.you .resources')?.getBoundingClientRect().left||edge.right;
    const x=!r?edge.left+(edge.width-w)/2:r.right+gap+w<=clear-2?r.right+gap:Math.max(edge.left+8,r.left-gap-w);
    const y=!r?edge.top+(edge.height-h)/2:r.top+(r.height-h)/2;
    Object.assign(node.style,{left:x-edge.left+'px',top:Math.max(8,Math.min(edge.height-h-8,y-edge.top))+'px'});
  }
  // Fills the dock after each drawing. An answer that has no card and no room there is asked on the table.
  function mount(resizing=false){
    const node=$('.dock'), {ask}=match, now=match.token+' '+ask.decision;
    $('.question')?.remove();
    if(now!==decision){
      if(!decision.startsWith(match.token+' '))shown=returning=false;
      decision=now;
    }
    if(!node || match.view.result || match.replay){shown=returning=false;resized.disconnect();covered.disconnect();return;}
    size=measure();
    // A table draw replaces these nodes. Resizing keeps them. Re-observing the same dock from its own
    // resize callback would immediately queue a second layout notification in the same frame.
    if(!resizing){
      resized.disconnect();
      resized.observe(node);
      covered.disconnect();
      for(const part of [$('.mat'),sheet()])covered.observe(part);
    }
    mark(ask);
    const choices=ask.choices||[], rest=choices.filter(m=>!closing(m)&&!reached(ask,m)), box=node.querySelector('.answers');
    const last=choices.filter(closing).map(m=>move(m,null,'gold')).join('');
    let alone=cutShort(ask)&&!chooser.confirms(ask);
    box.innerHTML=rest.map(m=>move(m)).join('')+last;
    if(rest.length && !fits(node,rest)){
      box.innerHTML=last;
      alone=true;
    }
    const onTable=alone || rest.length>0 && !!ask.source && !['main','block','counter','mulligan'].includes(ask.kind);
    node.classList.toggle('elsewhere',onTable);
    if(onTable){
      box.innerHTML='';
      question(rest,last,cutShort(ask)&&!chooser.confirms(ask));
    }
    paint();
    greet();
  }
  function paint(){
    const list=sheet();
    if(!list)return;
    list.hidden=!shown;
    $('[data-list=show]').setAttribute('aria-expanded',String(shown));
    cover();
  }
  // What the open list lies over cannot be reached with Tab.
  function cover(){
    const r=shown?sheet()?.getBoundingClientRect():null;
    for(const button of document.querySelectorAll('.tucked .mat button')){
      const b=button.getBoundingClientRect(), x=b.left+b.width/2, y=b.top+b.height/2;
      /** @type {HTMLElement} */(button).inert=!!r && x>r.left && x<r.right && y>r.top && y<r.bottom;
    }
  }
  function show(open){
    if(!sheet())return;
    shown=open;
    paint();
    // On a phone the tray lies over the dock, and Moves with it.
    const moves=/** @type {HTMLElement} */($('[data-list=show]'));
    (open?sheet():moves.closest('[inert]')?/** @type {HTMLElement} */($('.tray')):moves)?.focus({preventScroll:true});
  }
  // An answer puts the list away, so the cards are seen moving. The computer's own steps leave it open.
  function chosen(data){
    if(data.op!=='move' || !shown)return;
    shown=false;
    // By a key of its own the player needs no button under the focus: Enter goes on with the gold one.
    returning=!shortcuts.led();
    paint();
  }
  // The list takes the focus when it opens by itself, and Moves gets it back after an answer from the list, unless a tray took it.
  function greet(){
    if($('#game').inert || dialog.open || !sheet())return;
    if(document.activeElement===document.body){
      if(shown)sheet().focus({preventScroll:true});
      else if(returning)/** @type {HTMLElement} */($('[data-list=show]')).focus({preventScroll:true});
    }
    returning=false;
  }
  new MutationObserver(greet).observe($('#game'),{attributes:true,attributeFilter:['inert']});
  document.addEventListener('keydown',e=>{if(e.key==='Escape' && shown && !dialog.open && !$('#game').inert)show(false);});
  // The setting changed, or the window crossed into or out of a shape that has the panel beside the mat.
  function redraw(){if(match && $('#game .table'))render();}
  beside.addEventListener('change',()=>{if(chosenHere())redraw();});
  return {on,dock,outcome,panel,mount,cover,show,chosen,redraw,open:()=>shown};
})();

// The night sea, the table's own view (DESIGN.md, "The night sea"), or the flat rows on the ocean of the menus. A setting.
const night=()=>document.body.dataset.view==='night';

// The mat only illustrates public engine events. No lookup in either hand or Life pile.
const duelFX=(()=>{
  function ornament(parent,style){
    const node=document.createElement('i');
    node.className=style;
    node.setAttribute('aria-hidden','true');
    parent.append(node);
    const done=()=>node.remove();
    node.addEventListener('animationend',done,{once:true});
    node.addEventListener('animationcancel',done,{once:true});
    setTimeout(done,1500);
    return node;
  }
  function life(own,life,board){
    if(!life || !board || !window.motion?.active())return;
    const r=life.getBoundingClientRect(), mat=board.getBoundingClientRect();
    const loss=ornament(document.body,'lifeBreak');
    loss.innerHTML=icon('helm')+'<b>−1 Life</b>';
    // Always a sleeve. A Life trigger or an opponent's draw must never show its face here.
    const x=Math.max(55,Math.min(innerWidth-55,r.left+r.width/2));
    const y=Math.max(62,Math.min(innerHeight-56,r.top+r.height/2));
    Object.assign(loss.style,{left:x+'px',top:y+'px'});
    loss.style.setProperty('--drift',Math.min(70,mat.width*.13)+'px');
    loss.style.setProperty('--rise',(own?-34:34)+'px');
  }
  function arrival(node){
    if(!node?.isConnected || !window.motion?.active() || !node.closest('.board'))return;
    window.effects?.splash(node);
    // On the table's sea the ring starts where the card meets the water.
    const r=node.getBoundingClientRect();
    document.dispatchEvent(new CustomEvent('ripple',{detail:{x:r.x+r.width/2,y:r.bottom,strength:1}}));
  }
  function resolve(events){
    if(!events?.length || !window.motion?.active() || !$('.mat') || match.view.result)return;
    const seen=new Set();
    for(const e of events){
      const trigger=e.kind==='trigger_activated';
      if(!trigger && e.kind!=='effect_started' && e.kind!=='event_activated')continue;
      if(!e.card?.number || !Number.isInteger(e.card.id) || seen.has(e.card.id))continue;
      const face=match.cards[e.card.number];
      if(!face)continue;
      seen.add(e.card.id);
      const source=$('.board [data-card="'+e.card.id+'"]');
      // A card that has just been played lands first, then its ability opens.
      if(source)window.effects?.rose(source,e.card.number,events.some(p=>p.kind==='card_played'&&p.card.id===e.card.id)?600:0);
      if(seen.size>1)continue;
      const label=ornament($('.mat'),'abilityCue');
      const timing=/^\[(On Play|When Attacking|On K.O.|On Block|Activate: Main|Trigger)\]/i.exec(e.text||'')?.[1];
      const kind=trigger?'Life trigger':e.kind==='event_activated'?'Event':timing||'Effect';
      label.innerHTML=icon('helm')+'<span><small>'+esc(kind)+'</small><b>'+esc(face.name)+'</b></span>';
      label.classList.toggle('fromRival',!!(source?.closest('.opponent') || e.seat && e.seat!==match.view.seat));
      const divider=$('.divide');
      if(divider&&matchMedia('(orientation:portrait) and (max-width:800px)').matches)
        label.style.top=divider.offsetTop+divider.offsetHeight/2+'px';
      window.audioDeck?.cue('ability');
    }
    for(const id of new Set(events.filter(e=>e.kind==='power_changed').map(e=>e.card))){
      if(!Number.isInteger(id))continue;
      $('.board [data-card="'+id+'"] .power')?.classList.add('powerSurge');
    }
  }
  // The face of an Event, Trigger or Counter as it is used. Only the card the event itself names; null shows nothing.
  // It hangs on the page, not the mat, because the next computer step redraws the mat before the card has been read.
  function reveal(events){
    if(!window.motion?.active() || !$('.mat') || match.view.result)return;
    const cards=new Map();
    for(const e of events)if(e.card?.number && Number.isInteger(e.card.id) && match.cards[e.card.number])cards.set(e.card.id,e);
    for(const own of [true,false]){
      const used=[...cards.values()].filter(e=>(e.seat===match.view.seat)===own).slice(-2);
      if(!used.length)continue;
      const node=document.createElement('div');
      node.className='resolved'+(own?'':' fromRival');
      node.setAttribute('aria-hidden','true');
      node.innerHTML=used.map(e=>image(e.card)).join('');
      Promise.all([...node.querySelectorAll('img')].map(img=>img.decode())).then(()=>{
        const line=$('.divide')?.getBoundingClientRect(), half=$(own?'.side.you':'.side.opponent')?.getBoundingClientRect();
        if(!line?.width || !half || !window.motion?.active())return;
        $('.resolved'+(own?':not(.fromRival)':'.fromRival'))?.remove();
        const fit=(innerWidth-16-10*(used.length-1))/used.length*1000/737;
        node.style.top=half.top+4+'px';
        node.style.setProperty('--tall',Math.min(half.height-8,250,fit)+'px');
        document.body.append(node);
        // Two cards are wider than what is left of a phone beside that point: the whole box stays in the window.
        const reach=node.offsetWidth/2+8;
        node.style.left=Math.max(reach,Math.min(innerWidth-reach,line.left+line.width*.74))+'px';
        for(const e of used)if(e.kind!=='counter_used')window.effects?.tide(e.card.number,half,node.getBoundingClientRect());
        node.addEventListener('animationend',()=>node.remove(),{once:true});
        setTimeout(()=>node.remove(),1500);
      },()=>{ /* no picture, nothing to show */ });
    }
  }
  for(const event of ['resize','hashchange'])window.addEventListener(event,()=>document.querySelectorAll('.resolved').forEach(n=>{n.remove();}));
  return {life,arrival,resolve,reveal};
})();

function battleText() {
  const {battle,active_seat} = match.view;
  const ours=active_seat===match.view.seat;
  if(!battle)return '<span class="course'+(ours?' ours':'')+'"><small>Turn '+match.view.turn+'</small><b>'+
    (ours?'Your turn':playerLabel(false)+'’s turn')+'</b></span>';
  const a=lookup(battle.attacker), b=lookup(battle.target);
  if(!a || !b || a.power==null || b.power==null)return 'Battle';
  // Ties go to the attacker, so a defender needs 1000 more than the difference.
  const defending=['block','counter'].includes(battle.step) && field(match.view.you).some(c=>c.id===battle.target);
  // Keep the public attack and defense totals readable even when both names are long.
  return '<span class="duelScore"><span class="fighter">'+title(a)+'</span>'+
    '<b class="attackValue'+(a.power>=b.power?' edge':'')+'">'+a.power+'</b><i>vs</i>'+
    '<b class="defenseValue'+(b.power>a.power?' edge':'')+'">'+b.power+'</b>'+
    '<span class="fighter">'+title(b)+'</span>'+
    (defending?'<em class="'+(a.power>=b.power?'need">Need +'+(a.power-b.power+1000):'holding">Holding')+'</em>':'')+'</span>';
}

function handPaging(){
  const hand=$('.hand'), strip=$('.hand>div');
  if(!strip) return;
  const at=strip.scrollLeft;
  hand.classList.remove('expanded');
  // Measured from where the cards are laid out: one still on its way there reaches further, and is no reason for the arrows. The
  // room for them ends before the padding only where the strip scrolls.
  const [first,last]=[strip.firstElementChild,strip.lastElementChild].map(n=>/** @type {HTMLElement|null} */(n)), style=getComputedStyle(strip);
  const room=strip.clientWidth-parseFloat(style.paddingLeft)-(style.overflowX==='visible'?0:parseFloat(style.paddingRight));
  const expanded=!!first && last.offsetLeft+last.offsetWidth-first.offsetLeft>room+1;
  hand.classList.toggle('expanded',expanded);
  for (const button of hand.querySelectorAll('.scrollHand')){
    button.hidden=!expanded;
    button.onclick=()=>strip.scrollBy((button.classList.contains('back')?-1:1)*strip.clientWidth*.65,0);
  }
  // Taking the padding away and back can move a strip that was scrolled to its end.
  strip.scrollLeft=at;
}
// A new window size reaches the strip and its cards a frame later, so their own sizes are what is watched. The arrows change
// the strip's padding, which its border box leaves out.
const paged=new ResizeObserver(()=>{handPaging();showMarked();});
// A guided game brings the card it marks into view where the hand is wider than the window.
function showMarked(){
  // The observer still reports a table the player has just left.
  const strip=$('.hand>div'), meant=match?.ask.lesson&&strip?.querySelector('.card.legal');
  if(!meant)return;
  const m=meant.getBoundingClientRect(), s=strip.getBoundingClientRect();
  if(m.left<s.left||m.right>s.right)strip.scrollLeft+=m.left+m.width/2-s.left-s.width/2;
}

// The list fades at its foot while more rows lie below.
function listFoot(){
  for(const list of /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('.moves')))
    list.classList.toggle('more',list.scrollHeight-list.clientHeight-list.scrollTop>4);
}
const footed=new ResizeObserver(listFoot);
document.addEventListener('scroll',e=>{if(e.target instanceof Element && e.target.matches('.moves'))listFoot();},{capture:true,passive:true});

// The answers in the side panel, or how the match ended.
const finish=()=>match.replay?'<div class="actions watchPlace"></div>':'<div class="actions '+(match.view.result?'finish':'')+'">'+actions()+'</div>';
let onTable='';
function render() {
  closeup.hide();
  const {view,ask} = match;
  // A banner belongs to the match it announced.
  if(match.token!==onTable)window.motion?.clear();
  onTable=match.token;
  const scroll=$('.hand>div')?.scrollLeft||0;
  const setup = ['first_player','mulligan'].includes(ask.kind);
  $('#log').hidden = setup;
  $('#status').textContent = setup ? 'Match setup' : 'Turn '+view.turn+'  /  '+(heading(ask) || (view.result?.reason==='lesson'?'Lesson complete':'Game over'));
  const waiting=ask.kind==='waiting' && !view.turn;
  $('#log').hidden=setup||waiting;
  const away=tucked.on(), over=view.result||match.replay;
  if(match.replay)$('#status').textContent='Replay'+(view.turn?'  /  Turn '+view.turn:'');
  watcher.lift();
  // The drawing is replaced on every reply; the swell under the cards goes on from where it was.
  $('#game').style.setProperty('--swell',-(performance.now()/1000).toFixed(2)+'s');
  $('#game').innerHTML = waiting?'<section class="opening waiting"><div class="duel">'+portrait('you')+'<i>VS</i>'+portrait('opponent')+'</div><div class="intro"><h1>Waiting for '+playerLabel(false)+'</h1><p>'+(match.players?'Waiting for the other player.':latest())+'</p></div>'+(match.replay?'<div class="watchPlace"></div>':'')+'</section>':setup ? opening() :
    '<div class="table'+(away?' tucked':'')+'"><div class="mat">'+side('opponent')+'<div class="divide" role="status"><span>'+
    (view.result?view.result.reason==='lesson'?'Lesson complete':'Match complete':battleText())+'</span></div>'+side('you')+
    '<section class="hand"><button class="scrollHand back" aria-label="Previous cards" hidden>‹</button>'+
    '<button class="scrollHand forward" aria-label="Next cards" hidden>›</button><small>Your hand · '+view.you.hand_count+'</small><div style="--cards:'+view.you.hand.length+'">'+
    (view.you.hand.map(c=>chooser.seat(c,card(c))).join('')||(view.result?'':'No cards in hand'))+'</div></section>'+(!away?'':over?tucked.outcome():tucked.dock())+'</div>'+
    (away?tucked.panel():'<aside>')+(away&&over?'':finish())+(away?'<section class="history"><h3>Battle log</h3><ol>':'<details class="history"'+(logOpen?' open':'')+'><summary>Battle log</summary><ol>')+
    match.history.slice().reverse().map(line=>'<li>'+esc(line)+'</li>').join('')+'</ol>'+(away?'</section>':'</details>')+'</aside></div>';
  chooser.mount();
  tucked.mount();
  watcher.mount();
  handPaging();
  paged.disconnect();
  for(const node of document.querySelectorAll('.hand>div,.hand>div>:first-child'))paged.observe(node,{box:'border-box'});
  if($('.hand>div')) $('.hand>div').scrollLeft=scroll;
  showMarked();
  gifts.place();
  shortcuts.mount();
  lobby.controls();
  footed.disconnect();
  for(const list of document.querySelectorAll('.moves'))footed.observe(list);
  window.motion?.battle();
  // Still water is drawn once, so it is drawn again for a changed table, and once its pictures are in.
  document.dispatchEvent(new Event('waterchange'));
  Promise.all([...document.querySelectorAll('.mat img')].map(img=>/** @type {HTMLImageElement} */(img).decode().catch(()=>{}))).then(()=>document.dispatchEvent(new Event('waterchange')));
}

// The numbers a card of this type prints: a Stage has no Counter, whatever the record holds.
const printed={leader:['power','life'],character:['cost','power','counter'],event:['cost'],stage:['cost']};
const statsOf=(card,record)=>(printed[record.category]||['cost','power','counter','life']).filter(k=>(card?.[k]??record[k])!=null);

const takenBack=n=>n+(n===1?' move':' moves')+' taken back';

// How the match ended, in a word. A guided game can end before the match it is played in does.
const outcomeWord=(r,you)=>r.draw?'Draw':r.reason==='lesson'?'Lesson complete':r.winner===you?'Victory':'Defeat';

// How the match ended, in a sentence.
function resultWords(r,you,opponent){
  const own=r.winner===you, loser=own?opponent+'’s':'your', lost=own?opponent:'You';
  const words={life:loser+' Leader was hit with no Life left', deck_out:loser+' deck ran out of cards',
    deck_out_win:(own?'your':opponent+'’s')+' deck ran out, which wins with this Leader', effect:'a card’s effect ended the match',
    concession:lost+(r.cause==='away'?' left the match':r.cause==='clock'?' ran out of time to choose':' conceded'), draw:'both captains lost at the same moment', loop:'neither captain could stop a loop', lesson:'the lesson ends here'}[r.reason]||
    r.reason.replaceAll('_',' ');
  return words[0].toUpperCase()+words.slice(1);
}

function show(content,style='') {
  dialog.className=style;
  $('#modal').innerHTML = content;
  if(!dialog.open) dialog.showModal();
  dialog.scrollTop=0;
}
// Why a card of the player's own has no move, in the server's words. It says nothing where it is not sure.
const unable=id=>match?.unable?.[id]?'<p class="unable">'+esc(match.unable[id])+'</p>':'';
function inspect(id) {
  const c=lookup(id);
  if (!c || !info(c)) return;
  const d=info(c);
  const moves=ranked((match.ask.choices||[]).filter(m=>m.card===id || m.cards?.includes(id) || m.target===id));
  const stats=statsOf(c,d).map(k=>k+' '+(c[k]??d[k]));
  show('<section class="inspect">'+image(c)+'<div><small>'+(d.number?d.number+' · ':'')+'#'+id+' · '+esc(d.category)+
    '</small><h2 id="title">'+title(c)+'</h2><strong>'+stats.join(' · ')+'</strong>'+trial.facts(id)+unable(id)+
    (c.keywords?.length?'<p>'+esc(c.keywords.join(' · '))+'</p>':'')+'<p>'+
    esc(d.effect||'')+'</p><p>'+esc(d.trigger||'')+'</p>'+
    (window.motion && moves.some(m=>m.do==='attack' && m.card===id)
      ? '<button class="gold target" data-aim="'+id+'">Choose attack target</button>':'')+moves.map(m=>move(m)).join('')+'</div></section>');
  shortcuts.number(dialog);
}

// Pointing at a small card opens a large copy beside it with its rules text in ordinary type. It takes no clicks,
// so the card under it can still be selected or dragged. Touch has no hover: a tap opens the inspection dialog.
const closeup=(()=>{
  const small='.card[data-card],[data-inspect],[data-preview],[data-take],[data-include],[data-face]';
  const gap=12, column=300, frame=48, shape=.737;
  const panel=document.createElement('div');
  panel.id='closeup';
  panel.hidden=true;
  panel.setAttribute('aria-hidden','true');
  let anchor=null, timer=0, x=-1, y=-1;
  function hide(){
    clearTimeout(timer);
    anchor=null;
    panel.hidden=true;
  }
  function find(target){
    const node=target instanceof Element?/** @type {HTMLElement|null} */(target.closest(small)):null;
    const picture=node?.querySelector('img');
    return picture && !node.closest('.orbit') && picture.clientWidth<column ? node : null;
  }
  const rules=text=>esc(text).replace(/\[[^\]]+\]/g,'<b>$&</b>');
  function fill(node){
    const inPlay=node.dataset.card?lookup(Number(node.dataset.card)):null;
    const number=inPlay?.number || node.querySelector('img').getAttribute('src').split('/').pop();
    const record=match?.cards[number] || decks.record(number);
    if(!record) return false;
    const stats=statsOf(inPlay,record)
      .map(k=>'<span>'+k+' <b>'+(inPlay?.[k]??record[k])+'</b></span>').join('');
    const text=[record.effect,record.trigger].filter(Boolean).map(t=>'<p>'+rules(t)+'</p>').join('');
    panel.innerHTML='<img src="/art/'+number+'" alt=""><div><small>'+esc([...record.colors,record.category].join(' · '))+
      (inPlay?' · #'+inPlay.id:'')+'</small><h3>'+esc(record.name)+'</h3><div class="facts">'+stats+'</div>'+(inPlay?unable(inPlay.id):'')+
      (text||'<p class="none">No effect text.</p>')+'<footer>'+esc(record.types.join(' / '))+'</footer></div>';
    return true;
  }
  // The side with room for the largest picture wins, so it stays off the card it describes.
  function place(node){
    const r=node.getBoundingClientRect();
    const most=Math.min(520,innerHeight*.6,innerHeight-2*gap-32);
    const tall=room=>Math.min(most,room-2*gap-32), wide=room=>Math.min(most,(room-2*gap-column-frame)/shape);
    const sides={above:tall(r.top),below:tall(innerHeight-r.bottom),right:wide(innerWidth-r.right),left:wide(r.left)};
    const side=Object.keys(sides).reduce((a,b)=>sides[b]>sides[a]?b:a);
    panel.style.setProperty('--tall',Math.max(220,sides[side])+'px');
    // Words taller than the room above or below the card get a wider column, where the window has the width for it.
    const room=side==='above'?r.top:side==='below'?innerHeight-r.bottom:Infinity;
    panel.classList.remove('wide');
    if(panel.offsetHeight>room-2*gap){
      panel.classList.add('wide');
      if(panel.offsetWidth>innerWidth-2*gap)panel.classList.remove('wide');
    }
    const w=panel.offsetWidth, h=panel.offsetHeight;
    const left=side==='right'?r.right+gap:side==='left'?r.left-gap-w:r.left+r.width/2-w/2;
    const top=side==='above'?r.top-gap-h:side==='below'?r.bottom+gap:r.top+r.height/2-h/2;
    panel.style.left=Math.max(gap,Math.min(innerWidth-w-gap,left))+'px';
    panel.style.top=Math.max(gap,Math.min(innerHeight-h-gap,top))+'px';
  }
  function open(node){
    const wait=panel.hidden?140:0;
    clearTimeout(timer);
    anchor=node;
    timer=setTimeout(()=>{
      if(!node.isConnected || !fill(node)) return hide();
      (node.closest('dialog')||document.body).append(panel);
      panel.hidden=false;
      place(node);
    },wait);
  }
  // Only a pointer that really moved opens it: cards sliding under a resting one do not.
  document.addEventListener('pointermove',e=>{
    if(e.pointerType==='touch') return;
    const rested=e.clientX===x && e.clientY===y;
    x=e.clientX;y=e.clientY;
    const node=e.buttons?null:find(e.target);
    if(node===anchor) return;
    if(!node) hide();
    else if(!rested) open(node);
  });
  document.addEventListener('focusin',e=>{
    const node=find(e.target);
    if(node?.matches(':focus-visible')) open(node);
    else hide();
  });
  document.documentElement.addEventListener('pointerleave',hide);
  for(const event of ['pointerdown','wheel','keydown']) document.addEventListener(event,hide,{passive:true});
  for(const event of ['blur','resize','hashchange']) window.addEventListener(event,hide);
  return {hide};
})();

// What ending the turn now would leave behind: a turn in which nothing was done (the server says when that is so), or an
// ability that can still be used. The second is asked about once in a turn, so a player who said no is not asked again.
let reminded='';
function leftBehind(){
  if(match.untouched)return 'You have not made a move this turn.';
  const turn=match.token+'/'+match.view.turn, ready=[...new Set(match.ask.choices.filter(m=>m.do==='activate_effect'&&!idleGift(m)).map(m=>m.card))];
  if(!ready.length || reminded===turn)return '';
  reminded=turn;
  const names=[...new Set(ready.map(id=>info(lookup(id)||{})?.name).filter(Boolean))];
  return names.length===1?'You can still use '+names[0]+'’s ability.':names.length===2?'You can still use the abilities of '+names.join(' and ')+'.':
    'You can still use the abilities of '+ready.length+' cards.';
}
async function press(choice){
  const asked=match;
  const left=match.ask.choices.find(m=>m.n===choice)?.do==='end_turn'?leftBehind():'';
  if(left){
    if(!await question('End your turn? '+left,'End turn'))return;
    // The match can have ended, or moved on in another window, behind the question.
    if(match.token!==asked.token || match.ask.decision!==asked.ask.decision || match.ask.kind!=='main')return;
  }
  return update({op:'move',choice});
}

$('#log').onclick=()=>show('<h2 id="title">Battle log</h2><section class="history">'+$('.history ol').outerHTML+'</section>');
$('#closeDialog').onclick=()=>dialog.close();
// Preview the actual cards affected by each choice, including duplicate copies.
function markMove(e) {
  const button = e.target.closest('main .move');
  if (!button) return;
  const highlight = e.type==='pointerover' || e.type==='focusin';
  for (const id of button.dataset.refs.split(' ')) {
    if (!id) continue;
    document.querySelectorAll('main [data-card="'+id+'"]').forEach(c=>{c.classList.toggle('preview',highlight);});
  }
}
for (const event of ['pointerover','pointerout','focusin','focusout']) {
  document.addEventListener(event,markMove);
}
document.addEventListener('click', e=>{
  const b=/** @type {Element} */(e.target).closest('button');
  if(!b || (busy && !pondering)) return;
  const d=b.dataset;
  if (b.id==='composeAnswer')composeAnswer(match.ask);
  if (d.move!==undefined) press(Number(d.move));
  if (d.answer!==undefined) update({op:'move',choice:Number(d.answer)});
  if (d.give) gifts.give(d.give==='all');
  if (d.choose) chooser.press(Number(d.choose),d.end);
  if (d.picks==='confirm') chooser.send();
  if (d.picks==='none') chooser.skip();
  if (d.picks==='reset') chooser.reset();
  if (d.tray) chooser.show(d.tray==='show');
  if (d.list==='log') $('#log').click();
  else if (d.list) tucked.show(d.list==='show');
  if (d.compose!==undefined) $('#composeAnswer')?.click();
  if (d.card) inspect(Number(d.card));
  if (d.seen!==undefined) show('<h2 id="title">Seen in '+playerLabel(false)+'’s hand</h2><p>You saw these cards go there, and they have not left.</p><ul class="seenList">'+
    (match.seen_hand||[]).map(number=>'<li>'+image({number})+'<div><h3>'+title({number})+'</h3><p>'+esc(info({number}).effect||'No effect.')+'</p>'+
      (info({number}).trigger?'<p>'+esc(info({number}).trigger)+'</p>':'')+'</div></li>').join('')+'</ul>');
  if (d.trash) show('<h2 id="title">'+(d.trash==='you'?'Your':playerLabel(false)+'’s')+' trash</h2><div class="pile">'+
    (match.view[d.trash].trash.map(c=>card(c)).join('')||'No cards here yet.')+'</div>');
  if (b.id==='nextRival'&&rivals.profile(match.settings)&&match.view.result?.winner===match.view.seat){
    const level=rivals.nextLevel(match.settings);
    if(level)update({op:'new',...match.settings,seed:null,level});
  }
  if (b.id==='rematch') update({op:'new',...match.settings,seed:null});
});
document.addEventListener('DOMContentLoaded',()=>window.hub ? hub.init() : update({op:'state'}));

// What the night sea knows of the table: where each card stands, how it stands, and its face. The faces are drawn into one
// texture, so the water can mirror them. The page is read on every frame while cards move, and not at all while they only
// ride the swell: those reads cost more than the drawing. Only faces already on the page are read, and never one of a hand
// on the table or of a Life pile.
const seaScene=(()=>{
  const MOST=16, LAMPS=12, HUSHED=8, cell=128, across=8;
  const atlas=document.createElement('canvas'), cells=new Map();
  atlas.width=atlas.height=cell*across;
  let fresh=true, resting=false, berth=null, spread=0, course=null, begun=0, ended=0, turn=0, count=0, rival=0, lie=null, at=0, listed=false, moving=0;
  const box=new Float32Array(MOST*4), mark=new Float32Array(MOST*4), lamp=new Float32Array(LAMPS*4), hush=new Float32Array(HUSHED*4), rings=[], pending=[];
  // How far down the rival's mirrors reach, where the next ones begin, and the lanterns from left to right.
  const bound=new Float32Array(4);
  // When each card came to stand here: its mirror comes up with it instead of appearing at once.
  let since=new Map();
  function face(img){
    const key=img?.getAttribute('src');
    if(!key || !img.complete || !img.naturalWidth)return -1;
    if(!cells.has(key)){
      if(cells.size>=across*across)cells.clear();
      const place=cells.size;
      cells.set(key,place);
      atlas.getContext('2d').drawImage(img,place%across*cell,Math.floor(place/across)*cell,cell,cell);
      fresh=true;
    }
    return cells.get(key);
  }
  // A layout box in the window. Unlike the drawn box it ignores the swell and a card's tilt, so the skyline holds still.
  function spot(node){
    let x=0,y=0;
    for(let n=node;n;n=/** @type {HTMLElement|null} */(n.offsetParent)){x+=n.offsetLeft;y+=n.offsetTop;}
    return {x,y,width:node.offsetWidth,height:node.offsetHeight};
  }
  const find=selector=>/** @type {HTMLElement|null} */($(selector));
  // The skyline and the moon [skyline, x, y, radius]. In a match the skyline runs behind the rival's Leader and the moon
  // stands over it. Before the first turn the moon stands between the two captains and the hand is dealt on the shore line.
  function goal(){
    const small=innerWidth<=800 || innerHeight<=620, lead=find('.side.opponent .leader');
    if(lead){
      const r=spot(lead);
      return [r.y+r.height*(small?.1:.36),r.x+r.width/2,small?r.y-(innerWidth>innerHeight?26:46):r.y-26,small?17:Math.min(50,r.width*.36)];
    }
    const duel=find('.opening .duel'), versus=find('.opening .duel i'), fan=find('.fan');
    if(!duel)return [innerHeight*.4,innerWidth/2,innerHeight*.18,small?24:50];
    const row=spot(duel), dealt=fan&&spot(fan), skyline=dealt?dealt.y+dealt.height*.5:innerHeight*.62;
    if(versus?.offsetWidth){const r=spot(versus);return [skyline,r.x+r.width/2,r.y+r.height/2,small?26:46];}
    // On a landscape phone the heading of the hand stands between the captains: the moon keeps to the gap beside it.
    const captain=find('.captain.you'), heading=find('.intro');
    if(!dealt || !captain || !heading)return [skyline,innerWidth/2,row.y+row.height/2,18];
    const left=spot(captain).x+captain.offsetWidth, right=spot(heading).x;
    return [skyline,(left+right)/2,row.y+row.height/2,Math.max(0,Math.min(18,(right-left)/2-6))];
  }
  // From the opening hand to the table the moon glides to its new place. Everything else is taken at once.
  function settle(now,still){
    if(lie?.there && listed && !still)return;
    const to=goal(), shape=innerWidth+'x'+innerHeight;
    if(!lie || still || lie.shape!==shape || !find('.side.opponent'))lie={shape,at:to};
    else {
      const step=1-Math.exp(-Math.min(.1,Math.max(0,now-at))*4.5);
      lie.at=lie.at.map((v,i)=>Math.abs(to[i]-v)<.2?to[i]:v+(to[i]-v)*step);
    }
    lie.there=lie.at.every((v,i)=>v===to[i]);
    at=now;
  }
  // The attack under decision, or the one that just ended, as a line over the water.
  function sail(now,still,live){
    if(!live){if(ended && now-ended>1.2){course=null;ended=0;}return;}
    const battle=match?.view.battle, on=battle && !match.view.result && ['attack','block','counter'].includes(battle.step);
    const a=on && $('.mat .board [data-card="'+battle.attacker+'"]'), b=on && $('.mat .board [data-card="'+battle.target+'"]');
    if(a && b){
      const pair=battle.attacker+'>'+battle.target;
      if(course?.pair!==pair || ended)begun=now;
      ended=0;
      course={pair,from:a.getBoundingClientRect(),to:b.getBoundingClientRect(),incoming:!!a.closest('.opponent')};
    } else if(course && !ended)ended=now;
    if(ended && (still || now-ended>1.2)){course=null;ended=0;}
  }
  // Moonlight is dimmed behind these words: they stand on the open water. Read again when the table or the window changes.
  function listen(){
    if(listed)return;
    listed=true;
    const small=innerWidth<=800 || innerHeight<=620;
    let i=0;
    for(const node of /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('.divide>span,.dock>.asked,.opening :is(.rivalLine,.hint)'+(small?',.side .stats,.side .resources':'')))){
      const r=node.getBoundingClientRect();
      if(!r.width || i>=HUSHED)continue;
      hush.set([r.x+r.width/2,r.y+r.height/2,r.width/2,r.height/2],i++*4);
    }
    hush.fill(0,i*4);
  }
  // still: one picture that is right at once, with nothing on its way.
  function read(now,still){
    const ours=match?.view.active_seat===match?.view.seat?1:-1;
    turn=still||!turn?ours:turn+(ours-turn)*.08;
    // Cards move while the table takes no input, while one is carried, and for a moment after the table was drawn.
    if(!listed || $('#game').inert || $('.floating'))moving=now+.6;
    const live=still || now<=moving;
    if(live){look(now,still);hidden=null;}
    resting=!live;
    sail(now,still,live);
    listen();
    for(const [x,y,strength] of pending.splice(0))if(!still)ring(x,y,now,strength);
    if(still)rings.length=0;
  }
  function look(now,still){
    let i=0;
    const here=new Map();
    // The rival's row first. A pixel of the water then asks only the row whose cards can reach it.
    bound.set([0,1e5,1e5,0]);
    for(const node of /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('.mat .opponent .board .card[data-card],.mat .you .board .card[data-card],.fan .card[data-card],.floating:has(img)'))){
      if(i>=MOST)break;
      const has=name=>node.classList.contains(name), flying=has('floating');
      // A card that is still being dealt shows its back, and one that waits for its deal behind the face-off is not there yet.
      if(has('lifted') || has('dealing') || getComputedStyle(node).visibility==='hidden')continue;
      const img=node.querySelector('img'), r=node.getBoundingClientRect(), wide=flying?r.width:Math.min(r.width,node.offsetWidth), tall=flying?r.height:node.offsetHeight;
      const key=flying?'':node.dataset.card, born=Math.min(now,since.get(key)??now);  // the still picture has a clock of its own
      if(key)here.set(key,born);
      const c=match && !flying?lookup(Number(key)):null, foot=r.y+r.height/2+tall/2;
      box.set([r.x+r.width/2,foot,wide/2,tall],i*4);
      if(node.closest('.opponent')){
        rival=i+1;
        bound[0]=Math.max(bound[0],foot+tall*1.05);
      } else bound[1]=Math.min(bound[1],foot-14);
      mark.set([face(img),c?.rested?1:0,has('legal')&&!node.closest('.fan')?1:0,still||flying?1:Math.min(1,(now-born)/.45)],i*4);
      i++;
    }
    since=here;
    count=i;
    if(!bound[0])rival=0;
    let j=0;
    for(const node of document.querySelectorAll('.mat .lifeTrack>i:not(.spent)')){
      if(j>=LAMPS)break;
      const r=node.getBoundingClientRect();
      if(!r.width)continue;
      lamp.set([r.x+r.width/2,r.y+r.height/2,r.width,node.classList.contains('shown')?2:1],j++*4);
      bound[2]=Math.min(bound[2],r.x-60);
      bound[3]=Math.max(bound[3],r.x+r.width+60);
    }
    lamp.fill(0,j*4);
    // The playmat comes up from the water once its owner has a row to lay it under.
    const row=find('.mat .you .board'), lead=row&&find('.mat .you .leader');
    if(lead){
      const l=spot(lead), r=spot(row);
      if(!berth)spread=now;
      berth=[l.x+l.width/2,l.y+l.height,Math.max(r.width*.52,l.width*3.2),l.height];
    } else berth=null;
  }
  // A card landing, a hit or a press sends rings over the water.
  function ring(x,y,now,strength=1){rings.push([x,y,now,strength]);if(rings.length>4)rings.shift();}
  document.addEventListener('ripple',e=>{
    const {x,y,strength}=/** @type {CustomEvent} */(e).detail;
    pending.push([x,y,strength]);
    if(pending.length>4)pending.shift();
  });
  // What no light reaches: the middle of every card that lies still, and an upright phone's list of moves. The water behind it is
  // not drawn, which pays for the weather and the playmat. While anything may move there is no such place.
  /** @type {number[][]|null} */
  let hidden=null;
  const nothing=/** @type {number[][]} */([]);
  function covers(){
    if(hidden)return hidden;
    hidden=[];
    // A full hand scrolls inside its strip, which cuts the cards at its ends.
    const strip=find('.hand>div')?.getBoundingClientRect();
    for(const node of /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('.mat :is(.board,.hand) .card[data-card]'))){
      const img=node.querySelector('img'), r=node.getBoundingClientRect(), wide=node.offsetWidth, tall=node.offsetHeight;
      if(!img?.complete || !img.naturalWidth || node.classList.contains('lifted') || node.classList.contains('dealing'))continue;
      // Clear of its round corners, of the swell, and of the lean of a rested card.
      const rim=4+wide*.05+(node.classList.contains('rested')||node.querySelector('.rest')?tall*.09:0);
      const inHand=strip && !!node.closest('.hand'), left=r.x+r.width/2-wide/2+rim, right=r.x+r.width/2+wide/2-rim;
      const place=[inHand?Math.max(left,strip.left):left,r.y+r.height/2-tall/2+rim,inHand?Math.min(right,strip.right):right,r.y+r.height/2+tall/2-rim];
      if(place[0]<place[2] && place[1]<place[3])hidden.push(place);
    }
    const list=upright.matches && find('.table>aside');
    if(list){const r=list.getBoundingClientRect();hidden.push([r.left,r.top+r.height*.14+2,r.right,r.bottom]);}
    return hidden;
  }
  const upright=matchMedia('(max-width:800px) and (orientation:portrait)');
  const changed=()=>{listed=false;hidden=null;};
  document.addEventListener('waterchange',changed);
  document.addEventListener('scroll',changed,{capture:true,passive:true});
  return {changed,atlas,box,mark,lamp,hush,rings,settle,read,ring,
    stale(){const was=fresh;fresh=false;return was;},
    get turn(){return turn;},
    covers(){return resting?covers():nothing;},
    get rows(){return [rival,count];},
    bound,
    get lie(){return lie.at;},
    berth(now,still){return berth?[...berth,still?1:Math.min(1,(now-spread)/1.2)]:[0,0,0,0,0];},
    heading(now,still){return course?[ended?Math.max(0,1-(now-ended)/1.2):1,still?1:now-begun,course.incoming?1:0]:[0,0,0];},
    course(){return course?[course.from.x+course.from.width/2,course.from.bottom,course.to.x+course.to.width/2,course.to.bottom]:[0,0,0,0];}};
})();

// The sea's own surface, worked out once for the ocean and for the light that card effects throw on it (effects.js).
let bed=null;
function shallows() {
  if (bed) return bed;
  // A periodic field of surface slopes. Sum directional waves once, then
  // sample at different scales and velocities to separate swell from ripples.
  const size = 256, slopes = new Float32Array(size*size*2);
  let seed = 93;
  const rand = () => { seed = seed*16807 % 2147483647; return seed/2147483647; };
  const wave = Float32Array.from({length:size}, (_,i)=>Math.cos(i*2*Math.PI/size));
  for (let k=0; k<96; k++) {
    const a = rand()*Math.PI, f = 3*Math.pow(7,rand());
    const dx = Math.round(f*Math.cos(a)), dy = Math.round(f*Math.sin(a));
    const phase = Math.floor(rand()*size), strength = 8*Math.pow(4/f,.32);
    let i = 0;
    for (let y=0; y<size; y++) {
      let j = phase+y*dy;
      for (let x=0; x<size; x++,j+=dx) {
        const slope = wave[j & 255]*strength/f;
        slopes[i++] += slope*dx;
        slopes[i++] += slope*dy;
      }
    }
  }
  // Focus refracted light onto a shallow seabed. Accumulating rays in a
  // periodic tile lets the shader sample the bright folds without a ray march.
  const light = new Float32Array(size*size);
  for (let i=0; i<light.length; i++) {
    const x=i%size, y=Math.floor(i/size);
    const right=y*size+(x+1)%size, down=(i+size)%light.length;
    for (let u=0; u<1; u+=.25) for (let v=0; v<1; v+=.25) {
      const sx=slopes[i*2]*(1-u-v)+slopes[right*2]*u+slopes[down*2]*v;
      const sy=slopes[i*2+1]*(1-u-v)+slopes[right*2+1]*u+slopes[down*2+1]*v;
      const rx=Math.floor(x+u+.11*sx)&255, ry=Math.floor(y+v+.11*sy)&255;
      light[ry*size+rx]++;
    }
  }
  bed={size,slopes,light};
  return bed;
}

// The chart stays visible if a device cannot render the water layer.
function ocean(canvas) {
  const gl = canvas.getContext('webgl', {antialias:false, depth:false, powerPreference:'low-power'});
  // One flat tint for each environment stands in for the water (table.css).
  document.body.classList.toggle('dry',!gl);
  if (!gl) return;

  const bed = seas.surface(gl);
  const program = gl.createProgram();
  function attach(type, source) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader,source);
    gl.compileShader(shader);
    gl.attachShader(program,shader);
  }
  attach(gl.VERTEX_SHADER, `
    attribute vec2 pos;
    varying vec2 uv;
    void main(){ uv=pos*.5+.5; gl_Position=vec4(pos,0.,1.); }`);
  attach(gl.FRAGMENT_SHADER, `
    precision highp float;
    varying vec2 uv;
    uniform float time, aspect, environment;
    uniform sampler2D surface;
    uniform vec3 splash;
    vec2 slope(vec2 p){return texture2D(surface,p).rg-.5;}
    void main(){
      float depth=1.0/(1.35-uv.y*.70);
      vec2 p=vec2((uv.x-.5)*aspect,uv.y*1.45)*depth;
      // Different phase velocities give the long waves time to overtake
      // the short ones. Horizontal displacement sharpens their crests.
      vec2 drift=vec2(.022,-.032)*time;
      vec2 a=slope(.36*p+drift);
      vec2 b=slope(.81*p-.05*a+vec2(-.029,-.016)*time);
      vec2 q=p-.075*a-.043*b;
      vec2 ripple=slope(q*1.86+time*vec2(.025,-.05));
      vec2 n=a*.62+b*.49+.32*ripple
             +.2*slope(q*4.65+time*vec2(-.045,-.019))
             +.13*slope(q*10.4-time*.075);
      // A tap produces a dispersing ring in the same surface normals,
      // so both the seabed and the specular reflection respond to it.
      float age=time-splash.z;
      if(age>0. && age<2.4){
        vec2 delta=(uv-splash.xy)*vec2(aspect,1.24);
        float radius=length(delta);
        float front=radius-age*.23;
        float envelope=exp(-front*front*220.)*smoothstep(0.,.17,age)*(1.-smoothstep(.15,2.4,age));
        n+=delta/max(radius,.001)*.19*envelope*sin(154.*front+.9*a.x);
      }
      vec3 normal=normalize(vec3(n.x,n.y*1.32,1.));
      vec3 eye=normalize(vec3(-p.x*.5,-1.25,1.03/depth));
      vec3 sky=reflect(-eye,normal);
      float fresnel=.02+.98*pow(1.-clamp(dot(normal,eye),0.,1.),4.);
      float sun=max(dot(sky,normalize(vec3(-.35,.87,.46))),0.);
      vec2 floorUV=p+.061*n;
      float shelf=smoothstep(.23,.63,abs(uv.x-.5)+.12*sin(uv.y*5.+.8)
                         +.08*slope(floorUV*.34).y);
      float caustic=texture2D(surface,floorUV*.58+.33*drift).b
                   *texture2D(surface,floorUV*.92-.41*drift).b;
      vec3 sea=mix(vec3(.008,.075,.158),vec3(.02,.36,.49),smoothstep(-.51,.56,a.y+b.y*.42));
      sea+=shelf*(vec3(.015,.32,.26)+vec3(.37,.88,.67)*caustic*2.);
      float crest=smoothstep(.31,.72,a.y+b.y*.62+ripple.y*.22);
      sea+=vec3(.035,.225,.164)*crest*(.65+.35*sky.y);
      vec3 reflection=mix(vec3(.79,.97,1.),vec3(.07,.39,.63),smoothstep(.0,.68,sky.z));
      vec3 water=mix(sea,reflection,.65*fresnel);
      water+=vec3(.27,.57,.67)*pow(sun,24.)*.48;
      water+=vec3(1.,.94,.79)*(.62*pow(sun,240.)+1.18*pow(sun,1300.));
      if(environment==1.) water=mix(water.bgr*vec3(1.45,.72,.5),vec3(.15,.04,.22),.35)+vec3(.42,.16,.03)*pow(sun,19.);
      if(environment==2.) water=vec3(.022,.036,.105)+water.b*vec3(.19,.36,.74)+vec3(.6,.63,.85)*pow(sun,165.);
      if(environment==3.) water=mix(vec3(dot(water,vec3(.25,.45,.3))),water,.22)*vec3(.62,.74,.78)+vec3(.012,.026,.034);
      if(environment==4.) water=vec3(.010,.022,.060)+water.g*water.g*vec3(.06,1.15,.62)+water.b*vec3(.11,.02,.24)+vec3(.5,.75,.68)*pow(sun,165.);
      if(environment==5.) water=vec3(.050,.052,.105)+water.b*vec3(.34,.31,.46)+vec3(.34,.17,.12)*pow(sun,12.);
      gl_FragColor=vec4(water,1.);
    }`);
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program,gl.LINK_STATUS)) return;
  gl.useProgram(program);
  const whole=gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER,whole);
  gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);
  const pos=gl.getAttribLocation(program,'pos'), time=gl.getUniformLocation(program,'time');
  gl.enableVertexAttribArray(pos);
  gl.vertexAttribPointer(pos,2,gl.FLOAT,false,0,0);

  // The night sea has its own water: the same slopes, drawn as the scene of this match in the captain's environment (seas.js).
  const sea=seas.painter(gl,pos,bed);
  const chosen=kind=>Number(document.body.dataset[kind])||0;
  function table(now,still){
    seaScene.settle(now,still);
    seaScene.read(now,still);
    sea.draw(seaScene,{width:canvas.clientWidth,height:canvas.clientHeight,now,still,sky:chosen('sky'),mat:chosen('mat')});
    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER,whole);
    gl.vertexAttribPointer(pos,2,gl.FLOAT,false,0,0);
  }
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  let frame, last=0, elapsed=0;
  // Where the night sea is drawn, and when it stands still: also with motion off, because its cards and lights belong to the match.
  const atTable=()=>night() && ['table','duel','watch'].includes(document.body.dataset.screen);
  const calm=()=>reduced.matches || document.body.classList.contains('calm') || atTable() && document.body.dataset.motion==='off';
  // Frames that come late make the scene cheaper, a step at a time and for this visit: first the cards stop riding the
  // swell, then the picture gets coarser, down to half its width.
  let share=1, lateness=0;
  function pace(gap){
    if(gap>400)return;
    lateness+=((gap>45?1:0)-lateness)*.03;
    const {classList}=document.body;
    if(lateness<.5 || share<=.5)return;
    lateness=0;
    if(atTable() && !classList.contains('moored')){classList.add('moored');return;}
    share=Math.max(.5,share*.75);
    fit();
  }
  const splash=gl.getUniformLocation(program,'splash');
  gl.uniform3f(splash,0,0,-3);
  // Still water keeps still: a ring in it would stand there until something else redraws the sea.
  function ripple(x,y){
    if (calm()) return;
    seaScene.ring(x,y,elapsed);
    gl.uniform3f(splash,x/canvas.clientWidth,1-y/canvas.clientHeight,elapsed);
  }
  document.addEventListener('pointerdown',event=>{
    if (!dialog.open && /** @type {Element} */(event.target).closest('main')) ripple(event.clientX,event.clientY);
  });
  // A heavy card or a Leader's hit moves the sea itself (effects.js).
  document.addEventListener('swell',event=>{
    const {x,y}=/** @type {CustomEvent<{x: number, y: number}>} */(event).detail;
    ripple(x,y);
  });
  function draw(){
    cancelAnimationFrame(frame);
    if (document.hidden || gl.isContextLost()) return;
    if (document.body.classList.contains('hasArena'))return;
    const now=performance.now(), still=calm(), away=atTable();
    if(!still && last)pace(now-last);
    if(away!==document.body.classList.contains('atSea'))fit();
    elapsed+=Math.min(80,now-last)/1000;
    last=now;
    document.body.classList.toggle('atSea',away);
    // A still night sea is always the same picture, whenever it is drawn.
    if(away)table(still?40:elapsed,still);
    else {
      gl.uniform1f(time,elapsed);
      gl.uniform1f(gl.getUniformLocation(program,"environment"),chosen('sky'));
      gl.drawArrays(gl.TRIANGLES,0,3);
    }
    if (!still) frame=requestAnimationFrame(tick);
  }
  function tick(now){
    if (now-last<28) frame=requestAnimationFrame(tick);
    else draw();
  }
  function fit(){
    const w=canvas.clientWidth,h=canvas.clientHeight;
    // The night sea asks more of each pixel, and its water is soft: it is drawn a little coarser.
    const scale=Math.min(devicePixelRatio, Math.sqrt((atTable()?880000:1350000)/(w*h)))*share;
    canvas.width=Math.round(w*scale);
    canvas.height=Math.round(h*scale);
    gl.viewport(0,0,canvas.width,canvas.height);
    gl.uniform1f(gl.getUniformLocation(program,'aspect'),w/h);
  }
  new ResizeObserver(()=>{fit();document.dispatchEvent(new Event('waterchange'));}).observe(canvas);
  // A new window size reaches the cards and the words over the next frames, so they are watched: a still sea follows them.
  // Their last step can be a move without a new size, which nothing reports, so it is drawn once more when they rest.
  let rest=0;
  const follow=()=>{seaScene.changed();if(calm() && atTable())draw();};
  const laid=new ResizeObserver(()=>{follow();clearTimeout(rest);rest=setTimeout(follow,200);});
  document.addEventListener('waterchange',()=>{
    laid.disconnect();
    if(atTable())for(const node of document.querySelectorAll('.mat,.mat .leader,.divide>span,.opening,.opening .duel,.fan .card:first-child'))laid.observe(node);
  });
  // A lost picture leaves the chart, as on a device without WebGL.
  canvas.addEventListener('webglcontextlost',()=>{document.body.classList.remove('atSea');document.body.classList.add('dry');});
  reduced.addEventListener('change',draw);
  document.addEventListener('waterchange',draw);
  document.addEventListener('visibilitychange',draw);
}
ocean($('#ocean'));
