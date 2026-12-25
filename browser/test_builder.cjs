// The deck builder's breakdown, list order, test hand, list text and deck deletion, kept in the browser and on a host,
// and every question asked in the page, because the Mac app shows no native confirm.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {mkdtempSync,rmSync,readdirSync,readFileSync}=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');
const {resized}=require('./settle.cjs');

async function serve(args,home){
  const server=spawn('python3',['-Bu',...args],{env:{...process.env,HOME:home}});
  server.stderr.pipe(process.stderr);
  const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0].replace(/\/$/,'');
  return {server,url};
}

// The Mac app's web view (wry) has no JavaScript confirm panel: window.confirm shows nothing and answers false.
// These pages do the same, so a question asked natively blocks the action here as it does there.
async function likeTheMac(context){
  await context.addInitScript(()=>{
    window.nativeDialogs=0;
    for(const name of ['confirm','alert','prompt'])window[name]=()=>{window.nativeDialogs++;return name==='prompt'?null:false;};
  });
}

// A native dialog fails the run; every question is the page's own.
function watch(page,errors){
  page.setDefaultTimeout(10000);
  page.on('pageerror',e=>errors.push(e.message));
  page.on('dialog',d=>{errors.push('native '+d.type()+': '+d.message());d.dismiss().catch(()=>{});});
}

// Answers the page's question and returns its wording.
async function reply(page,yes,label=null){
  const box=page.locator('dialog#question[open]');
  await box.waitFor();
  const text=await box.locator('p').textContent();
  if(label)assert.equal(await box.locator('[value=yes]').textContent(),label);
  await box.locator(yes?'[value=yes]':'[value=no]').click();
  await box.waitFor({state:'detached'});
  return text;
}

// No script in browser/web may call confirm, alert or prompt: the Mac app would show nothing.
function noNativeDialogs(){
  const web=path.join(__dirname,'web'),found=[];
  for(const name of readdirSync(web).filter(f=>f.endsWith('.js'))){
    readFileSync(path.join(web,name),'utf8').split('\n').forEach((line,i)=>{
      if(/(?<![\w$.])(?:(?:window|self|globalThis)\.)?(?:confirm|alert|prompt)\s*\(/.test(line))found.push(name+':'+(i+1));
    });
  }
  assert.deepEqual(found,[],'native dialogs in browser/web');
}

// The pager's arrows and page number share one row at every size.
async function pagerOnOneRow(page){
  for(const [width,height] of [[1280,800],[844,390],[750,292],[390,844]]){
    await page.setViewportSize({width,height});
    const boxes=await page.$$eval('#prev,#page,#next',els=>els.map(e=>{const r=e.getBoundingClientRect();return {top:r.top+r.height/2,right:r.right};}));
    const middles=boxes.map(b=>b.top);
    assert(Math.max(...middles)-Math.min(...middles)<=.5,'pager on one row at '+width+'x'+height+': '+middles.join(', '));
    const edge=await page.$eval('.browse',e=>e.getBoundingClientRect().right);
    assert(boxes.every(b=>b.right<=edge+.5),'pager inside the collection at '+width+'x'+height);
  }
  await page.setViewportSize({width:1280,height:800});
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
    await likeTheMac(context);
    const page=await context.newPage();
    watch(page,errors);
    const catalog=await (await fetch(url+'/catalog')).json();
    const starter=catalog.formats.decks.find(d=>d.id==='ST-01');

    // 1 and 2: the breakdown follows every change, the list reads by cost then number, the saved order does not move.
    await page.goto(url+'/#decks');
    await page.click('[data-build="ST-01"]');
    await page.waitForSelector('#playDeck:enabled');
    await pagerOnOneRow(page);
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
    const reported=async text=>{
      await page.fill('#listText',text);
      await page.waitForSelector('#listReport:not([aria-busy])',{state:'attached'});
      return page.$$eval('#listNews li',l=>l.map(e=>e.textContent));
    };
    const report=await reported(messy);
    assert.deepEqual(report.map(r=>r.split(':')[0]),['Line 4','Line 5','Line 7','Line 8','Line 9']);
    assert.match(report[1],/ZZ99-999 is not a known card number/);
    assert.match(report[3],/1 Leader, not 4/);
    assert.match(await page.textContent('#listNews'),new RegExp('^'+red.name.replaceAll('.','\\.')+' · 6 cards\\.Left out:'));
    assert(await page.isEnabled('#useList'),'what could be read can be used');
    // Nothing readable: nothing to use. Markup in a list stays text.
    assert.deepEqual(await reported('4 <img src=x onerror=window.hit=1>'),['Line 1: “4 <img src=x onerror=window.hit=1>” This is not a card number or the whole name of a card.']);
    assert(await page.isDisabled('#useList'));
    await reported('');
    assert(await page.isHidden('#listReport'));
    assert.deepEqual(await reported(reds[0].number+' x4'),[]);
    assert.match(await page.textContent('#listNews'),/^No Leader yet · 4 cards\./);
    // A name that fits several cards lists them beside its line. The player picks, and may pick again; the rest is there already.
    const blue=leaders.find(c=>c.colors.length===1&&c.colors[0]==='Blue'&&c.name!=='Nami');
    const named=color=>Object.values(catalog.cards).filter(c=>c.name==='Nami'&&c.category!=='leader'&&c.colors.includes(color)).map(c=>c.number);
    const mixed='// from a chat\nLeader: '+red.number.toLowerCase()+'\n4 Nami\n4 x '+reds[0].number+'\nLuffy please\n'+reds[1].name+' ('+reds[1].number+') x2';
    assert.deepEqual(await reported(mixed),['Line 5: “Luffy please” This is not a card number or the whole name of a card.']);
    assert.match(await page.textContent('#listNews'),/ · 6 cards\..*One name fits several cards/s);
    const offered=()=>page.$$eval('#listChoices option',l=>l.map(o=>o.value).filter(Boolean));
    assert.deepEqual((await offered()).sort(),named('Red').sort());
    assert.match(await page.textContent('#listChoices span'),/^Line 3: “4 Nami”$/);
    for(const [width,height] of [[1280,800],[390,844],[844,390]]){
      await resized(page,width,height);
      const out=await page.evaluate(()=>[...document.querySelectorAll('.sheet :is(h2,textarea,#listReport,.save button)')].filter(n=>{
        const r=n.getBoundingClientRect();
        return r.width<20||r.left<-.5||r.top<-.5||r.right>innerWidth+.5||r.bottom>innerHeight+.5;
      }).map(n=>n.id||n.tagName));
      assert.deepEqual(out,[],width+'x'+height);
      const [field,news,save]=await page.evaluate(()=>['#listText','#listReport','.sheet .save'].map(s=>{const {top,bottom}=$(s).getBoundingClientRect();return {top,bottom};}));
      assert(field.bottom<=news.top&&news.bottom<=save.top,'nothing of the sheet overlaps at '+width+'x'+height);
      assert(await page.evaluate(()=>$('#listReport').scrollWidth<=$('#listReport').clientWidth),'the list of cards fits at '+width+'x'+height);
    }
    await resized(page,1280,800);
    await page.focus('#listChoices select');
    const [first,second]=named('Red');
    for(const number of [first,second]){
      await page.selectOption('#listChoices select',number);
      await page.waitForFunction(()=>!$('#useList').disabled&&/ · 10 cards/.test($('#listNews').textContent));
      assert.equal(await page.inputValue('#listChoices select'),number);
    }
    assert.equal(await page.evaluate(()=>document.activeElement.tagName),'SELECT','the picked line keeps the focus');
    // Another Leader color offers other cards, and a pick that no longer fits is dropped.
    await reported(mixed.replace(red.number.toLowerCase(),blue.number));
    assert.deepEqual((await offered()).sort(),named('Blue').sort());
    assert.equal(await page.inputValue('#listChoices select'),named('Blue').includes(second)?second:'');
    await reported(mixed);
    await page.waitForFunction(()=>/ · 10 cards/.test($('#listNews').textContent));
    await page.click('#useList');
    await reply(page,true);
    await page.waitForSelector('#print',{state:'hidden'});
    assert.equal(await page.textContent('#total'),'10 / 50');
    assert.equal(await page.locator('#lineup [data-row="'+second+'"]').count(),1);
    await page.fill('#deckName','Ordered, edited');
    await page.click('#pasteList');
    const good=['','1x'+red.number+'   '+red.name,'4x'+reds[0].number+' '+reds[0].name,'',reds[1].number.toLowerCase()+' x2','3 '+reds[2].number,'1 '+reds[2].number,'  '].join('\r\n');
    await page.fill('#listText',good);
    await page.waitForSelector('#useList:enabled');
    await page.click('#useList');
    assert.equal(await reply(page,false,'Replace'),'Replace your unsaved deck edits?');
    assert.equal(await page.inputValue('#deckName'),'Ordered, edited');
    assert(await page.isVisible('#listText'),'Cancel keeps the pasted text open');
    await page.click('#useList');
    await reply(page,true);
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
    await reply(page,true);
    await page.waitForSelector('.redraw span:text("Only 3 cards in the list")');
    assert.equal(await page.locator('.drawn [data-preview]').count(),3);
    await page.click('#pasteList');
    await page.fill('#listText','1x'+red.number);
    await page.click('#useList');
    await reply(page,true);
    await page.waitForSelector('#hand p:text("Add cards to draw a test hand.")');

    // 5: delete from the builder and from My decks, each after a confirmation naming the deck. An open match keeps its deck.
    assert(await page.isDisabled('#deleteDeck'),'nothing saved, nothing to delete');
    // Changing the base over unsaved edits asks first; Cancel puts the list back as it was.
    await page.selectOption('#base','ST-02');
    assert.equal(await reply(page,false),'Replace your unsaved deck edits?');
    assert.equal(await page.inputValue('#base'),'');
    assert.equal(await page.textContent('#total'),'0 / 50');
    await page.selectOption('#base','ST-02');
    await reply(page,true);
    await page.waitForSelector('#total:text("50 / 50")');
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
    await page.click('.savedDecks .box:has-text("Second") [data-drop]');
    assert.equal(await reply(page,false,'Delete'),'Delete the deck “Second”?');
    assert.equal(await page.locator('.savedDecks .box').count(),2);
    await page.click('.savedDecks .box:has-text("Second") [data-drop]');
    await reply(page,true);
    await page.waitForFunction(()=>document.querySelectorAll('.savedDecks .box').length===1);
    assert.deepEqual(JSON.parse(await page.evaluate(()=>localStorage.getItem('grandline.decks.v1'))).map(d=>d.name),['Ordered']);
    await page.goto(url+'/#table');
    await page.waitForSelector('main .opening,main [data-move]');
    assert.equal(await page.evaluate('match.view.you.leader.number'),leader);
    await page.goto(url+'/#decks');
    await page.click('.savedDecks [data-build]');
    await page.waitForSelector('#saveDeck:enabled');
    // Escape answers Cancel and closes only the question: the builder stays open and focus returns to Delete.
    await page.focus('#deleteDeck');
    await page.keyboard.press('Enter');
    await page.locator('dialog#question[open]').waitFor();
    assert.equal(await page.evaluate(()=>document.activeElement.textContent),'Cancel');
    await page.keyboard.press('Escape');
    await page.locator('#question').waitFor({state:'detached'});
    assert(await page.evaluate(()=>dialog.open&&dialog.classList.contains('builder')),'the builder stayed open');
    assert.equal(await page.evaluate(()=>document.activeElement.id),'deleteDeck');
    assert.equal(await page.inputValue('#deckName'),'Ordered');
    assert(await page.isEnabled('#deleteDeck'));
    await page.click('#deleteDeck');
    assert.equal(await reply(page,true),'Delete the deck “Ordered”?');
    await page.waitForSelector('#deleteDeck:text("Deleted")');
    assert.equal(await page.inputValue('#base'),'');
    assert.deepEqual(JSON.parse(await page.evaluate(()=>localStorage.getItem('grandline.decks.v1'))),[]);
    await page.keyboard.press('Escape');
    await page.waitForSelector('#deckShelves');
    assert.equal(await page.locator('.savedDecks').count(),0);
    assert.equal(await page.evaluate('nativeDialogs'),0);
    await context.close();
  }finally{await new Promise(done=>{if(server.exitCode!==null||server.signalCode!==null)return done();server.once('exit',done);server.kill('SIGINT');setTimeout(done,5000);});rmSync(home,{recursive:true,force:true});}
}

async function hosted(browser,errors){
  const home=mkdtempSync(path.join(os.tmpdir(),'grandline-builder-host-'));
  const {server,url}=await serve([path.join(__dirname,'host.py'),'run','--port','0','--state',home],home);
  try{
    const context=await browser.newContext({viewport:{width:390,height:844},reducedMotion:'reduce',hasTouch:true,isMobile:true});
    await likeTheMac(context);
    const page=await context.newPage();
    watch(page,errors);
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
    assert.equal(await reply(page,true,'Delete'),'Delete the deck “Changed elsewhere”? It goes from every linked device.');
    await page.waitForSelector('#validation:text("This deck changed on another device. Reload before deleting it.")');
    assert.equal(await page.inputValue('#deckName'),'Changed elsewhere');
    assert.deepEqual(await names(),['Changed on the phone','Kept']);
    await page.keyboard.press('Escape');
    await page.reload();
    await page.waitForSelector('.savedDecks');
    await page.tap('.savedDecks .box:has-text("Changed on the phone") [data-drop]');
    assert.equal(await reply(page,true),'Delete the deck “Changed on the phone”? It goes from every linked device.');
    await page.waitForFunction(()=>document.querySelectorAll('.savedDecks .box').length===1);
    assert.deepEqual(await names(),['Kept']);
    await page.tap('.savedDecks [data-build]');
    await page.waitForSelector('#saveDeck:enabled');
    await page.tap('[data-view=breakdown]');
    assert.equal(await page.locator('.curve li').count(),9);
    await page.tap('#deleteDeck');
    await reply(page,true);
    await page.waitForSelector('#deleteDeck:text("Deleted")');
    assert.deepEqual(await names(),[]);
    // Nothing was left waiting in the outbox.
    assert.equal(await page.evaluate(()=>Object.keys(localStorage).filter(k=>k.startsWith('grandline.pending.')).length),0);
    await page.keyboard.press('Escape');

    // Replacing the synced solo game asks in the page; Cancel keeps it, Replace starts a new one.
    await page.goto(url+'/#play');
    await page.tap('#startDuel');
    await page.waitForSelector('main .opening,main [data-move]');
    const first=await page.evaluate('match.token');
    await page.goto(url+'/#play');
    await page.reload();
    await page.tap('#startDuel');
    assert.equal(await reply(page,false,'Replace'),'Replace your synced solo game?');
    assert.equal(await page.evaluate(()=>location.hash),'#play');
    assert(await page.isEnabled('#startDuel'));
    await page.tap('#startDuel');
    await reply(page,true);
    await page.waitForSelector('main .opening,main [data-move]');
    assert.notEqual(await page.evaluate('match.token'),first);

    // Conceding a ranked battle against another captain asks in the page as well.
    const rivalContext=await browser.newContext({viewport:{width:844,height:390},reducedMotion:'reduce',hasTouch:true});
    await likeTheMac(rivalContext);
    const rival=await rivalContext.newPage();
    watch(rival,errors);
    await rival.goto(url+'/#profile');
    await rival.fill('#nickname','Dawn');await rival.click('#rename button');
    await rival.click('#hostSync');await rival.click('#enableHost');
    await rival.waitForSelector('#hostSync:text("Synced")');
    for(const p of [page,rival]){
      await p.goto(url+'/#play');await p.tap('[data-group="ranked"]');await p.tap('#findMatch');
    }
    for(const p of [page,rival])await p.waitForSelector('main .opening,main [data-move]');
    await page.tap('header .brand');
    await page.tap('#leaveRoom');
    assert.equal(await reply(page,false,'Concede'),'Concede this battle? Your opponent will win.');
    assert(await page.isVisible('#leaveRoom'));
    await page.tap('#leaveRoom');
    await reply(page,true);
    await page.waitForSelector('.finish');
    assert.equal(await page.textContent('.finish h2'),'Defeat');
    await rival.waitForSelector('.finish');
    for(const p of [page,rival])assert.equal(await p.evaluate('nativeDialogs'),0);
    await rivalContext.close();
    await context.close();
  }finally{await new Promise(done=>{if(server.exitCode!==null||server.signalCode!==null)return done();server.once('exit',done);server.kill('SIGINT');setTimeout(done,5000);});rmSync(home,{recursive:true,force:true});}
}

async function run(){
  const browser=await chromium.launch({args:require('./settle.cjs').GPU});
  const errors=[];
  try{
    noNativeDialogs();
    await local(browser,errors);
    await hosted(browser,errors);
    assert.deepEqual(errors,[]);
    console.log('No native dialogs; the page asks instead, with confirm() answering false as in the Mac app. Pager on one row at 4 sizes. '+
      'Breakdown, list order, test hand, list text, deletion, solo replacement and concession passed in browser storage and on the host.');
  }finally{await browser.close();}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
