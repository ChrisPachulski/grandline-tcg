// One look on every screen: allowed fonts only, nothing from /design/, no button text spills, no sideways scroll,
// and the pairs that must match (seats, the shelf of draft sets, bounty rows, draft counts) line up to half a pixel.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {mkdtempSync,rmSync,mkdirSync}=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');

const FONTS=new Set(['Georgia, serif','system-ui, sans-serif','monospace']);
const SIZES=[[1440,900],[750,292],[390,844]];
const DRAFT={edition:'OP-04',seed:20261216,picks:Array(72).fill(0),results:{},chosen:[]};

// Runs in the page: every rule the look must keep on the screen that is showing now.
function inspect(){
  const problems=[];
  const shown=el=>el.getClientRects().length>0&&getComputedStyle(el).visibility!=='hidden';
  const name=el=>el.tagName.toLowerCase()+(el.id?'#'+el.id:'')+(el.className&&typeof el.className==='string'?'.'+el.className.trim().split(/\s+/).join('.'):'');
  for(const el of document.body.querySelectorAll('*')){
    if(!shown(el))continue;
    const font=getComputedStyle(el).fontFamily;
    if(!['Georgia, serif','system-ui, sans-serif','monospace'].includes(font))problems.push('font '+JSON.stringify(font)+' on '+name(el));
  }
  for(const b of document.body.querySelectorAll('button')){
    if(!shown(b)||!b.textContent.trim())continue;
    const box=b.getBoundingClientRect();
    const walk=document.createTreeWalker(b,NodeFilter.SHOW_TEXT);
    for(let t=walk.nextNode();t;t=walk.nextNode()){
      if(!t.textContent.trim()||!shown(t.parentElement))continue;
      // Badges placed on purpose across a card's edge are positioned, and an ellipsis is a deliberate cut, after one line or
      // after a clamped few (whose box must fit); any other text must sit inside its button.
      let el=t.parentElement,meant=false;
      for(;el&&el!==b;el=el.parentElement){
        const style=getComputedStyle(el);
        if(style.position==='absolute'||style.textOverflow==='ellipsis'&&style.overflowX!=='visible')meant=true;
        if(style.webkitLineClamp!=='none'&&style.overflowY==='hidden'){
          const r=el.getBoundingClientRect();
          if(r.left>=box.left-1&&r.right<=box.right+1&&r.top>=box.top-1&&r.bottom<=box.bottom+1)meant=true;
        }
      }
      if(meant)continue;
      const range=document.createRange();range.selectNodeContents(t);
      for(const r of range.getClientRects()){
        if(r.width<1)continue;
        if(r.left<box.left-1||r.right>box.right+1||r.top<box.top-1||r.bottom>box.bottom+1)
          problems.push('text outside '+name(b)+' "'+t.textContent.trim().slice(0,40)+'"');
      }
    }
  }
  const wide=document.documentElement.scrollWidth;
  if(wide>innerWidth)problems.push('page '+wide+'px wide in a '+innerWidth+'px window');
  return [...new Set(problems)];
}

// Runs in the page: things on one screen that must share a size or a line, measured in CSS pixels.
function aligned(screen){
  const problems=[];
  const box=el=>el.getBoundingClientRect();
  const same=(what,values)=>{
    if(values.length>1&&Math.max(...values)-Math.min(...values)>.5)problems.push(what+' differ: '+values.map(v=>v.toFixed(1)).join(', '));
  };
  if(screen==='play'||screen==='lobby'){
    const seats=()=>[...document.querySelectorAll('.showdown .seatCard')];
    const measure=when=>{
      for(const [what,part,edge] of [['seat tops',null,'top'],['side labels','.flag','top'],['card tops','.stackFace','top'],
        ['card heights','.stackFace','height'],['names','strong','top']])
        same(what+when,seats().map(s=>box(part?s.querySelector(part):s)[edge]));
    };
    measure('');
    const name=seats()[0].querySelector('strong'),was=name.textContent,before=box(name).height;
    name.textContent='Charlotte Linlin of the Four Emperors and Whole Cake Island';
    if(box(name).height<before*1.5)problems.push('the long seat name did not wrap, so the two-line case was not measured');
    measure(' with a two-line name');
    name.textContent=was;
  }
  if(screen==='events'){
    const tiles=[...document.querySelectorAll('.eventShelf button')];
    if(tiles.length<2)problems.push('only '+tiles.length+' sets on the shelf to measure');
    same('shelf tile widths',tiles.map(t=>box(t).width));
    same('shelf picture widths',tiles.map(t=>box(t.querySelector('img')).width));
    same('shelf picture heights',tiles.map(t=>box(t.querySelector('img')).height));
    same('shelf code heights',tiles.map(t=>box(t.querySelector('small')).height));
    const rows=new Map();
    for(const t of tiles){const top=Math.round(box(t).top);rows.set(top,[...(rows.get(top)||[]),t]);}
    if(rows.size===tiles.length)problems.push('no two shelf tiles share a row');
    for(const row of rows.values()){
      same('shelf tile bottoms',row.map(t=>box(t).bottom));
      same('shelf picture tops',row.map(t=>box(t.querySelector('img')).top));
      for(const t of row)
        if(Math.abs(box(t.querySelector('img')).left-box(t).left-box(row[0].querySelector('img')).left+box(row[0]).left)>.5)problems.push('shelf picture inset differs');
    }
  }
  if(screen==='voyage'){
    const cards=[...document.querySelectorAll('.bountyBoard article')];
    for(const c of cards){
      const bar=c.querySelector('progress');
      if(!bar||box(bar).height<4||box(bar).width<20)problems.push('no visible progress bar on '+c.querySelector('small').textContent);
    }
    const rows=new Map();
    for(const c of cards){const top=Math.round(box(c).top);rows.set(top,[...(rows.get(top)||[]),c]);}
    for(const row of rows.values()){
      same('bounty progress tops',row.map(c=>box(c.querySelector('progress')).top));
      same('bounty reward row tops',row.map(c=>box(c.querySelector('article>div:last-child')).top));
      same('bounty reward row bottoms',row.map(c=>box(c.querySelector('article>div:last-child')).bottom));
    }
  }
  if(screen==='draft-deck'){
    for(const b of document.querySelectorAll('.draftCards button')){
      const face=box(b.querySelector('img')),count=box(b.querySelector('b'));
      if(count.top<face.bottom-.5&&count.bottom>face.top+.5&&count.left<face.right-.5&&count.right>face.left+.5)
        problems.push('copy count covers the card face of '+b.dataset.include);
    }
  }
  return problems;
}

async function run(){
  const home=mkdtempSync(path.join(os.tmpdir(),'grandline-look-'));
  const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0'],{env:{...process.env,HOME:home}});
  server.stderr.pipe(process.stderr);
  const shots=process.env.GRANDLINE_LOOK_SHOTS;
  if(shots)mkdirSync(shots,{recursive:true});
  let browser;
  const failures=[];let checked=0;
  try{
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch();
    for(const [width,height] of SIZES){
      const context=await browser.newContext({viewport:{width,height},reducedMotion:'reduce',hasTouch:height<500});
      const p=await context.newPage();
      p.setDefaultTimeout(10000);
      const errors=[],design=[];
      p.on('pageerror',e=>errors.push(e.message));
      p.on('request',r=>{if(new URL(r.url()).pathname.startsWith('/design/'))design.push(r.url());});
      // A native dialog shows nothing in the Mac app; the page must ask in its own question instead.
      p.on('dialog',d=>{errors.push('native '+d.type()+': '+d.message());d.dismiss().catch(()=>{});});
      const click=s=>p.locator(s).first().click();
      const go=async(hash,ready)=>{await p.goto(url+'#'+hash);await p.waitForSelector(ready);};
      const check=async name=>{
        await p.evaluate(()=>document.fonts.ready.then(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))));
        if(shots)await p.screenshot({path:path.join(shots,name+'-'+width+'x'+height+'.png')});
        for(const problem of await p.evaluate(inspect))failures.push(name+' '+width+'x'+height+': '+problem);
        for(const problem of await p.evaluate(aligned,name))failures.push(name+' '+width+'x'+height+': '+problem);
        for(const request of design.splice(0))failures.push(name+' '+width+'x'+height+': requested '+request);
        checked++;
      };
      const screens=[
        ['home','home','.destinations'],
        ['play','play','#startDuel'],
        ['decks','decks','#crewQuery'],
        ['collection','collection','#binder article'],
        ['history','history','#pageBody .pageTitle'],
        ['voyage','voyage','.milestones'],
        ['profile','profile','#nickname'],
        ['style','style','[data-variant]'],
        ['packs','packs','#packs button'],
        ['friends','friends','#roomDeck'],
        ['settings','settings','.preferences'],
        ['guide','guide','[data-lesson]'],
        ['audio','audio','#enableAudio'],
        ['health','health','#health button'],
      ];
      for(const [name,hash,ready] of screens){await go(hash,ready);await check(name);}
      await go('decks','#crewQuery');
      await click('[data-build="ST-01"]');
      await p.waitForSelector('#saveDeck');
      await check('builder');
      // The page's own question over the open builder: same type, buttons and width rules.
      await p.fill('#deckName','Unsaved');
      await p.selectOption('#base','ST-02');
      await p.waitForSelector('dialog#question[open]');
      await check('question');
      await p.keyboard.press('Escape');
      await p.waitForSelector('#question',{state:'detached'});
      await p.keyboard.press('Escape');
      await go('lobby','#findMatch');
      await check('lobby');
      await click('#findMatch');
      await p.waitForSelector('#cancelSearch');
      await check('search');
      await click('#cancelSearch');
      await p.waitForSelector('#findMatch');
      await go('play','#startDuel');
      await click('[data-group=events]');
      await p.waitForSelector('[data-event="OP-01"]');
      await check('events');
      await click('[data-event="OP-01"]');
      await p.waitForSelector('[data-auto]');
      await Promise.all([p.waitForResponse(r=>r.url()===url+'table'&&r.request().postDataJSON().op==='draft'),click('[data-auto]')]);
      await click('[data-take="1"]');
      await p.waitForSelector('[data-take="1"][aria-pressed=true]');
      await check('draft');
      await p.evaluate(run=>{localStorage.setItem('grandline.draft.OP-04',JSON.stringify(run));localStorage.setItem('grandline.draft.current','OP-04');},DRAFT);
      await go('home','.destinations');
      await go('events','#captainDraft');
      await check('draft-deck');
      await go('play','#startDuel');
      await click('#startDuel');
      await p.waitForSelector('.fan');
      await check('opening');
      await click('[data-action=keep_hand]');
      await p.waitForSelector('main .mat');
      await p.waitForSelector('main:not([inert])');
      await check('duel');
      for(const e of errors)failures.push(width+'x'+height+': page error '+e);
      await context.close();
    }
  }finally{
    await browser?.close();
    server.kill('SIGINT');
    rmSync(home,{recursive:true,force:true});
  }
  assert.deepEqual(failures,[],failures.length+' look problems');
  console.log('Fonts, /design/ requests, button text, page width and alignment passed on '+checked+' screen checks ('+SIZES.length+' sizes).');
}
run().catch(e=>{console.error(e);process.exitCode=1;});
