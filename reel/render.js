// node render.js out.mp4 [workers] [page]: draws the page (reel.html) frame by frame with Chrome, no packages needed (Node 22+).
// Each worker films its own stretch, then ffmpeg joins them and puts the music under it.
const {spawn, execFileSync} = require('child_process'), fs = require('fs'), os = require('os'), path = require('path');
const FPS = 30, out = path.resolve(process.argv[2]), workers = +process.argv[3] || Math.min(4, os.cpus().length), html = process.argv[4] || 'reel.html';
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'reel-'));

async function page(n) {
  const chrome = spawn(process.env.CHROME || 'google-chrome', ['--headless', '--no-sandbox', '--disable-gpu', '--hide-scrollbars', '--allow-file-access-from-files',
    '--disable-background-networking', '--disable-component-update', '--remote-debugging-port=0', '--user-data-dir=' + path.join(tmp, 'p' + n), 'about:blank'], {stdio: ['ignore', 'ignore', 'pipe']});
  const url = await new Promise((ok, no) => {
    let s = ''; chrome.stderr.on('data', d => { s += d; const m = /listening on (ws:\S+)/.exec(s); if (m) ok(m[1]); });
    chrome.on('error', no); chrome.on('exit', () => no(new Error('Chrome did not start')));
  });
  const ws = new WebSocket(url), wait = new Map(); let id = 0, session;
  await new Promise((ok, no) => { ws.onopen = ok; ws.onerror = () => no(new Error('no connection to Chrome')); });
  ws.onmessage = e => { const m = JSON.parse(e.data), w = wait.get(m.id); if (w) { wait.delete(m.id); m.error ? w[1](new Error(m.error.message)) : w[0](m.result); } };
  ws.onclose = () => { for (const w of wait.values()) w[1](new Error('Chrome closed')); };
  const send = (method, params = {}) => new Promise((ok, no) => { wait.set(++id, [ok, no]); ws.send(JSON.stringify({id, method, params, sessionId: session})); });
  const {targetId} = await send('Target.createTarget', {url: 'about:blank'});
  session = (await send('Target.attachToTarget', {targetId, flatten: true})).sessionId;
  const run = async js => {
    const r = await send('Runtime.evaluate', {expression: js, awaitPromise: true, returnByValue: true});
    if (r.exceptionDetails) throw new Error('page: ' + (r.exceptionDetails.exception?.description || r.exceptionDetails.text));
    return r.result.value;
  };
  await send('Emulation.setDeviceMetricsOverride', {width: 1080, height: 1920, deviceScaleFactor: 1, mobile: false});
  await send('Page.navigate', {url: 'file://' + path.join(__dirname, html)});
  for (let i = 0; await run('document.readyState + (location.protocol == "file:")') !== 'completetrue'; i++) {
    if (i > 100) throw new Error('the page did not load');
    await new Promise(r => setTimeout(r, 100));
  }
  await run(`(async () => { await document.fonts.ready; for (const f of ['9px Anton', '9px Bangers', '700 9px OS']) if (!(await document.fonts.load(f)).length) throw new Error('no font ' + f);
    for (const n of ['rib', 'ribbg', 'ball', 'bridge', 'mic', 'quill']) { const i = new Image(); i.src = 'l_' + n + '.png'; await i.decode(); } })()`);
  return {run, shot: async () => Buffer.from((await send('Page.captureScreenshot', {format: 'jpeg', quality: 93})).data, 'base64'), close: () => { ws.close(); chrome.kill(); }};
}

async function film(n, from, to) {
  const p = await page(n), file = path.join(tmp, n + '.mp4');
  const f = spawn('ffmpeg', ['-v', 'error', '-y', '-f', 'image2pipe', '-framerate', FPS, '-c:v', 'mjpeg', '-i', '-', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '21', '-preset', 'medium', file], {stdio: ['pipe', 'inherit', 'inherit']});
  const done = new Promise((ok, no) => { f.on('error', no); f.on('close', c => c ? no(new Error('ffmpeg ' + c)) : ok(file)); });
  f.stdin.on('error', () => {});
  for (let i = from; i < to; i++) {
    await p.run(`renderAt(${i / FPS})`);
    if (!f.stdin.write(await p.shot())) await Promise.race([new Promise(r => f.stdin.once('drain', r)), done]);
  }
  f.stdin.end(); p.close();
  return done;
}

(async () => {
  const p = await page('x'), dur = await p.run('DUR'), N = Math.round(dur * FPS); p.close();
  const at = k => Math.round(k * N / workers);
  const parts = await Promise.all([...Array(workers).keys()].map(k => film(k, at(k), at(k + 1))));
  fs.writeFileSync(path.join(tmp, 'list.txt'), parts.map(f => `file '${f}'`).join('\n'));
  execFileSync('ffmpeg', ['-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', path.join(tmp, 'list.txt'), '-i', path.join(__dirname, 'music.m4a'), '-map', '0:v', '-map', '1:a',
    '-c:v', 'copy', '-c:a', 'aac', '-b:a', '160k', '-ar', '44100', '-af', `afade=t=out:st=${(dur - 0.5).toFixed(2)}:d=0.5`, '-t', String(dur), '-movflags', '+faststart', out], {stdio: 'inherit'});
  console.log(`${N} frames, ${dur} s`);
  fs.rmSync(tmp, {recursive: true, force: true, maxRetries: 5}); process.exit(0);
})().catch(e => { console.error(String(e)); process.exit(1); });
