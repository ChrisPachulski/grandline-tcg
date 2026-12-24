'use strict';
// A local transfer never contains friend keys, seat keys, match logs or ranked results.
const transfer=(()=>{
  const captain='grandline.captain.v1', library='grandline.decks.v1';
  function encode(state){
    const {name,face,sky,mat,sleeve,owned}=state;
    const lists=decks.saved().map(({name,deck})=>({name,deck}));
    return JSON.stringify({format:'grandline-library',version:1,name,face,sky,mat,sleeve,owned,lists},null,2);
  }
  function open(state,catalog,done){
    show('<h2 id="title">Transfer your library</h2><p>Copy your captain, style, collection and saved decks between devices. Rank, rewards, history and friends stay on this device.</p>'+
      '<p><button id="exportLibrary">Save a copy</button></p><label>Choose a Grandline copy<input type="file" accept=".json,application/json" id="importLibrary"></label>'+
      '<p role="status" id="transferMessage"></p><button class="gold" id="mergeLibrary" hidden>Merge library</button>');
    const merge=$('#mergeLibrary'),message=$('#transferMessage');
    $('#exportLibrary').onclick=()=>{
      const blob=new Blob([encode(state)],{type:'application/json'});
      const link=document.createElement('a');
      link.href=URL.createObjectURL(blob);
      link.download='grandline-library.json';
      link.click();setTimeout(()=>URL.revokeObjectURL(link.href),30000);
    };
    let version=0;
    $('#importLibrary').onchange=async e=>{
      const rev=++version;
      merge.hidden=true;message.textContent='Checking copy…';
      const file=e.target.files[0];
      const check=ok=>{if(!ok)throw Error('Invalid or incompatible library. No changes made.');};
      try{
        check(file&&file.size<=1024*1024);
        const source=JSON.parse(await file.text());
        check(source?.format==='grandline-library'&&source.version===1&&Array.isArray(source.lists)&&source.lists.length<=200);
        const exists=n=>typeof n==='string'&&Object.hasOwn(catalog.cards,n);
        const title=(s,max)=>typeof s==='string'&&s.trim()&&s.length<=max;
        check(title(source.name,18)&&exists(source.face)&&[source.sky,source.mat,source.sleeve].every(i=>Number.isInteger(i)&&i>=0&&i<=5));
        check(source.owned&&typeof source.owned==='object'&&!Array.isArray(source.owned));
        const incoming=Object.entries(source.owned);
        for(const [n,q] of incoming)check(exists(n)&&Number.isSafeInteger(q)&&q>=0&&q<=100000);
        const previous=[localStorage.getItem(captain),localStorage.getItem(library)];
        const saved=JSON.parse(previous[1]||'[]');
        check(Array.isArray(saved));
        const signature=d=>JSON.stringify([d.name,d.deck.leader,d.deck.cards]);
        const known=new Set(saved.map(signature));
        let added=0;
        for(const item of source.lists){
          if(rev!==version||!dialog.open||!message.isConnected)return;
          check(title(item?.name,100)&&Array.isArray(item.deck?.cards));
          const {leader,cards}=item.deck;
          check((leader===null||exists(leader))&&cards.length<=50&&cards.every(row=>Array.isArray(row)&&row.length===2&&exists(row[0])&&Number.isInteger(row[1])&&row[1]>0));
          check(cards.reduce((n,row)=>n+row[1],0)<=50&&new Set(cards.map(row=>row[0])).size===cards.length);
          if(known.has(signature(item)))continue;
          const deck={leader,cards};
          const res=await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({op:'check',deck})});
          check(res.ok);
          const verdict=await res.json();
          const id=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
          saved.push({id,deck,name:item.name,dirty:false,legal:verdict.legal===true});
          known.add(signature(item));added++;
        }
        if(rev!==version||!message.isConnected)return;
        message.textContent='Use '+source.name+' and their style, add '+added+' decks and keep the higher count for each card. Your existing decks stay saved.';
        merge.hidden=false;
        merge.onclick=()=>{
          if(previous[0]!==localStorage.getItem(captain)||previous[1]!==localStorage.getItem(library)){
            message.textContent='Library changed in another tab. Choose the file again.';merge.hidden=true;return;
          }
          // A sleeve or playmat bought in a Mac's store stays there; this browser uses the first one instead.
          const {name,face}=source, sky=catalog.store.styles.sky[source.sky]?source.sky:0, mat=source.mat>2?0:source.mat, sleeve=source.sleeve>2?0:source.sleeve;
          const owned={...state.owned};
          for(const [n,q] of incoming)owned[n]=Math.max(owned[n]||0,q);
          try{
            localRecords.write(library,saved);
            localRecords.write(captain,{...state,name,face,sky,mat,sleeve,owned});
          }catch{
            if(previous[1]===null)localStorage.removeItem(library);
            else localStorage.setItem(library,previous[1]);
            message.textContent='Unable to save. Check device storage.';return;
          }
          dialog.close();done();
        };
      }catch{if(rev===version)message.textContent='Unreadable or incompatible library. No changes made.';}
    };
  }
  return {open};
})();
