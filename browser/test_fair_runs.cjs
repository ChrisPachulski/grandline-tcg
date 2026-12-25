// An event match is settled once: every way out of a Draft or Sealed match leads back to it, giving it up is a loss of the run, and a
// table that keeps no save says beforehand that its end is one too. GL_SHOTS_DIR=folder keeps pictures.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const fs=require('node:fs');
const net=require('node:net');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');
const {resized,settled,kept}=require('./settle.cjs');

const shots=process.env.GL_SHOTS_DIR;
const EVENTS={draft:{hash:'#events',name:'Draft',shelf:'drafts',next:'Play next crew'},pool:{hash:'#pool',name:'Sealed',shelf:'pools',next:'Play captain 1'}};
const port=()=>new Promise(resolve=>{const s=net.createServer().listen(0,'127.0.0.1',()=>{const {port}=s.address();s.close(()=>resolve(port));});});

async function open(browser,errors){
  const page=await browser.newPage({viewport:{width:1280,height:800},reducedMotion:'reduce'});
  await kept(page,{moves:'beside'});
  page.setDefaultTimeout(10000);
  page.on('pageerror',e=>errors.push(e.message));
  return page;
}
const shot=async(page,name)=>{if(shots)await page.screenshot({path:path.join(shots,name+'.png')});};
// The page's question: its words, answered.
async function answer(page,yes){
  const box=page.locator('dialog#question[open]');
  await box.waitFor();
  const words=[await box.locator('p').textContent(),await box.locator('.gold').textContent()];
  await box.locator(yes?'[value=yes]':'[value=no]').click();
  await box.waitFor({state:'detached'});
  return words;
}
// The table once the computer has played and the player is asked.
const asked=page=>page.waitForFunction(()=>location.hash==='#table'&&document.body.dataset.screen==='table'&&match&&!busy&&(match.view.result||match.ask.yours));
const position=page=>page.evaluate(()=>JSON.stringify([match.token,{...match.view,game:''},match.ask.choices]));
// A run with its deck built, without opening its packs one by one: the server deals and builds, the page or the captain keeps it.
const prepare=(page,mode)=>page.evaluate(async mode=>{
  const ask=async(op,run,build)=>{
    const res=await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({op,[op]:run,build,profileDevice:harbor.device})});
    const data=await res.json();
    if(!res.ok)throw Error(data.error);
    return data;
  };
  const {formats}=await decks.load();
  let run, state;
  if(mode==='pool'){
    run={edition:'OP-01',rules:formats.pool.rules,seed:14,opened:0,leader:null,chosen:[],level:'fast',results:{}};
    run={...run,...(await ask(mode,run)).run,opened:formats.pool.packs};
    state=await ask(mode,run,true);
    Object.assign(run,state.run,state.suggest);
    Object.assign(run,(await ask(mode,run)).run);
  }else{
    run={edition:'OP-01',rules:formats.draftRules,seed:14,picks:Array(72).fill(0),chosen:[],results:{}};
    state=await ask(mode,run);
    const usable=l=>state.pool.filter(n=>state.playable[l].includes(n));
    run.leader=state.leaders.toSorted((a,b)=>usable(b).length-usable(a).length)[0];
    run.chosen=usable(run.leader).slice(0,30);
  }
  localStorage.setItem('grandline.'+mode+'.OP-01',JSON.stringify(run));
  localStorage.setItem('grandline.'+mode+'.current','OP-01');
},mode);

// The browser keeps the run and the server the match, for as long as it runs.
async function alone(browser,errors){
  const own=String(await port());
  let server;
  const start=async()=>{
    server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port',own]);
    server.stderr.pipe(process.stderr);
    return String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
  };
  const stop=async()=>{server.kill('SIGINT');if(server.exitCode===null&&server.signalCode===null)await once(server,'exit');};
  try{
    const url=await start();
    const page=await open(browser,errors);
    for(const [mode,event] of Object.entries(EVENTS)){
      const results=()=>page.evaluate(mode=>Object.values(JSON.parse(localStorage.getItem('grandline.'+mode+'.OP-01')).results),mode);
      const to=async hash=>{await page.evaluate(hash=>{location.hash=hash;},hash);};
      await page.goto(url+'#home');
      await page.waitForSelector('.destinations');
      await prepare(page,mode);
      await to(event.hash);
      await page.waitForSelector('#startDuel:enabled');
      assert.equal(await page.textContent('#startDuel'),event.next);
      assert.match(await page.textContent('.draftList'),/stays open until it ends or you concede it\. This table keeps no save: if its server stops meanwhile, the match counts as a loss\./);
      await settled(page);
      await shot(page,mode+'-before');
      await page.click('#startDuel');
      await asked(page);
      for(let i=0;i<3;i++){await page.click('main [data-move]');await asked(page);}
      const before=await position(page);
      assert(await page.evaluate(()=>match.binding&&!match.view.result&&!!match.view.turn));

      // The helm to the menu, and back.
      await page.click('header .brand');
      await page.click('.continue');
      await asked(page);
      assert.equal(await position(page),before,mode+': the menu resumes it');

      // New match: the setup offers no replacing, and the start leads back.
      await page.click('#new');
      await page.waitForSelector('#startDuel');
      assert.match(await page.textContent('#startDuel'),/^Set sail/);
      await page.click('#startDuel');
      await page.waitForSelector('#question');
      await settled(page);
      await shot(page,mode+'-new-match');
      assert.deepEqual(await answer(page,false),['Your '+event.name+' match is still open. It counts for your run, so finish it or concede it before you start another.','Resume match']);
      assert.equal(await page.evaluate(()=>location.hash),'#play');
      await page.click('#startDuel');
      await answer(page,true);
      await asked(page);
      assert.equal(await position(page),before,mode+': New match resumes it');

      // The run's own page, also after a reload: one gold button, and it goes back to the match.
      await to(event.hash);
      for(const size of [[1280,800],[844,390],[390,844]]){
        await page.waitForSelector('[data-resume]');
        await resized(page,...size);
        assert.equal(await page.locator('#startDuel').count(),0);
        assert.equal(await page.locator('.setSail:visible,.gold:visible').count(),1,mode+' '+size);
        const button=await page.locator('[data-resume]').boundingBox();
        assert(button.x>=0&&button.x+button.width<=size[0]&&button.y+button.height<=size[1],mode+' '+size+' '+JSON.stringify(button));
        await shot(page,mode+'-open-'+size.join('x'));
        await page.reload();
      }
      await resized(page,1280,800);
      await page.click('[data-resume]');
      await asked(page);
      assert.equal(await position(page),before,mode+': its own page resumes it');
      const refusal=await page.evaluate(async()=>{
        const res=await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({op:'new',mode:'bot',token:match.token,decision:match.ask.decision})});
        return [res.status,(await res.json()).error];
      });
      assert.equal(refusal[0],400);
      assert.match(refusal[1],/finished or conceded/);
      assert.deepEqual(await results(),[],mode+': nothing so far was a result');

      // Conceding says what it costs, and costs it.
      await page.click('#concede');
      await page.waitForSelector('#question');
      await shot(page,mode+'-concede');
      assert.deepEqual(await answer(page,true),['Concede this match? The computer will win. It counts as a loss for your run.','Concede']);
      await page.waitForSelector('.actions h2:text-is("Defeat")');
      assert.deepEqual(await results(),[false]);
      await to(event.hash);
      await page.waitForSelector('#startDuel:enabled');
      await page.click('#startDuel');
      await asked(page);
      await page.click('main [data-move]');
      await asked(page);

      // The server stops, and with it the match: the loss the run's page spoke of, said once.
      await stop();
      await start();
      const gone='The server stopped during your '+event.name+' match and kept no save of it, so it counts as a loss.';
      if(mode==='draft'){
        await page.goto(url+event.hash);
        await page.reload();
        await page.click('[data-resume]');
        await page.waitForSelector('#notice:not([hidden]) #reload');
        await shot(page,mode+'-server-stopped');
        assert.equal(await page.textContent('#notice'),gone+' Open current table');
      }else{
        await page.goto(url+'#play');
        await page.reload();
        await page.click('#startDuel');
        assert.deepEqual(await answer(page,true),[gone,'Continue']);
        await asked(page);
        assert.equal(await page.evaluate(()=>match.settings.mode),'bot','the match asked for begins');
      }
      assert.deepEqual(await results(),[false,false]);
      await page.goto(url+'#history');
      await page.waitForSelector('.record');
      assert.equal(await page.locator('.record').filter({hasText:event.name}).count(),2);
      await page.goto(url+event.hash);
      await page.waitForSelector('[data-next]');
      assert.match(await page.textContent('#eventBody'),/0 wins · 2 losses/);
    }
    await page.close();
  }finally{await stop();}
}

// The Mac keeps the run and the match: closing the app is no way out, and neither is Captain sync.
async function onTheMac(browser,errors){
  const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-fair-'));
  let server;
  const start=async()=>{
    server=spawn('python3',['-Bu',path.join(__dirname,'desktop.py')],{env:{...process.env,HOME:home,GRANDLINE_CARDS:path.join(__dirname,'../assets/cards'),GRANDLINE_PORT:String(await port())}});
    server.stderr.pipe(process.stderr);
    return 'http://127.0.0.1:'+String((await once(server.stdout,'data'))[0]).trim()+'/';
  };
  const stop=async()=>{server.stdin.end();if(server.exitCode===null&&server.signalCode===null)await once(server,'exit');};
  try{
    for(const [mode,event] of Object.entries(EVENTS)){
      let url=await start(), page=await open(browser,errors);
      const results=()=>page.evaluate(async shelf=>{await harbor.refresh();return Object.values(harbor.profile[shelf]['OP-01'].results);},event.shelf);
      await page.goto(url+'#home');
      await page.waitForSelector('.destinations');
      if(mode==='pool')await prepare(page,mode);
      else{
        // A captain drafts one card at a time.
        await page.evaluate(async()=>{
          const {formats}=await decks.load();
          let run={edition:'OP-01',rules:formats.draftRules,seed:14,picks:[],chosen:[],results:{}};
          const send=async()=>{
            const res=await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({op:'draft',draft:run,profileDevice:harbor.device})});
            const data=await res.json();
            if(!res.ok)throw Error(data.error);
            run=data.run;
            return data;
          };
          await send();
          let state;
          for(let i=0;i<72;i++){run.picks.push(0);state=await send();}
          const usable=l=>state.pool.filter(n=>state.playable[l].includes(n));
          run.leader=state.leaders.toSorted((a,b)=>usable(b).length-usable(a).length)[0];
          run.chosen=usable(run.leader).slice(0,30);
          await send();
          localStorage.setItem('grandline.draft.current','OP-01');
        });
      }
      await page.goto(url+event.hash);
      await page.reload();
      await page.waitForSelector('#startDuel:enabled');
      assert.match(await page.textContent('.draftList'),/stays open until it ends or you concede it\./);
      assert.doesNotMatch(await page.textContent('.draftList'),/keeps no save/);
      await page.click('#startDuel');
      await asked(page);
      for(let i=0;i<3;i++){await page.click('main [data-move]');await asked(page);}
      const before=await position(page);

      await page.close();
      await stop();
      url=await start();page=await open(browser,errors);
      await page.goto(url+'#home');
      await page.click('.continue');
      await asked(page);
      assert.equal(await position(page),before,mode+': the app closed and opened again');
      assert.deepEqual(await results(),[]);
      // A page that has not opened the table yet knows it from the captain, and never offers to replace it.
      await page.goto(url+'#play');
      await page.reload();
      await page.click('#startDuel');
      assert.match((await answer(page,true))[0],/still open\. It counts for your run/);
      await asked(page);
      assert.equal(await position(page),before,mode+': New match after a restart');

      await page.evaluate(mode=>{localStorage.setItem('grandline.'+mode+'.current','OP-01');location.hash=mode==='pool'?'pool':'events';},mode);
      await page.waitForSelector('[data-resume]');
      await page.goto(url+'#profile');
      await page.click('#hostSync');
      await page.click('details summary');
      assert.equal(await page.textContent('#endSolo'),'Concede solo game');
      // Conceding reloads the page: the mark goes with the old page, and the results are read from the new one.
      await page.evaluate(()=>{window.conceding=true;});
      await page.click('#endSolo');
      assert.deepEqual(await answer(page,true),['Concede the synced solo match for every linked device? It counts as a loss.','Concede']);
      await page.waitForFunction(()=>{try{return !window.conceding&&harbor.profile&&!harbor.solo;}catch{return false;}});
      assert.deepEqual(await results(),[false],mode+': thrown away is given up');
      await page.close();
      await stop();
    }
  }finally{
    await stop().catch(()=>{});
    fs.rmSync(home,{recursive:true,force:true});
  }
}

(async()=>{
  const browser=await chromium.launch({args:require('./settle.cjs').GPU}), errors=[];
  try{
    await alone(browser,errors);
    console.log('An event match on a browser-only table: resumed from everywhere, conceded as a loss, and lost with its server.');
    await onTheMac(browser,errors);
    assert.deepEqual(errors,[]);
    console.log('An event match on the Mac: resumed after a restart, and conceded from Captain sync.');
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
