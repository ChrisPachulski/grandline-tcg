// The solo page in Chromium at a phone's size, with no network once it has loaded.
//   node engine-rs/web/test_solo.cjs [--games N] [--seed S] [--level fast] [--out DIR]
// Run engine-rs/web/build.sh first. NODE_PATH must reach playwright (app/node_modules).
//
// 1. Same games, two builds: the page plays N seeded games alone (auto=1, the computer's clock standing still),
//    keeping every request line, every reply and the state digest after each. The native binary then answers the
//    same lines (grandline-engine rerun) and every digest and every reply must be equal.
// 2. A game by touch: a fresh page, real clock, CPU slowed 4 times; the test taps a choice button until the game
//    ends. Network off after loading in both parts; any request the page makes after that fails the test.
// It prints what was downloaded, how long loading took, how long the computer took per move, and memory.
'use strict';
const {chromium, devices} = require('playwright');
const http = require('http');
const fs = require('fs');
const path = require('path');
const {execFileSync} = require('child_process');

const arg = (name, fallback) => (process.argv.includes(name) ? process.argv[process.argv.indexOf(name) + 1] : fallback);
const DIST = path.join(__dirname, 'dist');
const BINARY = path.join(__dirname, '..', 'target', 'release', 'grandline-engine');
const OUT = arg('--out', path.join(__dirname, 'dist'));
const TYPES = {'.html': 'text/html', '.js': 'text/javascript', '.wasm': 'application/wasm', '.gz': 'application/gzip'};

function serve() {
  const sent = [];
  const server = http.createServer((req, res) => {
    const name = req.url.split('?')[0].replace(/^\/$/, '/index.html');
    const file = path.join(DIST, path.basename(name));
    if (!fs.existsSync(file)) {
      res.writeHead(404).end();
      return;
    }
    const body = fs.readFileSync(file);
    sent.push([path.basename(file), body.length]);
    res.writeHead(200, {'content-type': TYPES[path.extname(file)] || 'application/octet-stream'}).end(body);
  });
  return new Promise((done) => server.listen(0, '127.0.0.1', () => done({server, sent, url: `http://127.0.0.1:${server.address().port}/`})));
}

const stats = (list) => {
  const sorted = [...list].sort((a, b) => a - b);
  const at = (q) => sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))] || 0;
  return {count: sorted.length, mean: sorted.reduce((a, b) => a + b, 0) / Math.max(1, sorted.length), median: at(0.5), p95: at(0.95), max: at(1)};
};
const ms = (s) => `mean ${s.mean.toFixed(1)} ms, median ${s.median.toFixed(1)}, 95th ${s.p95.toFixed(1)}, longest ${s.max.toFixed(1)} (${s.count})`;

async function openPage(browser, url, query, throttle) {
  const context = await browser.newContext({...devices['Pixel 7']});
  const page = await context.newPage();
  const late = [];
  let loaded = false;
  page.on('request', (r) => loaded && late.push(r.url()));
  page.on('pageerror', (e) => late.push(`page error: ${e.message}`));
  const client = await context.newCDPSession(page);
  await client.send('Performance.enable');
  if (throttle) await client.send('Emulation.setCPUThrottlingRate', {rate: throttle});
  await page.goto(url + query);
  return {context, page, client, late, markLoaded: () => { loaded = true; }};
}

async function memory(page, client) {
  const heap = await page.evaluate(() => ({wasm: window.grandline.memory(), js: performance.memory ? performance.memory.usedJSHeapSize : 0}));
  const metrics = Object.fromEntries((await client.send('Performance.getMetrics')).metrics.map((m) => [m.name, m.value]));
  return {...heap, jsHeapUsed: metrics.JSHeapUsedSize};
}


// The Chromium this Playwright was built for, or else the one that is installed (an older build number).
async function launch() {
  try {
    return await chromium.launch();
  } catch (e) {
    const root = process.env.PLAYWRIGHT_BROWSERS_PATH || '';
    const found = (root && fs.existsSync(root) ? fs.readdirSync(root) : []).filter((d) => /^chromium_headless_shell-\d+$/.test(d)).sort().pop();
    if (!found) throw e;
    return chromium.launch({executablePath: path.join(root, found, 'chrome-headless-shell-linux64', 'chrome-headless-shell')});
  }
}

(async () => {
  const games = Number(arg('--games', '6'));
  const seed = Number(arg('--seed', '4100001'));
  const level = arg('--level', 'fast');
  const {server, sent, url} = await serve();
  const browser = await launch();
  let failed = false;
  const fail = (what) => { failed = true; console.log(`FAIL ${what}`); };
  try {
    // ---- part 1: the same games in the page and natively
    const one = await openPage(browser, url, `?auto=1&noclock=1&games=0&level=${level}`, 0);
    await one.page.waitForFunction(() => window.grandline && window.grandline.done, null, {timeout: 120000});
    const loadMs = await one.page.evaluate(() => window.grandline.record.loadMs);
    one.markLoaded();
    await one.context.setOffline(true);
    const started = Date.now();
    const error = await one.page.evaluate(({seed, games}) => {
      try {
        for (let k = 0; k < games; k++) playAlone(seed + k);
        return null;
      } catch (e) {
        return String(e && e.stack ? e.stack : e);
      }
    }, {seed, games});
    if (error) fail(`the page stopped: ${error}`);
    const record = await one.page.evaluate(() => window.grandline.record);
    const mem1 = await memory(one.page, one.client);
    if (record.error) fail(`the page reported: ${record.error}`);
    if (record.results.length !== games) fail(`${record.results.length} of ${games} games finished in the page`);
    if (one.late.length) fail(`requests after loading, network off: ${one.late.slice(0, 3).join(', ')}`);
    fs.mkdirSync(OUT, {recursive: true});
    const linesFile = path.join(OUT, 'solo-requests.jsonl');
    fs.writeFileSync(linesFile, record.lines.join('\n') + '\n');
    const native = execFileSync(BINARY, ['rerun', linesFile], {maxBuffer: 1 << 30}).toString().trimEnd().split('\n');
    const loose = (text) => text.replace(/"seconds":[0-9.e+-]+/, '"seconds":0');
    let alike = 0;
    for (let k = 0; k < record.lines.length; k++) {
      const [digest, reply] = [native[k].slice(0, native[k].indexOf('\t')), native[k].slice(native[k].indexOf('\t') + 1)];
      if (digest !== record.digests[k] || loose(reply) !== loose(record.replies[k])) {
        fail(`request ${k + 1} differs: ${record.lines[k].slice(0, 200)}\n  page   ${record.digests[k]} ${record.replies[k].slice(0, 300)}\n  native ${digest} ${reply.slice(0, 300)}`);
        break;
      }
      alike++;
    }
    console.log(`same games: ${record.results.length} games played in the page with the network off (${((Date.now() - started) / 1000).toFixed(1)} s), ` +
      `${alike} of ${record.lines.length} requests with equal digest and reply natively; final digests ${record.results.map((r) => r.digest).join(' ')}`);
    console.log(`computer's time per move in the page (${level}, clock off, no slowdown): ${ms(stats(record.aiMs))}`);
    await one.context.close();

    // ---- part 2: a game by touch on a slowed CPU, real clock
    const two = await openPage(browser, url, `?seed=${seed + 1000}&level=${level}`, 4);
    await two.page.waitForFunction(() => window.grandline && window.grandline.done, null, {timeout: 240000});
    const slowLoad = await two.page.evaluate(() => window.grandline.record.loadMs);
    two.markLoaded();
    await two.context.setOffline(true);
    // two games: tap a choice (seldom the last one, which ends the turn) until none is offered, then New game
    let taps = 0;
    const ends = [];
    for (let round = 0; round < 2; round++) {
      for (; taps < 6000; taps++) {
        const buttons = two.page.locator('#choices button');
        const count = await buttons.count();
        if (!count) break;
        const pick = (taps * 7 + 3) % count;
        await buttons.nth(pick === count - 1 && taps % 5 ? 0 : pick).tap();
      }
      ends.push(await two.page.locator('#status').textContent());
      if (round === 0) await two.page.locator('#again').tap();
    }
    const status = ends.join(' / ');
    if (!ends.every((e) => /won|draw/i.test(e))) fail(`a game by touch did not end: ${status}`);
    const touch = await two.page.evaluate(() => window.grandline.record);
    const mem2 = await memory(two.page, two.client);
    const wide = await two.page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    if (touch.error) fail(`the page reported: ${touch.error}`);
    if (!/won|draw/i.test(status)) fail(`the game by touch did not end: "${status}" after ${taps} taps`);
    if (two.late.length) fail(`requests after loading, network off: ${two.late.slice(0, 3).join(', ')}`);
    if (wide) fail('the page is wider than the phone screen');
    await two.page.screenshot({path: path.join(OUT, 'solo-phone.png'), fullPage: false});
    console.log(`two games by touch (${devices['Pixel 7'].viewport.width}x${devices['Pixel 7'].viewport.height}, CPU slowed 4x, network off): ${taps} taps, "${status}"`);
    console.log(`computer's time per move, CPU slowed 4x (${level}, real clock): ${ms(stats(touch.aiMs))}`);

    // ---- what it costs
    const once = new Map(sent);
    const total = [...once.values()].reduce((a, b) => a + b, 0);
    console.log(`download: ${total} bytes in ${once.size} files (${[...once].map(([n, b]) => `${n} ${b}`).join(', ')})`);
    console.log(`load (fetch, unpack, card data read, engine ready): ${loadMs.toFixed(0)} ms; CPU slowed 4x: ${slowLoad.toFixed(0)} ms`);
    const mb = (b) => (b / 1048576).toFixed(1);
    console.log(`memory after ${games} games: engine (WebAssembly) ${mb(mem1.wasm)} MB, page's own heap ${mb(mem1.jsHeapUsed)} MB; ` +
      `after the game by touch: engine ${mb(mem2.wasm)} MB, heap ${mb(mem2.jsHeapUsed)} MB`);
  } finally {
    await browser.close();
    server.close();
  }
  console.log(failed ? 'test_solo: FAILED' : 'test_solo: passed');
  process.exitCode = failed ? 1 : 0;
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
