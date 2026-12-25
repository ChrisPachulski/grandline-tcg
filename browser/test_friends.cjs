const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const {once}=require('node:events');
const {spawn}=require('node:child_process');
const path=require('node:path');

async function run(){
  const child=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0']);
  child.stderr.pipe(process.stderr);
  let b;
  try{
    const url=String((await once(child.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    b=await chromium.launch({args:require('./settle.cjs').GPU});
    const pages=[],errors=[];
    for(const name of ['Reef','Sundown']){
      const p=await b.newPage({viewport:{width:844,height:390},reducedMotion:'reduce',hasTouch:true});
      pages.push(p);p.on('pageerror',e=>errors.push(e.message));p.setDefaultTimeout(9500);
      await p.goto(url+'#profile');
      await p.fill('#nickname',name);await p.click('#rename button');
      await p.click('.friendShortcut');await p.click('#enableBook');
      await p.waitForSelector('#friendTag:visible');
    }
    const [host,guest]=pages;
    const tag=await guest.textContent('#friendTag');
    await host.fill('#friendRequest input',tag);await host.click('#friendRequest button');
    await guest.click('[data-social=accept]');
    await host.waitForSelector('[data-social=challenge]:enabled');
    await host.reload();
    await host.click('[data-social=challenge]:enabled');
    await guest.waitForSelector('[data-social=play]:enabled');
    if(process.env.GL_SHOTS_DIR){
      await guest.locator('#friendList').scrollIntoViewIfNeeded();
      await guest.screenshot({path:path.join(process.env.GL_SHOTS_DIR,'friends.jpg')});
    }
    await guest.click('[data-social=play]');
    await Promise.all(pages.map(p=>p.waitForSelector('main .opening,main [data-move]')));
    await guest.reload();await guest.waitForSelector('main .opening,main [data-move]');
    // A friend challenge has no winner to declare: the table's own control ends it, with the lobby's question.
    await guest.click('#concede');
    assert.equal(await guest.getAttribute('#concede','aria-label'),'End table');
    assert.equal(await guest.textContent('#questionText'),'End this multiplayer table for both players?');
    await guest.click('#question [value=yes]');
    await Promise.all(pages.map(p=>p.waitForURL(u=>u.hash!=='#duel')));
    assert.deepEqual(errors,[]);
    console.log('Two local profiles connected, accepted, challenged, auto-paired, resumed, ended the table from its header.');
  }finally{await b?.close();child.stdin.end();child.kill('SIGINT');}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
