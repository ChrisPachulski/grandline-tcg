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
    // A private table shared from the Mac window (its sharing is stood in for, on this server's own address): exactly the address
    // on the host's screen takes a friend who has never been here to the code box, filled in.
    await host.route('**/catalog',async route=>{const r=await route.fetch();await route.fulfill({response:r,json:{...await r.json(),desktop:true}});});
    await host.route('**/desktop/**',route=>route.fulfill({json:{url:url+'#lobby'}}));
    await host.goto(url+'#friends');await host.reload();
    await host.click('#codesTab');
    await host.selectOption('#roomFirst','host');
    await host.click('#hostRoom');
    const code=await host.textContent('.invite strong');
    await host.click('text=Share this table');
    const address=await host.textContent('.address');
    assert(address.includes(code)&&(await host.textContent('.roomFoot:has(.addresses)')).includes('joins with code '+code));
    const newcomer=async(width,height)=>{
      const p=await (await b.newContext({viewport:{width,height},reducedMotion:'reduce',hasTouch:true})).newPage();
      p.on('pageerror',e=>errors.push(e.message));p.setDefaultTimeout(9500);
      return p;
    };
    const landed=async p=>{
      await p.waitForSelector('#roomCode',{state:'attached'});
      return p.evaluate(()=>{
        const box=/** @type {HTMLInputElement} */(document.querySelector('#roomCode'));
        return {code:box.value,open:!!box.offsetWidth&&!box.disabled,focused:document.activeElement===box,
          tab:document.querySelector('.friendTabs [aria-pressed=true]').id,gold:[...document.querySelectorAll('#pageBody .gold')].map(n=>n.id)};
      });
    };
    const invited={code,open:true,focused:true,tab:'codesTab',gold:['joinRoom']};
    // Without a table to join the page opens on Friends, as ever.
    for(const plain of ['#friends','?code=nope#friends']){
      const other=await newcomer(844,390);
      await other.goto(url+plain);
      assert.deepEqual(await landed(other),{code:'',open:false,focused:false,tab:'contactsTab',gold:['hostRoom']},plain);
      await other.context().close();
    }
    const friend=await newcomer(390,844);
    await friend.goto(address);
    assert.deepEqual(await landed(friend),invited);
    if(process.env.GL_SHOTS_DIR)await friend.screenshot({path:path.join(process.env.GL_SHOTS_DIR,'friends-shared-address.png')});
    // Naming a captain first keeps the invitation, and so does a reload.
    await friend.click('.roomIdentity');await friend.fill('#nickname','driftwood');await friend.click('#rename button');
    await friend.goBack();
    assert.deepEqual(await landed(friend),invited);
    await friend.reload();
    assert.deepEqual(await landed(friend),invited);
    await friend.click('#joinRoom');
    await friend.waitForSelector('.seats .seat');
    assert(!friend.url().includes('code='),'a taken seat leaves no invitation behind');
    await host.click('#beginRoom:enabled');
    // Both sit at the table, and each reads the other's name on the board, in the log and over the Trash.
    for(const p of [host,friend])await p.click('main [data-action=keep_hand]');
    for(const [p,own,other] of [[host,'Reef','driftwood'],[friend,'driftwood','Reef']]){
      await p.waitForSelector('.mat');
      assert.deepEqual((await p.locator('.stats strong').allTextContents()).map(t=>t.trim()),[other,own]);
      await p.waitForFunction(()=>match.history.some(l=>/ turn$/.test(l)));
      const log=await p.evaluate(()=>match.history);
      assert(log.includes(other+' keeps the opening hand.')&&log.includes('You keep the opening hand.'),log.join(' | '));
      assert(log.some(l=>l==='Turn 1 · '+(p===host?'Your':"Reef's")+' turn'),log.join(' | '));
      assert.deepEqual(log.filter(l=>/\bOpponent\b/.test(l)),[]);
      await p.click('[data-trash=opponent]');
      assert.equal(await p.textContent('#title'),other+'’s trash');
      await p.click('#closeDialog');
    }
    console.log('Shared address: a newcomer landed on the filled code box, named a captain, joined and sat down; both read one name for the other.');
    assert.deepEqual(errors,[]);
    console.log('Two local profiles connected, accepted, challenged, auto-paired, resumed, ended the table from its header.');
  }finally{await b?.close();child.stdin.end();child.kill('SIGINT');}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
