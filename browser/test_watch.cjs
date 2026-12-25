// A finished match watched again from the result and from Match history, and a problem report that opens again.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const fs=require('node:fs');
const assert=require('node:assert/strict');
const path=require('node:path');
const zlib=require('node:zlib');
const {resized,settled}=require('./settle.cjs');

// Plays a solo match through the server from the page: moves by a fixed rule, at most `most` steps. Returns what the page was sent.
const play=(page,settings,most=2000)=>page.evaluate(async([settings,most])=>{
  const call=async body=>{
    const response=await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const data=await response.json();
    if(!response.ok)throw Error(data.error);
    return data;
  };
  let now=await call({op:'state'}), draw=7;
  now=await call({op:'new',token:now.token,decision:now.ask.decision,deck:'ST-01',opponent:'ST-02',first:'you',level:'fast',mode:'bot',style:'pressure',seed:5,...settings});
  const seen=[now];
  while(!now.view.result&&seen.length<=most){
    const at={token:now.token,decision:now.ask.decision}, offered=now.ask.choices||[], moves=offered.filter(c=>c.do!=='end_turn');
    draw=draw*16807%2147483647;
    now=await call(now.ask.kind==='waiting'?{op:'advance',...at}:{op:'move',choice:(moves.length?moves:offered)[draw%(moves.length||offered.length)].n,...at});
    seen.push(now);
  }
  return seen.map(({view,history,token})=>({view,history,token}));
},[settings,most]);
const bare=view=>({...view,game:null});

(async()=>{
  const server=spawn('python3',['-B',path.join(__dirname,'gui.py'),'--port','0']);
  server.stderr.pipe(process.stderr);
  let browser;
  try{
    const [ready]=await once(server.stdout,'data');
    const url=String(ready).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const page=await browser.newPage({viewport:{width:1512,height:982},reducedMotion:'reduce'});
    page.setDefaultTimeout(15000);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.stack));
    const open=async hash=>{await page.goto(url+'#home');await page.goto(url+hash);};
    const jump=n=>page.evaluate(n=>{const slide=$('#watchSlide');slide.value=String(n);slide.dispatchEvent(new Event('change',{bubbles:true}));},n);
    const shown=()=>page.evaluate(()=>({view:match.view,log:match.history,step:$('#watchStep').textContent,line:$('#watchLine').textContent,turn:$('#watchTurn').selectedOptions[0].textContent}));
    const tape=act=>page.click('[data-tape='+act+']');

    await open('#home');
    await page.waitForSelector('.destinations');
    const seen=await play(page), last=seen.length-1, {token,view:{result}}=seen[last];
    assert(last>40);

    // From the result: every step is the view and the log of the match, whichever way it is reached.
    await open('#table');
    await page.click('.spoils [data-watch="'+token+'"]');
    await page.waitForSelector('.watch');
    assert.equal(await page.title(),'Grandline · Replay');
    const same=async n=>{
      const {view,log,step}=await shown();
      assert.deepEqual(bare(view),bare(seen[n].view),'step '+n);
      assert.deepEqual(log.slice(-150),seen[n].history,'the battle log at step '+n);
      assert.equal(step,(n+1)+' / '+seen.length);
      return JSON.stringify([view,log]);
    };
    await same(0);
    const going=[];
    for(let n=1;n<=6;n++){await tape('forward');going[n]=await same(n);}
    for(let n=5;n>=1;n--){await tape('back');assert.equal(await same(n),going[n],'back lands on the same step');}
    await jump(last);
    await same(last);
    assert.match((await shown()).line,result.winner===1?/^Victory/:/^Defeat/);
    assert(await page.isDisabled('[data-tape=forward]')&&await page.isDisabled('[data-tape=turnOn]'));
    // The start of the turn, then of the ones before, and forward again; the list goes to any of them.
    const starts=seen.flatMap(({view},n)=>!n||view.turn!==seen[n-1].view.turn?[n]:[]);
    await tape('turnBack');await same(starts.at(-1));
    await tape('turnBack');await same(starts.at(-2));
    await tape('turnOn');await same(starts.at(-1));
    await page.selectOption('#watchTurn',String(starts[3]));await same(starts[3]);
    assert.match((await shown()).turn,/^Turn 3 · You$/);
    await page.focus('[data-tape=forward]');
    await page.keyboard.press('ArrowRight');await same(starts[3]+1);
    await page.keyboard.press('ArrowLeft');await same(starts[3]);
    assert.equal(await page.evaluate(()=>document.activeElement.dataset.tape),'forward','the controls keep the focus while the table is drawn');
    // A held key steps once, Space plays and pauses from anywhere, and the table's own keys do nothing here.
    await page.keyboard.down('ArrowRight');
    await page.keyboard.down('ArrowRight');
    await page.keyboard.up('ArrowRight');
    await same(starts[3]+1);
    await page.keyboard.press('ArrowLeft');
    await page.evaluate(()=>/** @type {HTMLElement} */(document.activeElement).blur());
    for(const key of ['1','e','m','Enter','ArrowUp'])await page.keyboard.press(key);
    await same(starts[3]);
    assert.equal(await page.locator('dialog[open]').count(),0);
    await page.keyboard.press(' ');
    assert.equal(await page.getAttribute('[data-tape=play]','title'),'Pause');
    await page.keyboard.press(' ');
    assert.equal(await page.getAttribute('[data-tape=play]','title'),'Play');
    await jump(starts[3]);
    // Nothing on a recorded table can be played, and no request reaches the match.
    assert.equal(await page.locator('main [data-move],main [data-choose],main .legal').count(),0);
    // The computer's hand is shown on request, under a label, as many cards as the table counts.
    assert.equal(await page.locator('.rivalHand:visible').count(),0);
    await tape('hand');
    assert.equal(await page.textContent('.rivalHand small'),'Rin’s hand · hidden in the match');
    assert.equal(await page.locator('.rivalHand [data-face]').count(),seen[starts[3]].view.opponent.hand_count);
    assert.equal(await page.evaluate(()=>match.view.opponent.hand),null,'the table itself stays as it was seen');
    // Every size and both views hold all the controls inside the window, with the hand out and put away.
    for(const view of ['night','flat'])for(const [width,height] of [[1512,982],[1280,800],[390,844],[844,390],[667,375]]){
      await page.evaluate(view=>applyPrefs({view}),view);
      await resized(page,width,height);
      for(const step of [0,starts[3]])for(const hand of [true,false]){
        await jump(step);
        if((await page.getAttribute('[data-tape=hand]','aria-pressed')==='true')!==hand)await tape('hand');
        await settled(page);
        const out=await page.evaluate(()=>[...document.querySelectorAll('.watch :is(button,input,select,p)')].filter(n=>{
          const r=n.getBoundingClientRect(), box=(n.closest('.dock,aside,.opening')).getBoundingClientRect();
          return r.width && (r.right>innerWidth+.5 || r.bottom>innerHeight+.5 || r.top<box.top-1 || r.left<box.left-.5);
        }).map(n=>n.id||n.dataset.tape||n.tagName));
        assert.deepEqual(out,[],[view,width,height,'step',step,hand?'with the hand':''].join(' '));
      }
    }
    await page.evaluate(()=>applyPrefs({}));
    await resized(page,1512,982);
    // Played, with motion: the steps follow each other to the end, and a press of the button stops them.
    await page.emulateMedia({reducedMotion:'no-preference'});
    await jump(last-3);
    await tape('speed');
    await tape('play');
    await page.waitForFunction(()=>$('.turnBanner')&&$('[data-tape=play]').title==='Play',null,{timeout:20000,polling:50});
    await same(last);
    await jump(3);
    await tape('play');
    await page.waitForFunction(()=>Number($('#watchStep').textContent.split(' ')[0])>=6,null,{timeout:20000});
    await tape('play');
    const {step}=await shown();
    await page.waitForTimeout(1200);
    assert.equal((await shown()).step,step,'paused');
    await page.emulateMedia({reducedMotion:'reduce'});
    // Leaving puts the table's own match back.
    await tape('close');
    await page.waitForSelector('.spoils [data-watch]');
    assert.equal(await page.evaluate(()=>location.hash+match.token+!!match.replay),'#table'+token+'false');

    // From Match history, after the server's own table went on to another match.
    await play(page,{seed:6},12);
    await open('#history');
    await page.click('.record [data-watch="'+token+'"]');
    await page.waitForSelector('.watch');
    await jump(20);await same(20);
    const kept=()=>page.evaluate(()=>JSON.parse(localStorage.getItem('grandline.replays')));
    const size=JSON.stringify(await kept()).length;
    assert(size<4096,'a recording is '+size+' characters');
    // A recording from another version is watched like any other, as long as it comes out as it did.
    const change=made=>page.evaluate(([token,made])=>{
      const all=JSON.parse(localStorage.getItem('grandline.replays'));
      all[token]={...all[token],...made};
      localStorage.setItem('grandline.replays',JSON.stringify(all));
    },[token,made]);
    const {record,rules}=(await kept())[token];
    const older=changes=>zlib.deflateSync(JSON.stringify({...JSON.parse(zlib.inflateSync(Buffer.from(record,'base64'))),rules:'0'.repeat(64),...changes})).toString('base64');
    await change({rules:'0'.repeat(64),record:older({})});
    await open('#history');
    await page.click('.record [data-watch="'+token+'"]');
    await page.waitForSelector('.watch');
    await jump(20);await same(20);
    // One that comes out differently is never shown: the page says why.
    await change({record:older({outcome:'0'.repeat(64)})});
    await open('#history');
    await page.click('.record [data-watch="'+token+'"]');
    await page.waitForSelector('#game .quiet a');
    assert.match(await page.textContent('#game'),/recorded with older rules/);
    assert.equal(await page.locator('.watch,.mat').count(),0);
    // One that does not say how it ended is not offered, and only the setup can be played again. A changed recording is refused.
    await change({lasting:undefined,record:older({outcome:undefined})});
    await open('#history');
    await page.waitForSelector('.record');
    await page.click('[data-revisit="'+token+'"]');
    await page.waitForSelector('#replayMatch');
    assert.match(await page.textContent('#modal'),/recorded with older rules/);
    assert.equal(await page.locator('#modal [data-watch]').count(),0);
    await page.keyboard.press('Escape');
    await change({rules,record:'broken'});
    await open('#history');
    await page.click('.record [data-watch="'+token+'"]');
    await page.waitForSelector('#game .quiet a');
    assert.match(await page.textContent('#game'),/This is not a recorded match/);
    await change({record});

    // A report. While the match goes on a browser's file holds what the page showed and not the match itself.
    const report=async text=>{
      await page.click('#preferences');
      await page.click('dialog [data-report]');
      await page.fill('#reportText',text);
      const form=await page.textContent('.report');
      assert.match(form,/Nothing is sent anywhere/);
      const down=page.waitForEvent('download');
      await page.click('.report .gold');
      const file=await down;
      await page.waitForSelector('.savedAt');
      assert.equal(await page.textContent('.savedAt'),file.suggestedFilename());
      await page.click('#reportDone');
      const place=await file.path(), body=fs.readFileSync(place,'utf8');
      return {place,body,data:JSON.parse(body)};
    };
    await open('#table');
    await page.waitForSelector('.mat');
    const live=await report('It did not ask me.');
    assert.deepEqual([live.data.match,live.data.text,live.data.window.width,live.data.window.view],[null,'It did not ask me.',1512,'night']);
    assert.equal(live.data.view.opponent.hand,null);
    assert(!/seed|profile|device|token/i.test(live.body.replace(live.data.text,'')),'nothing of the match setup or the account');
    // A match between two people goes in as its own seat saw it, without the other captain's name.
    await page.evaluate(()=>{
      const names=['Zed','A.B'];
      match={...match,players:names.map(name=>({name,face:'ST01-001',leader:'ST01-001',online:true})),history:['Turn 2 · A.B’s turn','A.B plays Karoo.','You draw a card.']};
    });
    const between=await report('Two people.');
    assert.equal(between.data.match,null);
    assert.deepEqual(between.data.log,['Turn 2 · Opponent’s turn','Opponent plays Karoo.','You draw a card.']);
    assert(!between.body.includes('Zed'));
    // From a step of a replay it holds the match, and opens again on that step.
    await open('#history');
    await page.click('.record [data-watch="'+token+'"]');
    await page.waitForSelector('.watch');
    await jump(17);
    const {place,data}=await report('Here.');
    assert.equal(data.match,record);
    assert.equal(data.step,17);
    const choose=async file=>{
      await open('#history');
      const chooser=page.waitForEvent('filechooser');
      await page.click('[data-open-report]');
      await (await chooser).setFiles(file);
      await page.waitForSelector('dialog[open] #title');
    };
    await choose(place);
    assert.equal(await page.textContent('.told'),'Here.');
    await page.click('#watchReport');
    await page.waitForSelector('.watch');
    await same(17);
    await choose({name:'x.json',mimeType:'application/json',buffer:Buffer.from('{"format":"grandline-report","text":"<img src=x onerror=window.hit=1>","log":["<b>x</b>",3]}')});
    assert.equal(await page.textContent('.told'),'<img src=x onerror=window.hit=1>');
    assert.equal(await page.locator('.report img,.report li b,#watchReport').count(),0);
    await choose({name:'x.json',mimeType:'application/json',buffer:Buffer.from('[]')});
    assert.match(await page.textContent('#modal'),/not a Grandline problem report/);
    assert.deepEqual(errors,[]);
    console.log(seen.length+' steps watched forward, back and by turn on both views; '+size+' characters kept; a report opens on its step.');
  }finally{
    await browser?.close();
    server.kill('SIGINT');
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
