// One look on every screen: allowed fonts only, nothing from /design/, no button text spills, no sideways scroll.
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
      // Badges placed on purpose across a card's edge are positioned, and an ellipsis is a deliberate cut;
      // any other text must sit inside its button.
      let el=t.parentElement,meant=false;
      for(;el&&el!==b;el=el.parentElement){
        const style=getComputedStyle(el);
        if(style.position==='absolute'||style.textOverflow==='ellipsis'&&style.overflowX!=='visible')meant=true;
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
      p.on('dialog',d=>d.accept());
      const click=s=>p.locator(s).first().click();
      const go=async(hash,ready)=>{await p.goto(url+'#'+hash);await p.waitForSelector(ready);};
      const check=async name=>{
        await p.evaluate(()=>document.fonts.ready.then(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))));
        if(shots)await p.screenshot({path:path.join(shots,name+'-'+width+'x'+height+'.png')});
        for(const problem of await p.evaluate(inspect))failures.push(name+' '+width+'x'+height+': '+problem);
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
  console.log('Fonts, /design/ requests, button text and page width passed on '+checked+' screen checks ('+SIZES.length+' sizes).');
}
run().catch(e=>{console.error(e);process.exitCode=1;});
