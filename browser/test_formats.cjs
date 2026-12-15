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
   const [res]=await Promise.all([p.waitForResponse(r=>r.url()===url+'table'&&r.request().postDataJSON().op===action),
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
  let state=await play('new');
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
  await p.goto(url+'#play');
  await click('[data-mode=standard]');
  await click('[data-opponent=computer]');
  state=await play('new');
  assert.equal(state.settings.mode,'standard');
  for(let i=0;i<300&&!state.view.result;i++)state=await play('move');
  assert(state.view.result);
  console.log('Standard game',state.view.turn,state.view.result);
  assert.deepEqual(errors,[]);
  console.log('Formats passed');
 }finally{await browser?.close();server.kill('SIGINT');}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
