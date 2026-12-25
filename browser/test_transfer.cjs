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
    const a=await browser.newPage({reducedMotion:'reduce'});
    const b=await browser.newPage({viewport:{width:750,height:292},reducedMotion:'reduce'});
    for(const p of [a,b])p.setDefaultTimeout(7000);
    await a.goto(url+'#decks');
    await a.selectOption('#crewSource','deck_');
    await a.fill('#crewQuery','Desert passage');
    await a.click('[data-build=deck_GL37]');
    await a.click('#saveDeck:enabled');
    await a.keyboard.press('Escape');
    await a.goto(url+'#profile');
    await a.fill('#nickname','Dawn');await a.click('#rename button');
    await a.click('#transfer');
    const [file]=await Promise.all([a.waitForEvent('download'),a.click('#exportLibrary')]);
    const copy=JSON.parse(require('node:fs').readFileSync(await file.path(),'utf8'));
    assert.equal(copy.lists.length,1);
    assert.equal(copy.lists[0].deck.leader,'ST37-001');
    assert.deepEqual(Object.keys(copy).sort(),['face','format','lists','mat','name','owned','sky','sleeve','version']);
    await b.goto(url+'#profile');
    const upload=async data=>b.setInputFiles('#importLibrary',{name:'test.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(data))});
    await b.click('#transfer');
    await upload({...copy,owned:{BAD:1}});
    await b.waitForSelector('#transferMessage:text("No changes")');
    assert(await b.isHidden('#mergeLibrary'));
    assert.notEqual(await b.inputValue('#nickname'),'Dawn');
    await upload(copy);await b.click('#mergeLibrary');
    assert.equal(await b.inputValue('#nickname'),'Dawn');
    await b.reload();await b.click('#transfer');await upload(copy);
    await b.waitForSelector('#transferMessage:text("add 0 decks")');await b.click('#mergeLibrary');
    await b.goto(url+'#decks');await b.waitForSelector('.savedDecks');
    assert.equal(await b.locator('.savedDecks .box').count(),1);
    console.log('Library copy, malformed input, new-device merge and duplicate prevention passed');
  }finally{await browser?.close();server.kill('SIGINT');}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
