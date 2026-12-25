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
    const base=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const p=await browser.newPage({viewport:{width:750,height:292},reducedMotion:'reduce'});
    p.setDefaultTimeout(6000);
    await p.goto(base+'#friends');
    await p.waitForSelector('#contactsTab');
    const tabTo=async selector=>{
      for(let i=0;i<32;i++){
        await p.keyboard.press('Tab');
        if(await p.evaluate(s=>document.activeElement.matches(s),selector)){
          assert(await p.evaluate(()=>getComputedStyle(document.activeElement).outlineStyle!=='none'));
          return;
        }
      }
      throw Error('Not reachable by keyboard '+selector);
    };
    await tabTo('#codesTab');
    await p.keyboard.press('Enter');
    await tabTo('#roomCode');
    await p.keyboard.type('AB1234');
    await p.keyboard.press('Enter');
    await p.waitForSelector('#roomStatus:text("Room closed")');
    await p.goto(base+'#profile');
    await tabTo('#transfer');
    await p.keyboard.press('Enter');
    await p.waitForSelector('dialog[open]');
    await p.keyboard.press('Escape');
    assert(await p.evaluate(()=>document.activeElement.id==='transfer'));
    await p.goto(base+'#collection');
    await p.selectOption('[data-filter=set]','ST-38');
    await p.waitForSelector('[data-inspect="ST38-003"]');
    await p.focus('[data-inspect="ST38-003"]');
    await p.keyboard.press('Enter');
    await p.waitForSelector('dialog[open] .inspect');
    assert((await p.innerText('#modal')).includes('Baroque Works'));
    await p.keyboard.press('Escape');
    assert(await p.evaluate(()=>document.activeElement.dataset.inspect==='ST38-003'));
    console.log('Keyboard navigation, invalid invitation, Escape, focus restoration and new-set card inspection passed.');
  }finally{await browser?.close();server.kill('SIGINT');}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
