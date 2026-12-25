// A tournament deck given to the computer and taken by the player in Set sail, and copied from in My decks.
// GL_SHOTS_DIR=<folder> keeps a picture of the shelf at the three sizes.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const path=require('node:path');
const assert=require('node:assert/strict');
const {resized,settled}=require('./settle.cjs');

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
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  p.setDefaultTimeout(10000);
  const catalog=await (await fetch(url+'catalog')).json();
  const placed=catalog.formats.decks.filter(d=>d.event);
  assert(placed.length>=12,'the shelf holds the lists');
  const words=async s=>(await p.locator(s).first().innerText()).replace(/\s+/g,' ');
  const shot=async name=>{if(process.env.GL_SHOTS_DIR)await p.screenshot({path:path.join(process.env.GL_SHOTS_DIR,name+'.png')});};

  // The shelf at the three sizes: every list is there, in order, with its Leader, event, placing and day, and nothing is cut.
  await p.goto(url+'#play');
  await p.waitForSelector('#startDuel');
  for(const [width,height] of SIZES){
   await resized(p,width,height);
   await p.click('.seatCard[data-side=ai]');
   await p.click('[data-lists=event]');
   await p.waitForFunction(n=>document.querySelectorAll('#pickList [data-pick]').length===n,placed.length);
   await settled(p);
   await shot('shelf-'+width+'x'+height);
   assert.deepEqual(await p.locator('#pickList [data-pick]').evaluateAll(all=>all.map(b=>b.dataset.pick)),placed.map(d=>d.id));
   const problems=await p.evaluate(()=>{
    const out=[],box=document.querySelector('#choicesPanel').getBoundingClientRect();
    if(document.documentElement.scrollWidth>innerWidth)out.push('page '+document.documentElement.scrollWidth);
    if(box.left<0||box.right>innerWidth||box.top<0||box.bottom>innerHeight)out.push('the panel leaves the window');
    for(const el of document.querySelectorAll('#choicesPanel button,#pickFilter')){
     if(!el.getClientRects().length)continue;
     const r=el.getBoundingClientRect();
     if(r.left<box.left-1||r.right>box.right+1||el.scrollWidth>el.clientWidth+1)out.push(el.textContent+' is cut');
    }
    const list=document.querySelector('#pickList').getBoundingClientRect();
    const whole=[...document.querySelectorAll('#pickList [data-pick]')].filter(b=>{const r=b.getBoundingClientRect();return r.top>=list.top-1&&r.bottom<=list.bottom+1;}).length;
    if(whole<2)out.push('only '+whole+' rows in view');
    return out;
   });
   assert.deepEqual(problems,[],'the shelf at '+width+'x'+height);
   await p.keyboard.press('Escape');
  }
  await resized(p,...SIZES[0]);

  // One for the computer, under a rival captain, and one for the player.
  const [theirs,mine]=placed;
  const says=(text,d)=>{
   assert(text.includes(catalog.cards[d.leader].name)&&text.includes(d.name)&&text.includes(d.date.slice(0,4)),text);
   assert(text.includes({1:'1st',2:'2nd',3:'3rd'}[d.place]||d.place+'th'),text);
  };
  await p.click('.pickTeam [data-side=ai]');
  says(await words('[data-pick="'+theirs.id+'"]'),theirs);
  await p.fill('#pickFilter',theirs.name);
  await p.click('[data-pick="'+theirs.id+'"]');
  says(await words('.seatCard[data-side=ai]'),theirs);
  await p.fill('#pickFilter','');
  await p.click('.pickTeam [data-side=you]');
  assert.equal(await p.getAttribute('[data-lists=event]','aria-pressed'),'true');
  await p.click('[data-pick="'+mine.id+'"]');
  says(await words('.seatCard[data-side=you]'),mine);
  await shot('chosen');
  await p.click('#rivalButton');
  await p.click('[data-rival=control]');
  await p.click('[data-skill=fast]');
  await p.click('#acceptRival');
  assert.equal(await p.inputValue('[name=level]:checked'),'fast');
  await p.fill('[name=seed]','5');
  await p.click('#startDuel');
  await p.waitForSelector('.fan');
  const seats=await p.evaluate(()=>[match.view.you.leader.number,match.view.opponent.leader.number,match.settings.style]);
  assert.deepEqual(seats,[mine.leader,theirs.leader,'control']);
  await settled(p);
  await shot('match');

  // Every list lists all decks again, and My decks has the same shelf to copy from.
  await p.goto(url+'#decks');
  await p.selectOption('#crewSource','event_');
  assert.match(await words('#deckShelves h2'),new RegExp('Tournament decks · '+placed.length));
  says(await words('#deckShelves .box'),placed[0]);
  await settled(p);
  await shot('my-decks');
  await p.click('#deckShelves [data-build="'+placed[0].id+'"]');
  await p.waitForSelector('#playDeck:enabled');
  assert.equal(await p.textContent('#total'),'50 / 50');
  assert.equal(await p.locator('#lineup [data-row]').count(),placed[0].cards.length);
  assert.deepEqual(errors,[]);
  console.log('Tournament shelf at three sizes, a list on each side, the right Leaders at the table and a copy in the builder passed: '+placed.length+' lists.');
 }finally{
  await browser?.close();
  if(server.exitCode===null&&server.signalCode===null){const done=once(server,'exit');server.kill('SIGINT');await done;}
 }
}
run().catch(e=>{console.error(e);process.exitCode=1;});
