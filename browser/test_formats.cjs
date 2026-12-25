// End-to-end mode selection, restrictions, guided decisions and draft persistence.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const path=require('node:path');
const assert=require('node:assert/strict');
const {kept}=require('./settle.cjs');

async function run(){
 const server=spawn('python3',['-B',path.join(__dirname,'gui.py'),'--port','0']);
 server.stderr.pipe(process.stderr);
 let browser;
 try{
  const [ready]=await once(server.stdout,'data');
  const url=String(ready).match(/http:\/\/\S+/)[0];
  browser=await chromium.launch({args:require('./settle.cjs').GPU});
  const p=await browser.newPage({viewport:{width:1280,height:800},reducedMotion:'reduce'});
  // These answers are pressed in the list, so it stands beside the table.
  await kept(p,{moves:'beside'});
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
  // Nothing on a draft screen runs past its box or the window, at the three sizes it is drawn for.
  // A measurement right after a resize can still read the old layout, so each one waits for two frames.
  const resize=async size=>{
   await p.setViewportSize(size);
   await p.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
   await p.waitForFunction(({width,height})=>innerWidth===width&&innerHeight===height&&document.documentElement.clientHeight===height,size);
  };
  const fits=async (name,scrollers)=>{
   const was=p.viewportSize();
   for(const [width,height] of [[1440,900],[844,390],[390,844]]){
    await resize({width,height});
    const problems=await p.evaluate(boxes=>{
     const out=[],page=document.documentElement;
     boxes=[...boxes,document.querySelector('.eventPage')?'.eventPage':'.sailPage'];
     if(page.scrollWidth>innerWidth||page.scrollHeight>innerHeight+1)out.push('page '+page.scrollWidth+'x'+page.scrollHeight);
     for(const box of boxes){
      const all=[...document.querySelectorAll(box)];
      if(!all.length)out.push('no '+box);
      for(const el of all){
       if(el.scrollWidth>el.clientWidth+1)out.push(box+' '+el.scrollWidth+' wide in '+el.clientWidth);
       const r=el.getBoundingClientRect();
       if(r.left<-1||r.right>innerWidth+1)out.push(box+' off the side');
      }
     }
     const gold=[...document.querySelectorAll('.setSail,.gold')].filter(b=>b.getClientRects().length).length;
     if(gold!==1)out.push(gold+' gold buttons');
     return out;
    },scrollers);
    assert.deepEqual(problems,[],name+' '+width+'x'+height);
   }
   await resize(was);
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
  const sets=await p.evaluate(async()=>(await (await fetch('/catalog')).json()).formats.events);
  assert(sets.length>2);
  await p.waitForSelector('.eventShelf');
  assert.deepEqual(await p.locator('[data-shelf]').evaluateAll(all=>all.map(b=>b.dataset.shelf)),sets);
  await fits('events',['.draftEvents','.eventWindow','.eventInfo','.eventShelf button','#versusStage']);
  for(const set of [sets[0],'OP-01']){
   await click('[data-shelf="'+set+'"]');
   assert.equal(await p.getAttribute('.eventWindow [data-event]','data-event'),set);
   assert.equal(await p.locator('[data-shelf][aria-pressed=true]').count(),1);
  }
  await click('[data-event="OP-01"]');
  await p.waitForSelector('[data-auto]');
  await shot('picks');
  await click('[data-take="2"]');
  await fits('pick',['.draftCards','.draftList','#eventFoot']);
  assert(await p.evaluate(()=>document.documentElement.scrollHeight<=innerHeight+1));
  for(let i=0;i<72;i++){
   if(i===4)await p.reload();
   await p.waitForSelector('[data-auto]');
   const [response]=await Promise.all([p.waitForResponse(r=>r.url()===url+'table'&&r.request().postDataJSON().op==='draft'),click('[data-auto]')]);
   const state=await response.json();
   assert.equal(state.pool.length,i+1);
  }
  await p.waitForSelector('.breakdown .curve');
  await fits('deck choices',['.draftCards','.draftList','.breakdown','#eventFoot']);
  // The Leader list shows its longest name of any draftable set with the number of cards after it.
  const size=p.viewportSize();
  for(const [width,height] of [[1440,900],[844,390],[390,844],[360,780]]){
   await resize({width,height});
   const room=await p.evaluate(async()=>{
    const {cards,formats}=await (await fetch('/catalog')).json();
    const names=Object.values(cards).filter(c=>c.category==='leader'&&formats.events.includes(c.set)).map(c=>c.name);
    const select=document.querySelector('#captainDraft'),style=getComputedStyle(select);
    const pen=document.createElement('canvas').getContext('2d');pen.font=style.font;
    // 20px for the arrow the browser draws inside the box.
    return {names:names.length,left:select.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight)-20
      -Math.max(...names.map(n=>pen.measureText(n+' · 72').width))};
   });
   assert(room.names>50&&room.left>=0,'the Leader list at '+width+': '+JSON.stringify(room));
  }
  await resize(size);
  const saved=await p.evaluate(()=>JSON.parse(localStorage.getItem('grandline.draft.OP-01')));
  assert.equal(saved.rules,2);
  // Cost first, then name.
  const order=await p.evaluate(async()=>{
   const {cards}=await (await fetch('/catalog')).json();
   return [...document.querySelectorAll('[data-include]')].map(b=>[cards[b.dataset.include].cost,cards[b.dataset.include].name]);
  });
  assert.deepEqual(order,order.slice().sort((a,b)=>a[0]-b[0]||a[1].localeCompare(b[1])));
  await click('[data-fill]');
  await p.waitForSelector('#startDuel:enabled');
  // The curve, the card types and the Counters each count the 30 chosen cards.
  const tally=await p.evaluate(()=>[...document.querySelectorAll('.breakdown .curve,.breakdown .tally')].map(list=>
   [...list.querySelectorAll('b,dd')].reduce((sum,n)=>sum+Number(n.textContent),0)));
  assert.deepEqual(tally,[30,30,30]);
  await fits('deck',['.draftCards','.draftList','.breakdown','#eventFoot']);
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
