// One look on every screen: allowed fonts only, nothing from /design/, no button text spills, no sideways scroll,
// and the pairs that must match (seats, the shelf of draft sets, bounty rows, draft counts) line up to half a pixel.
// Then the night sea at its own sizes: nothing of the table covers another part of it or leaves the window, and every text
// that stands on the water is read against the pixels behind it, in every environment and over every playmat.
// The second half of the environments is measured by test_environments.cjs, so that neither file takes two minutes.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {mkdtempSync,rmSync,mkdirSync}=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');
const {winningLine}=require('./gui_harness.cjs');
const {resized}=require('./settle.cjs');

// The Mac's own graphics draw a sea several times faster than the browser's software does.
const GPU=process.platform==='darwin'?['--enable-gpu','--use-angle=metal','--ignore-gpu-blocklist']:[];
const FONTS=new Set(['Georgia, serif','system-ui, sans-serif','monospace']);
const SIZES=[[1440,900],[750,292],[390,844]];
const {sky:SKIES,mat:MATS}=require('./web/store.json').styles;
const SEA=[[1920,1080],[1512,982],[1280,800],[1024,768],[1024,640],[844,390],[667,375],[390,844]];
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

// Runs in the page: the parts of the night table that cover each other, are cut, or leave the window.
function crossed(){
  const problems=[], box=n=>n.getBoundingClientRect();
  const all=s=>[...document.querySelectorAll(s)].filter(n=>box(n).width&&box(n).height&&!n.closest('[hidden]'));
  const name=n=>(n.className||n.tagName)+(n.dataset.card?' #'+n.dataset.card:'')+' "'+n.textContent.trim().slice(0,20)+'"';
  const meet=(a,b,by)=>a.left<b.right-by&&b.left<a.right-by&&a.top<b.bottom-by&&b.top<a.bottom-by;
  if(document.body.dataset.view!=='night'||!document.body.classList.contains('atSea'))problems.push('the night sea is not drawn');
  if(document.documentElement.scrollWidth>innerWidth||document.documentElement.scrollHeight>innerHeight+1)problems.push('page overflow');
  const strip=$('.hand>div')&&box($('.hand>div'));
  const parts={card:all('.board .card'),numbers:all('.stats>*,.resources>*'),line:all('.divide>span'),dock:all('.dock>:not(.finish),.dock .finish>*>*'),
    // A hand that scrolls is cut by its strip.
    hand:all('.hand .card').filter(n=>box(n).left>=strip.left-1&&box(n).right<=strip.right+1),header:all('body>header :is(a,button)')};
  // A rested card leans over its place, so cards may touch by a little.
  for(const [a,b,by] of [['card','numbers',6],['card','line',6],['card','dock',6],['card','hand',6],['card','header',6],['numbers','hand',1],['numbers','dock',1],
    ['numbers','header',1],['numbers','line',1],['line','dock',1],['dock','hand',1]])
    for(const x of parts[a])for(const y of parts[b])if(meet(box(x),box(y),by))problems.push(name(x)+' covers '+name(y));
  for(const n of [...Object.values(parts).flat(),...all('.dock *,.opening button,.opening h1,.opening .captain')]){
    const r=box(n);
    if(!n.closest('svg')&&(r.left<-1||r.right>innerWidth+1||r.top<-1||r.bottom>innerHeight+1))problems.push(name(n)+' leaves the window');
  }
  const dock=$('.dock');
  if(dock&&dock.scrollHeight>dock.clientHeight+1)problems.push('the dock is cut');
  return [...new Set(problems)];
}
// Runs in the page: the texts that stand on the water, with their boxes and colours.
function onWater(){
  const out=[];
  for(const n of document.querySelectorAll('.stats *,.resources *,.divide *,.slot,.dock :is(h2,p,a),.opening :is(h1,p,small,b,strong)')){
    const s=getComputedStyle(n);
    if(s.visibility==='hidden'||n.closest('button,[hidden],[inert]'))continue;
    for(const t of n.childNodes){
      if(t.nodeType!==Node.TEXT_NODE||!t.textContent.trim())continue;
      const range=document.createRange();
      range.selectNodeContents(t);
      for(const r of range.getClientRects())if(r.width>3&&r.height>5)
        out.push({text:t.textContent.trim().slice(0,24),rgb:s.color.match(/[\d.]+/g).slice(0,3).map(Number),large:parseFloat(s.fontSize)>=24||parseFloat(s.fontSize)>=18.6&&+s.fontWeight>=700,
          x:Math.floor(r.x),y:Math.floor(r.y),w:Math.ceil(r.width),h:Math.ceil(r.height)});
    }
  }
  return out;
}
// Runs in an empty page: the contrast of each text against the lightest twentieth of the picture behind it, and those that fall short.
async function dim({png,spots}){
  const image=new Image();
  image.src='data:image/png;base64,'+png;
  await image.decode();
  const pen=new OffscreenCanvas(image.width,image.height).getContext('2d');
  pen.drawImage(image,0,0);
  const part=v=>v/255<=.03928?v/255/12.92:((v/255+.055)/1.055)**2.4, light=(r,g,b)=>.2126*part(r)+.7152*part(g)+.0722*part(b);
  return spots.flatMap(s=>{
    const {data}=pen.getImageData(s.x,s.y,s.w,s.h), behind=[];
    for(let i=0;i<data.length;i+=4)behind.push(light(data[i],data[i+1],data[i+2]));
    behind.sort((a,b)=>a-b);
    const contrast=(light(...s.rgb)+.05)/(behind[Math.floor(behind.length*.95)]+.05);
    return contrast<(s.large?3:4.5)?['"'+s.text+'" '+contrast.toFixed(1)+':1']:[];
  });
}
// The table of a recorded match on the night sea: the opening hand, a main phase, an attack and the result.
async function night(browser,url,failures,shots,skies){
  const context=await browser.newContext({viewport:{width:1512,height:982},reducedMotion:'reduce'});
  const p=await context.newPage();
  // The client's own page may not open a picture made here: an empty one reads it.
  const meter=await context.newPage();
  p.setDefaultTimeout(20000);
  p.on('pageerror',e=>failures.push('night sea: page error '+e.message));
  await p.goto(url+'#table');
  await p.waitForSelector('.mat,.opening');
  await p.evaluate(()=>update({op:'new',deck:'ST-01',opponent:'ST-02',level:'fast',first:'you',seed:11}));
  let texts=0, tables=0;
  const read=[];
  // The still sea is drawn at once for another environment and playmat. Between them the sizes show every pair of a sea and a mat.
  const wear=pair=>p.evaluate(([sky,mat])=>{Object.assign(document.body.dataset,{sky,mat});document.dispatchEvent(new Event('waterchange'));},pair);
  const wanted=['mulligan','main','block','result'];
  for(let i=0;wanted.length;i++){
    await p.waitForFunction(()=>!busy&&!$('#game').inert&&(match.ask.kind!=='waiting'||match.view.result));
    const kind=await p.evaluate(()=>match.view.result?'result':match.ask.kind);
    // Of the main phases a late one, with cards on both sides.
    if(kind===wanted[0]&&(kind!=='main'||i>8)){
      wanted.shift();
      for(const [size,[width,height]] of SEA.entries()){
        await resized(p,width,height);
        const label='night sea, '+kind+' at '+width+'x'+height+': ';
        for(const problem of await p.evaluate(crossed))failures.push(label+problem);
        // A still sea is drawn once more when the last cards have come to rest.
        await p.waitForTimeout(250);
        const spots=await p.evaluate(onWater);
        // The picture without its letters. Their shadows stay: they belong to what is behind them.
        const bare=await p.addStyleTag({content:'*:not(.battleArrow,.battleArrow *){color:transparent!important;transition:none!important}'});
        for(const sky of skies){
          const mat=(sky+size)%MATS.length;
          await wear([sky,mat]);
          const png=(await p.screenshot()).toString('base64');
          // Read in the other page while this one draws the next sea.
          read.push(meter.evaluate(dim,{png,spots}).then(found=>{for(const problem of found)failures.push(label+SKIES[sky]+' with '+MATS[mat]+': '+problem);}));
          texts+=spots.length;
        }
        await bare.evaluate(n=>/** @type {Element} */(n).remove());
        await wear([0,0]);
        if(shots)await p.screenshot({path:path.join(shots,'night-'+kind+'-'+width+'x'+height+'.png')});
        tables++;
      }
      await resized(p,1512,982);
    }
    if(kind!=='result')await p.evaluate(n=>{update({op:'move',choice:n});},winningLine[i]);
    if(kind!=='result')await p.waitForTimeout(30);
  }
  // The same finished match as one between two people. No room is opened here: the page is given a room's answers.
  const players=['Ada','A captain with a long name'].map((name,i)=>({name,face:'ST01-001',leader:['ST01-001','ST02-001'][i],online:true}));
  const state=await p.evaluate(players=>({...match,token:'room-1',players,settings:{level:'human'}}),players);
  await p.route('**/room',r=>r.fulfill({json:{code:'ABC234',seat:1,first:'host',started:true,players,state}}));
  await p.evaluate(()=>{sessionStorage.setItem('grandline.room',JSON.stringify({key:'k',code:'ABC234'}));});
  await p.goto('about:blank');
  await p.goto(url+'#duel');
  await p.waitForSelector('.finish');
  for(const [width,height] of SEA){
    await resized(p,width,height);
    for(const problem of await p.evaluate(crossed))failures.push('night sea, a match between two people at '+width+'x'+height+': '+problem);
    tables++;
  }
  await Promise.all(read);
  await context.close();
  return {tables,texts};
}

async function run(sizes,skies){
  const home=mkdtempSync(path.join(os.tmpdir(),'grandline-look-'));
  const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0'],{env:{...process.env,HOME:home}});
  server.stderr.pipe(process.stderr);
  const shots=process.env.GRANDLINE_LOOK_SHOTS;
  if(shots)mkdirSync(shots,{recursive:true});
  let browser;
  const failures=[];let checked=0,sea;
  try{
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch({args:GPU});
    for(const [width,height] of sizes){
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
        ['records','records','#standings .quiet'],
        ['voyage','voyage','.milestones'],
        ['profile','profile','#nickname'],
        ['style','style','[data-variant]'],
        ['packs','packs','#packs button'],
        ['friends','friends','#roomDeck'],
        ['settings','settings','.preferences'],
        ['guide','guide','[data-lesson]'],
        ['course','course','.courseStage'],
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
    sea=await night(browser,url,failures,shots,skies);
  }finally{
    await browser?.close();
    server.kill('SIGINT');
    rmSync(home,{recursive:true,force:true});
  }
  assert.deepEqual(failures,[],failures.length+' look problems');
  if(checked)console.log('Fonts, /design/ requests, button text, page width and alignment passed on '+checked+' screen checks ('+SIZES.length+' sizes).');
  console.log('Night sea: '+sea.tables+' tables at '+SEA.length+' sizes with nothing covered or cut, '+sea.texts+' texts on the water at 4.5:1 or more (3:1 when large): '+skies.map(sky=>SKIES[sky]).join(', ')+'.');
}
const half=Math.ceil(SKIES.length/2), all=[...SKIES.keys()];
module.exports={run,rest:all.slice(half),GPU};
if(require.main===module)run(SIZES,all.slice(0,half)).catch(e=>{console.error(e);process.exitCode=1;});
