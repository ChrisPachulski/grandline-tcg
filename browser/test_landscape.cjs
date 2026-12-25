// Simulated touch and CSS pixels only. No physical-device or remote-network claims.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {mkdtempSync,rmSync}=require('node:fs');
const {tmpdir}=require('node:os');
const {join}=require('node:path');
const assert=require('node:assert/strict');

// Playwright's tap scrolls controls into view. Verify visibility and hit testing before tapping.
async function visible(page,selector){
  const item=page.locator(selector).first();
  await item.waitFor();
  await item.evaluate(el=>Promise.all(document.getAnimations().filter(a=>a.effect.target.contains(el)&&Number.isFinite(a.effect.getComputedTiming().endTime)).map(a=>a.finished.catch(()=>{}))));
  const box=await item.evaluate(el=>{
    const {top,bottom,left,right}=el.getBoundingClientRect();
    const hit=el.contains(document.elementFromPoint((left+right)/2,(top+bottom)/2));
    return {top,bottom,left,right,hit,overflow:document.documentElement.scrollWidth>innerWidth};
  });
  const {width,height}=page.viewportSize();
  assert(box.hit&&!box.overflow&&box.top>=0&&box.bottom<=height&&box.left>=0&&box.right<=width,
    width+'×'+height+' '+selector+' '+JSON.stringify(box));
  return item;
}

(async()=>{
  const home=mkdtempSync(join(tmpdir(),'grandline-landscape-'));
  const server=spawn('python3',['-Bu',join(__dirname,'host.py'),'run','--port','0','--state',join(home,'state')],
    {env:{...process.env,HOME:home}});
  server.stderr.pipe(process.stderr);
  let browser;
  try{
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/127\.0\.0\.1:\d+/)[0];
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const page=await browser.newPage({hasTouch:true});
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    const go=tab=>page.goto(url+'/#'+tab);
    await go('profile');
    await page.tap('#hostSync');await page.tap('#enableHost');
    await page.waitForSelector('#hostSync:text("Synced")');
    for(const [width,height] of [[667,320],[844,390],[932,430]]){
      await page.setViewportSize({width,height});
      await go('store');
      await visible(page,'.windowPack img');
      await visible(page,'.windowBuy [data-free]');
      await visible(page,'.windowBuy [data-count="10"]');
      await (await visible(page,'.windowCards button')).tap();
      await page.waitForSelector('.inspect');
      await page.keyboard.press('Escape');
      await go('decks');
      await page.tap('[data-build="ST-01"]');
      await page.waitForSelector('#playDeck:enabled');
      await visible(page,'#collection [data-plus]');
      await visible(page,'#playDeck');
      assert.equal(await page.textContent('#type option:first-child'),'Type');
      await page.setViewportSize({width:height,height:width});
      await page.waitForFunction(()=>document.querySelector('#type option').textContent==='All types');
      await page.setViewportSize({width,height});
      await page.waitForFunction(()=>document.querySelector('#type option').textContent==='Type');
      assert.equal(await page.textContent('#total'),'50 / 50');
      await (await visible(page,'[data-view=hand]')).tap();
      await page.waitForSelector('.drawn [data-preview]');
      await page.keyboard.press('Escape');
      await go('collection');
      await visible(page,'#binder .setPrize');
      await (await visible(page,'#binder [data-set]')).tap();
      await page.waitForSelector('#binder [data-inspect]');
      await page.tap('#setTop [data-set]');
      await go('lobby');
      await visible(page,'#findMatch');
      await (await visible(page,'[data-side=you] .changeSide')).tap();
      await page.waitForSelector('#pickList button');
      console.log(width+'×'+height+' store, builder, collection and friendly lobby passed');
    }
    assert.deepEqual(errors,[]);
  }finally{
    await browser?.close();
    if(server.exitCode===null&&server.signalCode===null){
      const closed=once(server,'exit');server.kill('SIGINT');await closed;
    }
    rmSync(home,{recursive:true,force:true});
  }
})().catch(e=>{console.error(e);process.exitCode=1;});
