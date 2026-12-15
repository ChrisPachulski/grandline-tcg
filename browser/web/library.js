'use strict';
const decks = (() => {
  const key='grandline.decks.v1';
  let library, working, timer, revision=0, page=0;
  const perPage=36;
  const saved=()=>{
    if(harbor.profile)return Object.values(harbor.profile.decks).map(d=>structuredClone(d));
    try { return JSON.parse(localStorage.getItem(key)) || []; }
    catch { return []; }
  };
  const specs=()=>saved().filter(d=>d.legal);
  const card=n=>library.cards[n];
  const thumb=n=>'<img loading="lazy" src="/thumb/'+n+'" alt="'+esc(card(n).name)+'">';
  const size=()=>working.deck.cards.reduce((sum,row)=>sum+row[1],0);
  const count=n=>working.deck.cards.find(row=>row[0]===n)?.[1]||0;
  const option=(value,text)=>'<option value="'+esc(value)+'">'+esc(text)+'</option>';
  const options=(name,values)=>option('',name)+values.map(v=>option(v,v)).join('');
  const chips=c=>c.colors.map(color=>'<i title="'+color+'" class="dot '+color+'"></i>').join('');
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
      library.formats.decks.map(s=>option(s.id,'Copy '+s.id+' · '+s.name)).join('')+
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
    return !c.banned && (c.category==='leader' ||
      (compatible(c) && count(c.number)<(c.copy_limit??50) && size()<50));
  }
  function quantity(c){
    const n=c.number;
    if(c.category==='leader') return '<button data-plus="'+n+'" '+(c.banned?'disabled':'')+'>'+
      (c.banned?'Banned':working.deck.leader===n?'Selected':'Set leader')+'</button>';
    return '<div class="qty"><button aria-label="Remove '+esc(c.name)+'" data-minus="'+n+'" '+
      (!count(n)?'disabled':'')+'>−</button><b>'+count(n)+'</b><button aria-label="Add '+esc(c.name)+
      '" data-plus="'+n+'" '+(canAdd(c)?'':'disabled')+'>+</button></div>';
  }
  function browse(top=false){
    const query=$('#search').value.toLowerCase().trim().split(/\s+/);
    const type=$('#type').value, color=$('#color').value, set=$('#set').value, cost=$('#cost').value;
    const filtered=Object.values(library.cards).filter(c=>{
      if(type && type!==c.category || color && !c.colors.includes(color) || set && set!==c.set) return false;
      if(cost && !(cost==='8+'?c.cost>=8:String(c.cost)===cost)) return false;
      if($('#standardOnly').checked && !c.standard) return false;
      if($('#ownedOnly').checked && !crew.count(c.number)) return false;
      if($('#fit').checked && (!compatible(c)||c.banned)) return false;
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
      '<div class="code">'+chips(c)+c.number+'</div>'+quantity(c)+'</article>').join('')||
      '<p class="empty">No cards match. Try another name or clear the filters.</p>';
    if(top) $('#collection').scrollTop=0;
  }
  function list(){
    const {leader,cards}=working.deck;
    $('#captain').innerHTML=leader?'<button data-preview="'+leader+'">'+thumb(leader)+'</button><div><small>'+
      chips(card(leader))+'Leader</small><strong>'+esc(card(leader).name)+'</strong></div>':'<span>Choose a leader</span>';
    $('#total').textContent=size()+' / 50';
    $('#meter').value=size();
    $('#lineup').innerHTML=cards.map(([n])=>'<div class="row" data-row="'+n+'"><button data-preview="'+n+'">'+
      thumb(n)+'<span>'+esc(card(n).name)+'<small>'+n+'</small></span></button>'+quantity(card(n))+'</div>').join('')||
      '<p>Add cards from the collection. Your Leader sets the deck colors.</p>';
  }
  function validate(){
    const version=++revision;
    clearTimeout(timer);
    $('#playDeck').disabled=true;
    $('#saveDeck').disabled=true;
    $('#validation').textContent='Checking deck…';
    timer=setTimeout(async()=>{
      try{
        const res=await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({op:'check',deck:working.deck,mode:$('#standardOnly').checked?'standard':'extra'})});
        const verdict=await res.json();
        if(!res.ok) throw Error(verdict.error);
        if(version!==revision || !$('#validation')) return;
        working.legal=verdict.legal;
        $('#validation').textContent=verdict.legal?'Ready to play · '+verdict.don+' DON!!':
          verdict.problems.map(p=>p.message+(p.cards.length?' '+p.cards.join(', '):'')).join(' ');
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
      $('#type').value='character';
      $('#fit').checked=true;
      $('#search').value='';
      page=0;
    } else if(row){
      row[1]+=amount;
      if(!row[1]) deck.cards.splice(deck.cards.indexOf(row),1);
    } else if(amount>0) deck.cards.push([n,1]);
    working.dirty=true;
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
        window.hub?.refreshDecks();
      }catch(error){if(button.isConnected)$('#validation').textContent=error.message;}
      finally{if(button.isConnected)button.disabled=false;}
      return;
    }
    const index=sets.findIndex(d=>d.id===entry.id);
    if(index>=0) sets[index]=entry;
    else sets.push(entry);
    try{localStorage.setItem(key,JSON.stringify(sets));}
    catch {$('#validation').textContent='Browser storage is unavailable. You can still play this deck.';return;}
    working.dirty=false;
    $('#base').innerHTML=sources();
    $('#base').value=working.id;
    $('#saveDeck').textContent='Saved';
    window.hub?.refreshDecks();
  }
  function preview(n){
    const c=card(n);
    const detail=$('#print');
    detail.innerHTML='<button aria-label="Back to collection" data-back>'+icon('close')+'</button>'+
      '<img src="/art/'+n+'" alt="'+esc(c.name)+'"><section><small>'+chips(c)+n+' · '+c.category+'</small>'+
      '<h2>'+esc(c.name)+'</h2><p>'+esc(c.types.join(' / '))+'</p><p>'+esc(c.effect||'')+'</p>'+
      '<p>'+esc(c.trigger||'')+'</p>'+(c.banned?'<p>Banned</p>':'')+quantity(c)+'</section>';
    detail.hidden=false;
    detail.querySelector('button').focus();
  }
  async function open(base=null,initial=null){
    if(typeof base!=='string') base=null;
    if(base && working?.dirty && !confirm('Replace your unsaved deck edits?')) return;
    show('<h2 id="title">Loading collection…</h2>');
    try{crew.init(await load());}catch(e){$('#title').textContent=e.message;return;}
    if(!dialog.open) return;
    if(base || !working) selectBase(base||'ST-01');
    if(initial && card(initial) && !card(initial).banned){
      if(card(initial).category==='leader') working.deck.leader=initial;
      else working.deck.cards.push([initial,1]);
      working.name=card(initial).name+' crew';
      working.dirty=true;
    }
    const sets=[...new Set(Object.values(library.cards).map(c=>c.set))].sort();
    show('<div class="workshop"><div class="worktop"><h2 id="title">Deck builder</h2>'+
      '<select id="base" aria-label="Load a deck">'+sources()+'</select><button id="duplicate">Duplicate</button></div>'+
      '<div class="shelves"><section class="browse"><div class="filters">'+
      '<input id="search" aria-label="Search cards" type="search" placeholder="Name, number, type or effect">'+
      '<select id="type" aria-label="Category">'+options('All types',['leader','character','stage','event'])+'</select>'+
      '<select id="color" aria-label="Color">'+options('All colors',['Red','Green','Yellow','Blue','Black','Purple'])+'</select>'+
      '<select id="set" aria-label="Set">'+options('All sets',sets)+'</select>'+
      '<select id="cost" aria-label="Cost">'+options('Cost',[0,1,2,3,4,5,6,7,'8+'])+'</select>'+
      '<select id="sort" aria-label="Sort">'+option('number','Number')+option('cost','Cost ↑')+option('power','Power ↓')+'</select></div>'+
      '<div class="pagination"><label><input type="checkbox" id="fit" checked> Leader colors</label><label><input type="checkbox" id="ownedOnly"> Owned</label><label><input type="checkbox" id="standardOnly"> Standard</label><span id="results"></span>'+
      '<button id="prev" aria-label="Previous page">‹</button><span id="page"></span><button id="next" aria-label="Next page">›</button></div>'+
      '<div id="collection"></div></section><section class="build"><input id="deckName" aria-label="Deck name" maxlength="48">'+
      '<div id="captain"></div><div class="meter"><progress id="meter" max="50"></progress><b id="total"></b></div>'+
      '<div id="lineup"></div><div id="validation" role="status"></div><div class="save">'+
      '<button id="saveDeck">Save</button><button id="playDeck" class="gold">Play deck</button></div></section></div>'+
      '<div id="print" hidden></div></div>');
    dialog.className='builder';
    function refresh(){
      $('#deckName').value=working.name;
      $('#base').value=working.id||'';
      $('#type').value=working.deck.leader?'':'leader';
      for(const id of ['search','set','color','cost']) $('#'+id).value='';
      page=0;
      list();browse(true);validate();
    }
    refresh();
    $('#base').onchange=e=>{
      if(!e.target.value) return;
      if(working.dirty && !confirm('Replace your unsaved deck edits?')){
        e.target.value=working.id||'';return;
      }
      selectBase(e.target.value);refresh();
    };
    $('#duplicate').onclick=()=>{working.id=null;working.name+=' copy';working.dirty=true;refresh();};
    $('#deckName').oninput=e=>{
      working.name=e.target.value;working.dirty=true;
      $('#saveDeck').textContent=working.legal?'Save deck':'Save draft';
    };
    $('.browse').oninput=e=>{page=0;browse(true);if(e.target.id==='standardOnly')validate();};
    $('#next').onclick=()=>{page++;browse(true);};
    $('#prev').onclick=()=>{page--;browse(true);};
    $('#saveDeck').onclick=save;
    $('#playDeck').onclick=()=>matchMenu(working);
    $('.workshop').onclick=e=>{
      const button=e.target.closest('button');
      if(!button) return;
      const d=button.dataset;
      if(d.preview) preview(d.preview);
      if(d.back!==undefined) $('#print').hidden=true;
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
      e.preventDefault();$('#print').hidden=true;
    }
  });
  $('#decks').hidden=false;
  $('#decks').onclick=open;
  return {open,load,specs,option,saved,thumbnail:thumb,colors:chips,dirty:()=>working?.dirty};
})();
