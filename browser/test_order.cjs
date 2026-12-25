// A legal Nami order beyond the numbered examples, through the real table UI.
const { chromium } = require('playwright');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const assert = require('node:assert/strict');
const path = require('node:path');
const {kept}=require('./settle.cjs');

async function run() {
  const server = spawn('python3', ['-Bu', path.join(__dirname,'gui.py'), '--port','0']);
  server.stderr.pipe(process.stderr);
  let browser;
  try {
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const page=await browser.newPage({viewport:{width:750,height:292},reducedMotion:'reduce'});
    // These answers are pressed in the list, so it stands beside the table.
    await kept(page,{moves:'beside'});
    page.setDefaultTimeout(7000);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    const starter=(await (await page.request.get(url+'catalog')).json()).starters.find(d=>d.id==='ST-01');
    const deck={leader:starter.leader,cards:starter.cards.map(([n,q])=>[n==='ST01-002'?'OP01-016':n,q])};
    const post=async data=>{
      const res=await page.request.post(url+'table',{headers:{Origin:url.slice(0,-1)},data});
      assert(res.ok(),await res.text());
      return res.json();
    };
    let s=await post({op:'state'});
    // The computer answers one decision per request until the turn comes back.
    const step=async data=>{
      let reply=await post({...data,token:s.token,decision:s.ask.decision});
      while(reply.ask.kind==='waiting'&&!reply.view.result)
        reply=await post({op:'advance',token:reply.token,decision:reply.ask.decision});
      return reply;
    };
    s=await step({op:'new',deck,seed:4});
    for(const choice of [0,1,2])s=await step({op:'move',choice});
    assert.equal(s.ask.kind,'order');
    assert.equal(s.ask.choices.length,24);
    await page.goto(url+'#table');
    await page.click('#composeAnswer');
    const order=s.ask.cards.map(item=>item.id).reverse();
    assert(!s.ask.choices.some(c=>JSON.stringify(c.order)===JSON.stringify(order)));
    for(const id of order)await page.click('[data-option="'+id+'"]');
    const [response]=await Promise.all([
      page.waitForResponse(r=>r.url()===url+'table'&&r.request().postDataJSON().op==='move'),
      page.click('#confirmAnswer')
    ]);
    const result=await response.json();
    assert(response.ok(),result.error);
    assert.deepEqual(response.request().postDataJSON().answer,{do:'order',order});
    assert.equal(result.ask.decision,s.ask.decision+1);
    assert.deepEqual(errors,[]);
    console.log('Unlisted five-card order accepted on a landscape table.');
  }finally{await browser?.close();server.kill('SIGINT');}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
