// The deck builder's breakdown, list order, test hand, list text and deck deletion, kept in the browser and on a host.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {mkdtempSync,rmSync}=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');

async function serve(args,home){
  const server=spawn('python3',['-Bu',...args],{env:{...process.env,HOME:home}});
  server.stderr.pipe(process.stderr);
  const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0].replace(/\/$/,'');
  return {server,url};
}

// What the breakdown must show, counted here from the catalog on its own.
function expected(catalog,cards){
  const curve=Array(9).fill(0),kinds={},counters={};
  let costless=0;
  for(const [n,q] of cards){
    const c=catalog.cards[n];
    if(c.cost==null)costless+=q;else curve[Math.min(c.cost,8)]+=q;
    kinds[c.category]=(kinds[c.category]||0)+q;
    counters[c.counter||'none']=(counters[c.counter||'none']||0)+q;
  }
  return {curve,kinds,counters,costless};
}

async function shown(page){
  return page.evaluate(()=>({
    curve:[...document.querySelectorAll('.curve li b')].map(b=>Number(b.textContent)),
    cells:Object.fromEntries([...document.querySelectorAll('.tally div')].map(d=>[d.querySelector('dt').textContent,Number(d.querySelector('dd').textContent)])),
    costless:document.querySelector('.costless')?.textContent||''
  }));
}

function sameBreakdown(seen,want){
  assert.deepEqual(seen.curve,want.curve);
  for(const [kind,label] of [['character','Characters'],['event','Events'],['stage','Stages']])
    assert.equal(seen.cells[label],want.kinds[kind]||0,label);
  assert.equal(seen.cells['+2000 counter'],want.counters[2000]||0);
  assert.equal(seen.cells['+1000 counter'],want.counters[1000]||0);
  assert.equal(seen.cells['No counter'],want.counters.none||0);
  assert.equal(seen.costless,want.costless?want.costless+' with no cost':'');
}

async function local(browser,errors){
  const home=mkdtempSync(path.join(os.tmpdir(),'grandline-builder-'));
  const {server,url}=await serve([path.join(__dirname,'gui.py'),'--port','0'],home);
  try{
    const context=await browser.newContext({viewport:{width:1280,height:800},reducedMotion:'reduce'});
    const page=await context.newPage();
    page.setDefaultTimeout(10000);
    page.on('pageerror',e=>errors.push(e.message));
    const prompts=[];let answer=true;
    page.on('dialog',d=>{prompts.push(d.message());return answer?d.accept():d.dismiss();});
    const catalog=await (await fetch(url+'/catalog')).json();
    const starter=catalog.formats.decks.find(d=>d.id==='ST-01');

    // 1 and 2: the breakdown follows every change, the list reads by cost then number, the saved order does not move.
    await page.goto(url+'/#decks');
    await page.click('[data-build="ST-01"]');
    await page.waitForSelector('#playDeck:enabled');
    const rows=await page.$$eval('#lineup [data-row]',r=>r.map(e=>e.dataset.row));
    const sorted=starter.cards.map(r=>r[0]).sort((a,b)=>catalog.cards[a].cost-catalog.cards[b].cost||a.localeCompare(b));
    assert.deepEqual(rows,sorted);
    assert.notDeepEqual(rows,starter.cards.map(r=>r[0]),'the starter is not already in cost order, so the order was tested');
    await page.focus('[data-view=breakdown]');
    await page.keyboard.press('Enter');
    sameBreakdown(await shown(page),expected(catalog,starter.cards));
    const removed=starter.cards.find(([n])=>catalog.cards[n].category==='event')[0];
    await page.click('[data-view=list]');
    await page.click('#lineup [data-minus="'+removed+'"]');
    await page.click('[data-view=breakdown]');
    const edited=starter.cards.map(([n,q])=>[n,n===removed?q-1:q]);
    sameBreakdown(await shown(page),expected(catalog,edited));
    // A card with no printed cost or counter is counted apart, never as a 0.
    const blank=starter.cards.find(([n])=>catalog.cards[n].counter)[0];
    await page.evaluate(n=>{const c=decks.record(n);c.cost=null;c.counter=null;},blank);
    await page.click('[data-view=list]');await page.click('[data-view=breakdown]');
    const odd=structuredClone(catalog);odd.cards[blank].cost=null;odd.cards[blank].counter=null;
    sameBreakdown(await shown(page),expected(odd,edited));
    await page.evaluate(([n,c])=>Object.assign(decks.record(n),c),[blank,{cost:catalog.cards[blank].cost,counter:catalog.cards[blank].counter}]);
    await page.fill('#deckName','Ordered');
    await page.click('#saveDeck:enabled');
    await page.waitForSelector('#saveDeck:text("Saved")');
    const stored=JSON.parse(await page.evaluate(()=>localStorage.getItem('grandline.decks.v1')))[0];
    assert.deepEqual(stored.deck.cards.map(r=>r[0]),starter.cards.map(r=>r[0]));

    // 3: the test hand reads the list only: no request, no save.
    const requests=[];
    page.on('request',r=>{if(!/\/(thumb|art)\//.test(r.url()))requests.push(r.url());});
    const before=await page.evaluate(()=>JSON.stringify(localStorage));
    await page.click('[data-view=hand]');
    const hand=await page.$$eval('.drawn [data-preview]',b=>b.map(e=>e.dataset.preview));
    assert.equal(hand.length,5);
    const copies=new Map(edited);
    for(const n of hand){assert(copies.get(n)>0,n+' is not in the list');copies.set(n,copies.get(n)-1);}
    let changed=false;
    for(let i=0;i<8&&!changed;i++){
      await page.click('#redraw');
      changed=JSON.stringify(await page.$$eval('.drawn [data-preview]',b=>b.map(e=>e.dataset.preview)))!==JSON.stringify(hand);
    }
    assert(changed,'Draw again drew another hand');
    assert.deepEqual(requests,[]);
    assert.equal(await page.evaluate(()=>JSON.stringify(localStorage)),before);

    // 4: copy as text, refused copy, then paste with problems reported by line and nothing changed until confirmed.
    await context.grantPermissions(['clipboard-read','clipboard-write'],{origin:url});
    await page.click('#copyList');
    await page.waitForSelector('#copyList:text("Copied")');
    const text=await page.evaluate(()=>navigator.clipboard.readText());
    const lines=['1x'+starter.leader,...edited.filter(r=>r[1]).sort((a,b)=>catalog.cards[a[0]].cost-catalog.cards[b[0]].cost||a[0].localeCompare(b[0])).map(([n,q])=>q+'x'+n)];
    assert.equal(text,lines.join('\n'));
    await page.evaluate(()=>{navigator.clipboard.writeText=()=>Promise.reject(new DOMException('Refused','NotAllowedError'));});
    await page.click('#copyList');
    await page.waitForSelector('#listText');
    assert.deepEqual(await page.$eval('#listText',t=>[t.value,t.selectionStart,t.selectionEnd,document.activeElement===t]),[text,0,text.length,true]);
    await page.keyboard.press('Escape');
    assert(await page.isHidden('#print'));
    assert.equal(await page.evaluate(()=>document.activeElement.id),'copyList');

    const leaders=Object.values(catalog.cards).filter(c=>c.category==='leader'&&!c.banned);
    const red=leaders.find(c=>c.colors.length===1&&c.colors[0]==='Red');
    const reds=Object.values(catalog.cards).filter(c=>c.category==='character'&&c.colors.includes('Red')&&!c.banned).slice(0,3);
    await page.click('[data-view=list]');
    await page.fill('#deckName','Ordered, edited');
    await page.click('#pasteList');
    const messy=['1x'+red.number+' '+red.name,'','4x'+reds[0].number+' '+reds[0].name,'Nonsense here','4 ZZ99-999',
      reds[1].number+' x2','1x'+leaders.find(c=>c!==red).number,'4x'+red.number,'0x'+reds[2].number].join('\n');
    await page.fill('#listText',messy);
    const report=await page.$$eval('#listReport li',l=>l.map(e=>e.textContent));
    assert.deepEqual(report.map(r=>r.split(':')[0]),['Line 4','Line 5','Line 7','Line 8','Line 9']);
    assert.match(report[1],/ZZ99-999 is not a known card number/);
    assert.match(report[3],/1 Leader, not 4/);
    assert(await page.isDisabled('#useList'));
    await page.fill('#listText',reds[0].number+' x4');
    assert.deepEqual(await page.$$eval('#listReport li',l=>l.map(e=>e.textContent)),['No Leader. Add it as a 1x line.']);
    const good=['','1x'+red.number+'   '+red.name,'4x'+reds[0].number+' '+reds[0].name,'',reds[1].number.toLowerCase()+' x2','3 '+reds[2].number,'1 '+reds[2].number,'  '].join('\r\n');
    await page.fill('#listText',good);
    await page.waitForSelector('#useList:enabled');
    answer=false;
    await page.click('#useList');
    assert.equal(prompts.at(-1),'Replace your unsaved deck edits?');
    assert.equal(await page.inputValue('#deckName'),'Ordered, edited');
    answer=true;
    await page.click('#useList');
    await page.waitForSelector('#print',{state:'hidden'});
    assert.equal(await page.textContent('#total'),'10 / 50');
    assert.equal(await page.inputValue('#deckName'),red.name+' crew');
    assert.deepEqual(await page.evaluate(()=>[...document.querySelectorAll('#lineup [data-row]')].map(r=>[r.dataset.row,Number(r.querySelector('.qty b').textContent)]).sort()),
      [[reds[0].number,4],[reds[1].number,2],[reds[2].number,4]].sort());
    // The rules are the engine's: an illegal list is taken in and the engine says why.
    await page.waitForSelector('#saveDeck:enabled');
    assert.doesNotMatch(await page.textContent('#validation'),/Ready to play/);
    await page.click('[data-view=hand]');
    assert.equal(await page.locator('.drawn [data-preview]').count(),5);
    await page.click('#pasteList');
    await page.fill('#listText','1x'+red.number+'\n3x'+reds[0].number);
    await page.click('#useList');
    await page.waitForSelector('.redraw span:text("Only 3 cards in the list")');
    assert.equal(await page.locator('.drawn [data-preview]').count(),3);
    await page.click('#pasteList');
    await page.fill('#listText','1x'+red.number);
    await page.click('#useList');
    await page.waitForSelector('#hand p:text("Add cards to draw a test hand.")');

    // 5: delete from the builder and from My decks, each after a confirmation naming the deck. An open match keeps its deck.
    assert(await page.isDisabled('#deleteDeck'),'nothing saved, nothing to delete');
    await page.selectOption('#base','ST-02');
    assert(await page.isDisabled('#deleteDeck'),'a starter cannot be deleted');
    await page.fill('#deckName','Second');
    await page.click('#saveDeck:enabled');
    await page.waitForSelector('#saveDeck:text("Saved")');
    assert(await page.isEnabled('#deleteDeck'));
    await page.click('#playDeck:enabled');
    await page.click('#startDuel');
    await page.waitForSelector('main .opening,main [data-move]');
    const leader=await page.evaluate('match.view.you.leader.number');
    await page.goto(url+'/#decks');
    await page.waitForSelector('.savedDecks');
    assert.equal(await page.locator('[data-drop]').count(),2);
    assert.equal(await page.locator('.boxes:not(.savedDecks) [data-drop]').count(),0,'templates have no Delete');
    answer=false;
    await page.click('.savedDecks .box:has-text("Second") [data-drop]');
    assert.equal(prompts.at(-1),'Delete the deck “Second”?');
    assert.equal(await page.locator('.savedDecks .box').count(),2);
    answer=true;
    await page.click('.savedDecks .box:has-text("Second") [data-drop]');
    await page.waitForFunction(()=>document.querySelectorAll('.savedDecks .box').length===1);
    assert.deepEqual(JSON.parse(await page.evaluate(()=>localStorage.getItem('grandline.decks.v1'))).map(d=>d.name),['Ordered']);
    await page.goto(url+'/#table');
    await page.waitForSelector('main .opening,main [data-move]');
    assert.equal(await page.evaluate('match.view.you.leader.number'),leader);
    await page.goto(url+'/#decks');
    await page.click('.savedDecks [data-build]');
    await page.waitForSelector('#saveDeck:enabled');
    await page.click('#deleteDeck');
    assert.equal(prompts.at(-1),'Delete the deck “Ordered”?');
    await page.waitForSelector('#deleteDeck:text("Deleted")');
    assert.equal(await page.inputValue('#base'),'');
    assert.deepEqual(JSON.parse(await page.evaluate(()=>localStorage.getItem('grandline.decks.v1'))),[]);
    await page.keyboard.press('Escape');
    await page.waitForSelector('#deckShelves');
    assert.equal(await page.locator('.savedDecks').count(),0);
    await context.close();
  }finally{server.kill('SIGINT');rmSync(home,{recursive:true,force:true});}
}

async function hosted(browser,errors){
  const home=mkdtempSync(path.join(os.tmpdir(),'grandline-builder-host-'));
  const {server,url}=await serve([path.join(__dirname,'host.py'),'run','--port','0','--state',home],home);
  try{
    const context=await browser.newContext({viewport:{width:390,height:844},reducedMotion:'reduce',hasTouch:true,isMobile:true});
    const page=await context.newPage();
    page.setDefaultTimeout(10000);
    page.on('pageerror',e=>errors.push(e.message));
    const prompts=[];
    page.on('dialog',d=>{prompts.push(d.message());return d.accept();});
    await page.goto(url+'/#profile');
    await page.fill('#nickname','Reef');await page.click('#rename button');
    await page.click('#hostSync');await page.click('#enableHost');
    await page.waitForSelector('#hostSync:text("Synced")');
    const save=async name=>{
      await page.goto(url+'/#decks');
      await page.tap('[data-build="ST-01"]');
      await page.waitForSelector('#saveDeck:enabled');
      await page.fill('#deckName',name);
      await page.tap('#saveDeck:enabled');
      await page.waitForSelector('#saveDeck:text("Saved")');
      await page.keyboard.press('Escape');
    };
    // What the host holds, read the way another device would.
    const names=()=>page.evaluate(async()=>{
      const res=await fetch('/profile',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({op:'read',device:localStorage.getItem('grandline.private.link.v1')})});
      return Object.values((await res.json()).profile.decks).map(d=>d.name).sort();
    });
    await save('Kept');
    await save('Changed elsewhere');
    await page.tap('.savedDecks .box:has-text("Changed elsewhere") [data-build]');
    await page.waitForSelector('#saveDeck:enabled');
    // Another device saves the same deck while this one still shows the older version: the delete is refused.
    await page.evaluate(async()=>{
      const d=Object.values(harbor.profile.decks).find(d=>d.name==='Changed elsewhere');
      const device=localStorage.getItem('grandline.private.link.v1');
      const nonce=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
      const res=await fetch('/profile',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({op:'deck',device,nonce,version:d.version,entry:{...d,name:'Changed on the phone'}})});
      if(!res.ok)throw Error(await res.text());
    });
    await page.tap('#deleteDeck');
    assert.match(prompts.at(-1),/^Delete the deck “Changed elsewhere”\? It goes from every linked device\.$/);
    await page.waitForSelector('#validation:text("This deck changed on another device. Reload before deleting it.")');
    assert.equal(await page.inputValue('#deckName'),'Changed elsewhere');
    assert.deepEqual(await names(),['Changed on the phone','Kept']);
    await page.keyboard.press('Escape');
    await page.reload();
    await page.waitForSelector('.savedDecks');
    await page.tap('.savedDecks .box:has-text("Changed on the phone") [data-drop]');
    await page.waitForFunction(()=>document.querySelectorAll('.savedDecks .box').length===1);
    assert.equal(prompts.at(-1),'Delete the deck “Changed on the phone”? It goes from every linked device.');
    assert.deepEqual(await names(),['Kept']);
    await page.tap('.savedDecks [data-build]');
    await page.waitForSelector('#saveDeck:enabled');
    await page.tap('[data-view=breakdown]');
    assert.equal(await page.locator('.curve li').count(),9);
    await page.tap('#deleteDeck');
    await page.waitForSelector('#deleteDeck:text("Deleted")');
    assert.deepEqual(await names(),[]);
    // Nothing was left waiting in the outbox.
    assert.equal(await page.evaluate(()=>Object.keys(localStorage).filter(k=>k.startsWith('grandline.pending.')).length),0);
    await context.close();
  }finally{server.kill('SIGINT');rmSync(home,{recursive:true,force:true});}
}

async function run(){
  const browser=await chromium.launch();
  const errors=[];
  try{
    await local(browser,errors);
    await hosted(browser,errors);
    assert.deepEqual(errors,[]);
    console.log('Breakdown, list order, test hand, list text and deletion passed in browser storage and on the host.');
  }finally{await browser.close();}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
