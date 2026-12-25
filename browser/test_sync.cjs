// Captain sync on the Mac app: a damaged local save pauses the automatic import until the player chooses,
// a refused import leaves the browser library working, and the permanent-address link puts a phone that
// opened the .local name first back on its old captain.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const fs=require('node:fs');
const net=require('node:net');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');

const free=()=>new Promise(resolve=>{const s=net.createServer().listen(0,'127.0.0.1',()=>{const {port}=s.address();s.close(()=>resolve(port));});});
const damaged='[{"token":"partial';

async function desktop(){
  const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-sync-'));
  const server=spawn('python3',['-Bu',path.join(__dirname,'desktop.py')],{env:{...process.env,HOME:home,
    GRANDLINE_CARDS:path.join(__dirname,'../assets/cards'),GRANDLINE_PORT:String(await free()),
    GRANDLINE_SHARE_ADDRESS:'127.0.0.1',GRANDLINE_SHARE_NAME:'LocalHost'}});
  server.stderr.on('data',()=>{});
  const url='http://127.0.0.1:'+String((await once(server.stdout,'data'))[0]).trim()+'/';
  return {url,async close(){
    server.stdin.end();
    if(server.exitCode===null&&server.signalCode===null)await once(server,'exit');
    fs.rmSync(home,{recursive:true,force:true});
  }};
}

async function run(){
  const browser=await chromium.launch({args:require('./settle.cjs').GPU});
  const errors=[];
  const stops=[];
  try{
    async function page(context){
      const p=await context.newPage();
      p.setDefaultTimeout(20000);
      p.on('pageerror',e=>errors.push(e.message));
      // A native dialog shows nothing in the Mac app; the page must ask in its own question instead.
      p.on('dialog',d=>{errors.push('native '+d.type()+': '+d.message());d.dismiss().catch(()=>{});});
      return p;
    }
    const captains=p=>p.evaluate(async()=>(await (await fetch('/desktop/captains',{method:'POST',
      headers:{'Content-Type':'application/json'},body:'{}'})).json()).captains);
    const seed=(context,storage)=>context.addInitScript(storage=>{
      if(sessionStorage.getItem('seeded'))return;
      sessionStorage.setItem('seeded','1');
      for(const [k,v] of Object.entries(storage))localStorage.setItem(k,v);
    },storage);
    const captain=JSON.stringify({name:'Marlin',face:'ST01-001',xp:250,packs:3,owned:{'ST01-001':1},awards:{x:150,y:100},
      sky:0,mat:0,sleeve:0,started:true});

    // A damaged match list: paused on load, after a reload and after another match, until the player chooses.
    {
      const mac=await desktop();stops.push(mac);
      const context=await browser.newContext({reducedMotion:'reduce'});
      await seed(context,{'grandline.captain.v1':captain,'grandline.matches':damaged});
      const p=await page(context);
      for(const step of ['load','reload']){
        if(step==='load')await p.goto(mac.url);else await p.reload();
        await p.waitForSelector('.destinations');
        await p.waitForSelector('#notice:not([hidden])');
        assert.match(await p.textContent('#notice'),/paused.*match history/,step);
        assert.equal((await captains(p)).length,0,'nothing was sent after '+step);
      }
      // Play a whole match from browser storage. Its write sets the damaged list aside and starts a new one.
      await p.evaluate(async()=>{
        const post=async data=>(await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})).json();
        const s=await post({op:'state'});
        await post({op:'new',token:s.token,decision:s.ask.decision,mode:'guided'});
      });
      const settled=async r=>r.url()===mac.url+'table'&&(await r.json().catch(()=>({}))).ask?.kind!=='waiting';
      let state=await Promise.all([p.waitForResponse(settled),p.goto(mac.url+'#table')]).then(([r])=>r.json());
      for(let i=0;i<80&&!state.view.result;i++)
        state=await Promise.all([p.waitForResponse(settled),p.click('main [data-move]')]).then(([r])=>r.json());
      assert(state.view.result);
      await p.waitForFunction(()=>JSON.parse(localStorage.getItem('grandline.matches')||'[]').length===1);
      assert.equal(await p.evaluate(()=>localStorage.getItem('grandline.matches.unreadable.1')),damaged);
      await p.goto(mac.url+'#home');await p.reload();
      await p.waitForSelector('#notice:not([hidden])');
      assert.equal((await captains(p)).length,0,'still paused after another match');
      await p.goto(mac.url+'#profile');
      await p.click('#hostSync');
      assert.match(await p.textContent('.hostPanel'),/could not read its match history/);
      await Promise.all([p.waitForEvent('load'),p.click('#adoptPartly')]);
      await p.waitForSelector('.destinations, .passport');
      const kept=await captains(p);
      assert.deepEqual(kept.map(c=>c.name),['Marlin']);
      const profile=await p.evaluate(()=>harbor.profile);
      assert.equal(profile.captain.xp,250);
      assert.equal(profile.results.length,1,'the new lesson came from its voyage receipt');
      assert.equal(await p.evaluate(()=>localStorage.getItem('grandline.matches.unreadable.1')),damaged,'the damaged text stays');
      await context.close();
      console.log('Damaged match list paused the import through a reload and a match, then moved only on request.');
    }

    // A refused import keeps every part in the browser and solo play working.
    {
      const mac=await desktop();stops.push(mac);
      const context=await browser.newContext({reducedMotion:'reduce'});
      const decks=JSON.stringify([{id:'b'.repeat(32),name:'Lost cards',deck:{leader:'ST01-001',cards:[['ZZ99-999',4]]},legal:false,dirty:false}]);
      await seed(context,{'grandline.captain.v1':captain,'grandline.decks.v1':decks});
      const p=await page(context);
      await p.goto(mac.url);
      await p.waitForSelector('#notice:not([hidden])');
      assert.match(await p.textContent('#notice'),/Decks could not be moved.*stays on this device/);
      assert.equal((await captains(p)).length,0);
      await p.goto(mac.url+'#decks');await p.waitForSelector('.savedDecks');
      assert.match(await p.textContent('.savedDecks'),/Lost cards/);
      const state=await p.evaluate(async()=>(await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"op":"state"}'})).json());
      assert.equal(state.ask.kind,'mulligan');
      assert.equal(await p.evaluate(()=>localStorage.getItem('grandline.decks.v1')),decks);
      assert.equal(await p.evaluate(()=>localStorage.getItem('grandline.private.imported.v1')),null);
      await context.close();
      console.log('A refused import left the browser library and solo play working.');
    }

    // A phone that opened the .local name first, then played on the number address, comes back to that captain.
    {
      const mac=await desktop();stops.push(mac);
      const window=await page(await browser.newContext({reducedMotion:'reduce'}));
      await window.goto(mac.url);await window.waitForSelector('.destinations');
      const share=await window.evaluate(async()=>(await fetch('/desktop/share',{method:'POST',headers:{'Content-Type':'application/json'}})).json());
      const named=share.url.replace('/#lobby',''),number=share.fallback.replace('/#lobby','');
      assert.match(named,/^http:\/\/localhost:\d+$/);
      const phone=await browser.newContext({reducedMotion:'reduce',viewport:{width:390,height:844}});
      const first=await page(phone);
      await first.goto(named+'/');await first.waitForSelector('.destinations');
      const leftover=await first.evaluate(()=>harbor.profile&&harbor.device);
      assert(leftover,'the .local address made its own captain');
      const p=await page(phone);
      await p.goto(number+'/#store');await p.waitForSelector('.shopWindow [data-free]');
      await p.click('.shopWindow [data-free]');await p.click('dialog#question[open] [value=yes]');await p.waitForSelector('.pullGrid');
      const pulled=await p.evaluate(()=>harbor.profile.captain.last.picks);
      assert.equal(pulled.length,12);
      assert.equal((await captains(window)).length,3);
      await p.goto(number+'/#profile');await p.click('#hostSync');
      await Promise.all([p.waitForURL(new RegExp('^'+named)),p.click('#permanentHost')]);
      await p.waitForSelector('.destinations');
      assert.equal(new URL(p.url()).hash,'','the code is removed from the address');
      assert.deepEqual(await p.evaluate(()=>harbor.profile.captain.last.picks),pulled);
      assert.equal(await p.evaluate(()=>harbor.device),leftover,'the same .local device key now holds the old captain');
      const listed=await captains(window);
      assert.equal(listed.length,2,'the untouched .local captain was removed');
      assert.equal(listed.find(c=>c.devices===2)?.devices,2);
      console.log('Permanent-address link moved the .local phone onto its played captain and removed only the empty one.');
    }
    assert.deepEqual(errors,[]);
  }finally{
    await browser.close();
    for(const s of stops)await s.close();
  }
}
run().catch(e=>{console.error(e);process.exitCode=1;});
