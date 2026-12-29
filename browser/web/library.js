'use strict';
// The Mac app's web view shows nothing for window.confirm and answers false, so every question is asked in the page.
// It opens above any open dialog without touching it, Escape is Cancel, and focus goes back where it was.
function question(text,action){
  const back=document.activeElement;
  const box=document.createElement('dialog');
  box.id='question';
  box.setAttribute('role','alertdialog');
  box.setAttribute('aria-labelledby','questionText');
  box.innerHTML='<p id="questionText"></p><div><button value="no">Cancel</button><button value="yes" class="gold"></button></div>';
  box.querySelector('p').textContent=text;
  box.querySelector('.gold').textContent=action;
  document.querySelector('#question')?.dispatchEvent(new Event('cancel'));
  document.body.append(box);
  box.showModal();
  /** @type {HTMLElement} */(box.querySelector('[value=no]')).focus();
  return new Promise(resolve=>{
    let open=true;
    const answer=yes=>{
      if(!open) return;
      open=false;
      box.close();box.remove();
      if(back instanceof HTMLElement && back.isConnected) back.focus();
      resolve(yes);
    };
    box.addEventListener('cancel',e=>{e.preventDefault();answer(false);});
    // Escape belongs to the question alone: the builder, a sheet or a page behind it must not react as well.
    box.addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();answer(false);}});
    box.addEventListener('click',e=>{
      const button=/** @type {Element} */(e.target).closest('button');
      if(button) answer(button.value==='yes');
    });
  });
}
const decks = (() => {
  const key='grandline.decks.v1';
  let library, working, timer, revision=0, page=0, view='list', hand=null, dealt='';
  // An event builds here too, from the copies opened in it, at its own size; the player's own deck waits meanwhile.
  let event=/** @type {Wire.EventDeck|null} */(null);
  const most=()=>event?event.size:50;
  const barred=c=>c.banned&&!event;
  const perPage=36;
  const saved=()=>{
    if(harbor.profile)return Object.values(harbor.profile.decks).map(d=>structuredClone(d));
    return localRecords.read(key,[]);
  };
  const specs=()=>saved().filter(d=>d.legal);
  const card=n=>library.cards[n];
  const thumb=n=>'<img loading="lazy" src="/thumb/'+n+'" alt="'+esc(card(n).name)+'">';
  const size=()=>working.deck.cards.reduce((sum,row)=>sum+row[1],0);
  const count=n=>working.deck.cards.find(row=>row[0]===n)?.[1]||0;
  const option=(value,text)=>'<option value="'+esc(value)+'">'+esc(text)+'</option>';
  const options=(name,values)=>option('',name)+values.map(v=>option(v,v)).join('');
  const chips=c=>c.colors.map(color=>'<i title="'+color+'" class="dot '+color+'"></i>').join('');
  // The list reads by cost, then number. The saved order is left as it was.
  const ordered=rows=>rows.slice().sort((a,b)=>(card(a[0])?.cost??Infinity)-(card(b[0])?.cost??Infinity)||a[0].localeCompare(b[0]));
  // A tournament list's placing and the event's last day; its name is the event.
  const placing=d=>(['1st','2nd','3rd'][d.place-1]||d.place+'th')+' · '+
    new Date(d.date+'T12:00:00').toLocaleDateString(undefined,{year:'numeric',month:'short',day:'numeric'});
  const label=d=>d.event?card(d.leader).name+' · '+d.name+' · '+placing(d):d.id+' · '+d.name;
  const plural=word=>word[0].toUpperCase()+word.slice(1)+'s';
  // Card kinds and printed counters come from the catalog, so a new set adds its own without a code change.
  function traits(){
    const all=Object.values(library.cards);
    const kinds=[...new Set(all.map(c=>c.category))].filter(k=>k!=='leader')
      .sort((a,b)=>all.filter(c=>c.category===b).length-all.filter(c=>c.category===a).length);
    const counters=[...new Set(all.map(c=>c.counter).filter(Boolean))].sort((a,b)=>b-a);
    return {kinds,counters};
  }
  async function load(){
    if(!library){
      const response=await fetch('/catalog');
      if(!response.ok) throw Error('The card catalog is unavailable.');
      library=await response.json();
    }
    return library;
  }
  function sources(){
    return option('','Choose a base…')+option('blank','Empty deck')+
      library.formats.decks.map(s=>option(s.id,'Copy '+label(s))).join('')+
      saved().map(s=>option(s.id,s.name+(s.legal?'':' · draft'))).join('');
  }
  function selectBase(id){
    const starter=library.formats.decks.find(s=>s.id===id);
    const existing=saved().find(d=>d.id===id);
    working=existing || {name:starter?card(starter.leader).name+' crew':'New crew',
      deck:{leader:starter?.leader||null,cards:starter?starter.cards.map(row=>row.slice()):[]}};
  }
  function compatible(c){
    const leader=card(working.deck.leader);
    return !leader || c.category==='leader' || c.colors.some(v=>leader.colors.includes(v));
  }
  function canAdd(c){
    if(event)return c.category==='leader' || count(c.number)<(event.copies.get(c.number)||0) && size()<most();
    return !c.banned && (c.category==='leader' ||
      (compatible(c) && count(c.number)<(c.copy_limit??50) && size()<50));
  }
  // A card of a set still being collected on this Mac counts only the copies the captain owns.
  const collecting=c=>!!(harbor.profile&&library.collect?.[c.set]);
  function owns(c){
    if(event) return c.category==='leader'?'':'<div class="owns">'+event.copies.get(c.number)+' opened</div>';
    if(!collecting(c)) return '';
    const have=crew.count(c.number), want=c.category==='leader'?(working.deck.leader===c.number?1:0):count(c.number);
    return '<div class="owns'+(want>have?' lacking':'')+'">'+have+' owned'+(want>have?' · '+(want-have)+' to collect':'')+'</div>';
  }
  // In the deck list the same count shares the line under the card name.
  function ownsShort(c){
    if(!collecting(c)) return '';
    const have=crew.count(c.number), want=count(c.number);
    return ' · <em class="owns'+(want>have?' lacking':'')+'">'+Math.min(have,want)+' of '+want+' owned</em>';
  }
  function quantity(c){
    const n=c.number;
    if(c.category==='leader') return '<button data-plus="'+n+'" '+(barred(c)?'disabled':'')+'>'+
      (barred(c)?'Banned':working.deck.leader===n?'Selected':'Set leader')+'</button>';
    return '<div class="qty"><button aria-label="Remove '+esc(c.name)+'" data-minus="'+n+'" '+
      (!count(n)?'disabled':'')+'>−</button><b>'+count(n)+'</b><button aria-label="Add '+esc(c.name)+
      '" data-plus="'+n+'" '+(canAdd(c)?'':'disabled')+'>+</button></div>';
  }
  function browse(top=false){
    const query=$('#search').value.toLowerCase().trim().split(/\s+/);
    const type=$('#type').value, color=$('#color').value, set=$('#set').value, cost=$('#cost').value;
    const filtered=(event?[...event.leaders,...event.copies.keys()].map(card):Object.values(library.cards)).filter(c=>{
      if(type && type!==c.category || color && !c.colors.includes(color) || set && set!==c.set) return false;
      if(cost && !(cost==='8+'?c.cost>=8:String(c.cost)===cost)) return false;
      if($('#standardOnly').checked && !c.standard) return false;
      if($('#ownedOnly').checked && !crew.count(c.number)) return false;
      if($('#fit').checked && (!compatible(c)||barred(c))) return false;
      const text=[c.number,c.name,...c.types,c.effect,c.trigger].join(' ').toLowerCase();
      return query.every(q=>text.includes(q));
    });
    if ($('#sort').value==='cost') filtered.sort((a,b)=>(a.cost??-1)-(b.cost??-1));
    if ($('#sort').value==='power') filtered.sort((a,b)=>b.power-a.power);
    const pages=Math.max(1,Math.ceil(filtered.length/perPage));
    page=Math.min(page,pages-1);
    $('#results').textContent=filtered.length.toLocaleString()+' cards';
    $('#page').textContent=(page+1)+' / '+pages;
    $('#prev').disabled=page===0;
    $('#next').disabled=page>=pages-1;
    $('#collection').innerHTML=filtered.slice(page*perPage,(page+1)*perPage).map(c=>
      '<article><button class="art" data-preview="'+c.number+'">'+thumb(c.number)+'</button>'+
      '<div class="code">'+chips(c)+c.number+'</div>'+owns(c)+quantity(c)+'</article>').join('')||
      '<p class="empty">No cards match. Try another name or clear the filters.</p>';
    if(top) $('#collection').scrollTop=0;
  }
  function list(){
    const {leader,cards}=working.deck;
    $('#captain').innerHTML=leader?'<button data-preview="'+leader+'">'+thumb(leader)+'</button><div><small>'+
      chips(card(leader))+'Leader'+(collecting(card(leader))?' · '+(crew.count(leader)?'owned':'<em class="owns lacking">to collect</em>'):'')+'</small><strong>'+esc(card(leader).name)+'</strong></div>':'<span>Choose a leader</span>';
    $('#total').textContent=size()+' / '+most();
    $('#meter').value=size();
    $('#lineup').innerHTML=ordered(cards).map(([n])=>'<div class="row" data-row="'+n+'"><button data-preview="'+n+'">'+
      thumb(n)+'<span>'+esc(card(n).name)+'<small>'+n+ownsShort(card(n))+'</small></span></button>'+quantity(card(n))+'</div>').join('')||
      (event?'<p>Add cards from your packs. Any color goes with any Leader.</p>':'<p>Add cards from the collection. Your Leader sets the deck colors.</p>');
    actions();
    showView();
  }
  function actions(){
    $('#copyList').disabled=!working.deck.leader&&!working.deck.cards.length;
    $('#deleteDeck').disabled=!saved().some(d=>d.id===working.id);
  }
  function showView(){
    for(const b of /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('[data-view]'))) b.setAttribute('aria-pressed',String(b.dataset.view===view));
    $('#lineup').hidden=view!=='list';
    $('#breakdown').hidden=view!=='breakdown';
    $('#hand').hidden=view!=='hand';
    if(view==='breakdown') $('#breakdown').innerHTML=breakdown(working.deck.cards);
    if(view==='hand') deal();
    if(view==='breakdown'&&size())$('#breakdown').insertAdjacentHTML('afterbegin',drawOdds.link());
  }
  // Counts of [card, copies] rows. A card with no printed cost or counter is counted apart, never as 0.
  function breakdown(rows){
    const {kinds,counters}=traits();
    const curve=Array(9).fill(0), types={}, counted={};
    let costless=0;
    for(const [n,q] of rows){
      const c=card(n);
      if(!c) continue;
      if(c.cost==null) costless+=q;
      else curve[Math.min(c.cost,8)]+=q;
      types[c.category]=(types[c.category]||0)+q;
      counted[c.counter||0]=(counted[c.counter||0]||0)+q;
    }
    const peak=Math.max(1,...curve);
    const cell=(label,value)=>'<div><dd>'+value+'</dd><dt>'+label+'</dt></div>';
    return '<small>Cost curve</small><ol class="curve">'+curve.map((q,i)=>{
      const cost=i<8?String(i):'8+';
      return '<li aria-label="Cost '+cost+': '+q+' card'+(q===1?'':'s')+'"><b>'+q+'</b><i style="height:'+
        Math.round(q/peak*100)+'%"></i><span>'+cost+'</span></li>';
    }).join('')+'</ol>'+(costless?'<p class="costless">'+costless+' with no cost</p>':'')+
      '<small>Card types</small><dl class="tally">'+kinds.map(k=>cell(plural(k),types[k]||0)).join('')+'</dl>'+
      '<small>Counters</small><dl class="tally">'+counters.map(v=>cell('+'+v+' counter',counted[v]||0)).join('')+
      cell('No counter',counted[0]||0)+'</dl>';
  }
  // A preview of an opening hand. It reads only the list on screen: no game, no request, no save.
  function deal(again=false){
    const pool=working.deck.cards.flatMap(([n,q])=>card(n)?Array(q).fill(n):[]);
    const signature=JSON.stringify(working.deck.cards);
    if(again || !hand || dealt!==signature){
      const order=pool.slice();
      const random=crypto.getRandomValues(new Uint32Array(order.length));
      for(let i=order.length-1;i>0;i--){
        const j=random[i]%(i+1);
        [order[i],order[j]]=[order[j],order[i]];
      }
      hand=order.slice(0,5);
      dealt=signature;
    }
    $('#hand').innerHTML=hand.length?drawOdds.link()+'<div class="drawn">'+hand.map(n=>'<button data-preview="'+n+'">'+thumb(n)+
      '</button>').join('')+'</div><div class="redraw"><span>'+(pool.length<5?'Only '+pool.length+' card'+
      (pool.length===1?'':'s')+' in the list':'5 of '+pool.length+' cards')+'</span><button id="redraw">Draw again</button></div>':
      '<p>Add cards to draw a test hand.</p>';
  }
  function validate(){
    const version=++revision;
    clearTimeout(timer);
    $('#playDeck').disabled=true;
    $('#saveDeck').disabled=!event;
    $('#validation').textContent='Checking deck…';
    const bounds=event;
    timer=setTimeout(async()=>{
      try{
        if(bounds){
          const found=await bounds.check(working.deck);
          if(version!==revision || !$('#validation')) return;
          $('#validation').textContent=found.legal?'Ready to play · '+found.don+' DON!!':
            found.problems.map(p=>p.message+(p.cards.length?' '+p.cards.map(n=>card(n).name).join(', '):'')).join(' ');
          $('#validation').classList.toggle('valid',found.legal);
          $('#playDeck').disabled=!found.legal;
          return;
        }
        const res=await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({op:'check',deck:working.deck,mode:$('#standardOnly').checked?'standard':'extra',profileDevice:harbor.device})});
        const verdict=await res.json();
        if(!res.ok) throw Error(verdict.error);
        if(version!==revision || !$('#validation')) return;
        working.legal=verdict.legal;
        $('#validation').textContent=verdict.legal?'Ready to play · '+verdict.don+' DON!!':
          verdict.problems.filter(p=>p.code!=='unowned').map(p=>p.message+(p.cards.length?' '+p.cards.join(', '):'')).join(' ');
        // Cards still to collect are marked on their rows; the line counts them and leads to the store.
        const unowned=verdict.problems?.find(p=>p.code==='unowned');
        if(unowned){
          const copies=Object.values(unowned.missing||{}).reduce((a,b)=>a+Number(b),0);
          $('#validation').insertAdjacentHTML('afterbegin','<a href="#store">Collect '+copies+' more '+(copies===1?'copy':'copies')+' in the Store →</a> ');
        }
        $('#validation').classList.toggle('valid',verdict.legal);
        $('#saveDeck').textContent=verdict.legal?'Save deck':'Save draft';
        $('#saveDeck').disabled=false;
        $('#playDeck').disabled=!verdict.legal;
      }catch(error){
        if(version===revision && $('#validation')) $('#validation').textContent=error.message;
      }
    },80);
  }
  function change(n,amount){
    const c=card(n), deck=working.deck, row=deck.cards.find(r=>r[0]===n);
    if(amount>0 && !canAdd(c)) return;
    if(c.category==='leader'){
      deck.leader=n;
      $('#type').value=event?'':'character';
      $('#fit').checked=!event;
      $('#search').value='';
      page=0;
    } else if(row){
      row[1]+=amount;
      if(!row[1]) deck.cards.splice(deck.cards.indexOf(row),1);
    } else if(amount>0) deck.cards.push([n,1]);
    working.dirty=!event;
    list();browse();validate();
  }
  async function save(){
    const sets=saved();
    working.name=$('#deckName').value.trim()||'My crew';
    if(!working.id) working.id=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
    const entry={...working,dirty:false};
    if(harbor.profile){
      const button=$('#saveDeck'),target=working;
      const snapshot=JSON.stringify(entry.deck),title=entry.name;
      button.disabled=true;
      try{
        const reply=await harbor.change('deck',{entry,version:entry.version||0});
        if(working!==target||!button.isConnected)return;
        const saved=reply.profile.decks[reply.saved];
        working.version=saved.version;working.id=saved.id;
        if(snapshot===JSON.stringify(working.deck)&&title===$('#deckName').value.trim()){
          working.name=saved.name;working.dirty=false;
          $('#deckName').value=saved.name;
          button.textContent=reply.conflict?'Saved both copies':'Saved';
        }
        $('#base').innerHTML=sources();$('#base').value=saved.id;
        actions();
        window.hub?.refreshDecks();
      }catch(error){if(button.isConnected)$('#validation').textContent=error.message;}
      finally{if(button.isConnected)button.disabled=false;}
      return;
    }
    const index=sets.findIndex(d=>d.id===entry.id);
    if(index>=0) sets[index]=entry;
    else sets.push(entry);
    try{localRecords.write(key,sets);}
    catch {$('#validation').textContent='Browser storage is unavailable. You can still play this deck.';return;}
    working.dirty=false;
    $('#base').innerHTML=sources();
    $('#base').value=working.id;
    $('#saveDeck').textContent='Saved';
    actions();
    window.hub?.refreshDecks();
  }
  // One line per card, the Leader first as 1x: "4xOP01-016".
  function text(){
    const {leader,cards}=working.deck;
    return [...(leader?['1x'+leader]:[]),...ordered(cards).map(([n,q])=>q+'x'+n)].join('\n');
  }
  let back=null;
  function sheet(html,focus){
    back=document.activeElement;
    const panel=$('#print');
    panel.className='sheet';
    panel.innerHTML='<button aria-label="Close" data-back>'+icon('close')+'</button><section>'+html+'</section>';
    panel.hidden=false;
    for(const part of ['.worktop','.shelves']) /** @type {HTMLElement} */($(part)).inert=true;
    $(focus).focus();
  }
  function closeSheet(){
    $('#print').hidden=true;
    for(const part of ['.worktop','.shelves']) if($(part)) /** @type {HTMLElement} */($(part)).inert=false;
    if(back?.isConnected) back.focus();
    back=null;
  }
  async function copy(){
    const button=$('#copyList'), list=text();
    try{
      await navigator.clipboard.writeText(list);
      button.textContent='Copied';
      setTimeout(()=>{if(button.isConnected)button.textContent='Copy list';},1800);
    }catch{
      // Clipboard access can be refused (an address without https, a setting): the text stays selectable.
      sheet('<h2>Deck list</h2><p>Copying was blocked here. The list is selected: copy it with ⌘C, Ctrl+C or a long press.</p>'+
        '<textarea id="listText" readonly aria-label="Deck list" spellcheck="false"></textarea>','#listText');
      $('#listText').value=list;
      $('#listText').select();
    }
  }
  // The server reads the list (lists.py): which card a name means depends on the Leader's colors. A name that fits several cards
  // comes back with all of them and the player picks one. Legality is checked once the list is used.
  function paste(){
    sheet('<h2>Paste a deck list</h2><p>One card per line: how many, and its number or its whole name, such as 4xOP01-016, OP01-016 x4 or 4 Nami. The Leader has a line too.</p>'+
      '<textarea id="listText" aria-label="Deck list" spellcheck="false" autocomplete="off" aria-describedby="listNews"></textarea>'+
      '<div id="listReport"><div id="listNews" role="status"></div><ul id="listChoices"></ul></div><div class="save"><button data-back>Cancel</button>'+
      '<button id="useList" class="gold" disabled>Use this list</button></div>','#listText');
    const field=$('#listText'), picks={};
    let reading=/** @type {Wire.ReadList|null} */(null), asked=0, soon=0;
    async function read(){
      const mine=++asked, source=field.value;
      wait();
      if(!source.trim()){report();return;}
      try{
        const response=await fetch('/list',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({list:source,picks})});
        const data=await response.json();
        if(!response.ok)throw Error(data.error);
        if(mine===asked&&field.isConnected){reading=data;report();}
      }catch(error){
        if(mine===asked&&field.isConnected)report(error instanceof TypeError?'Grandline does not answer. Try again.':error.message);
      }
    }
    function report(problem=''){
      $('#listReport').removeAttribute('aria-busy');
      const news=$('#listNews'), choices=$('#listChoices'), held=/** @type {HTMLElement} */(document.activeElement)?.dataset.pick;
      const open=reading?.choices.filter(c=>!c.number).length||0, missed=reading?.missed||[];
      const whole=!!reading&&!!reading.leader&&!missed.length&&!open;
      $('#useList').disabled=!reading||!reading.leader&&!reading.cards.length;
      $('#listReport').classList.toggle('valid',whole);
      news.textContent=problem;
      choices.innerHTML='';
      if(!reading)return;
      news.innerHTML='<p>'+(reading.leader?esc(card(reading.leader).name):'No Leader yet')+' · '+reading.size+(reading.size===1?' card':' cards')+
        (whole?'. The rules check runs after you use it.':'.')+(reading.leader?'':' Add it as a line, or choose one in the deck builder.')+'</p>'+
        (missed.length?'<p>Left out:</p><ul class="missed">'+missed.map(m=>'<li>Line '+m.line+': “'+esc(m.text)+'” '+esc(m.why)+'</li>').join('')+'</ul>':'')+
        (open?'<p>'+(open===1?'One name fits':open+' names fit')+' several cards. Pick the card, or the line is left out.</p>':'');
      choices.innerHTML=reading.choices.map(c=>'<li><label><span>Line '+c.line+': “'+esc(c.text)+'”</span><select data-pick="'+esc(c.text)+'">'+option('','Choose 1 of '+c.options.length)+
        c.options.map(n=>option(n,[n,card(n).category,...(card(n).cost==null?[]:['cost '+card(n).cost]),...(card(n).power==null?[]:[card(n).power+' power']),card(n).colors.join(' and ')].join(' · '))).join('')+
        '</select></label></li>').join('');
      for(const select of /** @type {NodeListOf<HTMLSelectElement>} */(choices.querySelectorAll('select'))){
        select.value=reading.choices.find(c=>c.text===select.dataset.pick).number||'';
        if(select.dataset.pick===held)select.focus({preventScroll:true});
      }
    }
    // What was read last stays in sight until the answer is there, but it cannot be used.
    function wait(){
      reading=null;
      $('#useList').disabled=true;
      $('#listReport').setAttribute('aria-busy','true');
    }
    field.oninput=()=>{
      asked++;
      wait();
      clearTimeout(soon);
      soon=setTimeout(read,120);
    };
    $('#listChoices').onchange=e=>{
      const select=/** @type {HTMLSelectElement} */(e.target);
      picks[select.dataset.pick]=select.value;
      read();
    };
    $('#useList').onclick=async()=>{
      const taken=reading, use=$('#useList');
      if(!taken) return;
      if(working.dirty){
        const yes=await question('Replace your unsaved deck edits?','Replace');
        // The sheet may have been closed or the text changed while the question was open.
        if(!yes || !use.isConnected || $('#print').hidden || reading!==taken) return;
      }
      working={name:taken.leader?card(taken.leader).name+' crew':'New crew',deck:{leader:taken.leader,cards:taken.cards},dirty:true};
      back=null;
      closeSheet();
      reload();
      $('#pasteList').focus();
    };
  }
  let reload=()=>{};
  // Deleting needs a confirmation that names the deck. On the host a deck changed on another device is refused.
  // version is the one the player was shown, so a deck saved since on another device is refused rather than lost.
  async function remove(id,version=undefined){
    const entry=saved().find(d=>d.id===id);
    if(!entry) return {ok:false,message:'That deck is no longer saved.'};
    const losing=working?.id===id && working.dirty;
    if(!await question('Delete the deck “'+entry.name+'”?'+(losing?' Your unsaved edits to it are lost too.':'')+
      (harbor.profile?' It goes from every linked device.':''),'Delete')) return {ok:false};
    // A sync while the question was open can have removed it already.
    if(!saved().some(d=>d.id===id)) return {ok:false,message:'That deck is no longer saved.'};
    if(harbor.profile){
      try{await harbor.change('remove-deck',{id,version:version??entry.version});}
      catch(error){
        return {ok:false,noticed:true,message:error.refused?error.message:'Host unavailable. The deck is deleted when the host is back.'};
      }
    }else{
      try{localRecords.write(key,localRecords.read(key,[]).filter(d=>d.id!==id));}
      catch{return {ok:false,message:'Browser storage is unavailable. The deck was not deleted.'};}
    }
    if(working?.id===id) working=null;
    window.hub?.refreshDecks();
    return {ok:true};
  }
  let aside=/** @type {any} */(null);
  function leave(bounds){
    if(event!==bounds)return;
    clearTimeout(timer);
    revision++;
    const {deck}=working;
    event=null;working=aside;aside=null;
    bounds.left(deck);
  }
  function preview(n){
    const c=card(n);
    const detail=$('#print');
    detail.className='';
    detail.innerHTML='<button aria-label="Back to collection" data-back>'+icon('close')+'</button>'+
      '<img src="/art/'+n+'" alt="'+esc(c.name)+'"><section><small>'+chips(c)+n+' · '+c.category+'</small>'+
      '<h2>'+esc(c.name)+'</h2><p>'+esc(c.types.join(' / '))+'</p><p>'+esc(c.effect||'')+'</p>'+
      '<p>'+esc(c.trigger||'')+'</p>'+(barred(c)?'<p>Banned</p>':'')+quantity(c)+'</section>';
    detail.hidden=false;
    detail.querySelector('button').focus();
  }
  // bounds: an event's deck, built from its own cards. Every change goes to the event, which keeps it, so there is nothing to save.
  async function open(base=null,initial=null,bounds=/** @type {Wire.EventDeck|null} */(null)){
    if(typeof base!=='string') base=null;
    if(event)leave(event);
    if(base && working?.dirty && !await question('Replace your unsaved deck edits?','Replace')) return;
    show('<h2 id="title">Loading collection…</h2>');
    try{crew.init(await load());}catch(e){$('#title').textContent=e.message;return;}
    if(!dialog.open) return;
    if(bounds){
      aside=working;
      event=bounds;
      working={name:bounds.title,deck:{leader:bounds.leader,cards:bounds.cards}};
      dialog.addEventListener('close',()=>leave(bounds),{once:true});
    }
    if(base || !working) selectBase(base||'ST-01');
    if(initial && card(initial) && !card(initial).banned){
      if(card(initial).category==='leader') working.deck.leader=initial;
      else working.deck.cards.push([initial,1]);
      working.name=card(initial).name+' crew';
      working.dirty=true;
    }
    const sets=[...new Set(Object.values(library.cards).map(c=>c.set))].sort();
    show('<div class="workshop"><div class="worktop"><h2 id="title">'+(event?esc(event.title):'Deck builder')+'</h2>'+
      '<select id="base" aria-label="Load a deck">'+sources()+'</select><div class="deckTools"><button id="duplicate">Duplicate</button>'+
      '<button id="copyList">Copy list</button><button id="pasteList">Paste list</button><button id="deleteDeck">Delete</button>'+
      '<button id="fillDeck">Build for me</button></div></div>'+
      '<div class="shelves"><section class="browse"><div class="filters">'+
      '<input id="search" aria-label="Search cards" type="search" placeholder="Name, number, type or effect">'+
      '<select id="type" aria-label="Category">'+options('All types',['leader','character','stage','event'])+'</select>'+
      '<select id="color" aria-label="Color">'+options('All colors',['Red','Green','Yellow','Blue','Black','Purple'])+'</select>'+
      '<select id="set" aria-label="Set">'+options('All sets',sets)+'</select>'+
      '<select id="cost" aria-label="Cost">'+options('Cost',[0,1,2,3,4,5,6,7,'8+'])+'</select>'+
      '<select id="sort" aria-label="Sort">'+option('number','Number')+option('cost','Cost ↑')+option('power','Power ↓')+'</select></div>'+
      '<div class="pagination"><label><input type="checkbox" id="fit" checked> Leader colors</label><label><input type="checkbox" id="ownedOnly"> Owned</label><label><input type="checkbox" id="standardOnly"> Standard</label><span id="results"></span>'+
      '<span class="pageSteps"><button id="prev" aria-label="Previous page">‹</button><span id="page"></span><button id="next" aria-label="Next page">›</button></span></div>'+
      '<div id="collection"></div></section><section class="build"><input id="deckName" aria-label="Deck name" maxlength="48">'+
      '<div id="captain"></div><div class="meter"><div class="views" role="group" aria-label="Show">'+
      '<button data-view="list">List</button><button data-view="breakdown">Breakdown</button><button data-view="hand">Test hand</button></div>'+
      '<progress id="meter" max="'+most()+'"></progress><b id="total"></b></div>'+
      '<div id="lineup"></div><div id="breakdown" hidden></div><div id="hand" hidden></div><div id="validation" role="status"></div><div class="save">'+
      '<button id="saveDeck">Save</button><button id="playDeck" class="gold">Play deck</button></div></section></div>'+
      '<div id="print" hidden></div></div>');
    dialog.className='builder';
    // Short labels keep landscape filters legible, including after rotating an open builder.
    const narrow=matchMedia('(orientation:landscape) and (min-width:600px) and (max-height:500px)');
    const labels=()=>{
      for(const [id,short,long] of [['type','Type','All types'],['color','Color','All colors'],['set','Set','All sets'],['sort','No.','Number']]){
        const option=dialog.querySelector('#'+id+' option');
        if(option)option.textContent=narrow.matches?short:long;
      }
      const field=dialog.querySelector('#search');
      if(field)field.setAttribute('placeholder',narrow.matches?'Search':'Name, number, type or effect');
    };
    labels();
    narrow.addEventListener('change',labels);
    dialog.addEventListener('close',()=>narrow.removeEventListener('change',labels),{once:true});
    $('#fillDeck').hidden=!event;
    if(event){
      for(const id of ['base','duplicate','pasteList','deleteDeck','set','deckName'])$('#'+id).hidden=true;
      for(const id of ['ownedOnly','standardOnly'])$('#'+id).parentElement.hidden=true;
      $('#saveDeck').textContent='Done';
      $('#playDeck').textContent=event.play;
      $('.workshop').classList.add('eventDeck');
    }
    function refresh(){
      $('#fit').checked=!event;
      $('#deckName').value=working.name;
      $('#base').value=working.id||'';
      $('#type').value=working.deck.leader?'':'leader';
      for(const id of ['search','set','color','cost']) $('#'+id).value='';
      page=0;
      list();browse(true);validate();
    }
    reload=()=>{$('#base').innerHTML=sources();refresh();};
    refresh();
    $('#base').onchange=async e=>{
      const select=e.target, chosen=select.value, held=working;
      if(!chosen) return;
      if(working.dirty){
        // The list shows the deck on screen until the player agrees to replace it.
        select.value=working.id||'';
        if(!await question('Replace your unsaved deck edits?','Replace')) return;
        if(!select.isConnected || working!==held) return;
      }
      selectBase(chosen);refresh();
    };
    $('#duplicate').onclick=()=>{working.id=null;working.name+=' copy';working.dirty=true;refresh();};
    $('#deckName').oninput=e=>{
      working.name=e.target.value;working.dirty=true;
      $('#saveDeck').textContent=working.legal?'Save deck':'Save draft';
    };
    $('.browse').oninput=e=>{page=0;browse(true);if(e.target.id==='standardOnly')validate();};
    $('#next').onclick=()=>{page++;browse(true);};
    $('#prev').onclick=()=>{page--;browse(true);};
    $('#saveDeck').onclick=()=>event?dialog.close():save();
    $('#fillDeck').onclick=async()=>{
      const bounds=event, button=$('#fillDeck');
      if(size()&&!await question('Replace the deck you have built?','Replace'))return;
      try{
        const deck=await bounds.suggest();
        if(!button.isConnected||event!==bounds)return;
        working.deck=deck;
        refresh();
      }catch(error){if(button.isConnected)$('#validation').textContent=error.message;}
    };
    $('#copyList').onclick=copy;
    $('#pasteList').onclick=paste;
    let deleting=false;
    $('#deleteDeck').onclick=async()=>{
      // The question keeps focus on the button for Escape; a second press while the host answers does nothing.
      if(deleting) return;
      deleting=true;
      const outcome=await remove(working.id,working.version).finally(()=>{deleting=false;});
      const button=$('#deleteDeck');
      if(!button) return;
      if(outcome.ok){
        selectBase('blank');reload();
        button.textContent='Deleted';
        setTimeout(()=>{if(button.isConnected)button.textContent='Delete';},1800);
      }else{
        actions();
        if(outcome.message) $('#validation').textContent=outcome.message;
      }
    };
    $('#playDeck').onclick=()=>event?event.start():matchMenu(working);
    $('.workshop').onclick=e=>{
      const button=e.target.closest('button');
      if(!button) return;
      const d=button.dataset;
      if(d.preview) preview(d.preview);
      if(d.back!==undefined) closeSheet();
      if(d.view){view=d.view;showView();}
      if(d.odds!==undefined)drawOdds.open(ordered(working.deck.cards),card,sheet);
      if(button.id==='redraw') deal(true);
      if(d.plus||d.minus){
        const n=d.plus||d.minus;
        change(n,d.plus?1:-1);
        if(!$('#print').hidden){
          if(card(n).category==='leader') $('#print').hidden=true;
          else preview(n);
        }
      }
    };
  }
  dialog.addEventListener('cancel',e=>{
    if(dialog.classList.contains('builder') && $('#print') && !$('#print').hidden){
      e.preventDefault();closeSheet();
    }
  });
  $('#decks').hidden=false;
  $('#decks').onclick=open;
  return {open,load,remove,record:n=>library?.cards[n]||library?.held?.[n],specs,option,saved,thumbnail:thumb,colors:chips,breakdown,placing,dirty:()=>working?.dirty};
})();
