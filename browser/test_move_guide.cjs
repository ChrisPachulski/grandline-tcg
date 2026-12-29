// The hint is a real offered answer, labelled with this printing, and the full visible search keeps the other cards inert.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const path=require('node:path'),os=require('node:os'),fs=require('node:fs');
const assert=require('node:assert/strict');
const {resized,settled,GPU}=require('./settle.cjs');
const {deck,opponent}=require('./web/study-example.json').record.settings;
const sizes=[[1512,982],[390,844],[844,390],[667,375],[320,568],[1280,800]];
async function walk(){
 const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-hints-'));
 const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0'],{env:{...process.env,HOME:home}});
 server.stderr.pipe(process.stderr);let browser;
 try{
  const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
  browser=await chromium.launch({args:GPU});
  const p=await browser.newPage({viewport:{width:1512,height:982},hasTouch:true,reducedMotion:'reduce'});
  p.setDefaultTimeout(30000);
  const errors=[],writes=[];
  p.on('pageerror',e=>{errors.push(e.message);console.error(e.stack)});
  p.on('request',r=>{if(r.url()===url+'table')writes.push(r.postDataJSON().op);});
  const click=sel=>p.locator(sel).first().click();
  const shot=async name=>process.env.GL_SHOTS_DIR&&p.screenshot({path:path.join(process.env.GL_SHOTS_DIR,name+'.jpg'),quality:90});
  const ready=()=>p.waitForFunction(()=>!busy&&match?.ask.yours);
  const start=async(seed,mode='bot')=>{
   await p.evaluate(async data=>{await update({op:'new',first:'you',level:'fast',...data});},{deck,opponent,seed,mode});
   await p.waitForSelector('.fan');
   await click('.openingActions .gold');await ready();await p.waitForSelector('.mat .hand');await settled(p);
  };
  const fit=async name=>{
   for(const [w,h] of sizes){
    await resized(p,w,h);
    const bad=await p.evaluate(()=>{
     const out=[];
     for(const b of document.querySelectorAll('body>header :is(a,button),dialog[open] :is(button,p,h2,h3,select),.trayCards .miss')){
      const r=b.getBoundingClientRect();if(!r.width)continue;
      if(r.left<-.5||r.right>innerWidth+.5||b.scrollWidth>b.clientWidth+2&&getComputedStyle(b).overflowX==='visible')out.push((b.id||b.className||b.tagName)+' width');
      if(b.closest('body>header')&&(r.y<-.5||r.bottom>document.querySelector('body>header').getBoundingClientRect().bottom+.5))out.push(b.id+' height');
     }
     if(document.documentElement.scrollWidth>innerWidth)out.push('document');
     return out;
    });
    await shot(name+'-'+w);assert.deepEqual(bad,[],name+' '+w);
   }
  };
  await p.goto(url+'#table');await p.waitForSelector('.fan');await ready();
  await start(4);
  assert(await p.isVisible('#moveGuide'),'the player can ask for a hint in Bot Match');
  assert.match(await p.innerText('.dock'),/first turn/i);
  assert(await p.locator('.hand .identity').first().evaluate(n=>!Number(getComputedStyle(n).opacity)),'the unique card is clear');
  await fit('opening');
  await click('#preferences');await p.check('#copyNumbers');
  await p.waitForFunction(()=>document.body.classList.contains('allCopies')&&
    +getComputedStyle(document.querySelector('.hand .identity')).opacity===1);
  await click('#closeDialog');
  assert(await p.locator('.hand .identity').first().evaluate(n=>Number(getComputedStyle(n).opacity)>0));
  await click('#preferences');await p.uncheck('#copyNumbers');await click('#closeDialog');
  writes.length=0;
  // The first legal card must not become a temporary, playable "suggestion" while Admiral is thinking.
  let deliver;
  const waiting=new Promise(resolve=>{deliver=resolve});
  await p.route('**/replay',async route=>{
   if(route.request().postDataJSON().op!=='hint')return route.continue();
   await waiting;
   await route.continue();
  });
  try{
   await p.tap('#moveGuide');await p.waitForSelector('#guideChoice');
   assert(await p.isDisabled('#guideUse'),'a pending hint has no default move');
   await p.selectOption('#guideChoice','1');
   assert(await p.isEnabled('#guideUse'),'the player can choose while waiting');
  }finally{deliver();await p.unrouteAll({behavior:'wait'});}
  await p.waitForSelector('[data-guide-ready]');
  assert.equal(await p.inputValue('#guideChoice'),'1','a late hint did not change the move under the pointer');
  await p.selectOption('#guideChoice','0');
  assert.match(await p.innerText('#guideMove'),/OP01-016/);
  assert.match(await p.innerText('#guideMove'),/Look at 5 cards/);
  assert.doesNotMatch(await p.innerText('#guideMove'),/Draw 2 cards/);
  await fit('suggestion');
  assert.deepEqual(writes,[],'no suggestion plays a move');
  await p.evaluate(()=>{
   window.trayWarnings=[];
   window.addEventListener('error',e=>{if(e.message?.includes('ResizeObserver'))window.trayWarnings.push(e.message);});
  });
  await p.tap('#guideUse');
  await p.waitForSelector('.tray');await ready();
  const search=async()=>{
   assert.equal(await p.locator('.trayCards .card').count(),5);
   assert.equal(await p.locator('.trayCards .miss').count(),3);
   assert.equal(await p.locator('.trayCards .choose:enabled').count(),2);
   assert.equal(await p.locator('.trayCards .miss [data-choose]').count(),0);
   assert.deepEqual(await p.locator('.trayCards .card img').evaluateAll(images=>images.map(i=>i.getAttribute('src').split('/').pop())),
     ['OP17-087','EB05-047','OP17-089','OP17-089','OP17-084']);
  };
  await search();await fit('search');
  assert.deepEqual(await p.evaluate(()=>window.trayWarnings),[],'sizing the tray must not schedule another resize of the cards it just sized');
  await p.reload();await p.waitForSelector('.tray');await search();
  await click('.trayCards .miss button');
  await p.waitForSelector('dialog .inspect');assert.equal(await p.locator('dialog[open] [data-move]').count(),0);
  await p.keyboard.press('Escape');
  await click('.trayCards [data-choose]');await ready();await p.waitForFunction(()=>match.ask.kind!=='pick_cards');
  assert.equal(await p.locator('.trayCards .miss').count(),0);
  await start(25);
  await click('#moveGuide');await p.waitForSelector('#guideMove');await p.selectOption('#guideChoice','0');
  const wording=await p.innerText('#guideMove');
  assert.match(wording,/OP17-086/);assert.match(wording,/Draw 2 cards/);assert.doesNotMatch(wording,/Look at 5 cards/);
  await shot('second-print');await click('#closeDialog');
  await start(4,'extra_ranked');assert(!await p.isVisible('#moveGuide'),'no hint in a counted game');
  assert.deepEqual(errors,[]);
  console.log('Two Nami printings, hint and consent, exact five-card search before and after reload, optional copy numbers at six sizes, no Ranked hint.');
 }finally{
  await browser?.close();
  if(server.exitCode===null&&server.signalCode===null){const done=once(server,'exit');server.kill('SIGINT');await done;}
  fs.rmSync(home,{recursive:true,force:true});
 }
}
walk().catch(e=>{console.error(e);process.exitCode=1});
