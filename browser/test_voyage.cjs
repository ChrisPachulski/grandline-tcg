// Two independent players. The winner is in the lobby when the other seat concedes.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const path=require('node:path');
const assert=require('node:assert/strict');

async function run(){
  const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0']);
  server.stderr.pipe(process.stderr);
  let browser;
  try{
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const pages=[],errors=[];
    const shot=async(p,name)=>{
      if(!process.env.GRANDLINE_CAPTURE)return;
      await p.waitForTimeout(300);
      await p.screenshot({path:path.join(process.env.GRANDLINE_CAPTURE,name+'.jpg'),quality:92});
    };
    for(const who of ['Iris','Jin']){
      const p=await browser.newPage({viewport:{width:844,height:390},reducedMotion:'reduce'});
      pages.push(p);p.setDefaultTimeout(9000);
      p.on('pageerror',e=>errors.push(e.message));
      // A native dialog shows nothing in the Mac app; the page must ask in its own question instead.
      p.on('dialog',d=>{errors.push('native '+d.type()+': '+d.message());d.dismiss().catch(()=>{});});
      await p.goto(url+'#profile');
      await p.fill('#nickname',who);
      await p.click('#rename button');
      await p.goto(url+'#play');
      await p.click('[data-group=ranked]');
      await p.click('#findMatch');
    }
    const [a,b]=pages;
    for(const p of pages){
      await p.waitForSelector('main .opening, main [data-move]');
      await p.click('header .brand');
      await p.waitForSelector('#leaveRoom');
    }
    await b.click('#leaveRoom');
    await b.click('dialog#question[open] [value=yes]');
    await b.waitForSelector('.finish');
    await a.click('.roomReturn');
    await a.waitForSelector('.finish');
    for(const [i,p] of pages.entries()){
      assert.equal(await p.textContent('.finish h2'),i?'Defeat':'Victory');
      assert.equal(await p.locator('.finish .victory').count(),i?0:1);
      assert.equal(await p.locator('.promotion').count(),0);
      if(!i){
        const promotion=await p.evaluate(()=>{
          const saved=match.receipt;
          try{
            match.receipt={mode:'standard_ranked',kind:'deck',before:5,after:6};
            return voyage.receipt();
          }finally{match.receipt=saved;}
        });
        assert.match(promotion,/Rank up · Pirate 3/);
      }
      await p.reload();
      await p.waitForSelector('.finish');
      await p.goto(url+'#voyage');
      await p.waitForSelector('.rivals article');
      assert.equal(await p.textContent('.rivals strong'),i?'Iris':'Jin');
      assert.equal(await p.locator('.ladder .ink').count(),i?0:1);
      assert.equal(await p.locator('.bountyBoard [data-claim]').count(),0);
      assert.equal(await p.locator('.rivals article').count(),1);
    }
    await a.click('[data-swap-bounty]');
    assert.equal(await a.textContent('dialog#question[open] p'),'Swap today’s bounty? You can do this once per day.');
    await a.click('dialog#question[open] [value=yes]');
    await a.waitForSelector('#question',{state:'detached'});
    await a.reload();
    await a.waitForSelector('.bountyBoard');
    assert.equal(await a.locator('[data-swap-bounty]').count(),0);
    // Deterministic synthetic completed matches exercise period cutoffs in an isolated profile.
    await a.evaluate(()=>{
      const key='grandline.voyage.v1';
      const state=JSON.parse(localStorage.getItem(key));
      for(let i=0;i<10;i++)state.receipts['completed'+i]={mode:'standard',won:true,completed:Date.now(),you:i%2?'ST01-001':'ST02-001'};
      localStorage.setItem(key,JSON.stringify(state));
    });
    await a.reload();
    await a.waitForSelector('.bountyBoard [data-claim]');
    assert.equal(await a.locator('.bountyBoard [data-claim]').count(),3);
    await shot(a,'voyage-landscape');
    await a.setViewportSize({width:1240,height:880});
    await shot(a,'voyage-desktop');
    const before=Number(await a.textContent('.packLink b'));
    await a.click('.bountyBoard [data-claim^=week-]');
    assert.equal(await a.textContent('.bountyBoard .rewardPaid'),'Claimed · +1 pack');
    assert.equal(await a.locator('.rewardPaid').evaluate(e=>getComputedStyle(e).animationName),'none');
    await a.reload();
    await a.waitForSelector('.bountyBoard');
    assert.equal(await a.locator('[data-claim^=week-]').count(),0);
    assert.equal(Number(await a.textContent('.packLink b')),before+1);
    await a.goto(url+'#decks');
    await a.waitForSelector('#crewQuery');
    await shot(a,'shelf');
    await a.goto(url+'#collection');
    await a.selectOption('[data-filter=set]','ST-01');
    await a.waitForSelector('.setMeter');
    assert.deepEqual(errors,[]);
    console.log('Concession, off-table result, reload, rank, rivals, daily swap, weekly claim and set progress passed');
  }finally{await browser?.close();server.kill('SIGINT');}
}
run().catch(e=>{console.error(e);process.exitCode=1});
