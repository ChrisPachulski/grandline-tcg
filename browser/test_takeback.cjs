// Taking moves back in a Bot Match: by the button and by its key, asked once, on both views of the table and at three sizes; then the
// match is played to its end, pays nothing, says so, and is recorded as it was finally played. GL_SHOTS_DIR=folder keeps pictures.
const {chromium}=require('playwright');
const {once}=require('node:events');
const {spawn}=require('node:child_process');
const path=require('node:path');
const assert=require('node:assert/strict');
const {resized,settled}=require('./settle.cjs');
const {winningLine}=require('./gui_harness.cjs');

const shots=process.env.GL_SHOTS_DIR;
const SIZES=[[1512,982],[844,390],[390,844]];

// Runs in the page: what is wrong with the header, or nothing. Every control is whole, on one line and clear of its neighbours.
function header(){
  const wrong=[], bar=document.querySelector('body>header').getBoundingClientRect();
  const parts=[...document.querySelectorAll('body>header .brand,body>header #status,body>header nav button')]
    .filter(el=>el.getClientRects().length&&(el.id!=='status'||el.textContent.trim()))
    .map(el=>({name:el.id||el.className,el,r:el.getBoundingClientRect()})).sort((a,b)=>a.r.left-b.r.left);
  parts.forEach(({name,el,r},i)=>{
    if(r.left<-.5||r.right>innerWidth+.5||r.top<bar.top-.5||r.bottom>bar.bottom+.5)wrong.push(name+' leaves the header');
    if(i&&r.left<parts[i-1].r.right-.5)wrong.push(name+' overlaps '+parts[i-1].name);
    if(el.scrollWidth>el.clientWidth+1)wrong.push(name+' spills its label');
  });
  if(document.documentElement.scrollWidth>innerWidth)wrong.push('the page scrolls sideways');
  return wrong;
}

async function run(){
  const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0']);
  server.stderr.pipe(process.stderr);
  let browser;
  try{
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const page=await (await browser.newContext({viewport:{width:1512,height:982},reducedMotion:'reduce'})).newPage();
    page.setDefaultTimeout(20000);
    const errors=[], sent=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('request',r=>{if(r.url()===url+'table'&&r.postDataJSON()?.op==='takeback')sent.push(r.postDataJSON());});
    const shot=async name=>{if(shots)await page.screenshot({path:path.join(shots,name+'.png')});};
    const ready=()=>page.waitForFunction(()=>!busy&&match.ask.kind!=='waiting');
    // What the player has before them: the table, the question, the log, and the cards as they are drawn.
    const board=()=>page.evaluate(()=>{
      const plain=({game,...rest})=>rest;
      return JSON.stringify([plain(match.view),plain(match.ask),match.history,[...document.querySelectorAll('#game .card[data-card]')].map(n=>n.dataset.card)]);
    });
    const begin=async settings=>{
      const old=await page.evaluate(s=>{update({op:'new',deck:'ST-01',opponent:'ST-02',first:'you',level:'fast',seed:11,mode:'bot',...s});return match.token;},settings);
      await page.waitForFunction(old=>match.token!==old,old);
      await ready();
    };
    const play=async choice=>{
      const at=await page.evaluate(choice=>{const n=match.view.decision;update({op:'move',choice});return n;},choice);
      await page.waitForFunction(at=>match.view.decision!==at,at);
      await page.waitForFunction(()=>!busy&&(match.ask.kind!=='waiting'||match.view.result));
    };
    // Waits for the answer to a take-back: the match has a new name then.
    const taken=async act=>{
      const old=await page.evaluate(()=>match.token);
      await act();
      await page.waitForFunction(old=>match.token!==old,old);
      await ready();
    };
    const button=()=>page.evaluate(()=>{const b=$('#takeback');return [b.hidden,b.disabled];});
    const view=async name=>{await page.evaluate(name=>{document.body.dataset.view=name;document.body.dataset.moves=name==='night'?'tucked':'beside';render();},name);await settled(page);};

    await page.goto(url+'#table');
    await page.waitForSelector('main [data-move]');
    await begin({});
    // Nothing has been answered yet: the control is there and waits.
    assert.deepEqual(await button(),[false,true]);
    await page.keyboard.press('z');
    assert.equal(await page.locator('#question').count(),0);

    const boards=[await board()];
    for(const choice of winningLine.slice(0,9)){await play(choice);boards.push(await board());}
    assert.deepEqual(await button(),[false,false]);
    assert.equal((await page.textContent('#takeback')).trim(),'Take back');
    assert.equal(await page.evaluate(()=>$('#takeback').classList.contains('gold')),false);

    // The first one asks, once, and Cancel leaves everything as it is.
    await page.click('#takeback');
    const asked=await page.textContent('#questionText');
    assert.match(asked,/practice match: it pays no XP or pack, earns no rival star and counts toward no bounty or achievement\./);
    await shot('question-1512x982');
    await resized(page,390,844);
    assert(await page.evaluate(()=>{const q=$('#question').getBoundingClientRect();return q.left>=0&&q.right<=innerWidth&&q.top>=0&&q.bottom<=innerHeight;}),'the question fits a phone');
    await shot('question-390x844');
    await resized(page,1512,982);
    await page.click('#question [value=no]');
    assert.equal(await board(),boards[9]);
    assert.deepEqual(sent,[]);
    await page.keyboard.press('Z');
    assert.equal(await page.textContent('#questionText'),asked,'asked again after Cancel');
    await page.click('#question [value=no]');

    // By button, then by key without a question: the earlier boards, card for card.
    await shot('before-1512x982');
    await page.click('#takeback');
    await taken(()=>page.click('#question [value=yes]'));
    assert.equal(await board(),boards[8]);
    await shot('after-1512x982');
    await taken(()=>page.keyboard.press('z'));
    assert.equal(await board(),boards[7]);
    assert.equal(await page.locator('#question').count(),0,'asked once in a match');
    assert.deepEqual(sent.map(({token,decision,...rest})=>rest),Array(2).fill({op:'takeback',profileDevice:null}));
    assert.equal(await page.evaluate(()=>match.takebacks),2);
    // Escape and a letter with a modifier are no take-back, and a held key counts once.
    await page.keyboard.press('Control+z');
    await page.keyboard.press('Meta+z');
    assert.equal(sent.length,2);
    // A reload finds the match as it is, still practice.
    await page.reload();
    await page.waitForSelector('main .table');
    await ready();
    assert.equal(await board(),boards[7]);
    assert.equal(await page.evaluate(()=>match.takebacks),2);

    // Both views, three sizes: the control is in view, whole, and gives the same answer.
    for(const name of ['night','flat'])for(const [width,height] of SIZES){
      await resized(page,width,height);
      await view(name);
      assert(await page.isVisible('#takeback'),name+' '+width);
      assert.deepEqual(await page.evaluate(header),[],name+' '+width+'x'+height);
      await shot(name+'-'+width+'x'+height);
    }
    await resized(page,360,740);
    assert.deepEqual(await page.evaluate(header),[],'a narrow phone');
    // The longest status keeps its room beside it, at the widths where the buttons change and at the ones around them.
    for(const width of [1920,1851,1850,1512,1501,1500,1440,1439,1251,1250,1200,1151,1024]){
      await resized(page,width,900);
      await page.evaluate(()=>{$('#status').textContent='Turn 12  /  Admiral is thinking…';});
      assert.deepEqual(await page.evaluate(header),[],'long status at '+width);
    }
    await resized(page,1512,982);
    await view('night');

    // While the computer decides it cannot be pressed, by hand or by key. Its answer is kept back here.
    let answer, held=false;
    const awaited=new Promise(resolve=>{answer=resolve;});
    const hold=route=>{
      if(held||route.request().postDataJSON()?.op!=='advance')return route.fallback();
      held=true;
      answer(route);
    };
    await page.route('**/table',hold);
    let next=7;
    while(await page.evaluate(()=>match.ask.kind!=='waiting')){
      const at=await page.evaluate(choice=>{const n=match.view.decision;update({op:'move',choice});return n;},winningLine[next++]);
      await page.waitForFunction(at=>match.view.decision!==at,at);
      await page.waitForFunction(()=>!busy||match.ask.kind==='waiting');
    }
    const kept=await awaited;
    assert.deepEqual(await button(),[false,true],'there, and not to be pressed');
    await shot('computer-thinking');
    await page.keyboard.press('z');
    await page.evaluate(()=>$('#takeback').click());
    assert.equal(sent.length,2);
    await kept.continue();
    await page.waitForFunction(()=>!busy&&match.ask.kind!=='waiting');

    // On to the end by the same moves: a win that pays nothing, in the result, the history, the bounties and the captain.
    for(const choice of winningLine.slice(next))await play(choice);
    await page.waitForSelector('.actions h2:text-is("Victory")');
    assert.equal(await page.textContent('.practiceNote'),'Practice · 2 moves taken back · no rewards');
    assert.equal(await page.locator('.finish a[href="#store"]').count(),0);
    assert.equal(await page.isHidden('#takeback'),true,'a finished match stays finished');
    const gained=()=>page.evaluate(()=>{const c=localRecords.read('grandline.captain.v1',{});return [c.xp||0,c.packs??1,Object.keys(c.awards||{}).length];});
    assert.deepEqual(await gained(),[0,1,0]);
    for(const name of ['night','flat'])for(const [width,height] of SIZES){
      await resized(page,width,height);
      await view(name);
      const cut=await page.evaluate(()=>{
        const r=$('.practiceNote').getBoundingClientRect();
        return [...document.querySelectorAll('.finish button,.finish a,.finish h2')].map(n=>[n.textContent,n.getBoundingClientRect()])
          .filter(([,b])=>b.width&&(b.bottom>innerHeight+.5||b.right>innerWidth+.5||b.left<r.right-.5&&b.right>r.left+.5&&b.top<r.bottom-.5&&b.bottom>r.top+.5)).map(([text])=>text);
      });
      assert.deepEqual(cut,[],'result '+name+' '+width);
      await shot('result-'+name+'-'+width+'x'+height);
    }
    await resized(page,1512,982);
    // A win with a move taken back earns no star; the same win without one does.
    assert.deepEqual(await page.evaluate(()=>{
      const won=(token,extra)=>voyage.record({...match,token,settings:{...match.settings,style:'pressure',level:'rookie'},takebacks:undefined,earned:undefined,...extra});
      won('practice',{takebacks:1,earned:0});
      const before=[...rivals.wins('pressure')];
      won('played',{});
      const after=[...rivals.wins('pressure')];
      const state=localRecords.read('grandline.voyage.v1',{});
      delete state.receipts.practice;delete state.receipts.played;
      localRecords.write('grandline.voyage.v1',state);
      return [before,after];
    }),[[],['rookie']]);

    await page.goto(url+'#history');
    await page.waitForSelector('.record [data-watch]');
    assert.match(await page.textContent('.record small'),/ · 2 moves taken back$/);
    await shot('history');
    await page.click('.record [data-revisit]');
    assert.match(await page.textContent('#modal'),/2 moves taken back/);
    await page.click('#closeDialog');
    await page.goto(url+'#voyage');
    await page.waitForSelector('.milestones');
    assert.equal(await page.locator('[data-claim]').count(),0);
    assert.deepEqual((await page.locator('.bountyBoard b,.milestones b').allTextContents()).filter(n=>!n.startsWith('0 /')),[]);

    // The recording is the line that was finally played: one step for each decision, and none for a move taken back.
    await page.goto(url+'#history');
    await page.click('.record [data-watch]');
    await page.waitForSelector('.watch');
    assert(await page.isHidden('#takeback'));
    const last=Number(await page.getAttribute('#watchSlide','max'));
    await page.evaluate(n=>{const s=$('#watchSlide');s.value=String(n);s.dispatchEvent(new Event('input',{bubbles:true}));s.dispatchEvent(new Event('change',{bubbles:true}));},last);
    await page.waitForFunction(()=>match.view.result);
    assert.equal(last,await page.evaluate(()=>match.view.decision),'as many steps as decisions');
    assert.match(await page.textContent('#watchLine'),/^Victory/);

    // The next match is an ordinary one: it pays, and nothing is said about practice.
    await page.goto(url+'#table');
    await page.waitForSelector('#rematch');
    await page.waitForFunction(()=>!busy);
    await begin({});
    assert.equal(await page.evaluate(()=>'takebacks' in match),false);
    for(const choice of winningLine)await play(choice);
    await page.waitForSelector('.actions h2:text-is("Victory")');
    assert.equal(await page.locator('.practiceNote').count(),0);
    assert.deepEqual(await gained(),[150,2,1]);

    // No other kind of match has it.
    for(const settings of [{mode:'guided'},{mode:'extra_ranked'}]){
      await begin(settings);
      await play(await page.evaluate(()=>match.ask.choices[0].n));
      assert(await page.isHidden('#takeback'),settings.mode);
      await page.keyboard.press('z');
      assert.equal(await page.locator('#question').count(),0,settings.mode);
    }
    assert.equal(sent.length,2);
    assert.deepEqual(errors,[]);
    console.log('Two moves taken back by button and by key, asked once; the match was won, paid nothing, says so in the result and the history, and is recorded as played.');
  }finally{await browser?.close();server.kill('SIGINT');}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
