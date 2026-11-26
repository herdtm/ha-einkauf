#!/usr/bin/env node
// Einkauf login helper – catches the app address at the end of a retailer login, so you don't have to dig
// in the browser's developer tools.
//
//   node login_helper.js "<login link from the Home Assistant setup step>"
//
// 1. In Home Assistant, at the step "Log in to …", right-click the link → copy link address.
// 2. Run this script with that link. A normal Chrome/Chromium/Edge window opens with an empty, temporary
//    profile. Log in there.
// 3. The script prints the address (`com.lidlplus.app://callback?code=…` / `edeka://…?code=…`) and copies it
//    to the clipboard. Paste it in Home Assistant.
//
// How: the browser is started with its debugging port on 127.0.0.1 and the script only *listens* to network
// events (CDP Network.enable). It does not click or type – retailers block remote-controlled browsers
// (Lidl uses Akamai bot protection). Nothing is sent anywhere; the temporary profile is deleted at the end.
// The code is exchanged for a token by Home Assistant, not by this script.
//
// Needs Node.js 22 or newer (built-in fetch and WebSocket) and Chrome, Chromium or Edge.
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawn, spawnSync } = require('child_process');

const REDIRECTS = ['com.lidlplus.app://callback', 'edeka://main/auth/redirect'];
const PORT = 9300 + Math.floor(Math.random() * 500);
const TIMEOUT_MS = 10 * 60 * 1000;

const BROWSERS = {
  darwin: ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/Applications/Chromium.app/Contents/MacOS/Chromium',
    '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge'],
  win32: [`${process.env['PROGRAMFILES'] || 'C:\\Program Files'}\\Google\\Chrome\\Application\\chrome.exe`,
    `${process.env['PROGRAMFILES(X86)'] || 'C:\\Program Files (x86)'}\\Google\\Chrome\\Application\\chrome.exe`,
    `${process.env['PROGRAMFILES(X86)'] || 'C:\\Program Files (x86)'}\\Microsoft\\Edge\\Application\\msedge.exe`,
    `${process.env.LOCALAPPDATA || ''}\\Google\\Chrome\\Application\\chrome.exe`],
  linux: ['/usr/bin/google-chrome', '/usr/bin/google-chrome-stable', '/usr/bin/chromium', '/usr/bin/chromium-browser',
    '/snap/bin/chromium', '/usr/bin/microsoft-edge'],
};

function browser() {
  if (process.env.BROWSER_PATH) return process.env.BROWSER_PATH;
  return (BROWSERS[process.platform] || []).find((p) => p && fs.existsSync(p));
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const escapeRx = (s) => s.replace(/[.*+?^${}()|[\]\\/]/g, '\\$&');
const PATTERN = new RegExp(`(?:${REDIRECTS.map(escapeRx).join('|')})\\?[^\\s"'\\\\]*code=[^\\s"'\\\\]*`);

function found(value) {
  const m = String(typeof value === 'string' ? value : JSON.stringify(value || '')).match(PATTERN);
  return m ? m[0] : '';
}

async function listen(stop) {
  const attached = new Set();
  let result = '';
  const check = (v) => { if (!result) result = found(v); };
  while (!result && !stop.now) {
    let targets = [];
    try { targets = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json(); } catch { /* starting */ }
    for (const t of targets) {
      if (t.type !== 'page' || attached.has(t.id) || !t.webSocketDebuggerUrl) continue;
      attached.add(t.id);
      const ws = new WebSocket(t.webSocketDebuggerUrl);
      ws.onopen = () => ws.send(JSON.stringify({ id: 1, method: 'Network.enable' }));
      ws.onmessage = (e) => {
        const msg = JSON.parse(e.data);
        const p = msg.params || {};
        if (msg.method === 'Network.requestWillBeSent') {
          check(p.request && p.request.url);
          check(p.redirectResponse && p.redirectResponse.headers);
        } else if (msg.method === 'Network.responseReceivedExtraInfo' || msg.method === 'Network.responseReceived') {
          check(p.headers || (p.response && p.response.headers));
        }
      };
      ws.onerror = () => {};
    }
    await sleep(400);
  }
  return result;
}

function toClipboard(text) {
  const tools = { darwin: [['pbcopy', []]], win32: [['clip', []]],
    linux: [['wl-copy', []], ['xclip', ['-selection', 'clipboard']], ['xsel', ['--clipboard', '--input']]] };
  for (const [cmd, args] of tools[process.platform] || []) {
    const r = spawnSync(cmd, args, { input: text });
    if (r.status === 0) return true;
  }
  return false;
}

(async () => {
  const link = process.argv[2] || process.env.TEST_URL;
  if (!link || !/^https?:\/\//.test(link)) {
    console.error('Usage: node login_helper.js "<login link from the Home Assistant setup step>"');
    process.exit(2);
  }
  const exe = browser();
  if (!exe) {
    console.error('No Chrome, Chromium or Edge found. Set BROWSER_PATH to the browser executable.');
    process.exit(2);
  }
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'einkauf-login-'));
  const child = spawn(exe, [`--user-data-dir=${profile}`, `--remote-debugging-port=${PORT}`,
    '--remote-debugging-address=127.0.0.1', '--no-first-run', '--no-default-browser-check',
    ...(process.env.TEST_URL ? ['--headless=new'] : []), link], { stdio: 'ignore' });
  let closed = false;
  child.on('exit', () => { closed = true; });
  console.log('A browser window opened. Log in there. At the end the page seems to do nothing – that is fine.');
  console.log('Waiting up to 10 minutes …');
  const stop = { now: false };
  const timer = setTimeout(() => { stop.now = true; }, TIMEOUT_MS);
  const watch = setInterval(() => { if (closed) stop.now = true; }, 400);
  const address = await listen(stop);
  clearTimeout(timer);
  clearInterval(watch);
  if (!closed) child.kill();
  for (let i = 0; i < 20 && !closed; i++) await sleep(250);
  try { fs.rmSync(profile, { recursive: true, force: true }); } catch { /* removed by the OS later */ }
  if (!address) {
    console.error('No app address seen. Try again, or use the developer tools as described in Home Assistant.');
    process.exit(1);
  }
  const copied = process.env.TEST_URL ? false : toClipboard(address);
  console.log(`\nPaste this into Home Assistant${copied ? ' (already in the clipboard)' : ''}:\n\n${address}\n`);
  process.exit(0);
})().catch((e) => { console.error(e.message); process.exit(1); });
