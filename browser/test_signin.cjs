// Accounts on a host open to everyone, through its real HTTPS name: create a captain on one device, sign in on another,
// change the password, sign out. The browser's requests are handed to a host on this machine. GL_SHOTS_DIR=folder keeps pictures.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const fs=require('node:fs');
const http=require('node:http');
const net=require('node:net');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');

const shots=process.env.GL_SHOTS_DIR, authority='grandline.example.invalid', site='https://'+authority;
const free=()=>new Promise(resolve=>{const s=net.createServer().listen(0,'127.0.0.1',()=>{const {port}=s.address();s.close(()=>resolve(port));});});

async function run(){
  const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-signin-')), port=await free();
  const server=spawn('python3',['-Bu',path.join(__dirname,'host.py'),'run','--state',path.join(home,'state'),'--port',String(port),
    '--origin',site,'--public'],{env:{...process.env,HOME:home}});
  server.stderr.pipe(process.stderr);
  let browser;
  const errors=[];
  try{
    await once(server.stdout,'data');
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const forward=request=>new Promise((resolve,reject)=>{
      const url=new URL(request.url());
      const out=http.request({host:'127.0.0.1',port,path:url.pathname+url.search,method:request.method(),
        headers:{'Content-Type':'application/json',Host:authority,Origin:site,'X-Forwarded-For':'192.0.2.1'}},reply=>{
        const parts=[];
        reply.on('data',part=>parts.push(part));
        reply.on('end',()=>resolve({status:reply.statusCode,contentType:reply.headers['content-type'],body:Buffer.concat(parts)}));
      });
      out.on('error',reject);
      out.end(request.postData()||undefined);
    });
    const device=async()=>{
      const context=await browser.newContext({viewport:{width:1440,height:900},reducedMotion:'reduce'});
      await context.route('**/*',async route=>{
        const answer=await forward(route.request()).catch(()=>null);
        await (answer?route.fulfill(answer):route.abort()).catch(()=>{});
      });
      const page=await context.newPage();
      page.setDefaultTimeout(20000);
      page.on('pageerror',e=>errors.push(e.message));
      await page.goto(site+'/#lobby');
      await page.waitForSelector('#findMatch');
      return page;
    };
    const captain=page=>page.waitForFunction(()=>typeof harbor!=='undefined'&&harbor.profile?.captain.name);
    const picture=async(page,name)=>{
      for(const [width,height] of [[390,844],[844,390],[1440,900]]){
        await page.setViewportSize({width,height});
        if(shots)await page.screenshot({path:path.join(shots,'signin-'+name+'-'+width+'.png')});
        await page.waitForFunction(width=>innerWidth===width&&[...document.querySelectorAll('dialog input,dialog button')].filter(e=>e.getClientRects().length)
          .every(e=>{const r=e.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth+1;}),width);
      }
    };
    const fill=async(page,form,login,password)=>{
      await page.fill(form+' [name=login]',login);await page.fill(form+' [name=password]',password);
      await page.click(form+' button');
    };
    const sync=async page=>{await page.goto(site+'/#profile');await page.click('#hostSync');await page.waitForSelector('#signOut');};

    // Pressing Find match without a captain asks for one instead of failing.
    const first=await device();
    await first.click('#findMatch');
    await first.waitForSelector('#signIn');
    await picture(first,'welcome');
    await fill(first,'#signIn','reef_king','tidal lantern 9');
    await first.waitForFunction(()=>/do not match/.test($('#syncMessage').textContent));
    await first.click('#newCaptain summary');
    await first.fill('#createCaptain input','Admin');
    await fill(first,'#signUp','reef_king','tidal lantern 9');
    await first.waitForFunction(()=>/another captain name/.test($('#syncMessage').textContent));
    await picture(first,'create');
    assert(await first.isHidden('#signIn'),'one form at a time');
    await first.fill('#createCaptain input','Reef');
    await Promise.all([first.waitForEvent('load'),first.click('#signUp button')]);
    assert.equal(await (await captain(first)).jsonValue(),'Reef');
    const saved=await first.evaluate(()=>JSON.stringify({...localStorage,...sessionStorage}));
    assert(!saved.includes('tidal lantern'),'the password is not kept in the browser');

    const second=await device();
    await second.click('#findMatch');
    await second.waitForSelector('#signIn');
    await Promise.all([second.waitForEvent('load'),fill(second,'#signIn','Reef_King','tidal lantern 9')]);
    assert.equal(await (await captain(second)).jsonValue(),'Reef','the same captain on another device');
    await sync(second);
    assert.match(await second.textContent('.hostPanel'),/2 devices/);
    await picture(second,'panel');
    await second.click('#loginPart summary');
    await fill(second,'#setLogin','reef_king','new moon harbor');
    await second.waitForFunction(()=>/^Saved/.test($('#syncMessage').textContent));
    await second.click('#signOut');
    await Promise.all([second.waitForEvent('load'),second.click('#question [value=yes]')]);
    await second.waitForFunction(()=>typeof harbor!=='undefined'&&!harbor.profile&&!harbor.device);
    await second.goto(site+'/#lobby');
    await second.click('#findMatch');
    await second.waitForSelector('#signIn');
    await fill(second,'#signIn','reef_king','tidal lantern 9');
    await second.waitForFunction(()=>/do not match/.test($('#syncMessage').textContent));
    await Promise.all([second.waitForEvent('load'),fill(second,'#signIn','reef_king','new moon harbor')]);
    assert.equal(await (await captain(second)).jsonValue(),'Reef');
    assert.deepEqual(errors,[]);
    console.log('Accounts: created, signed in on a second device, password changed and signed out.');
  }finally{
    await browser?.close();
    server.kill();
    if(server.exitCode===null&&server.signalCode===null)await once(server,'exit');
    fs.rmSync(home,{recursive:true,force:true});
  }
}
run().catch(error=>{console.error(error);process.exitCode=1;});
