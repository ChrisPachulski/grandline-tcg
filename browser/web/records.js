'use strict';
// Records: how a captain is doing, counted from the finished matches Match history already holds.
// The counting (entry, tally) touches no page, so browser/test_records.cjs holds it to a history worked out by hand.
const tallies=(()=>{
  const PAIR=3, SHOWN=8, DAY=86400000;
  const kinds={bot:'Bot Match',ranked:'Ranked',open:'Standard and Extra',draft:'Draft',pool:'Sealed',friend:'Friend challenge'};
  const formats={'':'All formats',bot:'Bot Match',standard:'Standard',extra:'Extra',draft:'Draft',pool:'Sealed',friend:'Friend challenge'};
  const spans={'':'All time',month:'Last 30 days',recent:'Last 20 matches'};
  const orders={first:'Going first',second:'Going second','':'Not recorded'};

  // The one place a stored match is read. A match it answers null for counts in no figure: a lesson, or a practice match with a move taken back; here is where
  // any other mark that should keep a match out belongs.
  function entry(r){
    const {settings,result}=r, human=settings.level==='human', mode=settings.mode||(human?'friendly':'bot');
    if(mode==='guided' || r.takebacks)return null;
    const drawn=!!result.draw, won=!drawn&&result.winner===(r.seat||1);
    const kind=mode.endsWith('_ranked')?'ranked':['standard','extra'].includes(mode)?'open':mode==='friendly'?'friend':mode;
    // Before the page wrote down who went first, only a solo match that did not roll for it can say so.
    const first=typeof r.first==='boolean'?r.first:({you:true,ai:false})[settings.first];
    return {token:r.token,finished:r.finished,turns:r.turn,won,drawn,lost:!drawn&&!won,conceded:result.reason==='concession',
      you:r.you,opponent:r.opponent,kind,format:mode.replace('_ranked','').replace('friendly','friend'),
      order:first===undefined?'':first?'first':'second',style:settings.style||'',level:settings.level||'',brought:!!r.brought};
  }
  const score=matches=>({matches,won:matches.filter(m=>m.won).length,lost:matches.filter(m=>m.lost).length,drawn:matches.filter(m=>m.drawn).length});
  // One row for each key, most matches first; rows of equal size stay in the order they were last played.
  function group(matches,key){
    const rows=new Map();
    for(const m of matches)rows.set(key(m),[...rows.get(key(m))||[],m]);
    return [...rows].map(([id,list])=>({id,...score(list)})).sort((a,b)=>b.matches.length-a.matches.length);
  }
  const arranged=(rows,keys)=>rows.sort((a,b)=>keys.indexOf(a.id)-keys.indexOf(b.id));
  const mean=list=>list.length?list.reduce((sum,m)=>sum+m.turns,0)/list.length:null;
  // The matches of the longest row of wins, the latest one where two are as long. A loss or a draw ends a run.
  function streak(matches){
    let best=[], run=[];
    for(const m of matches.toReversed()){
      run=m.won?[m,...run]:[];
      if(run.length&&run.length>=best.length)best=run;
    }
    return best;
  }
  // rows: matches as Match history lists them. The last 20 are counted after the format is chosen.
  function tally(rows,{format='',span=''}={},now=Date.now()){
    const counted=rows.map(entry).filter(Boolean).sort((a,b)=>b.finished-a.finished);
    let matches=counted.filter(m=>!format||m.format===format);
    if(span==='month')matches=matches.filter(m=>m.finished>=now-30*DAY);
    if(span==='recent')matches=matches.slice(0,20);
    const won=matches.filter(m=>m.won), lost=matches.filter(m=>m.lost);
    const pairs=group(matches,m=>m.you+' '+m.opponent);
    return {counted:counted.length,...score(matches),
      gaveUp:lost.filter(m=>m.conceded),handed:won.filter(m=>m.conceded),
      streak:streak(matches),turns:{won:mean(won),lost:mean(lost)},
      yours:group(matches,m=>m.you),theirs:group(matches,m=>m.opponent),
      pairs:pairs.filter(p=>p.matches.length>=PAIR),fewer:pairs.filter(p=>p.matches.length<PAIR).length,
      rivals:group(matches.filter(m=>m.kind==='bot'),m=>[m.style||(m.level||!m.brought?'classic':'unknown'),m.level].join(' ')),
      kinds:arranged(group(matches,m=>m.kind),Object.keys(kinds)),
      orders:arranged(group(matches,m=>m.order),Object.keys(orders))};
  }

  // ---- The page ----
  const chosen={format:'',span:''}, whole=new Set();
  let opened='';
  const rate=row=>Math.round(100*row.won/row.matches.length)+'%';
  const count=n=>n.toLocaleString()+(n===1?' match':' matches');
  function rivalName(id){
    const [style,level]=id.split(' ');
    if(style==='unknown')return 'Rival not recorded';
    return (rivals.profile({mode:'bot',style})?.name||'Classic AI')+' · '+({...rivals.levels,admiral:'Admiral'}[level]||'level not recorded');
  }
  const rivalOrder=()=>[...['pressure','control','guard','classic'].flatMap(s=>[...Object.keys(rivals.levels),'admiral',''].map(l=>s+' '+l)),'unknown '];
  // matches: every match the captain has. name: a card's name, safe in the page. note: what is counted. open(label,tokens) shows matches.
  function page({matches,name,note,tabs,open}){
    const back=opened;
    opened='';
    const root=$('#pageBody'), links=new Map();
    const code=n=>' <small class="cardCode">'+esc(n)+'</small>';
    // A long name breaks after a full stop or a quotation mark before it breaks inside a word.
    const soft=n=>name(n).replace(/\.|&quot;|&#34;|&#39;|"/g,m=>m+'<wbr>');
    const face=n=>'<img loading="lazy" src="/thumb/'+esc(n)+'" alt="">';
    const pick=(id,title,values)=>'<select id="'+id+'" aria-label="'+title+'">'+Object.entries(values).map(([k,v])=>decks.option(k,v)).join('')+'</select>';
    function table(id,title,head,rows,label,shown,extra=''){
      if(!rows.length&&!extra)return '';
      const draws=rows.some(r=>r.drawn), cut=whole.has(id)?rows:rows.slice(0,SHOWN);
      return '<section class="standing"><h2 id="'+id+'Title">'+title+'</h2>'+(rows.length?'<table aria-labelledby="'+id+'Title"><thead><tr><th scope="col">'+head+'</th>'+
        ['Played','Won','Lost',...(draws?['Drawn']:[]),'Win rate'].map(t=>'<th scope="col">'+t+'</th>').join('')+'</tr></thead><tbody>'+
        cut.map(r=>{
          const key=id+' '+r.id;
          links.set(key,[label(r.id),r.matches]);
          return '<tr data-behind="'+esc(key)+'"><th scope="row"><button type="button">'+shown(r.id)+'</button></th>'+
            [r.matches.length,r.won,r.lost,...(draws?[r.drawn]:[]),rate(r)].map(n=>'<td>'+n.toLocaleString()+'</td>').join('')+'</tr>';
        }).join('')+'</tbody></table>':'')+
        (cut.length<rows.length?'<button type="button" data-whole="'+id+'">Show all '+rows.length+'</button>':'')+extra+'</section>';
    }
    // A figure with no match behind it is no button.
    function figure(id,title,value,list,text){
      links.set(id,[title,list]);
      const inner='<b>'+value+'</b><small>'+title+'</small><span>'+text+'</span>';
      return list.length?'<button type="button" data-behind="'+id+'">'+inner+'</button>':'<div>'+inner+'</div>';
    }
    function draw(){
      const t=tally(matches,chosen), size=t.matches.length;
      links.clear();
      const part=n=>size?Math.round(100*n/size)+'% of '+count(size):'No matches';
      const turns=n=>n===null?'–':n.toFixed(1);
      const leader=n=>name(n)+' ('+esc(n)+')';
      const vs=id=>id.split(' ');
      const single=n=>face(n)+'<span>'+soft(n)+code(n)+'</span>';
      $('#standings').innerHTML=!t.counted?'<div class="quiet">'+icon('time')+'<h2>No matches to count yet</h2><p>Finish a match, and this page shows which of your Leaders win, who beats them and whether going first helps.</p><button class="gold" data-solo>Play solo</button></div>':
        !size?'<div class="quiet">'+icon('time')+'<h2>No matches fit this filter</h2><p>'+esc(formats[chosen.format])+' · '+esc(spans[chosen.span])+'. Other choices have '+count(t.counted)+'.</p><button type="button" data-unfiltered>Show all matches</button></div>':
        '<div class="figures">'+figure('all','Matches',size.toLocaleString(),t.matches,'finished')+
          figure('won','Won',t.won.toLocaleString(),t.matches.filter(m=>m.won),part(t.won))+
          figure('lost','Lost',t.lost.toLocaleString(),t.matches.filter(m=>m.lost),part(t.lost))+
          (t.drawn?figure('drawn','Drawn',t.drawn.toLocaleString(),t.matches.filter(m=>m.drawn),part(t.drawn)):'')+
          (t.gaveUp.length?figure('gaveUp','You conceded',t.gaveUp.length.toLocaleString(),t.gaveUp,'counted as lost'):'')+
          (t.handed.length?figure('handed','They conceded',t.handed.length.toLocaleString(),t.handed,'counted as won'):'')+
          figure('streak','Longest winning run',t.streak.length.toLocaleString(),t.streak,t.streak.length===1?'win':'wins in a row')+
          figure('turnsWon','Turns in a win',turns(t.turns.won),t.matches.filter(m=>m.won),'average of '+count(t.won))+
          figure('turnsLost','Turns in a loss',turns(t.turns.lost),t.matches.filter(m=>m.lost),'average of '+count(t.lost))+'</div>'+
        '<div class="standings">'+
          table('yours','Your Leaders','Leader',t.yours,n=>'Your Leader '+leader(n),single)+
          table('theirs','Opposing Leaders','Leader',t.theirs,n=>'Against '+leader(n),single)+
          table('pairs','Leader against Leader','Yours against theirs',t.pairs,id=>vs(id).map(leader).join(' against '),
            id=>vs(id).map(face).join('')+'<span>'+soft(vs(id)[0])+code(vs(id)[0])+'<i>against '+soft(vs(id)[1])+code(vs(id)[1])+'</i></span>',
            t.fewer?'<p class="subtle">'+(t.pairs.length?t.fewer+(t.fewer===1?' other pair has':' other pairs have'):'Every pair so far has')+' fewer than '+PAIR+' matches.</p>':'')+
          table('rivals','Rival captains','Captain and level',arranged(t.rivals,rivalOrder()),rivalName,rivalName)+
          table('kinds','Kinds of match','Kind',t.kinds,id=>kinds[id]||'Other',id=>kinds[id]||'Other')+
          table('orders','Turn order','Turn order',t.orders,id=>id?orders[id]:'Turn order not recorded',id=>orders[id])+'</div>';
    }
    root.innerHTML='<div class="pageTitle"><h1>Records</h1>'+tabs+'</div><p class="subtle">'+note+'</p>'+
      '<div class="recordFilters">'+pick('recordFormat','Format',formats)+pick('recordSpan','Time',spans)+'</div><div id="standings"></div>';
    $('.recordFilters').hidden=!tally(matches).counted;
    $('#recordFormat').value=chosen.format;$('#recordSpan').value=chosen.span;
    $('.recordFilters').onchange=()=>{Object.assign(chosen,{format:$('#recordFormat').value,span:$('#recordSpan').value});draw();};
    $('#standings').onclick=e=>{
      const at=/** @type {HTMLElement} */(e.target), row=/** @type {HTMLElement|null} */(at.closest('[data-behind]'));
      const more=/** @type {HTMLElement|null} */(at.closest('[data-whole]'));
      if(row){
        const [label,list]=links.get(row.dataset.behind);
        opened=row.dataset.behind;
        open(label,list.map(m=>m.token));
      }else if(more){
        whole.add(more.dataset.whole);draw();
        // The first row that was hidden takes the focus the button had.
        /** @type {HTMLElement} */(document.querySelectorAll('[aria-labelledby="'+more.dataset.whole+'Title"] tbody button')[SHOWN])?.focus();
      }else if(at.closest('[data-unfiltered]')){
        Object.assign(chosen,{format:'',span:''});
        $('#recordFormat').value=$('#recordSpan').value='';
        draw();$('#recordFormat').focus();
      }
    };
    draw();
    // Back from the matches of a row: the keyboard goes on where it was.
    const last=back&&/** @type {HTMLElement|null} */(document.querySelector('[data-behind="'+CSS.escape(back)+'"]'));
    if(last)(last.querySelector('button')||last).focus();
  }
  return {entry,tally,page};
})();
