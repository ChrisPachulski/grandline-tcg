// Shared by the test_gui*.cjs files: a temporary local table (gui.py) and whole matches played through the page.
// Optional browser regression suite. Uses an existing Playwright and Chromium.
const { chromium } = require('playwright');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const assert = require('node:assert/strict');
const path = require('node:path');
const {kept}=require('./settle.cjs');

// Recorded from engine2 fast self-play, seed 11, seat one.
const winningLine = [0,0,1,0,6,7,2,0,0,3,2,4,0,0,0,2,2,3,4,2,4,9,7,7,14,1,8,2,10,
  0,15,7,7,15,8,14,5,5,5,11,4,2,1,10,10,0,10,5,12,6,12,9,9,2,9,6,1,0,4,9,8,6,8];

// The matches each file plays: deck, who goes first, seed, and the window size.
const MATCHES = {
  phones: [['ST-01','you',11,844,390], ['ST-02','ai',2,667,375], ['ST-01','you',11,1440,900]],
  screens: [['ST-01','you',7,1366,768], ['ST-02','ai',2,390,844], ['ST-01','roll',1,1024,768], ['ST-02','you',5,1280,800]],
};

// Plays the given matches on a fresh table; the first file also checks card art, the moving water and the inspect dialog.
async function run(matches, opening, summary) {
  const server = spawn('python3', ['-B', path.join(__dirname, 'gui.py'), '--port', '0']);
  server.stderr.pipe(process.stderr);
  let browser;
  try {
    const [ready] = await once(server.stdout, 'data');
    const url = String(ready).match(/http:\/\/\S+/)[0];
    browser = await chromium.launch({args:require('./settle.cjs').GPU});
    const page = await browser.newPage();
    // These answers are pressed in the list, so it stands beside the table.
    await kept(page,{moves:'beside'});
    page.setDefaultTimeout(9000);
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    const click = selector => page.locator(selector).first().click();
    // The computer answers one decision per request: wait for the reply that hands the turn back. At full strength a
    // turn is up to ten answers, each a second or more of thinking on a busy Mac, so this wait is 20 s, as in the other
    // files that wait for the computer. 9 s ran out on the Intel Mac at load 11; the longest wait seen is 17.7 s, at
    // load 180 on the Apple Silicon Mac.
    const settled = async r => r.url()===url+'table' && r.request().postDataJSON()?.op!=='check' && (await r.json().catch(()=>({}))).ask?.kind!=='waiting';
    const table = async action => {
      const [reply] = await Promise.all([page.waitForResponse(settled,{timeout:20000}), action()]);
      const data = await reply.json();
      assert(reply.ok(), data.error);
      assert.equal(data.view.opponent.hand, null);
      assert.equal(data.ask.kind === 'waiting', false);
      await page.waitForSelector('#notice', {state:'hidden'});
      return data;
    };
    const first = await table(()=>page.goto(url+'#table'));
    if (opening) {
      const brokenArt = await page.evaluate(async numbers => {
        const bad = [];
        for (const number of numbers) {
          const image = new Image();
          image.src = '/art/'+number;
          try { await image.decode(); } catch { bad.push(number); }
        }
        return bad;
      }, Object.keys(first.cards));
      assert.deepEqual(brokenArt, []);
      console.log(Object.keys(first.cards).length,'card images decoded');
      // Capture actual rendered pixels with and without the animation.
      const water = () => page.screenshot({clip:{x:10,y:100,width:100,height:90}});
      const before = await water();
      await page.waitForTimeout(260);
      assert.notDeepEqual(await water(),before,'ocean should move');
      await page.emulateMedia({reducedMotion:'reduce'});
      await page.waitForTimeout(150);
      const still = await water();
      await page.waitForTimeout(250);
      assert.deepEqual(await water(),still,'reduced motion must freeze the water');
      await click('.fan button');
      await page.waitForSelector('dialog[open] .inspect');
      await page.keyboard.press('Escape');
    }
    // Every match plays with reduced motion, as all seven did after the water check when they shared one file.
    await page.emulateMedia({reducedMotion:'reduce'});
    for (const [deck, starts, seed, width, height] of matches) {
      await page.setViewportSize({width,height});
      await click('#new');
      await click('.seatCard[data-side=you]');
      await click('[data-pick="'+deck+'"]');
      await page.check('[name=first][value="'+starts+'"]');
      await page.check('[name=level][value="'+(seed===5?'full':'fast')+'"]');
      await page.fill('[name=seed]', String(seed));
      let state = await table(()=>click('form button'));
      assert.equal(state.settings.deck, deck);
      const initial = state;
      state = await table(()=>page.reload());
      assert.deepEqual(state.view, initial.view);
      const kinds = new Set();
      let moves = 0;
      while (!state.view.result) {
        assert(++moves < 350);
        kinds.add(state.ask.kind);
        const offered = await page.locator('main [data-move]').evaluateAll(nodes=>nodes.map(n=>+n.dataset.move));
        assert.deepEqual(offered.sort((a,b)=>a-b), state.ask.choices.map(c=>c.n));
        if(await page.evaluate(()=>document.documentElement.scrollWidth > innerWidth)){
          console.log(width,height,state.ask.kind,moves,await page.evaluate(()=>[...document.querySelectorAll('*')].filter(el=>el.getBoundingClientRect().right>innerWidth+1).map(el=>[el.tagName,el.className,el.getBoundingClientRect().right]).slice(0,12)));
          assert.fail('horizontal overflow');
        }
        if (await page.evaluate(()=>document.documentElement.scrollHeight > innerHeight+1)) {
          console.log(state.ask.kind, moves, await page.evaluate(()=>['body','.opening','.table','.mat','aside','.moves','.actions','.history','.hand'].map(k=>[k,...['scrollHeight','clientHeight','offsetTop'].map(a=>document.querySelector(k)?.[a])])));
          assert.fail('viewport overflow');
        }
        if (height<=390 && state.ask.kind==='main' && moves===2) {
          await click('#log');
          await page.waitForSelector('dialog[open] .history li');
          await click('#closeDialog');
          await page.setViewportSize({width:height,height:width});
          await page.waitForSelector('.hand');
          await page.setViewportSize({width,height});
        }
        if (state.view.turn && width<1000) {
          const mat=await page.locator('.mat').boundingBox();
          const panel=await page.locator('aside').boundingBox();
          if (width>height) assert(mat.x+mat.width<=panel.x+1,'panel covers the field');
          else assert(mat.y+mat.height<=panel.y+1,'panel covers the hand');
        }
        const choice = state.ask.choices[seed===11 ? winningLine[moves-1] : seed===2 && state.ask.kind==='mulligan'?1:0];
        if (choice.card && state.ask.kind==='main') {
          await click('main [data-card="'+choice.card+'"]');
          state=await table(()=>click('dialog [data-move="'+choice.n+'"]'));
        } else {
          state=await table(()=>click('main [data-move="'+choice.n+'"]'));
        }
      }
      assert.equal(await page.locator('.actions h2').textContent(), state.view.result.draw?'Draw':state.view.result.winner===1?'Victory':'Defeat');
      if (seed===11) assert.equal(state.view.result.winner,1);
      console.log({deck, first:starts, seed, moves, kinds:[...kinds], turn:state.view.turn, result:state.view.result});
      const next=await table(()=>click('#rematch'));
      assert.notEqual(next.token,state.token);
      const stale=await page.evaluate(async data=>{
        const reply=await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
        return reply.status;
      }, {op:'move',token:state.token,decision:next.ask.decision,choice:0});
      assert.equal(stale,400);
      assert.deepEqual((await table(()=>page.reload())).view,next.view);
    }
    assert.deepEqual(errors,[]);
    console.log(summary);
  } finally {
    await browser?.close();
    server.kill('SIGINT');
  }
}
module.exports = {MATCHES, run, winningLine};
