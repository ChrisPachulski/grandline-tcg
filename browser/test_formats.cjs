// End-to-end mode selection, restrictions, guided decisions and draft persistence.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const path=require('node:path');
const assert=require('node:assert/strict');

async function run(){
 const server=spawn('python3',['-B',path.join(__dirname,'gui.py'),'--port','0']);
 server.stderr.pipe(process.stderr);
 let browser;
 try{
  const [ready]=await once(server.stdout,'data');
  const url=String(ready).match(/http:\/\/\S+/)[0];
  browser=await chromium.launch();
  const p=await browser.newPage({viewport:{width:1280,height:800},reducedMotion:'reduce'});
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  p.setDefaultTimeout(10000);
  const click=s=>p.locator(s).first().click();
  const shot=async name=>{
   if(!process.env.GRANDLINE_CAPTURE)return;
   await p.waitForTimeout(240);
   await p.screenshot({path:path.join(__dirname,'../docs/mode-'+name+'.jpg'),quality:93});
  };
  const play=async action=>{
   // The computer answers one decision per request: wait for the reply that hands the turn back.
   const settled=async r=>r.url()===url+'table'&&[action,'advance'].includes(r.request().postDataJSON().op)&&
     (await r.json().catch(()=>({}))).ask?.kind!=='waiting';
   const [res]=await Promise.all([p.waitForResponse(settled),
      click(action==='new'?'#startDuel':'main [data-move]')]);
   const state=await res.json();
   assert(res.ok(),state.error);
   await p.waitForSelector('main:not([inert])');
   return state;
  };
  await p.goto(url);
  await click('[data-solo]');
  await p.waitForSelector('#startDuel');
  assert.equal(await p.locator('dialog[open]').count(),0);
  await shot('play');
  await click('[data-group=ranked]');
  assert(await p.isDisabled('[data-pick="ST-01"]'));
  assert(await p.isEnabled('[data-pick="ST-21"]'));
  await shot('ranked');
  // A fresh captain may play a legal constructed list before collecting its cards.
  const captain=()=>p.evaluate(()=>JSON.parse(localStorage.getItem('grandline.captain.v1')));
  const start=await captain();
  assert.equal(start.xp,0);
  assert.equal(start.packs,1);
  await click('[data-group=play]');
  await click('[data-mode=standard]');
  await click('[data-opponent=computer]');
  await click('[data-pick="ST-21"]');
  let state=await play('new');
  assert.equal(state.settings.mode,'standard');
  const list=state.settings.deck;
  assert.equal(list.leader,state.view.you.leader.number);
  assert(list.cards.some(([n,q])=>(start.owned[n]||0)<q));
  for(let i=0;i<300&&!state.view.result;i++)state=await play('move');
  assert(state.view.result);
  const finish=await captain();
  assert.deepEqual(finish.owned,start.owned);
  assert.equal(finish.packs,start.packs+1);
  assert.equal(finish.xp,state.view.result.winner===1?150:100);
  console.log('Standard with uncollected cards',state.view.turn,state.view.result);
  await p.goto(url+'#play');
  await p.waitForSelector('#startDuel');
  await p.setViewportSize({width:844,height:390});
  await click('[data-group=events]');
  await shot('events');
  assert(await p.locator('[data-event="OP-04"]').isVisible());
  await click('[data-event="OP-01"]');
  await p.waitForSelector('[data-auto]');
  await shot('picks');
  assert(await p.evaluate(()=>document.documentElement.scrollHeight<=innerHeight+1));
  for(let i=0;i<72;i++){
   if(i===4)await p.reload();
   await p.waitForSelector('[data-auto]');
   const [response]=await Promise.all([p.waitForResponse(r=>r.url()===url+'table'&&r.request().postDataJSON().op==='draft'),click('[data-auto]')]);
   const state=await response.json();
   assert.equal(state.pool.length,i+1);
  }
  await click('[data-fill]');
  await shot('deck');
  state=await play('new');
  assert.equal(state.settings.mode,'draft');
  for(let i=0;i<300&&!state.view.result;i++) state=await play('move');
  assert(state.view.result);
  console.log('Draft result',state.view.result);
  await p.goto(url+'#play');
  await click('[data-mode=guided]');
  await shot('guided');
  state=await play('new');
  for(let i=0;i<60&&!state.view.result;i++){
    assert.equal(state.ask.choices.length,1);
    state=await play('move');
  }
  assert.equal(state.view.result.winner,1);
  console.log('Lesson won',state.view.turn);
  await p.goto(url+'#play');
  await click('[data-mode=friendly]');
  await p.waitForSelector('#findMatch');
  assert.equal(await p.locator('#roomCode').count(),0);
  await click('#friendChallenge');
  await click('#codesTab');
  await p.waitForSelector('#hostRoom');
  await p.goto(url+'#play');
  await click('[data-group=ranked]');
  await click('[data-mode=extra_ranked]');
  await click('[data-opponent=computer]');
  state=await play('new');
  assert.equal(state.settings.mode,'extra_ranked');
  for(let i=0;i<300&&!state.view.result;i++)state=await play('move');
  assert(state.view.result);
  await p.goto(url+'#voyage');
  await p.waitForSelector('.milestones');
  await shot('voyage');
  await click('[data-claim="First voyage"]');
  await p.reload();
  await p.waitForSelector('.milestones');
  assert.equal(await p.locator('[data-claim="First voyage"]').count(),0);
  assert.deepEqual(errors,[]);
  console.log('Formats passed');
 }finally{await browser?.close();server.kill('SIGINT');}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
