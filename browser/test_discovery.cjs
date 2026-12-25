// Two extra browser contexts verify format discovery without revealing identities or codes.
const {chromium}=require('playwright');
const {once}=require('node:events');
const {spawn}=require('node:child_process');
const path=require('node:path');
const assert=require('node:assert/strict');

async function run(){
  const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0']);
  server.stderr.pipe(process.stderr);
  let browser;
  try{
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const phone=await browser.newPage({viewport:{width:750,height:292},reducedMotion:'reduce',hasTouch:true});
    const mac=await browser.newPage({viewport:{width:1360,height:800},reducedMotion:'reduce'});
    const errors=[];
    for(const p of [phone,mac]){
      p.setDefaultTimeout(9000);
      p.on('pageerror',e=>errors.push(e.message));
    }
    await mac.goto(url+'#play');
    await mac.click('[data-mode=standard]');
    await phone.goto(url+'?format=standard#lobby');
    await phone.waitForSelector('[data-mode=standard][aria-pressed=true]');
    assert.equal(await phone.locator('#roomCode').count(),0);
    const fits=async()=>assert(await phone.evaluate(()=>document.documentElement.scrollHeight<=innerHeight+1
      &&document.documentElement.scrollWidth<=innerWidth+1));
    await fits();
    await phone.click('[data-opponent=computer]');
    await fits();
    await phone.click('[data-opponent=human]');
    await phone.click('#findMatch');
    await phone.waitForSelector('#cancelSearch');
    await fits();
    await mac.waitForSelector('.guestSeat .occupied');
    await mac.click('[data-group=ranked]');
    assert.equal(await mac.locator('.occupied').count(),0);
    await phone.click('#cancelSearch');
    await phone.waitForSelector('[data-mode=standard][aria-pressed=true]');
    await phone.click('[data-group=ranked]');
    await phone.click('#findMatch');
    await mac.waitForSelector('.guestSeat .occupied');
    await mac.click('#findMatch');
    await Promise.all([phone,mac].map(p=>p.waitForURL(u=>u.hash==='#duel')));
    await Promise.all([phone,mac].map(p=>p.waitForSelector('main .opening, main [data-move]')));
    assert.deepEqual(errors,[]);
    console.log('Standard deep link, AI toggle, cancellation, ranked separation and automatic pairing passed.');
  }finally{
    await browser?.close();
    server.kill('SIGINT');
  }
}
run().catch(error=>{console.error(error);process.exitCode=1;});
