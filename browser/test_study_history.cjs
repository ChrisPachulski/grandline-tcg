// A real recording, the result page, a different live match and a cancelled request on a small Flat table.
// No Rust or external services needed. An arriving answer may never redraw a rehearsal after the player has left it.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const assert=require('node:assert/strict');
const path=require('node:path'),os=require('node:os'),fs=require('node:fs');
const {kept,GPU}=require('./settle.cjs');

async function run(){
 const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-study-history-'));
 const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0'],{env:{...process.env,HOME:home,GRANDLINE_ADMIRAL:''}});
 server.stderr.pipe(process.stderr);
 let browser,release;
 try{
  const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
  browser=await chromium.launch({args:GPU});
  const p=await browser.newPage({viewport:{width:844,height:390},reducedMotion:'reduce'});
  await kept(p,{moves:'beside',view:'flat'});
  p.setDefaultTimeout(30000);
  const errors=[],writes=[];
  p.on('pageerror',error=>{errors.push(error.message);console.error(error.stack)});
  p.on('request',r=>{if(r.url()===url+'table')writes.push(r.postDataJSON().op);});
  const ready=()=>p.waitForFunction(()=>!busy&&match?.ask.yours);
  const keep=()=>p.locator('.openingActions [data-action=keep_hand]').click();
  const current=()=>p.evaluate(()=>JSON.stringify([match.token,match.ask,match.view]));
  const history=()=>p.evaluate(()=>['matches','current','replays','captain.v1','voyage.v1'].map(k=>localStorage.getItem('grandline.'+k)));
  // Boot the captain, including the normal welcome pack, before the first snapshot.
  await p.goto(url);await p.waitForSelector('.landing');await p.goto(url+'#table');await ready();
  await keep();await ready();
  await p.click('#concede');await p.click('#question [value=yes]');
  await p.waitForSelector('.spoils [data-watch]');
  await p.waitForFunction(()=>Object.keys(JSON.parse(localStorage.getItem('grandline.replays')||'{}')).length===1&&!busy);
  const result=await current(),saved=await history();
  await p.click('.spoils [data-watch]');await p.waitForSelector('.watch');
  await p.click('#studyReview');
  assert.equal(await p.locator('#studyCoach').count(),0,'no model review on a concession');
  assert.match(await p.innerText('#studyChoice p'),/5 cards.*You go first/,'show the hand and turn order before Life is dealt');
  await p.click('#studyStart');await ready();
  assert.equal(await p.evaluate(()=>match.ask.kind),'mulligan');
  await keep();await ready();
  assert.equal(await p.evaluate(()=>match.practice.count),1);
  await p.click('#moveGuide');await p.waitForSelector('[data-guide-ready]');
  assert.equal(await p.locator('#guideNote button').count(),0,'the guide cannot invent a suggestion');
  await p.keyboard.press('Escape');
  await p.click('#studyReturn');await p.waitForSelector('.watch');
  // At the final result there is no player prompt. Offer the last one but keep the frame we came from.
  await p.evaluate(()=>{const slider=$('#watchSlide');slider.value=slider.max;slider.dispatchEvent(new Event('change',{bubbles:true}));});
  const last=await p.innerText('#watchStep');
  assert(await p.evaluate(()=>!!match.view.result));
  await p.click('#studyTry');await ready();
  assert(await p.evaluate(()=>match.practice&&match.ask.yours));
  await p.click('#studyReturn');await p.waitForSelector('.watch');
  assert.equal(await p.innerText('#watchStep'),last,'leaving practice must restore the exact replay frame');
  await p.click('[data-tape=close]');await p.waitForSelector('.spoils');await p.waitForFunction(()=>!busy);
  assert.equal(await current(),result,'the result remained the same');
  assert.deepEqual(await history(),saved);
  await p.click('#rematch');await ready();
  const fresh=await current(),next=await history();
  await p.goto(url+'#history');await p.click('.record [data-watch]');await p.waitForSelector('.watch');
  writes.length=0;
  await p.click('#studyTry');await ready();
  assert(await p.isHidden('#new'));
  // Make the server answer the move but delay its delivery to the browser until after navigation.
  const waiting=p.waitForRequest(r=>r.url()===url+'replay'&&r.postDataJSON()?.action==='move');
  const held=new Promise(resolve=>{release=resolve});
  await p.route('**/replay',async route=>{
   const body=route.request().postDataJSON();
   if(body.op!=='practice'||body.action!=='move')return route.continue();
   const response=await route.fetch();await held;
   await route.fulfill({response}).catch(()=>{});
  });
  await keep();await waiting;
  await p.click('header .brand');await p.waitForSelector('.landing');
  release();
  await p.unrouteAll({behavior:'wait'});
  assert(await p.isHidden('#studyBar'));
  assert(await p.isHidden('#moveGuide'));
  assert.deepEqual(writes,[]);
  await p.click('.destinations [href="#table"]');await ready();
  assert.equal(await current(),fresh,'return to the untouched, later match');
  assert.deepEqual(await history(),next);
  assert.deepEqual(errors,[]);
  console.log('Original result and rematch preserved after practice from both entry points, including a delayed response. Flat phone, no Rust.');
 }finally{
  release?.();
  await browser?.close();
  if(server.exitCode===null&&server.signalCode===null){const done=once(server,'exit');server.kill('SIGINT');await done;}
  fs.rmSync(home,{recursive:true,force:true});
 }
}
run().catch(e=>{console.error(e);process.exitCode=1});
