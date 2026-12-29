'use strict';
// Synced data stays separate from the pre-link, browser-local library.
const harbor=(()=>{
  const linked='grandline.private.link.v1',deviceKey='grandline.friends.device.v1',imported='grandline.private.imported.v1';
  const random=n=>Array.from(crypto.getRandomValues(new Uint8Array(n)),v=>v.toString(16).padStart(2,'0')).join('');
  let paying='off',solo=null,enabled=false,current=null,owner=null,devices=0,device,login=null,live=null,loading=/** @type {Promise<void>|false} */(false),issue='',catalog=null,damaged=[];
  // Everything a browser kept before this Mac held the captains. The originals are only read, never changed.
  const parts=[['captain','grandline.captain.v1','captain and collection'],['decks','grandline.decks.v1','saved decks'],
    ['matches','grandline.matches','match history'],['voyage','grandline.voyage.v1','voyage and ranks']];
  // One draft for each set that can be drafted, oldest set first.
  const draftParts=()=>catalog.formats.events.slice().reverse().map(id=>[id,'grandline.draft.'+id,(catalog.shop.names[id]||id)+' draft']);
  const poolParts=()=>catalog.formats.pool.sets.slice().reverse().map(id=>[id,'grandline.pool.'+id,(catalog.shop.names[id]||id)+' Sealed run']);
  function library(){
    const lib={drafts:{},pools:{}},broken=[];
    const drafts=draftParts(), runs=poolParts();
    for(const part of [...parts,...drafts,...runs]){
      const [name,key,label]=part;
      const record=localRecords.inspect(key);
      if(record.damaged){broken.push(label);continue;}
      if(record.value===undefined)continue;
      if(drafts.includes(part))lib.drafts[name]=record.value;
      else if(runs.includes(part))lib.pools[name]=record.value;
      else lib[name]=record.value;
    }
    return {lib,broken};
  }
  function notice(message){
    const target=$('#syncMessage')||$('#notice');
    target.hidden=false;target.textContent=message;
  }
  function ingest(data){
    if(data&&'solo' in data)solo=data.solo;
    if(typeof data?.payments==='string')paying=data.payments;
    if(data&&'login' in data)login=data.login;
    if(data?.unchanged){live=data.seat;devices=data.devices;return;}
    if(!data?.profile||current&&owner===data.owner&&current.revision>data.profile.revision)return;
    current=data.profile;owner=data.owner;devices=data.devices;live=data.seat;
    document.dispatchEvent(new Event('captainsync'));
  }
  async function request(op,props={}){
    const controller=new AbortController();
    const timeout=setTimeout(()=>controller.abort(),12000);
    try{
      const res=await fetch('/profile',{method:'POST',headers:{'Content-Type':'application/json'},
        signal:controller.signal,body:JSON.stringify({op,device,...props})});
      const data=await res.json();
      if(!res.ok){
        const error=/** @type {Error & {refused?: boolean}} */(Error(data.error||'Host unavailable'));
        error.refused=res.status===400;
        throw error;
      }
      ingest(data);
      return data;
    }finally{clearTimeout(timeout);}
  }
  function outbox(){return 'grandline.pending.'+owner+'.';}
  async function deliver(id,command){
    try{
      const result=await request(command.op,command.data);
      localStorage.removeItem(id);
      if(result.conflict)notice('Another device edited this deck. Both copies were kept.');
      return result;
    }catch(error){
      if(error.refused){
        localStorage.removeItem(id);
        notice(error.message);
      }else notice('Host unavailable. Change saved on this device for retry.');
      throw error;
    }
  }
  async function refresh(){
    if(!enabled||!device)return;
    if(loading)return loading;
    loading=fetchChanges();
    try{await loading;}finally{loading=false;}
  }
  async function fetchChanges(){
    try{
      try{await request('read',{revision:current?.revision,owner});}
      catch(error){
        if(error.refused){
          localStorage.removeItem(linked);sessionStorage.removeItem('grandline.room');
          device=null;
          if(current){current=null;location.reload();return;}
        }
        throw error;
      }
      const ids=Object.keys(localStorage).filter(k=>k.startsWith(outbox())).sort();
      for(const id of ids){
        const cmd=JSON.parse(localStorage.getItem(id));
        if(cmd)await deliver(id,cmd);
      }
      issue='';
    }catch(error){
      issue=error.refused?error.message:'Host unavailable. Reconnect to sync.';
      notice(issue);
    }
  }
  // The permanent-address code comes first: before the stored link, before read and before any import.
  async function permanent(){
    const code=/^#link=([A-Fa-f0-9]{16})$/.exec(location.hash)?.[1];
    if(!code)return;
    history.replaceState(null,'',location.pathname+location.search);
    const key=localStorage.getItem(linked)||localStorage.getItem(deviceKey)||random(32);
    localStorage.setItem(deviceKey,localStorage.getItem(deviceKey)||key);
    device=key;
    try{
      await request('link',{code});
      localStorage.setItem(linked,key);
      localStorage.setItem(imported,'1');
    }catch(error){notice(error.message);}
  }
  // Sent once by an unlinked browser of the Mac app. A damaged part pauses it until the player decides.
  async function adopt(skipDamaged=false){
    const {lib,broken}=library();
    damaged=broken;
    if(broken.length&&!skipDamaged){
      notice('Captain sync is paused. This device could not read its '+broken.join(', ')+'. Open Captain sync to continue without it.');
      return;
    }
    const key=localStorage.getItem(deviceKey)||random(32);
    localStorage.setItem(deviceKey,key);
    device=key;
    try{
      await request('enable',{library:lib});
      localStorage.setItem(linked,key);
      localStorage.setItem(imported,'1');
      damaged=[];
    }catch(error){
      device=null;current=null;
      notice(error.refused?error.message+' Everything stays on this device.':'Host unavailable. Your library stays on this device.');
    }
  }
  async function boot(data){
    catalog=data;
    if(catalog.trial){document.body.dataset.trial='on';if(catalog.trial.drawn)document.body.dataset.drawn='on';if(catalog.trial.early){document.body.dataset.early='on';$('#problem').hidden=false;$('#rival span').textContent='Report player';}}
    enabled=!!catalog.privateHost;
    if(!enabled)return;
    try{
      await permanent();
      device=catalog.windowKey||localStorage.getItem(linked);
      await refresh();
      if(!current&&catalog.autoLink&&!localStorage.getItem(imported))await adopt();
      // Linked here, even if an earlier reply was lost: this browser never imports again by itself.
      else if(current&&catalog.autoLink&&!localStorage.getItem(imported))localStorage.setItem(imported,'1');
    }catch{return;}
    // The Mac's own window keeps playing solo from browser storage while it is not linked.
    catalog.guest=!current&&!catalog.desktop;
  }
  async function change(op,data){
    const nonce=random(16),id=outbox()+Date.now()+'.'+nonce;
    const command={op,data:{...data,nonce}};
    try{localStorage.setItem(id,JSON.stringify(command));}
    catch{notice('Unable to save the change on this device. Check browser storage.');throw Error('Storage unavailable');}
    return deliver(id,command);
  }
  // Match history lists the newest 100; Records counts every one. A level that was never written down stays unknown.
  const matches=(all=false)=>current.results.filter(r=>!r.unlisted).slice(all?0:-100).reverse().map(r=>({...r,settings:{mode:r.mode,level:r.human?'human':r.level,style:r.style}}));
  function voyage(){
    const receipts=Object.fromEntries(current.results.map(r=>[r.token,{
      mode:r.mode,won:r.result.winner===r.seat,draw:r.result.draw,kind:['draft','pool'].includes(r.mode)?'draft':r.mode.endsWith('_ranked')?'deck':null,
      before:r.before,after:r.after,completed:r.finished,opponent:r.human?r.name:null,face:r.face,you:r.you,turn:r.turn,
      conceded:r.result.reason==='concession',brought:!!r.brought,takebacks:r.takebacks}]));
    return {receipts,deck:current.rank,draft:current.draftRank||0,swap:current.swap};
  }
  function recoverSeat(){
    if(!live)return;
    sessionStorage.setItem('grandline.room',JSON.stringify({code:live.code,key:live.key}));
    location.hash=live.started?'duel':'lobby';location.reload();
  }
  // One name and password form for all three uses. The browser's own password manager fills and keeps them.
  const signForm=(id,label,fresh)=>'<form id="'+id+'" class="signForm"><label>Sign-in name<input name="login" autocomplete="username" autocapitalize="none" spellcheck="false" '+
    'required minlength="3" maxlength="20" pattern="[A-Za-z0-9_\\-]+" value="'+esc(fresh&&login||'')+'"></label><label>Password<input name="password" type="password" autocomplete="'+
    (fresh?'new-password':'current-password')+'" required minlength="10" maxlength="128"></label><button class="gold">'+label+'</button></form>';
  const typed=form=>({login:form.elements.login.value,password:form.elements.password.value});
  // A host open to everyone: a stranger signs in or starts a captain here, and nothing earned in this browser is taken along.
  function welcome(state){
    show('<div class="hostPanel"><h2 id="title">Play online</h2>'+signForm('signIn','Sign in',false)+
      '<details id="newCaptain"><summary>New here? Create a captain</summary><p>Your name, portrait and saved decks come along. Cards and ranks start fresh for everyone.</p>'+
      '<form id="createCaptain" class="signForm"><label>Captain name, shown to other players<input name="captain" maxlength="18" required autocomplete="off" value="'+esc(state.name)+'"></label></form>'+
      signForm('signUp','Create captain',true)+'<p>No email needed. Make a recovery key afterwards in case you forget the password.</p></details>'+
      '<details><summary>Forgot your password?</summary><form id="recover"><input aria-label="Recovery key" type="password" autocomplete="off" maxlength="48" required placeholder="Recovery key"><button>Recover captain</button></form>'+
      '<p>Or open Captain sync on a device that is still signed in and set a new password.</p></details>'+
      '<p role="status" id="syncMessage">'+esc(issue)+'</p></div>');
    const enter=async(form,op,data)=>{
      const button=form.querySelector('button');
      const key=random(32);
      button.disabled=true;
      device=key;
      try{
        await request(op,data);
        // The password's work is done: only this device's own key is kept.
        localStorage.setItem(deviceKey,key);localStorage.setItem(linked,key);
        location.reload();
      }catch(error){device=null;current=null;notice(error.message);button.disabled=false;}
    };
    $('#signIn').onsubmit=e=>{e.preventDefault();enter(e.currentTarget,'sign-in',typed(e.currentTarget));};
    $('#createCaptain').onsubmit=e=>{e.preventDefault();$('#signUp [name=login]').focus();};
    $('#signUp').onsubmit=e=>{
      e.preventDefault();
      const name=$('#createCaptain [name=captain]').value.trim();
      if(!name){$('#createCaptain [name=captain]').focus();return;}
      enter(e.currentTarget,'enable',{captain:{name,face:state.face},decks:decks.saved().map(({id,name,deck})=>({id,name,deck})),...typed(e.currentTarget)});
    };
    $('#recover').onsubmit=async e=>{
      e.preventDefault();
      const form=e.currentTarget, code=form.querySelector('input').value;
      if(await question('Recover this captain and disconnect all previous devices? Its old password stops working.','Recover')&&form.isConnected)enter(form,'recover',{code});
    };
  }
  function open(state){
    if(catalog?.publicHost&&!current)return welcome(state);
    const body=current?
      '<p>Connected as <b>'+esc(current.captain.name)+'</b> · '+devices+' device'+(devices===1?'':'s')+'</p>'+
      (live?'<button id="resumeHost" class="gold">Resume battle</button>':'')+
      (catalog?.publicHost?(login?'<p>Sign in on any device as <b>'+esc(login)+'</b>.</p>':'<p>Set a sign-in name to reach this captain from any device.</p>')+
        '<details id="loginPart" '+(login?'':'open')+'><summary>'+(login?'Change sign-in name or password':'Sign-in name and password')+'</summary>'+signForm('setLogin','Save',true)+'</details>'+
        '<button id="signOut">Sign out here</button>':'')+
      '<button id="linkCode">Link another device</button><button id="refreshHost">Sync now</button>'+
      (catalog?.permanent&&location.origin!==catalog.permanent?'<button id="permanentHost">Use the permanent address</button>':'')+
      '<output id="pairCode" aria-live="polite"></output>'+
      '<form id="pairDevice"><label>Switch captain<input id="pairInput" aria-label="Device code" required pattern="[a-fA-F0-9]{16}" maxlength="16" placeholder="16-character device code" autocomplete="off"></label><button>Switch</button></form>'+
      '<details><summary>Manage devices &amp; data</summary>'+(solo?'<button id="endSolo">'+(solo.binding?'Concede':'Discard')+' solo game</button>':'')+'<button id="profileExport">Export synced data</button><button id="recoveryKey">Make recovery key</button><button id="revokeDevices">Disconnect other devices</button>'+
      '<button id="deleteProfile">Delete host profile</button></details>'+
      (catalog?.publicHost?'<details id="blockedCaptains"><summary>Blocked players</summary><div></div></details>':''):
      (catalog?.autoLink?'<p>Keep your captain, collection, decks, history, ranks and drafts on this Mac. The originals stay in this browser.</p>':
      '<p>Keep your captain, decks and collection on this private host. New multiplayer results and rewards follow you. Local history and rank stay here.</p>')+
      (damaged.length?'<p>This device could not read its '+esc(damaged.join(', '))+'. The damaged text stays here.</p>'+
        '<button class="gold" id="adoptPartly">Use this captain without the damaged part</button>':
        '<button class="gold" id="enableHost">Use this captain</button>')+'<form id="pairDevice"><label>Already linked elsewhere?<input id="pairInput" aria-label="Device code" required pattern="[a-fA-F0-9]{16}" maxlength="16" placeholder="16-character device code" autocomplete="off"></label><button>Link device</button></form>'+
      '<details><summary>Lost your devices?</summary><form id="recover"><input aria-label="Recovery key" type="password" autocomplete="off" maxlength="48" required placeholder="Recovery key"><button>Recover captain</button></form></details>';
    show('<div class="hostPanel">'+(catalog?.publicHost?'':'<small>Private host</small>')+'<h2 id="title">Captain sync</h2>'+body+
      '<p role="status" id="syncMessage">'+esc(issue||'Your original local library stays on this device.')+'</p></div>');
    // A question in the page (window.confirm shows nothing in the Mac app). The answer counts only if the panel and
    // the captain it was asked about are still the ones on screen.
    const viewed=current;
    async function sure(button,text,action){
      const yes=await question(text,action);
      return yes && button.isConnected && current===viewed;
    }
    async function connect(op,data,whole=false){
      if(lobby.active()){notice('Leave your table before linking.');return;}
      try{
        if(!current||!device){
          device=localStorage.getItem(deviceKey)||random(32);
          localStorage.setItem(deviceKey,device);
        }
        const response=await request(op,data);
        if(device!==catalog?.windowKey)localStorage.setItem(linked,device);
        if(whole||catalog?.autoLink)localStorage.setItem(imported,'1');
        if(response.seat)recoverSeat();else location.reload();
      }catch(error){notice(error.message);}
    }
    if(!current){
      if(damaged.length){
        $('#adoptPartly').onclick=async()=>{
          await adopt(true);
          if(current)location.reload();
        };
      }else $('#enableHost').onclick=()=>{
        if(catalog?.autoLink)return connect('enable',{library:library().lib},true);
        const {name,face,owned,xp,packs,sky,sleeve,mat}=state;
        connect('enable',{captain:{name,face,owned,xp,packs,sky,sleeve,mat},
          decks:decks.saved().map(({id,name,deck})=>({id,name,deck}))});
      };
      $('#recover').onsubmit=async e=>{
        e.preventDefault();
        const form=/** @type {HTMLFormElement} */(e.currentTarget), code=form.querySelector('input').value;
        if(await sure(form.querySelector('button'),'Recover this captain and disconnect all previous devices?','Recover'))connect('recover',{code});
      };
      $('#pairDevice').onsubmit=e=>{e.preventDefault();connect('link',{code:$('#pairInput').value});};
      return;
    }
    $('#pairDevice').onsubmit=async e=>{
      e.preventDefault();
      const code=$('#pairInput').value;
      if(await sure($('#pairDevice button'),'Move this device to another captain? Your current captain stays on the host unless it was never used.','Switch'))
        connect('link',{code});
    };
    if($('#permanentHost'))$('#permanentHost').onclick=async()=>{
      try{
        const {code}=await request('pair');
        location.href=catalog.permanent+'/#link='+code;
      }catch(error){notice(error.message);}
    };
    if(live)$('#resumeHost').onclick=recoverSeat;
    if(solo)$('#endSolo').onclick=async()=>{
      // The token is the match the player was shown; the server refuses it if the match has moved on since.
      const {token,binding}=solo, way=binding?'Concede':'Discard';
      if(!await sure($('#endSolo'),way+' the synced solo match for every linked device?'+(binding?' It counts as a loss.':''),way))return;
      const response=await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({op:'discard',token,profileDevice:device})});
      if(response.ok)location.reload();else notice('The match changed. Refresh before discarding.');
    };
    $('#linkCode').onclick=async()=>{
      try{
        const {code}=await request('pair');
        const output=$('#pairCode');
        if(!output)return;
        output.textContent=code;
        notice('Use once within two minutes. Share only with your own device.');
        setTimeout(()=>{if(output.textContent===code)output.textContent='Expired';},120000);
      }catch(error){notice(error.message);}
    };
    if($('#setLogin'))$('#setLogin').onsubmit=async e=>{
      e.preventDefault();
      try{
        await request('set-login',typed(e.currentTarget));
        open(state);
        notice('Saved. Sign in with it on your other devices.');
      }catch(error){notice(error.message);}
    };
    if($('#signOut'))$('#signOut').onclick=async()=>{
      if(!await sure($('#signOut'),'Sign out on this device? Your captain stays on the host.','Sign out'))return;
      try{
        await request('sign-out');
        // A used key cannot start or open a captain again, so this device takes a new one next time.
        for(const key of [linked,deviceKey])localStorage.removeItem(key);
        sessionStorage.removeItem('grandline.room');
        location.reload();
      }catch(error){notice(error.message);}
    };
    const shut=$('#blockedCaptains'), rows=shut?.querySelector('div');
    // Nobody is told about a block, and taking one back is as quiet.
    const list=async(op='blocked',other='')=>{
      try{
        const {blocked}=await request(op,{other});
        rows.innerHTML=blocked.map(p=>'<p>'+esc(p.name)+' <button data-unblock="'+esc(p.id)+'">Unblock</button></p>').join('')||'<p>You have blocked nobody.</p>';
      }catch(error){notice(error.message);}
    };
    if(shut){
      shut.ontoggle=()=>{if(/** @type {HTMLDetailsElement} */(shut).open)list();};
      rows.onclick=e=>{
        const button=/** @type {HTMLElement|null} */(/** @type {Element} */(e.target).closest('[data-unblock]'));
        if(button)list('unblock',button.dataset.unblock);
      };
    }
    $('#refreshHost').onclick=async()=>{await refresh();if(!issue)location.reload();};
    $('#profileExport').onclick=()=>{
      const {name,face,sky,mat,sleeve,owned,xp,packs}=current.captain;
      const contents={format:'grandline-library',version:1,name,face,sky,mat,sleeve,owned,
        lists:Object.values(current.decks).map(({name,deck})=>({name,deck})),
        progress:{xp,packs,rank:current.rank,draftRank:current.draftRank||0},
        games:current.results.map(({mode,turn,finished,you,opponent,result,seat})=>({mode,turn,finished,you,opponent,result,seat}))};
      const link=document.createElement('a');
      link.href=URL.createObjectURL(new Blob([JSON.stringify(contents,null,2)],{type:'application/json'}));
      link.download='grandline-captain.json';
      link.click();setTimeout(()=>URL.revokeObjectURL(link.href),30000);
    };
    $('#recoveryKey').onclick=async()=>{
      if(!await sure($('#recoveryKey'),'Replace any previous recovery key? Keep the new key somewhere private.','Replace'))return;
      try{
        const {code}=await request('recovery-key');
        if(!$('#pairCode'))return;
        $('#pairCode').textContent=code;
        notice('Save this one-use key now. It disappears when you close this panel.');
      }catch(error){notice(error.message);}
    };
    $('#revokeDevices').onclick=async()=>{
      if(!await sure($('#revokeDevices'),'Disconnect other devices and invalidate outstanding pairing and recovery keys?','Disconnect'))return;
      try{await request('revoke');open(state);}catch(error){notice(error.message);}
    };
    $('#deleteProfile').onclick=async()=>{
      // Pearls were bought with money: the question names what is lost with them.
      const held=current?.captain?.pearls||0, name=catalog?.store?.pearls?.name||'Pearls';
      if(!await sure($('#deleteProfile'),'Delete this captain, synced decks, results and friendships from the host?'+
        (held>0?' Its '+held.toLocaleString()+' '+name+' are lost too, and are not refunded.':'')+' Local copies and existing backups remain.','Delete'))return;
      try{
        await request('delete',{confirm:owner});
        localStorage.removeItem(linked);
        for(const id of Object.keys(localStorage))if(id.startsWith(outbox()))localStorage.removeItem(id);
        location.reload();
      }catch(error){notice(error.message);}
    };
  }
  window.addEventListener('online',()=>refresh());
  window.addEventListener('focus',()=>{if(!dialog.open&&!decks.dirty())refresh();});
  // A captain's cash orders and the host's payment setting; read only, so no change identifier.
  const orders=()=>request('orders');
  // True when online play first needs a captain; the panel that makes one is then open.
  function needed(state){
    if(catalog?.trial?.early)return trial.asks();
    if(!catalog?.publicHost||current)return false;
    welcome(state);
    return true;
  }
  // The early test: a captain made without an account, kept by this browser alone.
  async function enlist({name,face}){
    const key=random(32);
    device=key;
    try{await request('enable',{captain:{name,face}});}
    catch(error){device=null;current=null;throw error;}
    catalog.guest=false;
    try{localStorage.setItem(linked,key);}catch{ /* a private window plays for this visit */ }
  }
  const rename=name=>{
    const {face,sky,mat,sleeve}=current.captain;
    return request('style',{version:current.appearance,nonce:random(16),captain:{name,face,sky,mat,sleeve}});
  };
  return {boot,open,needed,enlist,rename,refresh,change,ingest,matches,voyage,notice,orders,
    get trainingKey(){return 'grandline.training.v1.'+(owner||'local');},
    get payments(){return paying;},get profile(){return current;},get device(){return enabled?device:null;},get live(){return live;},get solo(){return solo;}};
})();
