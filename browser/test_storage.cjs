// An interrupted write must not erase the only copy when a new captain or deck is saved.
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
    const page=await browser.newPage({reducedMotion:'reduce'});
    page.setDefaultTimeout(10000);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    const keys=['grandline.captain.v1','grandline.decks.v1','grandline.draft.OP-01'];
    await page.addInitScript(keys=>{
      if(localStorage.seeded)return;
      localStorage.seeded='1';
      for(const key of keys){
        localStorage.setItem(key,'{"partial":"'+key);
        localStorage.setItem(key+'.unreadable.1','older copy');
      }
    },keys);
    await page.goto(url+'#decks');
    await page.click('[data-build="ST-02"]');
    await page.waitForSelector('#playDeck:enabled');
    await page.fill('#deckName','Recovered');
    await page.click('#saveDeck');
    await page.click('#closeDialog');
    await page.goto(url+'#play');
    await page.click('[data-group=events]');
    await page.click('[data-event="OP-01"]');
    await page.click('[data-auto]');
    await page.waitForFunction(key=>JSON.parse(localStorage.getItem(key)).picks.length===1,keys[2]);
    await page.reload();
    await page.waitForSelector('[data-auto]');
    const copy=await page.evaluate(()=>({...localStorage}));
    for(const key of keys){
      assert.equal(copy[key+'.unreadable.1'],'older copy');
      // A fresh captain is never written over a damaged one: it stays in place until the player decides.
      if(key==='grandline.captain.v1'){
        assert.equal(copy[key],'{"partial":"'+key);
        assert.equal(copy[key+'.unreadable.2'],undefined);
        continue;
      }
      assert.equal(copy[key+'.unreadable.2'],'{"partial":"'+key);
      assert.equal(copy[key+'.unreadable.3'],undefined);
    }
    assert.equal(JSON.parse(copy[keys[1]])[0].name,'Recovered');
    assert.equal(JSON.parse(copy[keys[2]]).picks.length,1);
    const retained=await page.evaluate(()=>{
      const key='grandline.matches',old='[{"unfinished":';
      localStorage.setItem(key,old);
      const put=Storage.prototype.setItem;
      Storage.prototype.setItem=function(k,v){
        if(k.includes('.unreadable.'))throw new DOMException('Full','QuotaExceededError');
        return put.call(this,k,v);
      };
      try{localRecords.write(key,[]);}
      catch(error){return error.name==='QuotaExceededError'&&localStorage.getItem(key)===old;}
      finally{Storage.prototype.setItem=put;}
      return false;
    });
    assert(retained);
    // What the Mac window says when open games did not replay after an update.
    for(const [unfinished,title,text] of [
      [{count:1,kept:0},'An open game was set aside','an unfinished game could not be replayed. Captains'],
      [{count:1,kept:2},'An open game was set aside','an unfinished game could not be replayed. The other open games go on.'],
      [{count:3,kept:1},'Open games were set aside','3 unfinished games could not be replayed. The other open games go on.'],
      [{count:null,kept:0},'Open games were set aside','the unfinished games could not be replayed. Captains']]){
      const mac=await browser.newPage({reducedMotion:'reduce'});
      mac.on('pageerror',e=>errors.push(e.message));
      await mac.route('**/catalog',async route=>{
        const reply=await route.fetch();
        await route.fulfill({response:reply,json:{...await reply.json(),desktop:true,temporaryProfile:false,
          unfinished:{file:'unfinished-1.json',reason:'x',...unfinished}}});
      });
      await mac.goto(url+'#home');
      assert.equal(await mac.textContent('#title'),title);
      const said=await mac.textContent('#title + p');
      assert(said.includes(text)&&said.includes('Captains, friends and results are safe.')&&said.includes('unfinished-1.json'),said);
      await mac.close();
    }
    assert.deepEqual(errors,[]);
    console.log('Damaged captain left in place; deck and draft backups survived reload. Full storage preserved original history.');
  }finally{await browser?.close();server.kill('SIGINT');}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
