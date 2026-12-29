'use strict';
// Each browser tab keeps its seat through reloads. The invitation code alone
// is sufficient to join an empty seat, never to read an occupied one.
const lobby=(()=>{
  const key='grandline.room';
  let sharedAddress=null, fallbackAddress=null, awayAddress=null, remembered;
  // The Bonjour name stays the same when the Mac's number address changes. The number is shown too, and the
  // Tailscale address for friends away from home when this Mac is on a tailnet.
  function addresses(hash){
    const rows=[[sharedAddress===awayAddress?'Away from home':'Same Wi-Fi',sharedAddress]];
    if(fallbackAddress&&fallbackAddress!==sharedAddress)rows.push(['Same Wi-Fi, by number',fallbackAddress]);
    if(awayAddress&&awayAddress!==sharedAddress)rows.push(['Away from home',awayAddress]);
    return '<div class="addresses">'+rows.map(([label,address])=>'<div><span><small>'+label+'</small><span class="address">'+
      esc(address.replace('#lobby',hash)).replace(/[?#]/,'<wbr>$&')+'</span></span><button type="button" data-copy aria-label="Copy the '+label+' address">Copy</button></div>').join('')+'</div>';
  }
  function announce(text){
    const notice=$('#notice');
    notice.hidden=false;notice.textContent=text;
    setTimeout(()=>{if(notice.textContent===text)notice.hidden=true;},1800);
  }
  document.addEventListener('click',async e=>{
    const button=/** @type {Element} */(e.target).closest('[data-copy]');
    if(!button)return;
    const shown=button.parentElement.querySelector('.address');
    let copied=true;
    try{await navigator.clipboard.writeText(shown.textContent);}
    catch{
      // Clipboard access can be refused: copy the selected text instead, and leave it selected if that fails too.
      const range=document.createRange(),chosen=getSelection();
      range.selectNodeContents(shown);
      chosen.removeAllRanges();chosen.addRange(range);
      copied=document.execCommand('copy');
      if(copied)chosen.removeAllRanges();
    }
    announce(copied?'Copied':'The address is selected: copy it with ⌘C, Ctrl+C or a long press.');
  });
  let seat=null,room=null,clock,version=0,changing=false,library;
  // held: the newest state that arrived behind an open dialog. flight: the one poll on its way.
  let held=null,flight=null;
  try{seat=JSON.parse(sessionStorage.getItem(key));}catch{}
  function store(value){
    seat=value;
    try{sessionStorage.setItem(key,JSON.stringify(value));}catch{}
    // Once a seat is taken an invitation in the address has done its work.
    if(value)history.replaceState(null,'',location.pathname+location.hash);
  }
  function depart(){
    if(!seat||!room?.queue||changing)return;
    if(room.finished && location.hash!=='#duel'){
      send('leave').catch(()=>{});
      store(null);room=null;
    }else if(!room.started && !['#lobby','#duel'].includes(location.hash)){
      const previous=seat;
      send('cancel').then(result=>{
        if(previous===seat&&result.left){store(null);room=null;}
      }).catch(()=>{});
    }
  }
  function stop(){
    clearTimeout(clock);
    version++;
    held=null;
    flight?.abort();flight=null;
    controls();
  }
  // A private table has no winner when one player leaves, so there the control says what it does instead.
  function controls(){
    const button=$('#concede');
    const solo=location.hash==='#table'&&!!match&&!match.players&&!match.view.result;
    button.hidden=!(solo||seat&&room?.started&&!room.finished&&location.hash==='#duel');
    const label=solo||room?.queue?'Concede':'End table';
    button.querySelector('span').textContent=button.title=label;
    button.setAttribute('aria-label',label);
    $('#rival').hidden=!(seat&&room?.conduct&&location.hash==='#duel');
    // The server says where moves can be taken back, and when: never in a match for a prize or against a person.
    const back=$('#takeback');
    back.hidden=!solo||match.takeback===undefined;
    back.disabled=!match?.takeback;
  }
  async function send(op,data={},controller=new AbortController()){
    const timer=setTimeout(()=>controller.abort(),10000);
    try{
      const response=await fetch('/room',{method:'POST',signal:controller.signal,headers:{'Content-Type':'application/json'},
        body:JSON.stringify({key:seat?.key,code:seat?.code,op,...data,profileDevice:harbor.device})});
      const result=await response.json();
      if(!response.ok)throw Error(result.error);
      if(result.state?.view.result&&harbor.device)await harbor.refresh();
      return result;
    }catch(error){
      if(error.name==='AbortError'||error instanceof TypeError||error instanceof SyntaxError)
        throw Error(seat?'Connection interrupted. Reconnecting…':'Cannot reach this table. Try again.');
      throw error;
    }finally{clearTimeout(timer);}
  }
  function report(error){
    const box=$('#roomStatus') || $('#notice');
    box.hidden=false;
    box.textContent=error.message;
    if(!$('#roomStatus')){
      const back=document.createElement('button');
      back.textContent='Lobby';
      back.onclick=()=>location.hash='lobby';
      box.append(back);
    }
  }
  // A private table's address carries its code: /?code=ABC234#friends. It stays there until this device takes a seat, so a
  // friend can reload or name their captain first.
  function invitation(){
    const code=new URLSearchParams(location.search).get('code')||'';
    return /^[A-HJ-NP-Z2-9]{6}$/i.test(code)?code.toUpperCase():'';
  }
  function friendBook(deck){
    const root=document.createElement('section');
    root.className='friendBook';
    root.innerHTML='<div class="friendTop"><h2>Friends</h2><span id="friendMode">Use your captain profile on this host</span></div>'+
      '<button type="button" id="enableBook">Connect this device</button><p id="friendHint">Use a local tag to add friends and accept challenges on this host.</p><div id="friendTools" hidden>'+
      '<div class="friendTools"><label>Your friend tag <output id="friendTag"></output></label>'+
      '<form id="friendRequest"><input aria-label="Friend tag" maxlength="16" pattern="[a-fA-F0-9]{16}" required placeholder="Friend’s 16-digit tag" autocomplete="off">'+
      '<button>Add friend</button></form></div><div id="friendList"></div></div><p id="socialStatus" role="status"></p>';
    const codePanel=$('.roomActions');
    const tabs=document.createElement('div');
    tabs.className='crewTabs friendTabs';
    tabs.innerHTML='<button type="button" id="contactsTab">Friends</button><button type="button" id="codesTab">Private code</button>';
    const area=document.createElement('div');
    area.className='friendArea';
    codePanel.replaceWith(area);
    area.append(tabs,codePanel,root);
    function choose(contacts){
      root.hidden=!contacts;codePanel.hidden=contacts;
      $('#roomCode').disabled=contacts;
      $('#contactsTab').setAttribute('aria-pressed',contacts);
      $('#codesTab').setAttribute('aria-pressed',!contacts);
    }
    $('#contactsTab').onclick=()=>choose(true);
    $('#codesTab').onclick=()=>choose(false);
    choose(!trial.early()&&!invitation());
    if(library.desktop){
      const connect=document.createElement('button');
      connect.type='button';connect.textContent='Share this table';
      connect.onclick=async()=>{
        try{
          await share();
          connect.hidden=true;
          $('.roomPanel').insertAdjacentHTML('beforeend',addresses('#friends'));
          $('.addresses').scrollIntoView({block:'nearest'});
        }catch(error){report(error);}
      };
      $('#roomArt').nextElementSibling.append(connect);
    }
    const deviceKey='grandline.friends.device.v1';
    let device,refresh,pending=false,last='';
    // A linked device uses its captain's key, so friendships stay with the captain.
    try{device=harbor.device||localStorage.getItem(deviceKey);}catch{}
    const status=$('#socialStatus');
    const button=(id,action,text,disabled=false)=>'<button type="button" data-peer="'+id+'" data-social="'+action+'" '+
      (disabled?'disabled':'')+'>'+text+'</button>';
    function person(p){
      let actions,detail;
      if(p.status==='incoming'){
        detail='Friend request';
        actions=button(p.tag,'accept','Accept')+button(p.tag,'remove','Decline');
      }else if(p.status==='sent'){
        detail='Request sent';actions=button(p.tag,'remove','Cancel');
      }else if(p.challenge){
        const incoming=p.challenge==='incoming';
        detail=incoming?'Extra challenge':'Waiting for reply';
        actions=(incoming?button(p.tag,'play','Play with selected deck',!p.online):'')+button(p.tag,'cancel',incoming?'Decline':'Cancel');
      }else{
        detail=p.online?'Available':'Offline';
        actions=button(p.tag,'challenge','Challenge',!p.online)+button(p.tag,'remove','Remove');
      }
      return '<article><div><strong>'+esc(p.name)+'</strong><small>'+esc(p.tag)+' · '+detail+'</small></div>'+actions+'</article>';
    }
    async function sync(action='list',friend=''){
      if(!root.isConnected||!device||pending||seat)return;
      pending=true;clearTimeout(refresh);
      try{
        const snapshot=await send('friends',{action,friend,device,...crew.identity(),
          ...(['challenge','play'].includes(action)?{deck:deck()}:{})});
        if(!root.isConnected||seat)return;
        if(snapshot.seat){
          store(snapshot.seat);room=null;location.hash='duel';return;
        }
        $('#enableBook').hidden=true;$('#friendHint').hidden=true;
        $('#friendTools').hidden=false;
        $('#friendTag').textContent=snapshot.tag;
        $('#friendMode').textContent=snapshot.persistent?'Saved on this host · Extra':'Session only · Extra';
        $('#contactsTab').textContent=snapshot.contacts.some(p=>p.status==='incoming'||p.challenge==='incoming')?'Friends •':'Friends';
        const next=JSON.stringify(snapshot.contacts);
        if(last!==next){
          $('#friendList').innerHTML=snapshot.contacts.map(person).join('')||'<p>Share your tag with a friend on this server. Both open Friends to play.</p>';
          last=next;
        }
        if(action!=='list')status.textContent=action==='challenge'?'Challenge sent · expires in 90 seconds':'';
      }catch(error){if(root.isConnected)status.textContent=error.message;}
      finally{
        pending=false;
        if(root.isConnected&&!seat)refresh=setTimeout(()=>sync(),document.hidden?6000:2500);
      }
    }
    $('#enableBook').onclick=async()=>{
      try{
        if(harbor.needed(crew.identity()))return;
        if(!device){
          const id=Array.from(crypto.getRandomValues(new Uint8Array(32)),b=>b.toString(16).padStart(2,'0')).join('');
          localStorage.setItem(deviceKey,id);device=id;
        }
        await sync();
      }catch{status.textContent='Device storage unavailable. You can still use a private code.';}
    };
    $('#friendRequest').onsubmit=e=>{
      e.preventDefault();const input=e.currentTarget.querySelector('input');
      sync('request',input.value);input.value='';
    };
    root.onclick=async e=>{
      const target=/** @type {HTMLElement|null} */(/** @type {Element} */(e.target).closest('[data-social]'));
      if(!target||pending)return;
      const {social,peer}=target.dataset;
      if(social==='remove'&&target.textContent==='Remove'){
        if(!await question('Remove this friend from both lists?','Remove'))return;
        // The list may have been redrawn or a request started while the question was open.
        if(pending||!root.isConnected)return;
      }
      sync(social,peer);
    };
    if(device&&!(library.publicHost&&!harbor.profile))sync();
  }
  function form(){
    const invited=invitation();
    const eligible=library.formats.decks.filter(d=>!d.problems.length);
    const options=eligible.map(s=>decks.option(s.id,s.event?library.cards[s.leader].name+' · '+s.name:s.id+' · '+library.cards[s.leader].name))
      .concat(decks.specs().map(d=>decks.option(d.id,d.name))).join('');
    $('#pageBody').innerHTML='<div class="pageTitle"><h1>Play a friend</h1><a href="#lobby">Find match</a><a href="#profile" class="roomIdentity">'+
      esc(crew.identity().name)+' · Edit profile</a></div>'+
      '<div class="roomPanel"><section><img id="roomArt" alt=""><div><label>Your deck<select id="roomDeck">'+options+
      '</select></label><p id="roomStatus" role="status">Private challenge · Extra</p></div></section>'+
      '<form class="roomActions"><div><h3>Invite a friend</h3><label>First turn<select id="roomFirst">'+decks.option('roll','Roll for choice')+
      decks.option('host','Host')+decks.option('guest','Guest')+'</select></label><button type="button" '+(invited?'':'class="gold" ')+'id="hostRoom">'+(trial.early()?'Open a table and get a link':'Get friend code')+'</button></div>'+
      '<div><h3>Accept invitation</h3><label>Friend code<input id="roomCode" required maxlength="6" placeholder="6 letters or digits" autocomplete="off" value="'+invited+'"></label>'+
      '<button '+(invited?'class="gold" ':'')+'id="joinRoom">Join friend</button></div></form></div>';
    const deck=()=>{
      const id=$('#roomDeck').value;
      const preset=eligible.find(d=>d.id===id);
      return preset?{leader:preset.leader,cards:preset.cards}:decks.specs().find(d=>d.id===id).deck;
    };
    $('#roomDeck').onchange=()=>{
      const spec=deck();
      const n=spec.leader||library.starters.find(d=>d.id===spec).leader;
      $('#roomArt').src='/art/'+n;
    };
    if(remembered && [...$('#roomDeck').options].some(o=>o.value===remembered))$('#roomDeck').value=remembered;
    $('#roomDeck').onchange();
    friendBook(deck);
    $('#hostRoom').onclick=()=>harbor.needed(crew.identity())||change('create',{...crew.identity(),deck:deck(),first:$('#roomFirst').value});
    $('.roomActions').onsubmit=e=>{
      e.preventDefault();
      if(harbor.needed(crew.identity()))return;
      change('join',{...crew.identity(),deck:deck(),code:$('#roomCode').value.trim().toUpperCase()});
    };
    if(invited)$('#roomCode').focus();
  }
  async function share(){
    const response=await fetch('/desktop/share',{method:'POST',headers:{'Content-Type':'application/json'}});
    const result=await response.json();
    if(!response.ok)throw Error(result.error);
    sharedAddress=result.url;
    fallbackAddress=result.fallback||null;
    awayAddress=result.away||null;
    try{sessionStorage.setItem('grandline.share',JSON.stringify([sharedAddress,fallbackAddress,awayAddress]));}catch{}
  }
  async function find(catalog,mode,deck,selection){
    if(seat){
      if(location.hash==='#lobby')open(catalog);
      else location.hash='lobby';
      return;
    }
    if(changing||harbor.needed(crew.identity()))return;
    library=catalog;
    const button=$('#findMatch');
    const current=version;
    changing=true;
    button.disabled=true;
    try{
      if(catalog.desktop)await share();
      if(current!==version)return;
      const response=await send('find',{...crew.identity(),mode,deck});
      store({key:response.key,code:response.code,selection});
      room=null;
      if(current!==version){
        const result=await send('cancel');
        if(result.left)store(null);
        return;
      }
      if(response.started)location.hash='duel';
      else if(location.hash==='#lobby'){
        // Without the key it equals the first poll's reply, which then has nothing to redraw under the player's hand.
        const {key:unused,...found}=response;
        showSearch(found);
      }
      else location.hash='lobby';
    }catch(error){
      button.disabled=false;
      const status=$('#roomStatus');
      if(status)status.textContent=error.message;
      else button.textContent=error.message;
    }finally{changing=false;schedule();}
  }
  function showSearch(data){
    room=data;
    const who=room.players[room.seat-1];
    const title=(selection.modes[seat.selection?.mode]||selection.modes[room.queue])[0];
    if(!sharedAddress && library.desktop)try{[sharedAddress,fallbackAddress,awayAddress]=JSON.parse(sessionStorage.getItem('grandline.share'))||[];}catch{}
    const format=room.queue==='extra'?'#lobby':'?format='+room.queue+'#lobby';
    const host=sharedAddress && library.desktop?addresses(format):'';
    $('#app').innerHTML='<main class="searchSea"><div class="seats searchCrew"><div class="stackFace"><img src="/art/'+who.leader+'" alt=""></div>'+
      '<div><small>'+esc(title)+' · Best of one</small><h1>Finding a player</h1><p>'+esc(library.cards[who.leader].name)+'</p>'+
      '<div class="tideLine"></div><p id="roomStatus" role="status">Waiting for another player in this format.</p>'+host+
      '<button id="cancelSearch">Cancel</button>'+(trial.early()?'<button id="soloInstead">Play the computer instead</button>':'')+'</div></div></main>';
    // Leaving this page gives the place in the queue up.
    if(trial.early())$('#soloInstead').onclick=()=>{location.hash='play';};
    $('#cancelSearch').onclick=()=>change('cancel');
  }
  function reset(previous){
    if(location.hash==='#friends')form();
    else if(location.hash==='#lobby')selection.render(library,true,previous);
    else location.hash='lobby';
  }
  async function resign(){
    const asked=room;
    if(!await (asked.queue?question('Concede this battle? Your opponent will win.','Concede'):
      question('End this multiplayer table for both players?','End table')))return;
    // A move may still be landing on the board. Its animation must not swallow the answer.
    while(changing||busy)await new Promise(resolve=>setTimeout(resolve,40));
    // Polling may have moved the room on: a finished or different battle is not conceded.
    if(room&&room.code===asked.code&&!room.finished)change('leave');
  }
  $('#concede').onclick=()=>location.hash==='#table'?concede():resign();
  $('#takeback').onclick=()=>takeBack();
  // Only a host open to everyone offers this, and it needs no words from the player: there is no chat to quote.
  $('#rival').onclick=()=>{
    const {code,key}=seat, name=match?.players?playerName(false):'Opponent';
    const reasons=[['name','Offensive name'],['stalling','Stalling on purpose'],['cheating','Cheating'],['other','Something else']];
    show('<form class="conduct"><h2 id="title">Report or block '+esc(name)+'</h2><fieldset><legend>What happened?</legend>'+
      reasons.map(([id,label])=>'<label><input type="radio" name="reason" value="'+id+'">'+label+'</label>').join('')+'</fieldset>'+
      '<label><input type="checkbox" name="block">Never match me with this player again</label>'+
      '<p role="status">The match goes on. They are not told.</p><button class="gold" disabled>Send</button></form>');
    const form=/** @type {HTMLFormElement} */($('.conduct')), sending=form.querySelector('button'), status=form.querySelector('p');
    const chosen=()=>{const data=new FormData(form);return {reason:data.get('reason'),block:data.has('block')};};
    form.onchange=()=>{const {reason,block}=chosen();sending.disabled=!reason&&!block;};
    form.onsubmit=async event=>{
      event.preventDefault();
      const {reason,block}=chosen();
      sending.disabled=true;
      try{
        await send(reason?'report':'block',{code,key,...(reason?{reason,block}:{})});
        form.querySelector('fieldset').disabled=true;
        /** @type {HTMLInputElement} */(form.querySelector('[name=block]')).disabled=true;
        sending.hidden=true;
        status.textContent=(reason?'Report sent. ':'')+(block?'You will not be matched again.':'');
      }catch(error){status.textContent=error.message;sending.disabled=false;}
    };
  };
  function waiting(){
    if(room.queue){
      if(!room.started)return showSearch(room);
      if(!room.finished){
        $('#pageBody').innerHTML='<div class="quiet seats"><h2>Battle in progress</h2><a href="#duel">Resume battle</a><button id="leaveRoom">Concede</button></div>';
        $('#leaveRoom').onclick=resign;
      }else{
        $('#pageBody').innerHTML='<div class="quiet seats"><h2>Battle complete</h2><a class="roomReturn" href="#duel">View result</a></div>';
      }
      return;
    }
    const panels=[0,1].map(i=>{
      const p=room.players[i];
      const badge=i===0?'Host':'Guest';
      return '<section class="seat">'+(p?'<img src="/art/'+p.leader+'" alt=""><div><small><img class="seatPhoto" src="/thumb/'+p.face+'" alt="">'+badge+(room.seat===i+1?' · You':'')+
        '</small><h3>'+esc(p.name)+'</h3><span>'+esc(library.cards[p.leader].name)+'</span><b>'+(p.online?'Connected':'Reconnecting…')+'</b></div>':
        icon('people')+'<strong>Waiting for guest</strong>')+'</section>';
    }).join('');
    const ready=room.players.length===2&&room.players.every(p=>p.online);
    const start=room.departed?'<span>Friend left</span>':room.finished?'<button id="rematchFriend" class="gold" '+
      (room.rematch?.[room.seat-1]?'disabled>Waiting for friend':room.rematch?.some(Boolean)?'>Accept rematch':'>Rematch')+'</button>':room.started?'<a class="roomReturn" href="#duel">Return to match</a>':
      room.seat===1?'<button id="beginRoom" class="gold" '+(ready?'':'disabled')+'>Start match</button>':'<span>Waiting for host</span>';
    $('#pageBody').innerHTML='<div class="pageTitle"><h1>Private table</h1><div class="invite"><small>Friend code</small><strong>'+
      esc(room.code)+'</strong></div></div><div class="seats">'+panels+'</div><div class="roomFoot"><button id="leaveRoom">'+
      (room.started?'End table':room.seat===1?'Close room':'Leave room')+'</button><span id="roomStatus" role="status">'+
      (ready?'First turn · '+esc(room.first):trial.early()?'Send your friend the link. The match can start once they are here.':'Open this server in another browser and enter the code.')+'</span>'+start+'</div>';
    if(room.direct)$('.invite').hidden=true;
    // On the website one link brings a friend straight to this table.
    if(trial.early() && room.seat===1 && !ready && !room.started)$('.roomFoot').insertAdjacentHTML('afterend','<div class="addresses"><div><span><small>Link for your friend</small><span class="address">'+
      esc(location.origin+'/?code='+room.code+'#friends')+'</span></span><button type="button" class="gold" data-copy aria-label="Copy the link">Copy link</button></div></div>');
    if(library.desktop && room.seat===1 && !room.started){
      const invite=document.createElement('div');
      invite.className='roomFoot';
      const button=document.createElement('button');
      button.textContent='Share this table';
      const note=document.createElement('span');
      note.textContent='For your Wi-Fi and your Tailscale network. Sharing ends when you quit Grandline.';
      function showAddress(){
        button.hidden=true;
        note.textContent='Your friend opens one of these addresses and joins with code '+room.code+'.';
        note.insertAdjacentHTML('afterend',addresses('?code='+room.code+'#friends'));
      }
      button.onclick=async()=>{
        button.disabled=true;
        try{
          await share();
          showAddress();
        }catch(error){note.textContent=error.message;button.disabled=false;}
      };
      invite.append(button,note);
      $('#pageBody').append(invite);
      if(sharedAddress)showAddress();
    }
    $('#leaveRoom').onclick=async()=>{
      if(!room.started||room.finished)return change('leave');
      const code=room.code;
      if(!await question('End this multiplayer table for both players?','End table'))return;
      if(room?.code===code)change('leave');
    };
    if($('#beginRoom'))$('#beginRoom').onclick=()=>change('start');
    if($('#rematchFriend'))$('#rematchFriend').onclick=()=>change('rematch');
    if(!room.started && room.seat===1 && room.players.length===2 && !ready){
      const button=document.createElement('button');
      button.textContent='Release offline guest';
      button.onclick=()=>change('release_guest');
      $('.roomFoot').append(button);
    }
  }
  function schedule(){
    clearTimeout(clock);
    // Only the opponent's decision is worth asking about more often.
    const awaited=location.hash==='#duel'&&match?.players&&!room?.finished&&(held?.state||match).ask.kind==='waiting';
    if(seat && ['#lobby','#duel','#friends'].includes(location.hash)) clock=setTimeout(poll,document.hidden?2400:awaited?250:650);
  }
  // The two Leaders meet once, when this tab first sees a match before its first turn. A reload finds the match remembered.
  function opens(state,previous){
    if(previous||state.view.turn||state.view.result)return false;
    try{
      if(sessionStorage.getItem('grandline.faced')===state.token)return false;
      sessionStorage.setItem('grandline.faced',state.token);
      return true;
    }catch{return false;}
  }
  async function present(state,origin){
    if(!state || location.hash!=='#duel')return;
    const previous=match?.players && match.token===state.token?match:null;
    const positions=motion.snapshot();
    if(previous) await motion.combat(state.events,state.cards);
    if(location.hash!=='#duel')return;
    match=state;
    hub.record(state);
    render();
    if(opens(state,previous))await effects.faceoff();
    audioDeck.events(state);
    if(previous)duelFX.resolve(state.events);
    if(previous||state.ask.kind==='mulligan')await motion.settle(positions,previous,origin);
  }
  async function apply({state,...meta}){
    const changed=JSON.stringify(room)!==JSON.stringify(meta);
    const started=meta.started && (!room?.started||room.finished&&!meta.finished);
    room=meta;
    controls();
    if(location.hash==='#duel'){
      if(!room.started){location.hash='lobby';return;}
      if(state){
        changing=true;
        // A remote decision can render a new hand before the card flights finish.
        // Block input until the visible controls can actually accept the next move.
        $('#game').inert=true;
        try{await present(state);}finally{changing=false;$('#game').inert=false;}
      }
      const notice=$('#notice');
      const rival=match?.players?playerName(false):'Opponent', left=s=>Math.floor(s/60)+':'+String(s%60).padStart(2,'0');
      // A matched game does not wait for ever: the host counts, and the last minute of a decision is shown.
      const words=room.finished?'':room.away!==undefined?rival+' disconnected. You win in '+left(room.away)+' if they stay away.':
        room.players.some(p=>!p.online)?rival+' disconnected. Waiting for them to return…':
        room.clock?.left<=60?(room.clock.seat===room.seat?'Choose within '+left(room.clock.left)+' or you lose this match.':rival+' has '+left(room.clock.left)+' left to choose.'):'';
      notice.hidden=!words;
      if(words)notice.textContent=words;
    }else if(started&&!room.finished){location.hash='duel';}
    else if(changed||!$('.seats'))waiting();
  }
  // A move sent from the dialog has already emptied held: its reply carries the newer board.
  async function release(){
    if(!held||changing||busy||dialog.open)return;
    const newest=held;
    stop();
    try{await apply(newest);}
    catch(error){report(error);}
    finally{schedule();}
  }
  dialog.addEventListener('close',release);
  async function poll(){
    if(!seat||flight)return;
    if(changing || busy){schedule();return;}
    const current=version, mine=new AbortController();
    flight=mine;
    const board=location.hash==='#duel'&&match?.players?match:null;
    const last=board&&held?.state||board;
    try{
      // Moves are counted from the board on screen, so a held state still brings every one the player has not seen.
      const response=await send('poll',{token:last?.token,decision:last?.ask.decision,since:board?.view.seq},mine);
      if(response.state?.view.result)hub.record(response.state);
      if(current!==version||changing||busy)return;
      const newest={...response,state:response.state||held?.state};
      held=dialog.open?newest:null;
      if(!held)await apply(newest);
    }catch(error){
      if(current!==version)return;
      if(/closed|Rejoin/.test(error.message)){
        store(null);room=null;
        reset();return;
      }
      report(error);
    }finally{if(flight===mine){flight=null;schedule();}}
  }
  async function change(op,data={},origin){
    if(changing)return;
    stop();
    const current=version;
    changing=true;
    try{
      const response=await send(op,data);
      if(response.state?.view.result)hub.record(response.state);
      if(response.key)store({key:response.key,code:response.code});
      const previous=seat?.selection;
      if(response.left){store(null);room=null;}
      if(current!==version)return;
      if(response.left){reset(previous);return;}
      const {key:unused,state,...meta}=response;
      room=meta;
      controls();
      if(op==='leave'&&state&&location.hash==='#duel')await present(state);
      else if(op==='start'||(op==='cancel'&&room.started)||(op==='leave'&&room.finished)||(op==='rematch'&&!room.finished))location.hash='duel';
      else if(op==='move')await present(state,origin);
      else waiting();
    }catch(error){report(error);}
    finally{changing=false;schedule();}
  }
  function open(catalog){
    library=catalog;
    if(seat)poll();else form();
  }
  function resume(){
    if(!seat){location.hash='lobby';return;}
    match=null;
    $('#game').innerHTML='<div class="quiet">Joining table…</div>';
    poll();
  }
  async function move(choice,origin){
    if(!match?.players || changing || match.ask.kind==='waiting')return;
    dialog.close();busy=true;
    $('#game').inert=true;
    try{
      const selection=typeof choice==='number'?{choice}:{answer:choice};
      await change('move',{...selection,decision:match.ask.decision,token:match.token,since:match.view.seq},origin);
    }finally{busy=false;$('#game').inert=false;}
  }
  return {remember:id=>{remembered=id;},open,stop,controls,depart,resume,move,find,available:async()=> (await send('available')).waiting,active:()=>!!seat,
    // For a problem report: which match, and that this player sits in it.
    place:()=>seat?{code:seat.code,key:seat.key}:{}};
})();
