// Sharing a table from the Mac app on its Tailscale address: friends away from home get their own link, only this Mac's
// tailnet name and number address are accepted there, and with Tailscale off nothing more opens.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const fs=require('node:fs');
const http=require('node:http');
const net=require('node:net');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');

const free=()=>new Promise(resolve=>{const s=net.createServer().listen(0,'127.0.0.1',()=>{const {port}=s.address();s.close(()=>resolve(port));});});
const NAME='holocron.example.ts.net';

async function desktop(env){
  const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-tailnet-'));
  const server=spawn('python3',['-Bu',path.join(__dirname,'desktop.py')],{env:{...process.env,HOME:home,
    GRANDLINE_CARDS:path.join(__dirname,'../assets/cards'),GRANDLINE_PORT:String(await free()),...env}});
  server.stderr.on('data',()=>{});
  const url='http://127.0.0.1:'+String((await once(server.stdout,'data'))[0]).trim()+'/';
  return {url,async close(){
    server.stdin.end();
    if(server.exitCode===null&&server.signalCode===null)await once(server,'exit');
    fs.rmSync(home,{recursive:true,force:true});
  }};
}

// One request to 127.0.0.1 with the Host header a friend's browser would send.
function asking(port,host,method='GET',origin){
  return new Promise((resolve,reject)=>{
    const headers={Host:host,...(origin?{Origin:origin,'Content-Type':'application/json'}:{})};
    const req=http.request({host:'127.0.0.1',port,path:method==='GET'?'/':'/table',method,headers},res=>{res.resume();resolve(res.statusCode);});
    req.on('error',reject);
    req.end(method==='GET'?undefined:'{"op":"check"}');
  });
}

async function share(page){
  return page.evaluate(async()=>(await fetch('/desktop/share',{method:'POST',headers:{'Content-Type':'application/json'}})).json());
}

async function guestCatalog(page,link,expected){
  const response=await page.request.get(new URL('/catalog',link).href);
  assert.equal(response.status(),200);
  const catalog=await response.json();
  assert.equal(catalog.permanent,new URL(expected).origin,'permanent address stays on the serving network');
  assert.equal(catalog.autoLink,true);
  assert.equal(catalog.guest,true);
  assert.equal(catalog.windowKey,undefined);
}

async function linkedGuest(page,url){
  await page.goto(new URL('/#profile',url).href);
  await page.waitForSelector('#hostSync:text("Synced")');
  await page.fill('#nickname','Offshore');
  await page.click('#rename button');
  await page.waitForFunction(()=>harbor.profile?.captain.name==='Offshore');
  await page.reload();
  await page.waitForSelector('#hostSync:text("Synced")');
  assert.equal(await page.inputValue('#nickname'),'Offshore');
  await page.click('#hostSync');
  await page.waitForSelector('#linkCode');
  assert.equal(await page.locator('#permanentHost').count(),0,'no Wi-Fi redirect on the away origin');
}

async function run(){
  const browser=await chromium.launch({args:require('./settle.cjs').GPU});
  const errors=[];
  const stops=[];
  try{
    const page=async()=>{const p=await (await browser.newContext({reducedMotion:'reduce'})).newPage();p.setDefaultTimeout(20000);
      p.on('pageerror',e=>errors.push(e.message));return p;};

    // Wi-Fi and Tailscale both on: a Wi-Fi link and its own away link.
    {
      const mac=await desktop({GRANDLINE_SHARE_ADDRESS:'127.0.0.1',GRANDLINE_SHARE_NAME:'LocalHost',
        GRANDLINE_TAILNET_ADDRESS:'127.0.0.1',GRANDLINE_TAILNET_NAME:NAME});stops.push(mac);
      const window=await page();
      await window.goto(mac.url);await window.waitForSelector('.destinations');
      const first=await share(window);
      assert.match(first.url,/^http:\/\/localhost:\d+\/#lobby$/);
      assert.match(first.away,/^http:\/\/127\.0\.0\.1:\d+\/#lobby$/,'the away link is the number address');
      assert.deepEqual(await share(window),first,'a second share reuses both listeners');
      const port=+new URL(first.away).port;
      assert.notEqual(port,+new URL(first.url).port);
      await guestCatalog(window,first.away,first.away);
      await guestCatalog(window,first.fallback,first.url);
      const friend=await page();
      await linkedGuest(friend,first.away);
      assert.equal(await asking(port,NAME+':'+port),200,'the tailnet name is accepted');
      assert.equal(await asking(port,'127.0.0.1:'+port),200,'the number address is accepted');
      assert.equal(await asking(port,'evil.example:'+port),403,'any other name is refused');
      assert.equal(await asking(port,NAME+':'+port,'POST','http://evil.example:'+port),403,'a post from another origin is refused');
      assert.notEqual(await asking(port,NAME+':'+port,'POST','http://'+NAME+':'+port),403,'a post from the tailnet name passes the address check');
      console.log('Away link serves the table; the tailnet name is accepted too; other names and origins are refused.');
    }

    // Tailscale off: only the Wi-Fi link, nothing more listens.
    {
      const mac=await desktop({GRANDLINE_SHARE_ADDRESS:'127.0.0.1',GRANDLINE_SHARE_NAME:'LocalHost',GRANDLINE_TAILNET_ADDRESS:''});
      stops.push(mac);
      const window=await page();
      await window.goto(mac.url);await window.waitForSelector('.destinations');
      const result=await share(window);
      assert.equal(result.away,null);
      assert.match(result.url,/^http:\/\/localhost:\d+\/#lobby$/);
      console.log('Tailscale off: only the Wi-Fi link.');
    }

    // Wi-Fi unusable, Tailscale on: the away link is the link.
    {
      const mac=await desktop({GRANDLINE_SHARE_ADDRESS:'192.0.2.1',GRANDLINE_TAILNET_ADDRESS:'127.0.0.1',GRANDLINE_TAILNET_NAME:NAME});
      stops.push(mac);
      const window=await page();
      await window.goto(mac.url);await window.waitForSelector('.destinations');
      const result=await share(window);
      assert.equal(result.url,result.away);
      await guestCatalog(window,result.away,result.away);
      await linkedGuest(await page(),result.away);
      assert.equal(result.fallback,null);
      console.log('No usable Wi-Fi: the away link is offered alone.');
    }
    assert.deepEqual(errors,[]);
  }finally{
    await browser.close();
    for(const stop of stops)await stop.close();
  }
}

run().then(()=>console.log('Tailscale sharing passed.')).catch(e=>{console.error(e);process.exitCode=1;});
