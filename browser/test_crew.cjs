// Verify the user's persistent collection and mix on a real browser and engine.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const path=require('node:path');
const assert=require('node:assert/strict');
async function run(){
 const server=spawn('python3',['-B',path.join(__dirname,'gui.py'),'--port','0']);
 server.stderr.pipe(process.stderr);
 let browser;
 try {
  const [ready]=await once(server.stdout,'data');
  const url=String(ready).match(/http:\/\/\S+/)[0];
  browser=await chromium.launch({args:require('./settle.cjs').GPU});
  const p=await browser.newPage({viewport:{width:844,height:390},reducedMotion:'reduce'});
  const errors=[];
  p.on('pageerror',err=>errors.push(err.message));
  p.setDefaultTimeout(7000);
  await p.addInitScript(()=>{
    const connect=AudioNode.prototype.connect;
    AudioNode.prototype.connect=function(target,...rest){
      if(target===this.context.destination){
        window.meter=this.context.createAnalyser();
        connect.call(this,window.meter);
      }
      return connect.call(this,target,...rest);
    };
    window.peak=()=>{
      const a=new Float32Array(window.meter.fftSize);
      window.meter.getFloatTimeDomainData(a);
      return Math.max(...a.map(Math.abs));
    };
  });
  const click=s=>p.locator(s).first().click();
  const go=async id=>{await p.goto(url+'#'+id);await p.waitForSelector('[data-screen="'+id+'"]')};
  await go('profile');
  await p.fill('#nickname','Halcyon');
  await click('#rename button');
  await click('[data-face="OP01-001"]');
  await go('style');
  for(const [k,i] of [['sky',2],['mat',1],['sleeve',1]])await click('[data-variant="'+k+'"][data-index="'+i+'"]');
  await p.reload();
  await p.waitForSelector('body[data-mat="1"][data-sky="2"][data-sleeve="1"]');
  await go('profile');
  assert.equal(await p.inputValue('#nickname'),'Halcyon');
  assert.equal(await p.locator('#portrait img').getAttribute('src'),'/thumb/OP01-001');
  // The old Packs address opens the Store, which for a browser-only captain holds the three free packs.
  await p.goto(url+'#packs');
  await p.waitForSelector('[data-screen="store"] #packs');
  await click('[data-pack="0"]');
  assert.equal(await p.locator('.pulls button').count(),5);
  await click('#keepPack');
  assert.equal(await p.locator('#packs button:disabled').count(),3);
  await p.reload();
  await click('#latest');
  assert.equal(await p.locator('.pulls button').count(),5);
  await click('#fiveHighlights');
  assert.equal(await p.textContent('#showIndex'),'1 / 5');
  await click('#inBinder');
  await p.waitForSelector('#binder [data-inspect]');
  assert.equal(await p.locator('#binder [data-inspect]').count(),5);
  await click('#clear');
  await go('collection');
  await p.selectOption('[data-filter=owned]','owned');
  assert.equal(await p.textContent('.pager span'),'39 cards');
  await p.selectOption('[data-filter=owned]','missing');
  const catalog=await (await p.request.get(url+'catalog')).json();
  const held=Object.keys(catalog.held);
  const missing=Object.keys(catalog.cards).length+held.length-39;
  assert.equal(await p.textContent('.pager span'),missing.toLocaleString('en-US')+' cards');
  if(held.length){
    await p.selectOption('[data-filter=owned]','held');
    assert.equal(await p.textContent('.pager span'),held.length.toLocaleString('en-US')+' cards');
    await click('#binder [data-inspect]');
    await p.waitForSelector('.inspect');
    assert.equal(await p.locator('.inspect [data-found]').count(),0);
    await p.keyboard.press('Escape');
  }
  await go('audio');
  await p.check('#enableAudio');
  await click('[data-preview-sound="victory"]');
  await p.waitForFunction(()=>window.peak()>.002);
  const peak=await p.evaluate(()=>window.peak());
  await p.uncheck('#enableAudio');
  // The mix fades in audio time, which a busy machine can run behind the clock: wait for the silence itself. While audio is
  // on the music never stops, so a mute that did nothing still fails here.
  await p.waitForFunction(()=>window.peak()<.0001,null,{timeout:3000});
  await p.locator('[data-track=volume]').press('Home');
  await p.reload();
  assert.equal(await p.inputValue('[data-track=volume]'),'0');
  assert(!await p.isChecked('#enableAudio'));
  for(const [width,height] of [[750,292],[844,390],[667,375],[390,844],[1280,800]]){
    await p.setViewportSize({width,height});
    await p.waitForFunction(([w,h])=>innerWidth===w&&innerHeight===h,[width,height]);
    for(const screen of ['home','profile','store','style','settings','audio','lobby','collection']){
      await go(screen);
      await p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
      const size=await p.evaluate(()=>[document.documentElement.scrollWidth,document.documentElement.scrollHeight]);
      assert(size[0]<=width,screen+' overflow at '+width+' ('+size+')');
      if((width===750 || width===844) && screen!=='collection') assert(size[1]<=height,screen+' too tall '+size);
    }
  }
  assert.deepEqual(errors,[]);
  console.log('Saved captain, style, five-card pack, owned counts, audio output (peak '+peak+'), mute and 40 viewport checks passed.');
 }finally{await browser?.close();server.kill('SIGINT');}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
