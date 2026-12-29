// Practice is a different game. Test the actual moves, original recording, visible hand and route, including touch.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const assert=require('node:assert/strict');
const path=require('node:path'),os=require('node:os'),fs=require('node:fs');
const {settled,resized,GPU}=require('./settle.cjs');

const shot=async(p,name)=>process.env.GL_SHOTS_DIR&&p.screenshot({path:path.join(process.env.GL_SHOTS_DIR,name+'.jpg'),quality:91});
const sizes=[[1512,982],[390,844],[844,390],[667,375],[568,320],[320,568],[1280,800]];
async function fits(p,screen){
 for(const [w,h] of sizes){
  await resized(p,w,h);
  const problems=await p.evaluate(()=>{
   const bad=[];
   if(document.documentElement.scrollWidth>innerWidth+1)bad.push('horizontal scroll');
   const surface=document.querySelector('dialog[open]')?'dialog[open] :is(button,select,h2,p,td,th)':'body>header :is(a,button),#game .watch button';
   for(const n of document.querySelectorAll(surface)){
    const r=n.getBoundingClientRect();
    if(!r.width||!r.height)continue;
    const b=n.closest('dialog')?.getBoundingClientRect();
    const left=b?.left??0,right=b?.right??innerWidth;
    if(r.left<left-1||r.right>right+1||n.scrollWidth>n.clientWidth+2&&getComputedStyle(n).overflowX==='visible')
     bad.push(n.id||n.className||n.innerText.slice(0,20));
    if(!b&&(r.y<-.5||r.bottom>innerHeight+.5))bad.push(n.id+' vertically outside');
   }
   const d=document.querySelector('dialog[open]');
   if(d&&d.scrollWidth>d.clientWidth+2)bad.push('dialog scrolls sideways');
   const inside=d?.querySelector('.studyBody');
   if(inside&&inside.scrollWidth>inside.clientWidth+1)bad.push('content scrolls sideways');
   const outcome=d?.querySelector('#studyOutcome');
   if(outcome&&outcome.querySelector('dl').getBoundingClientRect().bottom>inside.getBoundingClientRect().bottom+1)
    bad.push('attack totals below fold');
   if(match?.practice&&!d){
    const plan=[...document.querySelectorAll('.plannedAttack')].find(n=>n.offsetWidth);
    if(!plan)bad.push('planned attack is missing');
    const names=plan?.querySelector('span');
    if(names&&names.scrollWidth>names.clientWidth+1)bad.push('attack names cut off');
    for(const b of document.querySelectorAll('.dock :is(.plannedAttack,.gold)')){
     const r=b.getBoundingClientRect();
     if(!r.width)continue;
     if(!b.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))||r.bottom>innerHeight+1)
      bad.push('cannot press '+b.textContent);
    }
   }
   return bad;
  });
  await shot(p,screen+'-'+w);
  assert.deepEqual(problems,[],screen+' at '+w+'×'+h);
 }
}
async function walk(){
 const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-study-'));
 const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0'],{env:{...process.env,HOME:home}});
 server.stderr.pipe(process.stderr);
 let browser;
 try{
  const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
  browser=await chromium.launch({args:GPU});
  const p=await browser.newPage({viewport:{width:1512,height:982},reducedMotion:'reduce',hasTouch:true});
  const errors=[],sent=[];
  p.setDefaultTimeout(30000);
  p.on('pageerror',e=>errors.push(e.message));
  p.on('request',r=>{if(r.url()===url+'table')sent.push(r.postDataJSON().op);});
  await p.goto(url+'#history');
  await p.waitForSelector('[data-open-report]');
  assert.equal(await p.locator('#studyExample').count(),1,'a new captain can practice a sample from history');
  const saved=()=>p.evaluate(()=>JSON.stringify(Object.entries(localStorage).filter(([k])=>/matches|voyage|captain|replays|current|draft|pool/.test(k)).sort()));
  const before=await saved();
  sent.length=0;
  await shot(p,'history');
  assert.match(await p.innerText('#pageBody'),/Sabo.*Buggy/,'show the example matchup to a captain with no games');
  assert.equal(await p.locator('#pageBody [data-solo]').count(),1);
  const sample=require('./web/study-example.json').record.settings;
  assert.deepEqual(await p.locator('.studyPair img').evaluateAll(items=>items.map(n=>n.getAttribute('src'))),
   [sample.deck,sample.opponent].map(d=>'/art/'+d.leader));
  for(const [w,h] of [[390,844],[320,568],[667,375],[1512,982]]){
   await resized(p,w,h);
   assert(await p.evaluate(()=>{
    const b=document.querySelector('#studyExample').getBoundingClientRect();
    return b.left>=0&&b.right<=innerWidth+1&&b.bottom<=innerHeight+1&&document.documentElement.scrollWidth<=innerWidth;
   }),'the sample should be visible immediately at '+w+'×'+h);
   await shot(p,'empty-'+w);
  }
  await p.tap('#studyExample');
  await p.waitForSelector('#studyBoost');
  assert.equal(await p.evaluate(()=>match.view.turn),9);
  await p.waitForSelector('[data-boost="5"]',{timeout:60000});
  assert.deepEqual(await p.locator('[data-boost] small').allTextContents(),
   ['Miss','Miss','Miss','Block','Block','−1 Life','−1 Life','−1 Life','−1 Life','−1 Life'],
   'each amount shows Veteran’s actual reply before the player picks one');
  await p.tap('[data-boost="3"]');
  assert.match(await p.innerText('#studyOutcome'),/Mihawk/);
  await p.tap('[data-boost="5"]');
  assert.match(await p.innerText('#studyOutcome'),/Life/);
  assert.match(await p.innerText('.studyBody'),/\+5 DON!!.*(least|lowest|first|minimum)/i,'compare the cost of identical outcomes');
  await fits(p,'amounts');
  await p.click('#closeDialog');
  await p.waitForSelector('.watch');
  const original=await p.evaluate(()=>[JSON.stringify(match.view),document.querySelector('#watchStep').textContent]);
  assert.equal(original[1],'68 / 92');
  await p.click('[data-tape=hand]');
  await p.waitForSelector('.rivalHand img');
  await p.click('#studyReview');
  await p.waitForSelector('#studyDecisions');
  assert.equal(await p.locator('[data-life-turn]').count(),10,'all ten recorded turns on the Life timeline');
  const turnNine=p.locator('[data-life-turn="9"]');
  assert.equal(await turnNine.getAttribute('aria-pressed'),'true');
  assert.match(await turnNine.getAttribute('aria-label'),/0 Life.*5 Life/);
  await p.tap('[data-life-turn="1"]');
  assert.match(await p.textContent('#studyChoice small'),/Turn 1\b/);
  assert.equal(await p.inputValue('#studyPick'),'2','first actual choice of turn 1');
  assert.equal(await p.textContent('#watchStep'),'68 / 92','selecting a decision alone does not move the original');
  await p.selectOption('#studyPick','67');
  assert.equal(await turnNine.getAttribute('aria-pressed'),'true');
  await fits(p,'decisions');
  await p.click('#studyBoost');
  await p.tap('[data-boost="5"]');
  await p.tap('#studyStart');
  const ready=()=>p.waitForFunction(()=>match?.practice&&!busy&&!document.querySelector('main').inert&&match.ask.kind!=='waiting');
  await ready();
  assert.equal(await p.evaluate(()=>match.view.you.don_active),4);
  assert.match(await p.innerText('#game'),/Zoro.*Buggy/,'show which attack to try after giving the DON!!');
  assert.equal(await p.locator('.rivalHand,.watch,#concede:visible,#new:visible,.spoils .earned').count(),0);
  assert.equal(await p.evaluate(()=>match.view.opponent.hand),null);
  // A native ResizeObserver error may reach the window without a JavaScript exception on the page.
  await p.evaluate(()=>{
   window.sizeWarnings=[];
   window.addEventListener('error',e=>{if(e.message?.includes('ResizeObserver'))window.sizeWarnings.push([innerWidth,e.message]);});
  });
  await fits(p,'practice');
  assert.deepEqual(await p.evaluate(()=>window.sizeWarnings),[],'resizing the practice dock must settle within the same layout pass');
  // Choose the same attack using the inspected card. The response changes because the player attached five DON!! first.
  const attack=await p.evaluate(()=>match.ask.choices.find(m=>m.do==='attack'&&m.target===match.view.opponent.leader.id
    &&match.view.you.character_area.some(c=>c.id===m.card&&c.don?.length===5)));
  assert(attack);
  assert.equal(await p.getAttribute('.dock .plannedAttack','data-move'),String(attack.n));
  await p.tap('.mat .you [data-card="'+attack.card+'"]');
  await p.tap('dialog [data-move="'+attack.n+'"]');
  await ready();
  await p.waitForFunction(()=>match.view.opponent.life_count===4&&!busy);
  assert.equal(await p.locator('.plannedAttack').count(),0,'the attack is no longer legal');
  await p.click('#studyCompare');
  await p.waitForSelector('.studyCompare');
  assert.match(await p.innerText('.studyCompare'),/Zoro/);
  assert.deepEqual(await p.locator('.studyCompare td .difference').allTextContents(),['−5','−1','+1']);
  await fits(p,'compare');
  await p.keyboard.press('Escape');
  await p.keyboard.press('z');
  await p.waitForFunction(()=>match.practice.count===5&&!busy);
  assert.equal(await p.evaluate(()=>match.view.opponent.life_count),5);
  await p.tap('.dock .plannedAttack');
  await p.waitForFunction(()=>match.view.opponent.life_count===4&&!busy);
  assert.equal(await p.evaluate(()=>match.practice.count),6,'the shortcut plays the legal attack once');
  await p.click('#studyReset');
  await p.waitForFunction(()=>match.practice.count===0&&!busy);
  assert.equal(await p.evaluate(()=>match.view.you.don_active),9);
  assert(await p.isDisabled('#studyUndo'));
  await p.click('#studyReturn');
  await p.waitForSelector('#watchStep');
  assert.deepEqual(await p.evaluate(()=>[JSON.stringify(match.view),document.querySelector('#watchStep').textContent]),original);
  assert.equal(await p.locator('.rivalHand:visible').count(),0);
  // A defensive choice on the computer's turn keeps the live battle arrow through a rotation.
  await p.click('#studyReview');
  await p.tap('[data-life-turn="4"]');
  assert.match(await p.innerText('#studyChoice'),/Counter with Goldberg/);
  await p.tap('#studyStart');await ready();
  assert.equal(await p.evaluate(()=>match.ask.kind),'counter');
  await p.evaluate(()=>{window.sizeWarnings=[];});
  for(const size of [[1512,982],[844,390],[667,375],[1280,800]]){
   await resized(p,...size);
   assert.equal(await p.locator('.battleArrow:not(.live)').count(),1);
  }
  assert.deepEqual(await p.evaluate(()=>window.sizeWarnings),[],'a defensive decision resizes without an observer loop');
  await p.click('#studyReturn');await p.waitForSelector('#watchStep');
  assert.equal(await p.innerText('#watchStep'),original[1]);
  await p.click('#studyReview');
  if(await p.locator('#studyCoach').count()){
   await p.click('#studyCoach');
   await p.waitForSelector('.studyAdvice',{timeout:70000});
   await shot(p,'admiral');
   assert(await p.locator('.studyBody').evaluate(n=>n.scrollHeight<=n.clientHeight+1),
    'on a laptop the review, Life totals and decision control fit together');
   const mark=p.locator('[data-mark]').first();
   if(await mark.count()){
    const step=Number(await mark.getAttribute('data-mark'));
    const suggestion=await mark.locator('b').first().innerText();
    await mark.click();
    assert.equal(await p.evaluate(()=>match.view.decision),step);
    assert.equal(await p.evaluate(()=>match.ask.yours),true);
    assert((await p.innerText('#watchLine')).includes(suggestion),'the suggestion stays with the selected decision');
    await p.click('#studyTry');await ready();
    assert((await p.innerText('#game')).includes(suggestion),'the suggestion is still visible when the decision is playable');
    await p.click('#studyReturn');await p.waitForSelector('#watchStep');
   }
  }
  if(await p.locator('dialog[open]').count())await p.keyboard.press('Escape');
  await p.click('[data-tape=close]');
  await p.waitForSelector('#studyExample');
  assert.deepEqual(sent,[],'practice must never send an action to the live table');
  assert.equal(await saved(),before,'the exercise paid nothing and no captain record changed');
  assert.deepEqual(errors,[]);
  console.log('Turn 9 played with 5 DON!! by touch and the planned attack. Compared, undid, reset and returned to the original. Seven sizes. No live table writes.');
 }finally{
  await browser?.close();
  if(server.exitCode===null&&server.signalCode===null){const stopped=once(server,'exit');server.kill('SIGINT');await stopped}
  fs.rmSync(home,{recursive:true,force:true});
 }
}
walk().catch(e=>{console.error(e);process.exitCode=1});
