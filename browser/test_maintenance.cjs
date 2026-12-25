// Maintenance on the Mac window: "Reconnect a device" gives a one-use code for a captain, a fresh phone that types it
// in Captain sync becomes that captain, and Maintenance and Profile fit at desktop, landscape phone and phone sizes.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const fs=require('node:fs');
const net=require('node:net');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');
const {resized}=require('./settle.cjs');

const free=()=>new Promise(resolve=>{const s=net.createServer().listen(0,'127.0.0.1',()=>{const {port}=s.address();s.close(()=>resolve(port));});});
const sizes=[[1440,900],[750,292],[390,844]];

async function desktop(){
  const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-maintenance-'));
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

// Everything on the page that is wider than the screen, cut off by its own box, or reaching past the right edge.
function faults(){
  const out=[];
  const width=document.documentElement.clientWidth;
  if(document.documentElement.scrollWidth>width+1)out.push('page '+document.documentElement.scrollWidth+' wide on a '+width+' screen');
  for(const el of document.querySelectorAll('#pageBody *')){
    const box=el.getBoundingClientRect();
    const style=getComputedStyle(el);
    if(!box.width||!box.height||style.visibility==='hidden')continue;
    const name=el.tagName.toLowerCase()+(el.id?'#'+el.id:'')+' "'+(el.textContent||'').trim().slice(0,40)+'"';
    if(box.right>width+1)out.push('past the right edge: '+name);
    if(style.overflowX!=='visible'&&el.scrollWidth>el.clientWidth+1)out.push('clipped: '+name);
  }
  return out;
}

// Two labels of Maintenance that must sit on separate lines when both are shown.
function lines(){
  const box=text=>[...document.querySelectorAll('#health small')].find(s=>s.textContent.startsWith(text))?.getBoundingClientRect();
  const solo=box('Solo recovery'),roster=box('Roster SHA-256');
  if(!solo?.height||!roster?.height)return {solo:0,roster:0};
  return {solo:solo.bottom,roster:roster.top};
}

async function run(){
  const browser=await chromium.launch({args:require('./settle.cjs').GPU});
  const mac=await desktop();
  const errors=[];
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
    const window=await page(await browser.newContext({reducedMotion:'reduce',viewport:{width:750,height:292}}));
    await window.goto(mac.url+'#profile');await window.waitForSelector('#hostSync');

    // Profile in a landscape phone window: the focused sync button stays clear of the totals and the card stays on screen.
    await window.focus('#hostSync');
    const profile=await window.evaluate(()=>{
      const sync=document.querySelector('#hostSync'),style=getComputedStyle(sync);
      const ring=sync.matches(':focus-visible')?parseFloat(style.outlineWidth)+parseFloat(style.outlineOffset):0;
      return {ring,sync:sync.getBoundingClientRect().top-ring,totals:Math.max(...[...document.querySelectorAll('.totals small')].map(s=>s.getBoundingClientRect().bottom)),
        card:document.querySelector('.passport').getBoundingClientRect().bottom,screen:innerHeight};
    });
    assert(profile.ring>0,'the sync button shows its focus ring');
    assert(profile.sync>=profile.totals,'the focused sync button ('+profile.sync+') covers the totals (to '+profile.totals+') at 750x292');
    assert(profile.card<=profile.screen,'the captain card ends at '+profile.card+' on a '+profile.screen+' screen');
    console.log('Profile at 750x292: the focused sync button clears the totals and the captain card is on screen.');

    const share=await window.evaluate(async()=>(await fetch('/desktop/share',{method:'POST',headers:{'Content-Type':'application/json'}})).json());
    const phoneUrl=share.fallback.replace('/#lobby','');

    // The first phone brings its own captain and opens a pack.
    const first=await browser.newContext({reducedMotion:'reduce',viewport:{width:390,height:844}});
    await first.addInitScript(storage=>{
      if(sessionStorage.getItem('seeded'))return;
      sessionStorage.setItem('seeded','1');
      for(const [k,v] of Object.entries(storage))localStorage.setItem(k,v);
    },{'grandline.captain.v1':JSON.stringify({name:'Marlin',face:'ST01-001',xp:250,packs:3,owned:{'ST01-001':1},
      awards:{x:150,y:100},sky:0,mat:0,sleeve:0,started:true})});
    const phone=await page(first);
    await phone.goto(phoneUrl+'/');await phone.waitForSelector('.destinations');
    await phone.goto(phoneUrl+'/#store');await phone.waitForSelector('.shopWindow [data-free]');
    await phone.click('.shopWindow [data-free]');await phone.click('dialog#question[open] [value=yes]');await phone.waitForSelector('.pullGrid');
    const shown=p=>p.evaluate(()=>({name:harbor.profile.captain.name,xp:harbor.profile.captain.xp,last:harbor.profile.captain.last}));
    const before=await shown(phone);
    assert.equal(before.name,'Marlin');
    assert.equal(before.xp,250);
    assert.equal(before.last.kind,'pack');
    assert.equal(before.last.picks.length,12);
    assert.equal((await captains(window)).find(c=>c.name==='Marlin').devices,1);

    // The window hands out a code for that captain.
    await window.setViewportSize({width:1440,height:900});
    await window.goto(mac.url+'#health');
    const row=window.locator('section[aria-label="Captains on this Mac"] p').filter({hasText:'Marlin'});
    await row.getByRole('button',{name:'Reconnect a device'}).click();
    const output=row.locator('output');
    await window.waitForFunction(el=>/^[0-9A-Fa-f]{16}$/.test(el.textContent),await output.elementHandle());
    const code=await output.textContent();
    console.log('Reconnect a device showed a 16-character code for Marlin.');

    // Maintenance fits with the code showing, and its labels keep their own lines.
    for(const [width,height] of sizes){
      await resized(window,width,height);
      assert.equal(await output.textContent(),code,'the code is still showing at '+width+'x'+height);
      assert.deepEqual(await window.evaluate(faults),[],'layout at '+width+'x'+height);
      const {solo,roster}=await window.evaluate(lines);
      assert(roster>=solo,'Solo recovery and Roster SHA-256 share a line at '+width+'x'+height);
      await row.scrollIntoViewIfNeeded();
      if(process.env.GRANDLINE_SHOTS)
        await window.screenshot({path:path.join(process.env.GRANDLINE_SHOTS,'maintenance-'+width+'x'+height+'.png')});
    }
    console.log('Maintenance fits at '+sizes.map(s=>s.join('x')).join(', ')+' with the code showing.');

    // A second, fresh phone types the code in Captain sync and becomes Marlin.
    const second=await page(await browser.newContext({reducedMotion:'reduce',viewport:{width:390,height:844}}));
    await second.goto(phoneUrl+'/#profile');await second.waitForSelector('#hostSync');
    await second.click('#hostSync');await second.waitForSelector('.hostPanel');
    await second.fill('#pairInput',code);
    await second.locator('#pairDevice button').click();
    // A phone that already holds a captain is asked in the page before it moves.
    assert.match(await second.textContent('dialog#question[open] p'),/^Move this device to another captain\?/);
    await Promise.all([second.waitForEvent('load'),second.locator('dialog#question[open] [value=yes]').click()]);
    await second.waitForSelector('.passport');
    assert.deepEqual(await shown(second),before);
    assert.equal(await second.inputValue('#nickname'),'Marlin');
    assert.match(await second.textContent('.passport'),/250 XP/);
    assert.equal((await captains(window)).find(c=>c.name==='Marlin').devices,2);
    await window.reload();
    await window.locator('section[aria-label="Captains on this Mac"] p').filter({hasText:'Marlin'}).filter({hasText:'2 devices'}).waitFor();
    console.log('The second phone became Marlin with the same XP and last pack; the window lists Marlin with 2 devices.');
    assert.deepEqual(errors,[]);
  }finally{
    await browser.close();
    await mac.close();
  }
}
run().catch(e=>{console.error(e);process.exitCode=1;});
