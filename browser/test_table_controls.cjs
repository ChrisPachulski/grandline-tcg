// The controls in the table's own header and what a match against a person needs from them: sound without leaving,
// no overflow at any size, quicker polls while the opponent decides, no stale board behind a dialog, Concede, Copy.
const {chromium}=require('playwright');
const {once}=require('node:events');
const {spawn}=require('node:child_process');
const path=require('node:path');
const assert=require('node:assert/strict');
const {kept}=require('./settle.cjs');

const SIZES=[[1512,982],[1440,900],[1200,800],[1024,768],[844,390],[390,844]];
const shots=process.env.GL_SHOTS_DIR;

// Runs in the page: every shown header control is on one line, inside the window and clear of its neighbours.
function header(){
  const problems=[];
  const parts=[...document.querySelectorAll('body>header .brand,body>header #status,body>header nav button')]
    .filter(el=>el.getClientRects().length&&(el.id!=='status'||el.textContent.trim()));
  const name=el=>el.id||el.className;
  const boxes=parts.map(el=>[name(el),el.getBoundingClientRect()]).sort((a,b)=>a[1].left-b[1].left);
  const bar=document.querySelector('body>header').getBoundingClientRect();
  boxes.forEach(([id,r],i)=>{
    if(r.left<-.5||r.right>innerWidth+.5||r.top<bar.top-.5||r.bottom>bar.bottom+.5)problems.push(id+' leaves the header');
    if(i&&r.left<boxes[i-1][1].right-.5)problems.push(id+' overlaps '+boxes[i-1][0]);
  });
  for(const el of parts){
    const range=document.createRange();range.selectNodeContents(el);
    const lines=new Set([...range.getClientRects()].filter(r=>r.width>1&&r.height>1).map(r=>Math.round((r.top+r.height/2)/8)));
    if(parseFloat(getComputedStyle(el).fontSize)&&lines.size>2)problems.push(name(el)+' wraps');
    if(el.scrollWidth>el.clientWidth+1)problems.push(name(el)+' spills its label');
  }
  if(document.documentElement.scrollWidth>innerWidth)problems.push('page scrolls sideways');
  if(problems.length)problems.push('window '+innerWidth+'x'+innerHeight+', brand '+getComputedStyle(parts[0]).fontSize);
  return problems;
}

// A new window size reaches the page's styles a frame or two later: ask until the answer is the wanted one.
async function settled(p,ask,good){
  let found=await p.evaluate(ask);
  for(let i=0;i<60&&!good(found);i++){await p.waitForTimeout(50);found=await p.evaluate(ask);}
  return found;
}

async function run(){
  const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0']);
  server.stderr.pipe(process.stderr);
  let browser;
  try{
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const errors=[];
    // The answers are pressed in the list, so it stands beside the table.
    const open=async(view='night')=>{
      const p=await (await browser.newContext({viewport:{width:1440,height:900},reducedMotion:'reduce'})).newPage();
      await kept(p,{view,moves:'beside'});
      p.setDefaultTimeout(9000);
      p.on('pageerror',e=>errors.push(e.message));
      return p;
    };
    const fits=async(p,name)=>{
      for(const [width,height] of SIZES){
        await p.setViewportSize({width,height});
        assert.deepEqual(await settled(p,header,found=>!found.length),[],name+' header at '+width+'x'+height);
        // Hovering and buttons easing back aside, the two icon buttons are one design.
        const [mute,settings]=await settled(p,()=>['#mute','#preferences'].map(id=>{
          const el=document.querySelector(id),s=getComputedStyle(el),r=el.getBoundingClientRect();
          return [s.backgroundColor,s.borderColor,s.borderRadius,s.color,r.width,r.height,r.top].join(' ');}),([a,b])=>a===b);
        assert.equal(mute,settings,name+' mute and settings buttons at '+width);
        if(shots)await p.screenshot({path:path.join(shots,name+'-'+width+'x'+height+'.png')});
      }
      await p.setViewportSize({width:1440,height:900});
    };

    // The flat view has the status line in its header; the night sea leaves its place to the moon (test_look.cjs measures that header).
    const solo=await open('flat');
    await solo.goto(url+'#table');
    await solo.waitForSelector('main [data-move]');
    assert(await solo.isVisible('#concede'),'a solo match can be conceded');
    await fits(solo,'solo-opening');
    await solo.locator('main [data-move]').first().click();
    await solo.waitForSelector('.table');
    await fits(solo,'solo');
    // The longest status has room beside Concede at the widths where the buttons change.
    const status=await solo.textContent('#status');
    await solo.evaluate(()=>{$('#status').textContent='Turn 12  /  Admiral is thinking…';});
    for(const width of [1501,1500,1440,1251,1250,1200,1151]){
      await solo.setViewportSize({width,height:800});
      assert.deepEqual(await settled(solo,header,found=>!found.length),[],'long status at '+width);
    }
    await solo.evaluate(text=>{$('#status').textContent=text;},status);
    await solo.setViewportSize({width:1440,height:900});
    const mix=()=>solo.evaluate(()=>JSON.parse(localStorage.getItem('grandline.mix')));
    assert.equal(await solo.getAttribute('#mute','aria-pressed'),'false');
    await solo.click('#mute');
    assert.equal(await solo.getAttribute('#mute','aria-pressed'),'true');
    assert.equal((await mix()).enabled,true);
    await solo.click('#preferences');
    assert.equal(await solo.locator('dialog [data-track]').count(),4);
    assert(await solo.isChecked('#enableAudio'));
    const levels={volume:'40',music:'15',surf:'5',effects:'90'};
    for(const [track,level] of Object.entries(levels))await solo.locator('[data-track='+track+']').fill(level);
    await solo.uncheck('#enableAudio');
    assert.equal(await solo.getAttribute('#mute','aria-pressed'),'false','the header follows the dialog');
    if(shots)for(const [width,height] of SIZES){
      await solo.setViewportSize({width,height});
      await solo.screenshot({path:path.join(shots,'settings-'+width+'x'+height+'.png')});
      if(height>400)continue;
      await solo.locator('[data-track=effects]').scrollIntoViewIfNeeded();
      await solo.screenshot({path:path.join(shots,'settings-end-'+width+'x'+height+'.png')});
    }
    for(const [width,height] of SIZES){
      await solo.setViewportSize({width,height});
      assert(await settled(solo,()=>{const d=document.querySelector('dialog');return d.scrollWidth<=d.clientWidth;},Boolean),'settings fit '+width);
    }
    await solo.setViewportSize({width:1440,height:900});
    await solo.click('#closeDialog');
    assert.equal(await solo.evaluate(()=>location.hash),'#table');
    await solo.reload();
    await solo.waitForSelector('main [data-move]');
    const {enabled,...saved}=await mix();
    assert.equal(enabled,false);
    assert.deepEqual(saved,Object.fromEntries(Object.entries(levels).map(([k,v])=>[k,+v])));
    assert.equal(await solo.getAttribute('#mute','aria-pressed'),'false');
    await solo.goto(url+'#audio');
    assert.equal(await solo.inputValue('[data-track=volume]'),'40','the Audio page shows the same mix');
    console.log('Sound from the table: mute, four sliders, saved, shared with the Audio page. Solo header fits '+SIZES.length+' sizes.');

    // Two players. Every /room poll is counted, and can be held back or slowed.
    const pair=[];
    for(const _ of [1,2]){
      const p=await open();
      const net={polls:[],flying:0,most:0,delay:0,blocked:false};
      await p.route('**/room',async route=>{
        if(route.request().postDataJSON().op!=='poll')return route.continue();
        if(net.blocked)return route.abort();
        net.polls.push(Date.now());net.flying++;net.most=Math.max(net.most,net.flying);
        try{
          const response=await route.fetch(),delay=net.delay;
          if(delay)await new Promise(r=>setTimeout(r,delay));
          await route.fulfill({response});
        }catch{}finally{net.flying--;}
      });
      pair.push({p,net});
    }
    const gaps=async({p,net})=>{
      net.polls.length=0;
      await p.waitForTimeout(3000);
      const g=net.polls.slice(1).map((t,i)=>t-net.polls[i]).sort((a,b)=>a-b);
      return g[Math.floor(g.length/2)];
    };
    const matched=async()=>{
      for(const {p} of pair){await p.goto(url+'#home');await p.goto(url+'?format=extra#lobby');await p.click('#findMatch');}
      await Promise.all(pair.map(({p})=>p.waitForSelector('main .opening,main .table')));
      await pair[0].p.waitForFunction(()=>match?.players);await pair[1].p.waitForFunction(()=>match?.players);
    };
    const kind=x=>x.p.evaluate(()=>match.ask.kind);
    const act=async x=>{
      const reply=x.p.waitForResponse(r=>r.url().endsWith('/room')&&r.request().postDataJSON().op==='move');
      await x.p.locator('main [data-move]').first().click();
      assert((await reply).ok());
      await x.p.waitForFunction(()=>!busy);
    };
    const sides=async()=>{
      await pair[0].p.waitForTimeout(700);
      const waiting=await kind(pair[0])==='waiting'?0:1;
      assert.equal(await kind(pair[waiting]),'waiting');
      assert.notEqual(await kind(pair[1-waiting]),'waiting');
      return [pair[waiting],pair[1-waiting]];
    };

    await pair[0].p.goto(url+'?format=extra#lobby');
    await pair[0].p.click('#findMatch');
    await pair[0].p.waitForSelector('#cancelSearch');
    const lobbyGap=await gaps(pair[0]);
    assert(lobbyGap>=620&&lobbyGap<900,'lobby polls every '+lobbyGap+' ms');
    await pair[0].p.click('#cancelSearch');
    await pair[0].p.waitForSelector('#findMatch');
    await matched();
    let [idle,active]=await sides();
    const [waitGap,ownGap]=await Promise.all([gaps(idle),gaps(active)]);
    assert(waitGap>=240&&waitGap<400,'the waiting side polls every '+waitGap+' ms');
    assert(ownGap>=620&&ownGap<900,'the deciding side polls every '+ownGap+' ms');
    idle.net.delay=900;idle.net.most=0;
    await idle.p.waitForTimeout(3000);
    assert.equal(idle.net.most,1,'a slow reply never overlaps the next poll');
    idle.net.delay=0;
    console.log('Median poll gap: lobby '+lobbyGap+' ms, waiting '+waitGap+' ms, own decision '+ownGap+' ms; one at a time when slow.');

    // Both keep their hands, then the first player ends turns while the other reads the settings.
    while(await kind(active)!=='main'){await act(active);[idle,active]=await sides();}
    const board=()=>idle.p.evaluate(()=>({decision:match.ask.decision,seq:match.view.seq,html:document.querySelector('#game').innerHTML}));
    await idle.p.click('#preferences');
    const before=await board();
    const start=await active.p.evaluate(()=>match.ask.decision);
    let moves=0;
    while(moves<3&&await kind(active)!=='waiting'){await act(active);moves++;}
    const newest=await active.p.evaluate(()=>match.ask.decision);
    assert(newest>start&&moves>1,'several states arrived behind the dialog');
    await idle.p.waitForTimeout(900);
    assert(await idle.p.locator('dialog[open]').count(),'the dialog stays open');
    assert.deepEqual(await board(),before,'nothing moves behind it');
    idle.net.blocked=true;
    await idle.p.click('#closeDialog');
    await idle.p.waitForFunction(d=>match.ask.decision===d,newest,{timeout:1500});
    assert.notEqual((await board()).html,before.html);
    const seen=await idle.p.evaluate(()=>match.events.map(e=>e.seq));
    assert(seen.length&&Math.min(...seen)===before.seq+1,'no event between the two boards is lost');
    idle.net.blocked=false;
    await idle.p.waitForSelector('#notice',{state:'hidden'});
    console.log('Deferred: '+moves+' moves behind a dialog, the newest shown on closing without another poll.');

    // More DON!! against a person: the repeats fly from the stack at Quick speed, as they do in solo.
    [idle,active]=await sides();
    const stacked=()=>active.p.evaluate(()=>match.ask.kind==='main'&&match.view.you.don_active>=3);
    for(let i=0;i<10&&!await stacked();i++){
      if(await kind(active)==='main'){
        const reply=active.p.waitForResponse(r=>r.url().endsWith('/room')&&r.request().postDataJSON().op==='move');
        const asks=await active.p.evaluate(()=>!!(match.untouched||match.ask.choices.some(m=>m.do==='activate_effect'&&!idleGift(m))));
        await active.p.click('main [data-action=end_turn]');
        if(asks)await active.p.click('#question [value=yes]');
        assert((await reply).ok());
        await active.p.waitForFunction(()=>!busy);
      }else await act(active);
      [idle,active]=await sides();
    }
    assert(await stacked(),'a main phase with three active DON!!');
    await active.p.evaluate(()=>{
      const {settle}=motion;
      window.origins=[];
      motion.settle=(positions,previous,origin)=>{
        if(origin)origins.push([!!origin.quick,!!origin.don,origin.box.width>0]);
        return settle(positions,previous,origin);
      };
    });
    const ready=await active.p.evaluate(()=>match.view.you.don_active);
    await active.p.click('#don');
    await active.p.locator('.you .board .leader').click({position:{x:20,y:40}});
    await active.p.waitForSelector('.moreDon');
    await active.p.waitForFunction(()=>!busy);
    await active.p.click('[data-give=all]');
    await active.p.waitForFunction(()=>!busy&&match.view.you.don_active===0);
    assert.equal(await active.p.evaluate(()=>match.view.you.leader.don.length),ready);
    assert.deepEqual(await active.p.evaluate(()=>origins),Array(ready-1).fill([true,true,true]),'every repeat knows where it came from');
    console.log('More DON!! against a person: '+(ready-1)+' repeats from the stack.');

    // Concede, asked at the table by the side that is waiting; Cancel changes nothing.
    // The hands are random: play on until the deciding side has a card with a move of its own.
    [idle,active]=await sides();
    const legal=()=>active.p.locator('.hand .card.legal,.you .board .card.legal').first();
    for(let i=0;i<8&&!await legal().count();i++){await act(active);[idle,active]=await sides();}
    for(const {p} of pair){
      assert.equal((await p.textContent('#concede')).trim(),'Concede');
      assert.deepEqual(await p.evaluate(()=>{
        const s=getComputedStyle(document.querySelector('#concede')),root=getComputedStyle(document.documentElement);
        return ['--gold','--warn'].filter(t=>{const i=document.createElement('i');i.style.color=root.getPropertyValue(t);document.body.append(i);
          const c=getComputedStyle(i).color;i.remove();return [s.color,s.backgroundColor,s.borderColor].includes(c);});
      }),[]);
    }
    await fits(idle.p,'human');
    await idle.p.click('#concede');
    assert.equal(await idle.p.textContent('#questionText'),'Concede this battle? Your opponent will win.');
    await idle.p.click('#question [value=no]');
    assert.equal(await idle.p.evaluate(()=>match.view.result),null);
    // The deciding side has a card with its moves open when the other concedes: the move is refused, then the result shows.
    await legal().click();
    await active.p.waitForSelector('dialog[open] [data-move]');
    await idle.p.click('#concede');
    await idle.p.click('#question [value=yes]');
    await idle.p.waitForSelector('.actions h2:text("Defeat")');
    await active.p.waitForTimeout(900);
    assert(await active.p.locator('dialog[open] [data-move]').count(),'the move in progress is left alone');
    assert.equal(await active.p.evaluate(()=>match.view.result),null);
    await active.p.locator('dialog[open] [data-move]').first().click();
    await active.p.waitForSelector('.actions h2:text("Victory")');
    for(const {p} of pair){
      const result=await p.evaluate(()=>({...match.view.result,seat:match.view.seat}));
      assert.equal(result.reason,'concession');
      assert.equal(result.winner===result.seat,p===active.p);
      assert(await p.isHidden('#concede'),'no Concede once the match is over');
    }
    console.log('Conceded at the table: right winner on both sides, header fits '+SIZES.length+' sizes.');

    // Copy beside each shared address. The Mac app's sharing is stood in for: only its window offers it.
    const mac=await open();
    await mac.context().grantPermissions(['clipboard-read','clipboard-write'],{origin:new URL(url).origin});
    await mac.route('**/catalog',async route=>{
      const response=await route.fetch();
      await route.fulfill({response,json:{...await response.json(),desktop:true}});
    });
    await mac.route('**/desktop/**',route=>route.fulfill({json:{url:'http://sunny-mac.local:4310/#lobby',
      fallback:'http://192.168.1.24:4310/#lobby',away:'http://100.101.102.103:4310/#lobby'}}));
    const shared=async(name,hash)=>{
      await mac.waitForSelector('[data-copy]');
      assert.equal(await mac.locator('[data-copy]').count(),3);
      const texts=await mac.locator('.address').allTextContents();
      assert(texts.every(t=>t.endsWith(hash)),texts.join());
      for(const [i,text] of texts.entries()){
        await mac.locator('[data-copy]').nth(i).click();
        await mac.waitForSelector('#notice:text-is("Copied")');
        assert.equal(await mac.evaluate(()=>navigator.clipboard.readText()),text);
      }
      for(const [width,height] of SIZES){
        await mac.setViewportSize({width,height});
        const misplaced=()=>[...document.querySelectorAll('.addresses>div')].filter(row=>{
          const [text,button]=[...row.children].map(el=>el.getBoundingClientRect()),r=row.getBoundingClientRect();
          return text.right>button.left+.5||button.right>r.right||r.right>innerWidth||r.bottom>document.documentElement.scrollHeight;}).length+Number(document.documentElement.scrollWidth>innerWidth);
        assert.equal(await settled(mac,misplaced,n=>!n),0,name+' rows at '+width);
        if(shots)await mac.locator('.addresses').scrollIntoViewIfNeeded();
        if(shots)await mac.screenshot({path:path.join(shots,name+'-'+width+'x'+height+'.png')});
      }
      await mac.setViewportSize({width:1440,height:900});
    };
    await mac.goto(url+'?format=standard#lobby');
    await mac.click('#findMatch');
    await mac.waitForSelector('#cancelSearch');
    await shared('share-search','?format=standard#lobby');
    // Refused clipboard: the selected text is copied instead; if that fails too the address stays selected.
    await mac.evaluate(()=>{navigator.clipboard.writeText=()=>Promise.reject(new DOMException('Refused','NotAllowedError'));});
    await mac.waitForSelector('#notice',{state:'hidden'});
    await mac.locator('[data-copy]').first().click();
    await mac.waitForSelector('#notice:text-is("Copied")');
    assert.equal(await mac.evaluate(()=>navigator.clipboard.readText()),await mac.locator('.address').first().textContent());
    await mac.evaluate(()=>{document.execCommand=()=>false;});
    await mac.locator('[data-copy]').nth(1).click();
    await mac.waitForSelector('#notice:has-text("is selected")');
    assert.equal(await mac.evaluate(()=>String(getSelection()).trim()),await mac.locator('.address').nth(1).textContent());
    await mac.click('#cancelSearch');
    await mac.waitForSelector('#findMatch');
    await mac.goto(url+'#friends');
    await mac.reload();
    await mac.click('text=Share this table');
    await shared('share-friends','#friends');
    await mac.click('#codesTab');
    await mac.click('#hostRoom');
    await mac.waitForSelector('.invite');
    await shared('share-code','#friends');
    console.log('Copy: three addresses on three screens, with both fallbacks.');
    assert.deepEqual(errors,[]);
    console.log('Table controls passed.');
  }finally{
    await browser?.close();
    server.kill('SIGINT');
  }
}
run().catch(error=>{console.error(error);process.exitCode=1;});
