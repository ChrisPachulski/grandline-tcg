// Giving up a solo match: Concede is there while one is under way, asks first, and ends it as a loss that stays over,
// also while the computer's move is still awaited. GL_SHOTS_DIR=folder keeps pictures.
const {chromium}=require('playwright');
const {once}=require('node:events');
const {spawn}=require('node:child_process');
const path=require('node:path');
const assert=require('node:assert/strict');

const shots=process.env.GL_SHOTS_DIR;

async function run(){
  const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0']);
  server.stderr.pipe(process.stderr);
  let browser;
  try{
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const page=await (await browser.newContext({viewport:{width:1440,height:900},reducedMotion:'reduce'})).newPage();
    page.setDefaultTimeout(20000);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    const shot=async name=>{if(shots)await page.screenshot({path:path.join(shots,'concede-'+name+'.png')});};
    const state=()=>page.evaluate(()=>JSON.stringify([match.token,match.view,match.ask]));
    const begin=async(settings)=>{
      // Not awaited in the page: update() returns only once the computer has played its turn.
      const old=await page.evaluate(s=>{update({op:'new',deck:'ST-01',opponent:'ST-02',first:'you',level:'fast',seed:11,...s});return match.token;},settings);
      await page.waitForFunction(old=>match.token!==old&&(!busy||match.ask.kind==='waiting'),old);
    };
    const give=async answer=>{await page.click('#concede');await page.click('#question [value='+answer+']');};
    // The result as the page and its records show it; the match is over for the server too.
    const lost=async why=>{
      await page.waitForSelector('.actions h2:text-is("Defeat")');
      await page.waitForFunction(()=>!busy);
      assert.match(await page.textContent('.actions'),/You conceded/,why);
      assert(await page.isHidden('#concede'),why+': no Concede once the match is over');
      assert(await page.isHidden('#notice'),why+': nothing is reported as a problem');
      assert.doesNotMatch(await page.textContent('.actions'),/XP|Berries|pack/,why+': no reward is shown');
      assert.deepEqual(await page.evaluate(()=>{const c=localRecords.read('grandline.captain.v1',{});return [harbor.profile,match.earned,c.xp||0,c.packs??1,Object.keys(c.awards||{}).length];}),
        [null,0,0,1,0],why+': no captain on the server, and nothing is paid');
      const seen=await page.evaluate(()=>({result:match.view.result,hand:match.view.opponent.hand,token:match.token,
        current:localRecords.read('grandline.current',null),receipt:localRecords.read('grandline.voyage.v1',{}).receipts?.[match.token],
        rows:localRecords.read('grandline.matches',[]).filter(r=>r.token===match.token).map(r=>r.result.reason)}));
      assert.deepEqual(seen.result,{winner:2,reason:'concession',draw:false},why);
      assert.equal(seen.hand,null,why+': the computer\'s hand stays hidden');
      assert.equal(seen.current,null,why+': no match to resume');
      return seen;
    };

    await page.goto(url+'#table');
    await page.waitForSelector('main [data-move]');
    await begin({mode:'bot'});
    assert(await page.isVisible('#concede'),'a solo match can be conceded');
    assert.equal((await page.textContent('#concede')).trim(),'Concede');
    await shot('opening');

    // Cancel changes nothing.
    const before=await state();
    await page.click('#concede');
    assert.equal(await page.textContent('#questionText'),'Concede this match? The computer will win.');
    await shot('question');
    await page.click('#question [value=no]');
    assert.equal(await state(),before);
    await page.evaluate(()=>update({op:'state'}));
    assert.equal(await state(),before,'the server heard nothing');
    assert(await page.isVisible('#concede'));

    // The player's own decision is open.
    await give('yes');
    const first=await lost('own decision');
    assert.deepEqual([first.receipt.conceded,first.receipt.won,first.rows],[true,false,['concession']]);
    await shot('result');

    // Over for good: after a reload, in the menu and in the history.
    await page.reload();
    const again=await lost('after a reload');
    assert.equal(again.token,first.token);
    assert.deepEqual(again.rows,['concession'],'recorded once');
    await page.goto(url+'#home');
    await page.waitForSelector('.destinations');
    assert.equal(await page.locator('.continue').count(),0,'nothing to resume');
    // The page keeps this captain itself. The first visit to the menu counted the history, and the concession in it paid nothing.
    const kept=()=>page.evaluate(()=>({captain:localRecords.read('grandline.captain.v1',null),packs:crew.packs(),berries:shop.balance()}));
    const captain=await kept();
    assert.deepEqual([captain.captain.started,captain.captain.xp,captain.packs,captain.berries,captain.captain.claimed||{}],[true,0,1,0,{}]);
    await page.goto(url+'#history');
    await page.waitForSelector('.record');
    assert.equal(await page.locator('.record strong:text-is("Defeat")').count(),1);

    await page.goto(url+'#voyage');
    await page.waitForSelector('.milestones');
    const unclaimed=async()=>{
      assert.equal(await page.locator('[data-claim]').count(),0,'no reward to claim');
      assert.deepEqual([...new Set(await page.locator('.bountyBoard b,.milestones b').allTextContents())].filter(n=>!n.startsWith('0 /')),[],'no bounty or achievement counts it');
    };
    await unclaimed();

    // The computer is deciding and its answer does not come. The table is held meanwhile, but not Concede.
    await page.goto(url+'#table');
    await page.waitForSelector('#rematch');
    let asked;
    const waiting=new Promise(resolve=>{asked=resolve;});
    const slow=route=>route.request().postDataJSON()?.op==='advance'?asked(route.request().postDataJSON()):route.fallback();
    await page.route('**/table',slow);
    await begin({mode:'bot',style:'pressure',level:'full',first:'ai'});
    if(await page.evaluate(()=>match.ask.kind!=='waiting'))await page.evaluate(()=>{update({op:'move',choice:match.ask.choices[0].n});});
    await page.waitForFunction(()=>busy&&match.ask.kind==='waiting');
    const step=await waiting;
    assert.deepEqual(await page.evaluate(()=>[busy,$('#game').inert,$('#new').inert,$('#concede').inert]),[true,true,true,false]);
    await page.click('#concede');
    assert.equal(await page.textContent('#questionText'),'Concede this match? Rin will win.');
    await page.click('#question [value=no]');
    assert(await page.evaluate(()=>busy&&match.ask.kind==='waiting'),'still the computer\'s decision');
    await give('yes');
    const second=await lost('the computer deciding');
    assert.notEqual(second.token,first.token);
    await page.unroute('**/table',slow);
    // Its answer arriving late moves nothing.
    assert.equal(await page.evaluate(body=>fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(r=>r.status),step),400);
    await page.reload();
    assert.equal((await lost('reloaded again')).token,second.token);

    // The guided game has the control too; the next match starts as usual.
    await begin({mode:'guided'});
    await give('yes');
    await lost('the guided game');
    assert.deepEqual(await kept(),captain,'three concessions later XP, packs, Berries, cards and claims are as they were');
    await page.goto(url+'#voyage');
    await page.waitForSelector('.milestones');
    await unclaimed();
    await page.goto(url+'#table');
    await page.waitForSelector('#rematch');
    await page.waitForFunction(()=>!busy);
    await page.click('#rematch');
    await page.waitForFunction(()=>!busy&&!match.view.result);
    assert(await page.isVisible('#concede'));
    // A question left open over a match that has gone concedes nothing.
    await page.click('#concede');
    await page.evaluate(()=>{location.hash='home';});
    await page.waitForSelector('.continue');
    await page.click('#question [value=yes]');
    await page.goto(url+'#table');
    await page.waitForFunction(()=>match&&!busy);
    assert.equal(await page.evaluate(()=>match.view.result),null);
    assert.deepEqual(errors,[]);
    console.log('Solo concession: asked, cancelled, conceded on both sides\' decisions and in the guided game, and over after a reload.');
  }finally{await browser?.close();server.kill('SIGINT');}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
