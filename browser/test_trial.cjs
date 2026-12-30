// The early test as strangers get it, through a real --trial host on this machine: straight into a match against the computer, a name
// instead of an account, two players who find each other and play to the end, and a problem report that arrives with the match.
// GL_SHOTS_DIR=folder keeps pictures.
const {chromium}=require('playwright');
const {spawn,execFileSync}=require('node:child_process');
const {once}=require('node:events');
const fs=require('node:fs');
const http=require('node:http');
const net=require('node:net');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');

const shots=process.env.GL_SHOTS_DIR, authority='grandline.example.invalid', site='https://'+authority;
const host=path.join(__dirname,'host.py');
const free=()=>new Promise(resolve=>{const s=net.createServer().listen(0,'127.0.0.1',()=>{const {port}=s.address();s.close(()=>resolve(port));});});

async function run(){
  const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-trial-')), state=path.join(home,'state'), port=await free();
  const server=spawn('python3',['-Bu',host,'run','--state',state,'--port',String(port),'--origin',site,'--trial'],{env:{...process.env,HOME:home}});
  server.stderr.pipe(process.stderr);
  let browser;
  const errors=[], refused=[];
  try{
    await once(server.stdout,'data');
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const forward=(request,from)=>new Promise((resolve,reject)=>{
      const url=new URL(request.url());
      const out=http.request({host:'127.0.0.1',port,path:url.pathname+url.search,method:request.method(),
        headers:{'Content-Type':'application/json',Host:authority,Origin:site,'X-Forwarded-For':from}},reply=>{
        const parts=[];
        reply.on('data',part=>parts.push(part));
        reply.on('end',()=>resolve({status:reply.statusCode,contentType:reply.headers['content-type'],body:Buffer.concat(parts)}));
      });
      out.on('error',reject);
      out.end(request.postData()||undefined);
    });
    const visitor=async(from,size={width:1440,height:900})=>{
      const context=await browser.newContext({viewport:size,reducedMotion:'reduce'});
      await context.addInitScript(()=>{try{if(!localStorage.getItem('grandline.preferences'))localStorage.setItem('grandline.preferences',JSON.stringify({motion:'off'}));}catch{}});
      await context.route('**/*',async route=>{
        const answer=await forward(route.request(),from).catch(()=>null);
        if(answer?.status>=400)refused.push(route.request().url()+' '+(route.request().postData()||'').slice(0,90)+' '+answer.body);
        await (answer?route.fulfill(answer):route.abort()).catch(()=>{});
      });
      const page=await context.newPage();
      page.setDefaultTimeout(15000);
      page.on('pageerror',e=>errors.push(e.message));
      await page.goto(site+'/');
      await page.waitForSelector('.trialMenu');
      return page;
    };
    const picture=async(page,name,sizes=[[390,844],[844,390],[1440,900]])=>{
      for(const [width,height] of sizes){
        await page.setViewportSize({width,height});
        await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
        if(shots)await page.screenshot({path:path.join(shots,'trial-'+name+'-'+width+'.png')});
      }
    };
    // One decision by whoever has it: an attack or a card first, so the match ends.
    const act=page=>page.evaluate(async()=>{
      if(!match||busy||match.view.result||!match.ask.choices?.length)return !!match?.view.result;
      const c=match.ask.choices, pick=c.find(x=>x.do==='attack')||c.find(x=>x.do==='play')||c[0];
      await update({op:'move',choice:pick.n});
      return !!match.view.result;
    });
    const report=async(page,words)=>{
      await page.click('#problem');
      await page.fill('#reportText',words);
      await page.click('.report .gold');
      await page.waitForFunction(()=>/Sent/.test($('#title')?.textContent));
      await page.click('#reportDone');
    };

    const first=await visitor('192.0.2.1');
    await picture(first,'home');
    const standing=page=>page.evaluate(()=>[document.querySelector('.crossingNow h2').textContent,...[...document.querySelectorAll('.crossingNow li')].map(li=>li.innerText.replace(/\s+/g,' ').trim()),document.querySelector('.sailActions [data-solo]')?.innerText.replace(/\s+/g,' ').trim()]);
    assert.deepEqual(await standing(first),['Deckhand rivals','Rin Next','Mako Hunter','Nori Guardian','Play your first match Against Rin · No sign-up']);
    for(const closed of ['arenas','cup','health']){
      await first.evaluate(hash=>{location.hash=hash;},closed);
      await first.waitForFunction(()=>location.hash==='#home');
      await first.waitForSelector('.trialMenu');
    }
    await first.click('#trialRules');
    await first.waitForSelector('.guideTabs');
    assert.equal(await first.locator('.guideTabs button').count(),5);
    await first.click('#closeDialog');
    await first.click('[data-solo]');
    await first.waitForSelector('#startDuel');
    assert.deepEqual(await first.locator('#pickList [data-pick]').evaluateAll(all=>all.slice(0,6).map(b=>b.getAttribute('data-pick'))),['ST-01','ST-02','ST-03','ST-04','ST-06','ST-07']);
    assert(await first.locator('#pickList [data-pick]').count()>100,'every ready deck can be played');
    await picture(first,'setup');
    for(const [width,height] of [[320,640],[390,844],[844,390],[1440,900]]){
      await first.setViewportSize({width,height});
      await first.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
      assert.deepEqual(await first.evaluate(()=>[...document.querySelectorAll('#playFoot fieldset span')].filter(s=>{
        const own=s.getBoundingClientRect(), text=document.createRange();text.selectNodeContents(s);
        const {left,right}=text.getBoundingClientRect();
        return left<own.left||right>own.right||own.right>innerWidth;
      }).map(s=>s.textContent)),[],'a choice is cut off at '+width);
    }
    // The early test has one level below Rookie, already chosen for a newcomer.
    await first.click('#rivalButton');
    assert.deepEqual(await first.locator('.rivalLevels button').allInnerTexts(),['Deckhand','Sailor','Mate','Veteran','Captain']);
    assert.equal(await first.getAttribute('[data-skill=deckhand]','aria-pressed'),'true');
    await picture(first,'rivals');
    await first.click('#closeDialog');
    await first.click('#startDuel');
    await first.waitForFunction(()=>location.hash==='#table'&&match?.view&&!busy);
    await picture(first,'table');
    // The first turn: Luffy may give a rested DON!!, and there is none yet. His ability stays in the list, says so and is not lit up.
    await act(first);
    await first.waitForFunction(()=>match.ask.kind==='main'&&!busy);
    assert.deepEqual(await first.evaluate(()=>{
      const m=match.ask.choices.find(c=>c.do==='activate_effect'), leader=document.querySelector('.side.you .board .leader');
      return [m.number,match.view.you.don_rested,leader.classList.contains('legal'),document.querySelector('main [data-move="'+m.n+'"] .noHelp')?.textContent];
    }),['ST01-001',0,false,'No rested DON!! to give yet']);
    // A newcomer meets Rin at the easiest level, and the first turn says what to do in words that fit the hand.
    assert.deepEqual(await first.evaluate(()=>[match.settings.style,match.settings.level]),['pressure','deckhand']);
    const said=await first.evaluate(()=>{
      const crew=match.ask.choices.filter(m=>m.do==='play_card'&&m.category==='character').sort((a,b)=>b.cost-a.cost)[0];
      return [firstTurn(match.ask),crew?'No attacks on the first turn. Drag '+info(lookup(crew.card)).name+' onto the sea. It costs '+crew.cost+' DON!!.':'No good play yet. End your turn: more DON!! comes next time.'];
    });
    assert.equal(said[0],said[1]);
    // After a win the next rival, after a loss the same one; three matches in, the hints stop.
    assert.deepEqual(await first.evaluate(()=>{
      const {results}=harbor.profile, kept=[...results], win=(style,level)=>results.push({mode:'bot',style,level,seat:1,result:{winner:1,draw:false}});
      const next=()=>/data-ahead>(.*?)</.exec(trial.onward(true))?.[1], seen=[/>(Play .*?)</.exec(trial.onward(false))[1]];
      win('pressure','deckhand');seen.push(next());win('control','deckhand');seen.push(next());win('guard','deckhand');
      localStorage.setItem('grandline.trial.practiced','{"play":3,"attack":3,"don":3}');seen.push(next(),trial.tip(match.ask));localStorage.removeItem('grandline.trial.practiced');
      win('pressure','fast');seen.push([...rivals.wins('pressure')].sort().join());
      for(const level of ['sailor','mate','fast','full'])for(const style of ['pressure','control','guard'])win(style,level);
      seen.push(/>(Play .*?)</.exec(trial.onward(true))[1]);
      results.splice(0,results.length,...kept);
      return seen;
    }),['Play Rin again','Play Mako','Play Nori','Play Rin','','deckhand,fast,mate,sailor','Play Rin again']);
    // Under attack: what is at stake and the cheapest answer, until the player has countered and blocked alone.
    assert.deepEqual(await first.evaluate(()=>{
      const kept=match, own=match.view.you.leader, foe=match.view.opponent.leader, hand=match.view.you.hand[0], was=hand.number;
      const catalogCard={number:'ST01-014',name:'Guard Point',category:'event',cost:1,effect:'[Counter] Up to 1 of your Leader or Character cards gains +3000 power during this battle.'};
      match=structuredClone(match);
      const say=(life,kind,choices,power=5000)=>{
        match.view.you.life_count=life;match.view.battle={attacker:foe.id,target:own.id,step:kind};
        lookup(foe.id).power=power;match.ask={...match.ask,kind,choices};
        return trial.tip(match.ask);
      };
      const card={do:'counter',card:hand.id,number:hand.number,category:'character',counter:2000,target:own.id}, name=info(lookup(hand.id)).name;
      const said=[say(5,'counter',[card]),say(2,'counter',[card]),say(0,'counter',[card],8000)+trial.answers(match.ask).replace(/<[^>]*>/g,''),say(3,'counter',[card],4000)].map(s=>s.replaceAll(name,'CARD'));
      // A counter Event names no target and carries its number in its text.
      hand.number=lookup(hand.id).number='ST01-014';match.cards['ST01-014']=catalogCard;
      said.push((say(2,'counter',[{do:'counter',card:hand.id,number:'ST01-014',category:'event',counter:null}])+'|'+trial.answers(match.ask).replace(/<[^>]*>/g,' ')).replace(/\s+/g,' '));
      hand.number=was;
      for(let i=0;i<3;i++)trial.noted({do:'counter'});
      said.push(say(2,'counter',[card]));
      localStorage.removeItem('grandline.trial.practiced');match=kept;
      return said;
    }),['You can take this one: the Life card goes to your hand. Or trash CARD for +2000 to stop it.','Trash CARD for +2000: 7000 beats 5000.',
      'If it hits, the match is lost. Nothing in hand stops it (7000 of 9000). Keep your counters.','This attack fails: 4000 against 5000. You can let it.','Play Guard Point for +3000: 8000 beats 5000.| If it hits: 2 Life becomes 1, and the card is yours. Guard Point 5000 → 8000 holds ','']);
    for(let i=0;i<12;i++){await act(first);await first.waitForTimeout(60);}
    await report(first,'The blocker did not block.');
    await first.reload();
    await first.waitForFunction(()=>match?.view&&!busy);
    // Reloaded while the computer moves, with the old page's step still on its way: the match goes on by itself.
    await first.waitForFunction(()=>!busy&&(match.view.result||match.ask.kind!=='waiting'));
    if(!await first.evaluate(()=>!!match.view.result)){
            for(let i=0;i<20&&await first.evaluate(()=>match.ask.kind!=='main');i++){await first.evaluate(()=>update({op:'move',choice:match.ask.choices.at(-1).n}));await first.waitForFunction(()=>!busy&&match.ask.kind!=='waiting');}
      await first.evaluate(async()=>{
        const real=window.fetch;let once=true;
        window.fetch=async(url,options)=>{
          // The step of the page before this one lands first.
          if(once&&url==='/table'&&JSON.parse(options.body).op==='advance'){once=false;await real(url,options);window.lateStep=true;}
          return real(url,options);
        };
        await update({op:'move',choice:match.ask.choices.find(c=>c.do==='end_turn').n});
      });
      await first.waitForFunction(()=>window.lateStep&&!busy&&(match.view.result||match.ask.kind!=='waiting'));
      assert.equal(await first.evaluate(()=>document.querySelector('#notice').hidden),true);
    }
    await first.goto(site+'/#home');
    await first.waitForSelector('.continue');
    await picture(first,'resume');

    // The main menu keeps the place among the rivals, and the setup opens on the one it names.
    await first.evaluate(()=>{
      harbor.profile.results.push({mode:'bot',style:'pressure',level:'deckhand',seat:1,result:{winner:1,draw:false}});
      trial.home(document.querySelector('#app'),null,'');
    });
    assert.deepEqual(await standing(first),['Deckhand rivals','Rin Beaten','Mako Next','Nori Guardian','Play Mako Deckhand · Hunter']);
    assert.deepEqual(await first.evaluate(()=>trial.upcoming()),{style:'control',level:'deckhand'});
    await picture(first,'returning',[[320,640],[390,844],[844,390],[1440,900]]);
    assert.deepEqual(await first.evaluate(()=>{
      const {results}=harbor.profile;
      for(const level of Object.keys(rivals.levels))for(const style of ['pressure','control','guard'])results.push({mode:'bot',style,level,seat:1,result:{winner:1,draw:false}});
      trial.home(document.querySelector('#app'),null,'');
      return [document.querySelector('.crossingNow h2').textContent,document.querySelectorAll('.crossingNow .beaten').length];
    }),['Every rival beaten',3]);
    await first.reload();

    const second=await visitor('192.0.2.2');
    const enter=async(page,name)=>{
      await page.goto(site+'/#lobby');
      await page.click('#findMatch');
      await page.waitForSelector('.trialName');
      if(name==='Reef')await picture(page,'name');
      await page.fill('.trialName input','Admin');
      await page.click('.trialName .gold');
      await page.waitForFunction(()=>/another captain name/.test($('.trialName p').textContent));
      await page.fill('.trialName input',name);
      await page.click('.trialName .gold');
    };
    await enter(first,'Reef');
    await first.waitForSelector('#soloInstead');
    await picture(first,'search');
    await enter(second,'Kelp');
    for(const page of [first,second])await page.waitForFunction(()=>location.hash==='#duel'&&match?.players);
    assert.deepEqual(await first.evaluate(()=>match.players.map(p=>p.name)),['Reef','Kelp']);
    await picture(second,'duel');
    let over=false;
    for(let i=0;i<900&&!over;i++){
      const done=await Promise.all([act(first),act(second)]);
      if(i===60)await picture(first,'board');
      if(i===30)await report(second,'It says I cannot attack.');
      over=done.every(Boolean);
      if(!over)await first.waitForTimeout(25);
    }
    assert(over,'the two players finish their match');
    await picture(first,'result');
    const ends=await Promise.all([first,second].map(page=>page.evaluate(()=>match.view.result.winner)));
    assert.equal(ends[0],ends[1]);

    const read=(...more)=>JSON.parse(execFileSync('python3',['-B',host,'problems','--state',state,...more],{encoding:'utf8'}));
    const box=read().problems;
    assert.deepEqual(box.map(p=>[p.text,p.match]),[['It says I cannot attack.',true],['The blocker did not block.',true]]);
    const kept=path.join(home,'one.json');
    read('--number','1','--file',kept);
    assert.equal(JSON.parse(fs.readFileSync(kept,'utf8')).format,'grandline-report');
    assert.deepEqual(errors,[]);
    assert.deepEqual(refused.filter(line=>!/another captain name|"op":"advance".*changed in another tab/.test(line)),[]);
    console.log('Early test: computer, names, a whole match between two visitors, and two reports with their matches.');
  }finally{
    if(errors.length||refused.length)console.error({errors,refused:refused.slice(0,8)});
    await browser?.close();
    server.kill();
    if(server.exitCode===null&&server.signalCode===null)await once(server,'exit');
    fs.rmSync(home,{recursive:true,force:true});
  }
}
run().catch(error=>{console.error(error);process.exitCode=1;});
