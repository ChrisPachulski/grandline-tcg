// Sealed from choosing the set to a finished first match: the packs, the deck builder, a reload in the middle of each, the run's record.
// GL_SHOTS_DIR=<folder> keeps a picture of every screen at the three sizes.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const fs=require('node:fs');
const net=require('node:net');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');
const {resized,settled,kept}=require('./settle.cjs');

const SIZES=[[1512,982],[844,390],[390,844]];

async function run(){
 const server=spawn('python3',['-B',path.join(__dirname,'gui.py'),'--port','0']);
 server.stderr.pipe(process.stderr);
 let browser;
 try{
  const [ready]=await once(server.stdout,'data');
  const url=String(ready).match(/http:\/\/\S+/)[0];
  browser=await chromium.launch({args:require('./settle.cjs').GPU});
  const p=await browser.newPage({viewport:{width:1512,height:982},reducedMotion:'reduce'});
  // These answers are pressed in the list, so it stands beside the table.
  await kept(p,{moves:'beside'});
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  p.setDefaultTimeout(10000);
  const click=s=>p.locator(s).first().click();
  const text=s=>p.locator(s).first().innerText();
  const run=()=>p.evaluate(()=>JSON.parse(localStorage.getItem('grandline.pool.OP-01')));
  // The reply to the last change of the run.
  const asked=async act=>{
   const [res]=await Promise.all([p.waitForResponse(r=>r.url()===url+'table'&&r.request().postDataJSON().op==='pool'),act()]);
   const state=await res.json();
   assert(res.ok(),state.error);
   return state;
  };
  // At each size: nothing runs past its box or the window, every named part is whole, and there is one gold button.
  const fits=async (name,boxes,gold=1)=>{
   for(const [width,height] of SIZES){
    await resized(p,width,height);
    if(process.env.GL_SHOTS_DIR)await p.screenshot({path:path.join(process.env.GL_SHOTS_DIR,name.replaceAll(' ','-')+'-'+width+'x'+height+'.png')});
    const problems=await p.evaluate(({boxes,gold})=>{
     const out=[],page=document.documentElement;
     if(page.scrollWidth>innerWidth||page.scrollHeight>innerHeight+1)out.push('page '+page.scrollWidth+'x'+page.scrollHeight);
     for(const box of boxes){
      const all=[...document.querySelectorAll(box)].filter(el=>el.getClientRects().length);
      if(!all.length)out.push('no '+box);
      for(const el of all){
       if(el.scrollWidth>el.clientWidth+1&&getComputedStyle(el).display!=='inline')out.push(box+' '+el.scrollWidth+' wide in '+el.clientWidth);
       const r=el.getBoundingClientRect();
       if(r.left<-1||r.right>innerWidth+1)out.push(box+' off the side');
      }
     }
     for(const el of document.querySelectorAll('#eventFoot>*,.openTools>*,.save button:not([hidden]),.pull,.playHead>*')){
      const r=el.getBoundingClientRect();
      if(el.getClientRects().length&&(r.top<-1||r.bottom>innerHeight+1||r.left<-1||r.right>innerWidth+1))out.push((el.id||el.className||el.tagName)+' leaves the window');
     }
     // The button of a panel stands clear of the footer under it.
     const foot=document.querySelector('#eventFoot')?.getBoundingClientRect().top;
     for(const el of document.querySelectorAll('#eventBody .gold'))if(el.getBoundingClientRect().bottom>foot)out.push('the footer covers '+el.textContent);
     const shown=[...document.querySelectorAll('.setSail,.gold')].filter(b=>b.getClientRects().length&&!b.closest('.mast')&&(!document.querySelector('dialog[open]')||b.closest('dialog'))).length;
     if(shown!==gold)out.push(shown+' gold buttons');
     return out;
    },{boxes,gold});
    assert.deepEqual(problems,[],name+' '+width+'x'+height);
   }
   await resized(p,...SIZES[0]);
  };

  // Events shows both, with what each asks; Sealed has every set of the draft and more.
  await p.goto(url+'#play');
  await click('[data-group=events]');
  await p.waitForSelector('.eventShelf');
  assert.deepEqual(await p.locator('[data-kind]').evaluateAll(all=>all.map(b=>b.innerText.replace(/\s+/g,' '))),
   ['Draft 72 picks · 30-card deck','Sealed 6 packs · 40-card deck']);
  assert.equal(await p.getAttribute('[data-kind=draft]','aria-pressed'),'true');
  await click('[data-kind=pool]');
  await p.waitForFunction(()=>document.querySelector('.eventWindow [data-event]')?.textContent==='Start Sealed');
  const catalog=await p.evaluate(async()=>(await fetch('/catalog')).json());
  const event=catalog.formats.pool;
  assert.deepEqual([event.packs,event.deck],[6,40]);
  assert.deepEqual(await p.locator('[data-shelf]').evaluateAll(all=>all.map(b=>b.dataset.shelf)),event.sets);
  assert(catalog.formats.events.every(set=>event.sets.includes(set))&&event.sets.length>catalog.formats.events.length);
  await click('[data-shelf="OP-01"]');
  await fits('events',['.draftEvents','.eventWindow','.eventInfo','.eventShelf button','#versusStage','[data-kind]']);

  // Six packs, opened like bought ones. A reload comes back to the pack in hand.
  const {packs}=await asked(()=>click('.eventWindow [data-event="OP-01"]'));
  assert.deepEqual(packs.map(pack=>pack.length),Array(6).fill(12));
  const pulls=()=>p.locator('.pull').evaluateAll(all=>all.map(b=>b.dataset.inspect));
  await p.waitForSelector('.pull.turned');
  assert.match(await text('#openTotal'),/^Pack 1 of 6 · 12 cards$/);
  assert.deepEqual(await pulls(),packs[0]);
  await fits('pack',['.unpack','.pullGrid','.openHead']);
  await asked(()=>click('#nextPack'));
  await asked(()=>click('#nextPack'));
  assert.match(await text('#openTotal'),/^Pack 3 of 6/);
  await p.reload();
  await p.waitForSelector('.pull.turned');
  assert.match(await text('#openTotal'),/^Pack 3 of 6/);
  assert.deepEqual(await pulls(),packs[2],'the same pack after a reload');
  for(const pack of packs.slice(3)){
   await asked(()=>click('#nextPack'));
   assert.deepEqual(await pulls(),pack);
  }
  assert.equal(await text('#nextPack'),'Summary');
  await asked(()=>click('#nextPack'));
  assert.equal(await text('#openTotal'),'72 cards');
  assert.deepEqual(await p.locator('.summaryGrid [data-inspect]').evaluateAll(all=>all.map(b=>b.dataset.inspect)),packs.flat());
  await fits('summary',['.unpack','.summaryGrid']);
  await click('#highlights');
  assert.match(await text('#showOwned'),/in these packs$/);
  await p.keyboard.press('Escape');
  await click('#doneOpening');

  // The run before there is a deck, then the deck builder over the opened cards alone.
  await p.waitForSelector('.poolPage [data-deck]');
  const copies=n=>packs.flat().filter(k=>k===n).length, unlike=[...new Set(packs.flat())];
  assert.equal(await p.locator('.poolPage .draftCards button').count(),unlike.length);
  await fits('run without a deck',['.draftCards','.draftList','.breakdown','#eventFoot','.poolCaptains li']);
  await asked(()=>click('.poolPage [data-deck]'));
  await p.waitForSelector('.eventDeck #collection [data-plus]');
  const leaders=Object.values(catalog.cards).filter(c=>c.set==='OP-01'&&c.category==='leader');
  assert.equal(await text('#results'),leaders.length+' cards','the Leaders of the set come first');
  const leader=leaders.find(c=>c.colors.length===1);
  await asked(()=>click('#collection [data-plus="'+leader.number+'"]'));
  assert.equal(await text('#results'),leaders.length+unlike.length+' cards','then every opened card, whatever its color');
  await p.selectOption('#type','character');
  const off=unlike.map(n=>catalog.cards[n]).find(c=>c.category==='character'&&!c.colors.includes(leader.colors[0]));
  await p.fill('#search',off.number);
  for(let i=0;i<copies(off.number);i++)await asked(()=>click('#collection [data-plus="'+off.number+'"]'));
  assert(await p.isDisabled('#collection [data-plus="'+off.number+'"]'),'no more copies than were opened');
  assert.equal(await text('#validation'),'The deck has '+copies(off.number)+(' cards. It needs exactly 40.'));
  assert(await p.isDisabled('#playDeck'));
  await click('#fillDeck');
  const filled=await asked(()=>click('#question .gold'));
  assert.equal(filled.suggest.chosen.length,40);
  await p.waitForSelector('#validation.valid');
  assert.equal(await text('#validation'),'Ready to play · 10 DON!!');
  assert.equal(await text('#total'),'40 / 40');
  await fits('builder',['.workshop','.worktop','.browse','.build','.meter','#lineup','.save']);
  const cut=filled.suggest.chosen[0];
  await asked(()=>click('#lineup [data-minus="'+cut+'"]'));
  assert.equal(await text('#validation'),'The deck has 39 cards. It needs exactly 40.');
  await p.reload();
  await p.waitForSelector('.poolPage [data-deck]');
  assert.equal(await text('#eventFoot b'),'39 / 40','each change is kept without a save');
  await asked(()=>click('.poolPage [data-deck]'));
  await p.waitForSelector('#lineup .row');
  await p.fill('#search',cut);
  await asked(()=>click('#collection [data-plus="'+cut+'"]'));
  await p.waitForSelector('#validation.valid');
  await asked(()=>click('#saveDeck'));
  await p.waitForSelector('.poolPage #startDuel');
  assert.deepEqual((await run()).chosen.toSorted(),filled.suggest.chosen.toSorted());
  await fits('run',['.draftCards','.draftList','.breakdown','#eventFoot','.poolCaptains li']);

  // The player's own deck builder is as it was.
  await p.goto(url+'#decks');
  await click('[data-build="ST-01"]');
  await p.waitForSelector('#playDeck:enabled');
  assert.deepEqual([await text('#title'),await text('#total'),await p.isVisible('#fillDeck'),await p.isVisible('#pasteList')],['Deck builder','50 / 50',false,true]);
  await p.goto(url+'#pool');
  await p.waitForSelector('.poolPage #startDuel');

  // Straight from the builder into the first match, with a reload in the middle of it.
  await asked(()=>click('.poolPage [data-deck]'));
  await p.waitForSelector('#playDeck:enabled');
  const settledReply=async(r,op)=>r.url()===url+'table'&&[op,'advance'].includes(r.request().postDataJSON().op)&&(await r.json().catch(()=>({}))).ask?.kind!=='waiting';
  const step=async(op,button)=>{
   const [res]=await Promise.all([p.waitForResponse(r=>settledReply(r,op)),click(button)]);
   const state=await res.json();
   assert(res.ok(),state.error);
   await p.waitForSelector('main:not([inert])');
   return state;
  };
  let state=await step('new','#playDeck');
  assert.equal(state.settings.mode,'pool');
  assert.equal(state.view.you.leader.number,filled.suggest.leader);
  for(let i=0;i<300&&!state.view.result;i++){
   if(i===6){
    await p.reload();
    await p.waitForSelector('main:not([inert]) [data-move]');
   }
   state=await step('move','main [data-move]');
  }
  assert(state.view.result);
  console.log('Sealed result',state.view.turn,state.view.result);
  await settled(p);
  assert.equal(await p.locator('#rematch').count(),0);
  if(process.env.GL_SHOTS_DIR)await p.screenshot({path:path.join(process.env.GL_SHOTS_DIR,'result.png')});

  // The run counts the match, shows the captain met, and names the next one.
  await click('a.earned[href="#pool"], a.promotion[href="#pool"]');
  await p.waitForSelector('.poolPage #startDuel');
  const won=state.view.result.winner===1;
  assert.deepEqual((await run()).results,{[state.token]:won});
  assert.equal(await text('.poolPage #startDuel'),'Play captain 2');
  const met=await p.locator('.poolCaptains li').evaluateAll(all=>all.map(li=>li.innerText.replace(/\s+/g,' ').toLowerCase()));
  assert.equal(met[0],(catalog.cards[state.view.opponent.leader.number].name+(won?' Won':' Lost')).toLowerCase());
  assert.equal(met[1],'captain 2 next');
  await p.goto(url+'#play');
  await click('[data-group=events]');
  await p.waitForSelector('.eventChoices button');
  assert.equal(await p.getAttribute('[data-kind=pool]','aria-pressed'),'true','the event looked at last');
  assert.match(await text('.eventChoices button'),won?/1 win · 0 losses/i:/0 wins · 1 loss/i);
  await p.goto(url+'#history');
  assert.match(await text('.record'),/turns · Sealed/i);
  await p.goto(url+'#voyage');
  await p.waitForSelector('[data-claim="Draft crew"]');
  assert.equal(await p.evaluate(()=>JSON.parse(localStorage.getItem('grandline.voyage.v1')).draft||0),won?1:0,'Sealed moves the Draft rank');

  // A finished run gives way to a new one.
  await p.evaluate(()=>{
   const key='grandline.pool.OP-01', run=JSON.parse(localStorage.getItem(key));
   localStorage.setItem(key,JSON.stringify({...run,results:{a:false,b:true,c:false}}));
  });
  await p.goto(url+'#pool');
  await p.waitForSelector('.poolPage [data-next]');
  await fits('finished',['#eventBody','.poolCaptains li']);
  const before=(await run()).seed;
  await asked(()=>click('[data-next]'));
  await p.waitForSelector('.pull.turned');
  const again=await run();
  assert(again.seed!==before&&again.opened===0&&!again.chosen.length&&!Object.keys(again.results).length);
  assert.deepEqual(errors,[]);
  console.log('Sealed passed');
 }finally{await browser?.close();server.kill('SIGINT');}
}
const port=()=>new Promise(resolve=>{const s=net.createServer().listen(0,'127.0.0.1',()=>{const {port}=s.address();s.close(()=>resolve(port));});});

// The same run kept with a captain on the Mac: quick changes one after another, a match given up, and the app started again.
async function onTheMac(){
 const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-pools-'));
 let server,browser;
 const start=async()=>{
  server=spawn('python3',['-Bu',path.join(__dirname,'desktop.py')],{env:{...process.env,HOME:home,GRANDLINE_CARDS:path.join(__dirname,'../assets/cards'),
   GRANDLINE_PORT:String(await port())}});
  server.stderr.pipe(process.stderr);
  return 'http://127.0.0.1:'+String((await once(server.stdout,'data'))[0]).trim()+'/';
 };
 const stop=async()=>{
  server.stdin.end();
  if(server.exitCode===null&&server.signalCode===null)await once(server,'exit');
 };
 try{
  browser=await chromium.launch({args:require('./settle.cjs').GPU});
  const p=await browser.newPage({viewport:{width:1280,height:800},reducedMotion:'reduce'});
  await kept(p,{moves:'beside'});
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  p.setDefaultTimeout(10000);
  const click=s=>p.locator(s).first().click();
  const saved=()=>p.evaluate(async()=>{await harbor.refresh();return harbor.profile.pools['OP-18'];});
  let url=await start();
  await p.goto(url+'#play');
  await click('[data-group=events]');
  await click('[data-kind=pool]');
  await click('[data-shelf="OP-18"]');
  await click('.eventWindow [data-event="OP-18"]');
  await click('#allPacks');
  await click('#doneOpening');
  await click('.poolPage [data-fill]');
  await p.waitForSelector('.poolPage #startDuel');
  const whole=(await saved()).chosen;
  assert.equal(whole.length,40);
  // Three cards out as fast as they can be pressed, then away at once: the last change is the one that is kept.
  await click('.poolPage [data-deck]');
  await p.waitForSelector('#lineup .row');
  for(let i=0;i<3;i++)await p.evaluate(()=>/** @type {HTMLElement} */(document.querySelector('#lineup [data-minus]')).click());
  await p.keyboard.press('Escape');
  await p.waitForFunction(()=>document.querySelector('#eventFoot b')?.textContent==='37 / 40'&&document.querySelector('.poolPage [data-deck].setSail'));
  assert.equal((await saved()).chosen.length,37);
  await click('.poolPage [data-deck]');
  await click('#fillDeck');
  await click('#question .gold');
  await p.waitForSelector('#playDeck:enabled');
  await click('#playDeck');
  await p.waitForSelector('#game:not([inert]) #concede, #concede:not([hidden])');
  assert.deepEqual((await saved()).chosen.toSorted(),whole.toSorted());
  await click('#concede');
  await click('#question .gold');
  await p.waitForSelector('a.earned[href="#pool"]');
  await stop();
  url=await start();
  await p.goto(url+'#pool');
  await p.waitForSelector('.poolPage #startDuel');
  assert.equal(await p.locator('.poolCaptains li small').first().innerText().then(t=>t.toLowerCase()),'lost');
  assert.deepEqual(Object.values((await saved()).results),[false]);
  assert.deepEqual(errors,[]);
  console.log('Sealed on the Mac passed');
 }finally{
  await browser?.close();
  if(server)await stop();
  fs.rmSync(home,{recursive:true,force:true});
 }
}
run().then(onTheMac).catch(e=>{console.error(e);process.exitCode=1;});
