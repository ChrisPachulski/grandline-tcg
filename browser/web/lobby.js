'use strict';
// Each browser tab keeps its seat through reloads. The invitation code alone
// is sufficient to join an empty seat, never to read an occupied one.
const lobby=(()=>{
  const key='grandline.room';
  let sharedAddress=null;
  let seat=null,room=null,clock,version=0,changing=false,library;
  try{seat=JSON.parse(sessionStorage.getItem(key));}catch{}
  function store(value){
    seat=value;
    try{sessionStorage.setItem(key,JSON.stringify(value));}catch{}
  }
  function stop(){
    clearTimeout(clock);
    version++;
  }
  async function send(op,data={}){
    const response=await fetch('/room',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({...seat,op,...data})});
    const result=await response.json();
    if(!response.ok)throw Error(result.error);
    return result;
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
  function form(){
    const options=library.starters.map(s=>decks.option(s.id,s.id+' · '+library.cards[s.leader].name))
      .concat(decks.specs().map(d=>decks.option(d.id,d.name))).join('');
    $('#pageBody').innerHTML='<div class="pageTitle"><h1>Multiplayer</h1><a href="#profile" class="roomIdentity">'+
      esc(crew.identity().name)+' · Edit profile</a></div>'+
      '<form class="roomPanel"><section><img id="roomArt" alt=""><div><label>Your deck<select id="roomDeck">'+options+
      '</select></label><p id="roomStatus" role="status">Two players · One shared server</p></div></section>'+
      '<div class="roomActions"><div><h3>Host a table</h3><label>First turn<select id="roomFirst">'+decks.option('roll','Roll for choice')+
      decks.option('host','Host')+decks.option('guest','Guest')+'</select></label><button type="button" class="gold" id="hostRoom">Create room</button></div>'+
      '<div><h3>Join a table</h3><label>Room code<input id="roomCode" required maxlength="6" placeholder="6 letters or digits" autocomplete="off"></label>'+
      '<button id="joinRoom">Join room</button></div></div></form>';
    const deck=()=>decks.specs().find(d=>d.id===$('#roomDeck').value)?.deck||$('#roomDeck').value;
    $('#roomDeck').onchange=()=>{
      const spec=deck();
      const n=spec.leader||library.starters.find(d=>d.id===spec).leader;
      $('#roomArt').src='/art/'+n;
    };
    $('#roomDeck').onchange();
    $('#hostRoom').onclick=()=>change('create',{...crew.identity(),deck:deck(),first:$('#roomFirst').value});
    $('.roomPanel').onsubmit=e=>{
      e.preventDefault();
      change('join',{...crew.identity(),deck:deck(),code:$('#roomCode').value.trim().toUpperCase()});
    };
  }
  function waiting(){
    const panels=[0,1].map(i=>{
      const p=room.players[i];
      const badge=i===0?'Host':'Guest';
      return '<section class="seat">'+(p?'<img src="/art/'+p.leader+'" alt=""><div><small><img class="seatPhoto" src="/thumb/'+p.face+'" alt="">'+badge+(room.seat===i+1?' · You':'')+
        '</small><h3>'+esc(p.name)+'</h3><span>'+esc(library.cards[p.leader].name)+'</span><b>'+(p.online?'Connected':'Reconnecting…')+'</b></div>':
        icon('people')+'<strong>Waiting for guest</strong>')+'</section>';
    }).join('');
    const ready=room.players.length===2&&room.players.every(p=>p.online);
    const start=room.started?'<a class="roomReturn" href="#duel">Return to match</a>':
      room.seat===1?'<button id="beginRoom" class="gold" '+(ready?'':'disabled')+'>Start match</button>':'<span>Waiting for host</span>';
    $('#pageBody').innerHTML='<div class="pageTitle"><h1>Private table</h1><div class="invite"><small>Room code</small><strong>'+
      esc(room.code)+'</strong></div></div><div class="seats">'+panels+'</div><div class="roomFoot"><button id="leaveRoom">'+
      (room.started?'End table':room.seat===1?'Close room':'Leave room')+'</button><span id="roomStatus" role="status">'+
      (ready?'First turn · '+esc(room.first):'Open this server in another browser and enter the code.')+'</span>'+start+'</div>';
    if(library.desktop && room.seat===1 && !room.started){
      const invite=document.createElement('div');
      invite.className='roomFoot';
      const button=document.createElement('button');
      button.textContent='Share on Wi-Fi';
      const note=document.createElement('span');
      note.textContent='For trusted networks. Sharing ends when you quit Grandline.';
      function showAddress(url){
        button.hidden=true;
        note.textContent='Open '+url+' on your phone and enter '+room.code+'.';
      }
      button.onclick=async()=>{
        button.disabled=true;
        try{
          const response=await fetch('/desktop/share',{method:'POST',headers:{'Content-Type':'application/json'}});
          const result=await response.json();
          if(!response.ok)throw Error(result.error);
          sharedAddress=result.url;
          showAddress(sharedAddress);
        }catch(error){note.textContent=error.message;button.disabled=false;}
      };
      invite.append(button,note);
      $('#pageBody').append(invite);
      if(sharedAddress)showAddress(sharedAddress);
    }
    $('#leaveRoom').onclick=()=>{if(!room.started||room.finished||confirm('End this multiplayer table for both players?')) change('leave');};
    if($('#beginRoom'))$('#beginRoom').onclick=()=>change('start');
  }
  function schedule(){
    clearTimeout(clock);
    if(seat && ['#lobby','#duel'].includes(location.hash)) clock=setTimeout(poll,document.hidden?2400:650);
  }
  async function present(state){
    if(!state || location.hash!=='#duel')return;
    const previous=match?.players && match.token===state.token?match:null;
    const positions=motion.snapshot();
    if(previous) await motion.combat(state.events);
    if(location.hash!=='#duel')return;
    match=state;
    hub.record(state);
    render();audioDeck.events(state);
    if(previous||state.ask.kind==='mulligan')await motion.settle(positions,previous);
  }
  async function poll(){
    if(!seat)return;
    if(changing || busy || dialog.open){schedule();return;}
    const current=version, live=location.hash==='#duel';
    const last=live&&match?.players?match:null;
    try{
      const response=await send('poll',{decision:last?.ask.decision,since:last?.view.seq});
      if(current!==version||changing||busy||dialog.open)return;
      const {state,...meta}=response;
      const changed=JSON.stringify(room)!==JSON.stringify(meta);
      const started=meta.started && !room?.started;
      room=meta;
      if(live){
        if(!room.started){location.hash='lobby';return;}
        if(state){
          changing=true;
          // A remote decision can render a new hand before the card flights finish.
          // Block input until the visible controls can actually accept the next move.
          $('#game').inert=true;
          try{await present(state);}finally{changing=false;$('#game').inert=false;}
        }
        const notice=$('#notice');
        if(room.players.some(p=>!p.online)){
          notice.hidden=false;notice.textContent='Opponent disconnected. Waiting for them to return…';
        }else notice.hidden=true;
      }else if(started){location.hash='duel';}
      else if(changed||!$('.seats'))waiting();
    }catch(error){
      if(current!==version)return;
      if(/closed|Rejoin/.test(error.message)){
        store(null);room=null;
        if(live)location.hash='lobby';else form();
      }
      report(error);
    }finally{schedule();}
  }
  async function change(op,data={}){
    if(changing)return;
    stop();
    const current=version;
    changing=true;
    try{
      const response=await send(op,data);
      if(response.key)store({key:response.key,code:response.code});
      if(response.left){store(null);room=null;}
      if(current!==version)return;
      if(response.left){form();return;}
      const {key:unused,state,...meta}=response;
      room=meta;
      if(op==='start')location.hash='duel';
      else if(op==='move')await present(state);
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
  async function move(choice){
    if(!match?.players || changing || match.ask.kind==='waiting')return;
    dialog.close();busy=true;
    $('#game').inert=true;
    try{
      await change('move',{choice,decision:match.ask.decision,token:match.token,since:match.view.seq});
    }finally{busy=false;$('#game').inert=false;}
  }
  return {open,stop,resume,move,active:()=>!!seat};
})();
