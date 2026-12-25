const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const path=require('node:path');
const assert=require('node:assert/strict');
const {kept}=require('./settle.cjs');

async function run(){
  const server=spawn('python3',['-B',path.join(__dirname,'gui.py'),'--port','0']);
  server.stderr.pipe(process.stderr);
  let browser;
  try {
    const [ready]=await once(server.stdout,'data');
    const url=String(ready).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const players=[],states=[],errors=[];
    const privateMatch=process.argv.includes('--friends');
    async function snap(page,file){
      if(!process.env.GRANDLINE_CAPTURE)return;
      await page.waitForTimeout(170);
      await page.screenshot({path:path.join(__dirname,'../docs/new-'+file+'.jpg'),quality:94});
    }
    for(const [i,n] of ['Mira','Kai'].entries()){
      const p=await browser.newPage({viewport:{width:844,height:390},reducedMotion:'reduce',hasTouch:true});
      // These answers are pressed in the list, so it stands beside the table.
      await kept(p,{moves:'beside'});
      players.push(p);
      p.setDefaultTimeout(8000);
      p.on('pageerror',e=>errors.push(e.message));
      p.on('response',async res=>{
        if(res.url()!==url+'room')return;
        const data=await res.json().catch(()=>null);
        if(data?.state)states[i]=data.state;
      });
      await p.goto(url+'#profile');
      await p.fill('#nickname',n);
      await p.click('#rename button');
      await p.click('a[href="#lobby"]');
      await p.waitForSelector('#findMatch');
      assert.equal(await p.locator('#roomCode').count(),0);
      if(privateMatch){
        await p.click('#friendChallenge');
        await p.click('#codesTab');
        await p.selectOption('#roomDeck',i?'ST-02':'ST-01');
      }else if(i){
        await p.click('[data-side=you]');
        await p.click('[data-pick="ST-02"]');
      }
    }
    const [host,guest]=players;
    if(privateMatch){
      await host.selectOption('#roomFirst','host');
      await snap(host,'lobby');
      await host.click('#hostRoom');
      const code=await host.textContent('.invite strong');
      await snap(host,'waiting');
      await guest.fill('#roomCode',code);
      await guest.click('#joinRoom');
      await host.waitForSelector('#beginRoom:enabled');
      await snap(host,'seats');
      await host.click('#beginRoom');
      await host.waitForSelector('.fan');
      await guest.waitForSelector('.waiting');
      await guest.reload();
      await guest.waitForSelector('.waiting');
      console.log('Both seats joined. Guest resumed after reload.');
    }else{
      await snap(host,'friendly');
      await host.click('#findMatch');
      await host.click('#cancelSearch');
      await host.waitForSelector('#findMatch');
      assert.equal((await (await host.request.get(url+'health')).json()).rooms,0);
      await host.click('#findMatch');
      await host.waitForSelector('#cancelSearch');
      await host.reload();
      await host.waitForSelector('#cancelSearch');
      await snap(host,'queue');
      await guest.waitForSelector('.guestSeat .occupied');
      await snap(guest,'discovered');
      await guest.click('#findMatch');
      await Promise.all(players.map(p=>p.waitForURL('**/#duel')));
      await guest.reload();
      await Promise.all(players.map(p=>p.waitForSelector('main .opening, main [data-move]')));
      console.log('Both players matched. Guest resumed after reload.');
    }
    let count=0;
    while(count<260){
      const i=states.findIndex(s=>s?.ask.yours && s.ask.decision===count);
      if(i<0){
        if(states.some(s=>s?.view.result))break;
        await Promise.race(players.map(p=>p.waitForSelector('main [data-move="0"]')));
        await host.waitForTimeout(60);
        continue;
      }
      const state=states[i];
      assert.equal(state.view.seat,i+1);
      assert.equal(state.view.opponent.hand,null);
      assert.equal(state.settings.seed,undefined);
      assert.equal(state.settings.opponent,undefined);
      const p=players[i];
      await p.waitForSelector('main [data-move="0"]');
      if(count===6)await snap(p,'duel');
      const [res]=await Promise.all([p.waitForResponse(r=>r.url()===url+'room'&&r.request().postDataJSON().op==='move'),p.click('main [data-move="0"]')]);
      assert(res.ok(),await res.text());
      const next=(await res.json()).state;
      assert.equal(next.ask.decision,++count);
      if(next.view.result)break;
      if(!next.ask.yours){
        await players[1-i].waitForSelector('main [data-move="0"]');
      }
    }
    await Promise.all(players.map(p=>p.waitForSelector('.finish')));
    const outcomes=states.map((s,i)=>s.view.result.winner===i+1);
    if(privateMatch){
      const previous=states[0].token;
      for(const p of players)await p.click('.roomReturn');
      await host.click('#rematchFriend');
      await guest.waitForSelector('#rematchFriend:enabled');
      await guest.click('#rematchFriend');
      await Promise.all(players.map(p=>p.waitForSelector('main .opening, main [data-move]')));
      assert.notEqual(states[0].token,previous);
      assert.equal(states[0].token,states[1].token);
      console.log('Both players accepted a rematch with a fresh game token.');
    }
    for(const [i,p] of players.entries()){
      const won=outcomes[i];
      if(!privateMatch)assert.equal(await p.textContent('.finish h2'),won?'Victory':'Defeat');
      await p.goto(url+'#profile');
      await p.waitForSelector('.rankBar');
      assert.equal(await p.textContent('.rankBar span'),won?'150 XP':'100 XP');
      await p.reload();
      assert.equal(await p.textContent('.rankBar span'),won?'150 XP':'100 XP');
      if(won)await snap(p,'earned');
    }
    assert.deepEqual(errors,[]);
    console.log(count,'moves, same result and correct XP from both perspectives.');
  }finally{await browser?.close();server.kill('SIGINT');}
}
run().catch(e=>{console.error(e);process.exitCode=1});
