// First run on the Mac: a browser profile filled by playing on the old build (commit 37ffd75) moves into the
// Mac's captains. Every field the player saw stays the same, a lost reply adds nothing and the originals stay.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const fs=require('node:fs');
const net=require('node:net');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');

// Recorded by playing on the old build: two bot matches, a lesson, a ranked win, a draft and a started draft,
// a pack, two decks, a claimed bounty and a swap. Match tokens were replaced by fixed ones so a secret
// scanner does not read them as keys; they are opaque identifiers.
const OLD={
 "build": "37ffd75",
 "time": 1797450667645,
 "storage": {
  "grandline.captain.v1": "{\"name\":\"Sundown\",\"face\":\"OP01-001\",\"xp\":450,\"packs\":5,\"owned\":{\"ST01-001\":1,\"ST01-002\":4,\"ST01-003\":4,\"ST01-004\":4,\"ST01-005\":4,\"ST01-006\":4,\"ST01-007\":4,\"ST01-008\":4,\"ST01-009\":4,\"ST01-010\":4,\"ST01-011\":2,\"ST01-012\":2,\"ST01-013\":2,\"ST01-014\":2,\"ST01-015\":2,\"ST01-016\":2,\"ST01-017\":2,\"ST02-001\":1,\"ST02-002\":4,\"ST02-003\":2,\"ST02-004\":4,\"ST02-005\":2,\"ST02-006\":4,\"ST02-007\":4,\"ST02-008\":4,\"ST02-009\":2,\"ST02-010\":2,\"ST02-011\":4,\"ST02-012\":4,\"ST02-013\":2,\"ST02-014\":4,\"ST02-015\":2,\"ST02-016\":4,\"ST02-017\":2,\"OP16-080\":1,\"OP16-109\":1,\"OP13-117\":1,\"OP07-108\":1,\"OP14-003\":1},\"awards\":{\"000000000000000000000001\":100,\"000000000000000000000002\":100,\"000000000000000000000003\":150,\"000000000000000000000004\":100},\"sky\":0,\"mat\":0,\"sleeve\":0,\"started\":true,\"last\":{\"name\":\"Sunrise\",\"picks\":[\"OP16-080\",\"OP16-109\",\"OP13-117\",\"OP07-108\",\"OP14-003\"]},\"claimed\":{\"First voyage\":true}}",
  "grandline.current": "null",
  "grandline.decks.v1": "[{\"name\":\"East Blue\",\"deck\":{\"leader\":\"ST01-001\",\"cards\":[[\"ST01-002\",3],[\"ST01-003\",4],[\"ST01-004\",4],[\"ST01-005\",4],[\"ST01-006\",4],[\"ST01-007\",4],[\"ST01-008\",4],[\"ST01-009\",4],[\"ST01-010\",4],[\"ST01-011\",2],[\"ST01-012\",2],[\"ST01-013\",2],[\"ST01-014\",2],[\"ST01-015\",2],[\"ST01-016\",2],[\"ST01-017\",2]]},\"legal\":false,\"dirty\":false,\"id\":\"979ecf89cb55392ab840a8264d66ff70\"},{\"name\":\"Supernovas\",\"deck\":{\"leader\":\"ST02-001\",\"cards\":[[\"ST02-002\",4],[\"ST02-003\",2],[\"ST02-004\",4],[\"ST02-005\",2],[\"ST02-006\",4],[\"ST02-007\",4],[\"ST02-008\",4],[\"ST02-009\",2],[\"ST02-010\",2],[\"ST02-011\",4],[\"ST02-012\",4],[\"ST02-013\",2],[\"ST02-014\",4],[\"ST02-015\",2],[\"ST02-016\",4],[\"ST02-017\",2]]},\"legal\":true,\"dirty\":false,\"id\":\"b10baf3413facdcceff9bfa8238f4382\"}]",
  "grandline.draft.OP-01": "{\"edition\":\"OP-01\",\"seed\":2606614949,\"picks\":[0,0,0,2,0,1,0,2,2,1,0,0,0,4,0,1,0,5,5,1,1,0,0,0,2,0,0,1,2,0,1,0,0,0,0,0,4,0,3,0,2,1,3,0,2,1,0,0,0,1,0,0,0,0,0,3,2,0,0,0,5,0,3,1,3,0,1,0,0,0,0,0],\"results\":{\"000000000000000000000004\":false},\"chosen\":[\"OP01-021\",\"OP01-021\",\"OP01-025\",\"OP01-023\",\"OP01-032\",\"OP01-035\",\"OP01-035\",\"OP01-052\",\"OP01-021\",\"OP01-019\",\"OP01-049\",\"OP01-011\",\"OP01-008\",\"OP01-008\",\"OP01-048\",\"OP01-039\",\"OP01-004\",\"OP01-039\",\"OP01-039\",\"OP01-053\",\"OP01-049\",\"OP01-019\",\"OP01-038\",\"OP01-012\",\"OP01-008\",\"OP01-005\",\"OP01-014\",\"OP01-036\",\"OP01-036\",\"OP01-010\"],\"leader\":\"OP01-002\",\"opponent\":0}",
  "grandline.draft.OP-04": "{\"edition\":\"OP-04\",\"seed\":4266360933,\"picks\":[0,5,0,1,1],\"results\":{},\"chosen\":[]}",
  "grandline.draft.current": "OP-04",
  "grandline.matches": "[{\"token\":\"000000000000000000000004\",\"settings\":{\"deck\":{\"leader\":\"OP01-002\",\"cards\":[[\"OP01-021\",3],[\"OP01-025\",1],[\"OP01-023\",1],[\"OP01-032\",1],[\"OP01-035\",2],[\"OP01-052\",1],[\"OP01-019\",2],[\"OP01-049\",2],[\"OP01-011\",1],[\"OP01-008\",3],[\"OP01-048\",1],[\"OP01-039\",3],[\"OP01-004\",1],[\"OP01-053\",1],[\"OP01-038\",1],[\"OP01-012\",1],[\"OP01-005\",1],[\"OP01-014\",1],[\"OP01-036\",2],[\"OP01-010\",1]]},\"opponent\":{\"leader\":\"OP01-061\",\"cards\":[[\"OP01-102\",5],[\"OP01-113\",1],[\"OP01-072\",1],[\"OP01-079\",1],[\"OP01-101\",2],[\"OP01-081\",1],[\"OP01-105\",3],[\"OP01-066\",3],[\"OP01-099\",3],[\"OP01-063\",1],[\"OP01-106\",1],[\"OP01-064\",3],[\"OP01-069\",1],[\"OP01-112\",1],[\"OP01-108\",1],[\"OP01-083\",1],[\"OP01-082\",1]]},\"first\":\"roll\",\"level\":\"fast\",\"seed\":1747809314,\"mode\":\"draft\",\"draft\":{\"edition\":\"OP-01\",\"seed\":2606614949,\"picks\":[0,0,0,2,0,1,0,2,2,1,0,0,0,4,0,1,0,5,5,1,1,0,0,0,2,0,0,1,2,0,1,0,0,0,0,0,4,0,3,0,2,1,3,0,2,1,0,0,0,1,0,0,0,0,0,3,2,0,0,0,5,0,3,1,3,0,1,0,0,0,0,0],\"results\":{},\"chosen\":[\"OP01-021\",\"OP01-021\",\"OP01-025\",\"OP01-023\",\"OP01-032\",\"OP01-035\",\"OP01-035\",\"OP01-052\",\"OP01-021\",\"OP01-019\",\"OP01-049\",\"OP01-011\",\"OP01-008\",\"OP01-008\",\"OP01-048\",\"OP01-039\",\"OP01-004\",\"OP01-039\",\"OP01-039\",\"OP01-053\",\"OP01-049\",\"OP01-019\",\"OP01-038\",\"OP01-012\",\"OP01-008\",\"OP01-005\",\"OP01-014\",\"OP01-036\",\"OP01-036\",\"OP01-010\"],\"leader\":\"OP01-002\",\"opponent\":0}},\"seat\":1,\"turn\":10,\"you\":\"OP01-002\",\"opponent\":\"OP01-061\",\"result\":{\"winner\":2,\"draw\":false,\"reason\":\"life\"},\"finished\":1797450660787},{\"token\":\"000000000000000000000003\",\"settings\":{\"level\":\"human\",\"mode\":\"standard_ranked\"},\"seat\":1,\"turn\":0,\"you\":\"ST21-001\",\"opponent\":\"ST21-001\",\"result\":{\"winner\":1,\"reason\":\"concession\",\"draw\":false},\"finished\":1797450640863},{\"token\":\"000000000000000000000005\",\"settings\":{\"deck\":\"ST-01\",\"opponent\":\"ST-02\",\"first\":\"you\",\"level\":\"fast\",\"seed\":11,\"mode\":\"guided\"},\"seat\":1,\"turn\":13,\"you\":\"ST01-001\",\"opponent\":\"ST02-001\",\"result\":{\"winner\":1,\"draw\":false,\"reason\":\"life\"},\"finished\":1797450637440},{\"token\":\"000000000000000000000002\",\"settings\":{\"deck\":\"ST-01\",\"opponent\":\"ST-02\",\"first\":\"you\",\"level\":\"fast\",\"seed\":11,\"mode\":\"bot\"},\"seat\":1,\"turn\":10,\"you\":\"ST01-001\",\"opponent\":\"ST02-001\",\"result\":{\"winner\":2,\"draw\":false,\"reason\":\"life\"},\"finished\":1797450602674},{\"token\":\"000000000000000000000001\",\"settings\":{\"deck\":\"ST-01\",\"opponent\":\"ST-02\",\"first\":\"you\",\"level\":\"fast\",\"seed\":7,\"mode\":\"bot\"},\"seat\":1,\"turn\":8,\"you\":\"ST01-001\",\"opponent\":\"ST02-001\",\"result\":{\"winner\":2,\"draw\":false,\"reason\":\"life\"},\"finished\":1797450589380}]",
  "grandline.matchup": "{\"you\":\"ST-01\",\"ai\":\"ST-02\"}",
  "grandline.voyage.v1": "{\"receipts\":{\"000000000000000000000001\":{\"mode\":\"bot\",\"won\":false,\"kind\":null,\"after\":0,\"before\":0,\"you\":\"ST01-001\",\"turn\":8,\"completed\":1797450589380,\"draw\":false,\"conceded\":false},\"000000000000000000000002\":{\"mode\":\"bot\",\"won\":false,\"kind\":null,\"after\":0,\"before\":0,\"you\":\"ST01-001\",\"turn\":10,\"completed\":1797450602674,\"draw\":false,\"conceded\":false},\"000000000000000000000005\":{\"mode\":\"guided\",\"won\":true,\"kind\":null,\"after\":1,\"before\":0,\"you\":\"ST01-001\",\"turn\":13,\"completed\":1797450637440,\"draw\":false,\"conceded\":false},\"000000000000000000000003\":{\"mode\":\"standard_ranked\",\"won\":true,\"kind\":\"deck\",\"after\":1,\"before\":0,\"you\":\"ST21-001\",\"turn\":0,\"completed\":1797450640863,\"draw\":false,\"opponent\":\"Jin\",\"face\":\"ST01-001\",\"conceded\":true},\"000000000000000000000004\":{\"mode\":\"draft\",\"won\":false,\"kind\":\"draft\",\"after\":0,\"before\":0,\"you\":\"OP01-002\",\"turn\":10,\"completed\":1797450660787,\"draw\":false,\"conceded\":false}},\"deck\":1,\"draft\":0,\"swap\":\"2026-12-16\"}"
 },
 "fields": {
  "profile level": [
   "LEVEL 2 · NAVIGATOR"
  ],
  "profile name": [
   "Sundown"
  ],
  "profile xp": [
   "450 XP\n50 to level 3"
  ],
  "profile totals": [
   "4\nMATCHES\n1\nWINS\n39\nCOLLECTED"
  ],
  "profile face": [
   "OP01-001"
  ],
  "profile packs": [
   "5 packs available\n›"
  ],
  "packs intro": [
   "5 available"
  ],
  "packs last pull": [
   "OP16-080 · L\nOP16-109 · UC\nOP13-117 · R\nOP07-108 · C\nOP14-003 · C"
  ],
  "packs last name": [
   "Sunrise"
  ],
  "decks saved": [
   "Draft\n49 / 50 CARDS\nEast Blue\nEditDelete\nSaved\n50 / 50 CARDS\nSupernovas\nEditPlayDelete"
  ],
  "collection owned": [
   "39 cards"
  ],
  "history summary": [
   "Completed matches · 2 wins in 5 matches"
  ],
  "history records": [
   "12/16/2026 · 10 TURNS · DRAFT\nTrafalgar Law vs Kaido\nDefeat\nMatch details",
   "12/16/2026 · 0 TURNS · MULTIPLAYER\nMonkey.D.Luffy vs Monkey.D.Luffy\nVictory\nMatch details",
   "12/16/2026 · 13 TURNS · GUIDED FIRST GAME\nMonkey.D.Luffy vs Eustass\"Captain\"Kid\nVictory\nMatch details",
   "12/16/2026 · 10 TURNS · BOT MATCH\nMonkey.D.Luffy vs Eustass\"Captain\"Kid\nDefeat\nMatch details",
   "12/16/2026 · 8 TURNS · BOT MATCH\nMonkey.D.Luffy vs Eustass\"Captain\"Kid\nDefeat\nMatch details"
  ],
  "voyage bountyBoard": [
   "DAILY BOUNTY\n2 / 2\nPlay two different Leaders\n1 pack\nClaim pack\nWEEKLY CHEST\n0 / 3\nWin three Standard, Extra or Draft games\n1 pack\nDECEMBER VOYAGE\n3 / 10\nFinish ten battles\n1 pack"
  ],
  "voyage rankPair": [
   "DECK RANK\nPirate 4\nDRAFT RANK\nPirate 4"
  ],
  "voyage rivals": [
   "Jin\nStandard Ranked · Victory"
  ],
  "voyage milestones": [
   "First voyage\n\nFinish a match\n\n1 / 1\nCLAIMED\nHelmsman\n\nWin three duels\n\n1 / 3\nNew waters\n\nPlay three formats\n\n3 / 3\nClaim pack\nDraft crew\n\nFinish a draft match\n\n1 / 1\nClaim pack\nCaptain\n\nPlay five Leaders\n\n3 / 5"
  ],
  "voyage packs": [
   "5"
  ],
  "events": [
   "Romance Dawn\n0 WINS · 1 LOSS",
   "Kingdoms of Intrigue\nRESUME · 5 / 72"
  ],
  "events rank": [
   "Draft Rank\n\nPirate 4\n\nChoose a set. Each pick passes the pack to another player. The three other seats are bots."
  ],
  "recent": [
   "Standard Ranked\nMONKEY.D.LUFFY · 0 TURNS\nGuided First Game\nMONKEY.D.LUFFY · 13 TURNS\nBot Match\nMONKEY.D.LUFFY · 10 TURNS"
  ]
 }
};

// What the store changed on a captain kept on the Mac: packs became Berries, and the five unopened packs are kept
// as five free packs of any set. The last pack still opens, card for card. The results it brought stay in History
// but count toward no bounty: those come only from games the Mac recorded.
const STORE={
 "profile packs": ["0 Berries · 5 free packs\n›"],
 "packs intro": ["0\nBerries · 5 free packs"],
 "packs last pull": ["OP16-080","OP16-109","OP13-117","OP07-108","OP14-003"],
 "packs last name": ["Sunrise pack"],
 "voyage bountyBoard": ["DAILY BOUNTY\n0 / 2\nPlay two different Leaders\n100 Berries\nWEEKLY CHEST\n0 / 3\nWin three Standard, Extra, Draft or Sealed games\n300 Berries\nDECEMBER VOYAGE\n0 / 10\nFinish ten battles\n500 Berries"],
 "voyage milestones": ["First voyage\n\nFinish a match\n\n0 / 1\nHelmsman\n\nWin three duels\n\n0 / 3\nNew waters\n\nPlay three formats\n\n0 / 3\nDraft crew\n\nFinish a Draft or Sealed match\n\n0 / 1\nCaptain\n\nPlay five Leaders\n\n0 / 5"],
 "voyage packs": ["0"]
};

// Every field the player sees on Profile, Packs, Decks, History, Voyage and Events, read from the page.
async function fields(p,url){
  const out={};
  const read=async(key,selector)=>{
    out[key]=await p.locator(selector).evaluateAll(nodes=>nodes.map(n=>n.dataset.face||(n.matches('input,select')?n.value:n.innerText.trim())));
  };
  const visit=async(hash,ready)=>{await p.goto(url+hash);await p.waitForSelector(ready);};
  await visit('#profile','.passport');
  for(const [k,s] of Object.entries({level:'.bio small',name:'#nickname',xp:'.rankBar',totals:'.totals',
    face:'#faces [aria-pressed=true]',packs:'.packCTA'}))await read('profile '+k,s);
  // On the Mac the Packs page became the Store; the last pack still opens from it.
  await visit('#packs','.purse');
  await read('packs intro','.storeHead .purse');
  await p.click('.storeNote a[href="#opening"]');await p.waitForSelector('.pullGrid');await p.evaluate(()=>document.querySelector('#showAll').click());
  out['packs last pull']=await p.locator('.pull').evaluateAll(nodes=>nodes.map(n=>n.dataset.inspect));
  await read('packs last name','.openHead h1');
  await visit('#decks','#deckShelves');
  await read('decks saved','.savedDecks');
  await visit('#collection','#binder');
  await p.selectOption('[data-filter=owned]','owned');
  await read('collection owned','.pager span');
  await visit('#history','.record');
  await read('history summary','#pageBody .subtle');await read('history records','.record');
  await visit('#voyage','.milestones');
  for(const k of ['bountyBoard','rankPair','rivals','milestones'])await read('voyage '+k,'.'+k);
  await read('voyage packs','.packLink b');
  await visit('#play','#playTabs');
  await p.click('[data-group=events]');await p.waitForSelector('.eventChoices');
  await read('events','.eventChoices button');await read('events rank','#choicesPanel');
  await p.click('[data-group=recent]');await p.waitForSelector('.recentPlays');
  await read('recent','.recentPlays');
  return out;
}

const port=()=>new Promise(resolve=>{const s=net.createServer().listen(0,'127.0.0.1',()=>{const {port}=s.address();s.close(()=>resolve(port));});});

async function run(){
  const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-import-'));
  const server=spawn('python3',['-Bu',path.join(__dirname,'desktop.py')],{env:{...process.env,HOME:home,
    GRANDLINE_CARDS:path.join(__dirname,'../assets/cards'),GRANDLINE_PORT:String(await port())}});
  server.stderr.pipe(process.stderr);
  let browser;
  try{
    const url='http://127.0.0.1:'+String((await once(server.stdout,'data'))[0]).trim()+'/';
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const context=await browser.newContext({viewport:{width:1280,height:800},reducedMotion:'reduce'});
    await context.clock.setFixedTime(OLD.time);
    await context.addInitScript(storage=>{
      if(sessionStorage.getItem('seeded'))return;
      sessionStorage.setItem('seeded','1');
      for(const [k,v] of Object.entries(storage))localStorage.setItem(k,v);
    },OLD.storage);
    const page=await context.newPage();
    page.setDefaultTimeout(20000);
    const errors=[];page.on('pageerror',e=>errors.push(e.message));
    // The Mac stores the library, but its reply never reaches the window.
    let dropped=0;
    await page.route(url+'profile',async route=>{
      if(route.request().postDataJSON().op==='enable'&&!dropped++){await route.fetch();return route.abort();}
      return route.continue();
    });
    const captains=()=>page.evaluate(async()=>(await (await fetch('/desktop/captains',{method:'POST',
      headers:{'Content-Type':'application/json'},body:'{}'})).json()).captains);
    await page.goto(url);
    await page.waitForSelector('.destinations');
    assert.equal(dropped,1);
    assert.equal(await page.evaluate(()=>localStorage.getItem('grandline.private.imported.v1')),null);
    assert.equal((await captains()).length,1,'the Mac kept the library although the reply was lost');
    await page.reload();
    await page.waitForFunction(()=>localStorage.getItem('grandline.private.imported.v1')==='1');
    const kept=await captains();
    assert.equal(kept.length,1,'the retry returned the same captain');
    assert.equal(kept[0].name,'Sundown');
    const record=await page.evaluate(()=>harbor.profile);
    assert.equal(record.results.length,Object.keys(JSON.parse(OLD.storage['grandline.voyage.v1']).receipts).length);
    const seen=await fields(page,url);
    for(const key of Object.keys(OLD.fields))assert.deepEqual(seen[key],STORE[key]??OLD.fields[key],key);
    const after=await page.evaluate(()=>Object.fromEntries(Object.keys(localStorage).map(k=>[k,localStorage.getItem(k)])));
    for(const [k,v] of Object.entries(OLD.storage))assert.equal(after[k],v,'the original '+k+' is unchanged');
    const added=Object.keys(after).filter(k=>!(k in OLD.storage));
    assert(added.includes('grandline.private.imported.v1')&&added.includes('grandline.friends.device.v1'));
    assert(added.every(k=>['grandline.friends.device.v1','grandline.private.imported.v1','grandline.private.link.v1'].includes(k)),added.join());
    assert.deepEqual(errors,[]);
    console.log('Old-build profile moved to the Mac:',Object.keys(OLD.fields).length,'fields equal,',record.results.length,'results, one captain after a lost reply.');
  }finally{
    await browser?.close();
    server.stdin.end();
    if(server.exitCode===null&&server.signalCode===null)await once(server,'exit');
    fs.rmSync(home,{recursive:true,force:true});
  }
}
run().catch(e=>{console.error(e);process.exitCode=1;});
