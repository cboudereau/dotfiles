#!/usr/bin/env node
// Records the page shown in the debug Chrome as JPEG frames, over the Chrome DevTools Protocol.
//   node screencast.mjs DIR [CDP_URL]
// Writes DIR/frames/NNNNNN.jpg and one line per frame to DIR/frames.tsv: the time it arrived, in
// seconds since the epoch on this machine's clock (the clock the narration uses), and the file.
// Chrome sends a frame only when the page changes. The recorder follows a new tab, goes back to the
// previous one when that tab closes, and follows the tab whose URL contains the text written to
// DIR/focus. Only the page is recorded: never the address bar, nor the other tabs.
// Node 22 or later: its built-in WebSocket, no package to install. Stops on SIGTERM or SIGINT.
import { appendFileSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const [dir, cdp = 'http://localhost:9222'] = process.argv.slice(2);
if (!dir) {
  console.error('usage: screencast.mjs DIR [CDP_URL]');
  process.exit(2);
}
const frames = join(dir, 'frames');
mkdirSync(frames, { recursive: true });
const index = join(dir, 'frames.tsv');
const focusFile = join(dir, 'focus');
const width = Number(process.env.WEB_DEMO_WIDTH ?? 1920);
const height = Number(process.env.WEB_DEMO_HEIGHT ?? 1080);

const version = await (await fetch(`${cdp}/json/version`)).json();
const socket = new WebSocket(version.webSocketDebuggerUrl);
await new Promise((resolve, reject) => {
  socket.onopen = resolve;
  socket.onerror = reject;
});

let nextId = 1;
const pending = new Map();
function send(method, params = {}, sessionId) {
  const id = nextId++;
  socket.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
  return new Promise((resolve, reject) => pending.set(id, { resolve, reject }));
}

// The tabs, most recent last: a closed tab hands the recording back to the one before it.
const tabs = [];
let current = null; // { targetId, sessionId }
let count = 0;
// False until the tab on show is recorded: the tabs Chrome announces at start are not new.
let started = false;

async function follow(targetId) {
  if (current?.targetId === targetId) return;
  const previous = current;
  current = null;
  if (previous) {
    await send('Page.stopScreencast', {}, previous.sessionId).catch(() => {});
    await send('Target.detachFromTarget', { sessionId: previous.sessionId }).catch(() => {});
  }
  const { sessionId } = await send('Target.attachToTarget', { targetId, flatten: true });
  current = { targetId, sessionId };
  await send('Page.startScreencast', { format: 'jpeg', quality: 85, maxWidth: width, maxHeight: height }, sessionId);
}

socket.onmessage = async ({ data }) => {
  const message = JSON.parse(data);
  if (message.id) {
    const waiting = pending.get(message.id);
    pending.delete(message.id);
    if (message.error) waiting?.reject(new Error(message.error.message));
    else waiting?.resolve(message.result);
    return;
  }
  const { method, params, sessionId } = message;
  if (method === 'Page.screencastFrame') {
    send('Page.screencastFrameAck', { sessionId: params.sessionId }, sessionId).catch(() => {});
    if (sessionId !== current?.sessionId) return;
    const file = `${String(++count).padStart(6, '0')}.jpg`;
    writeFileSync(join(frames, file), Buffer.from(params.data, 'base64'));
    appendFileSync(index, `${(Date.now() / 1000).toFixed(3)}\t${file}\n`);
  } else if (method === 'Target.targetCreated' && params.targetInfo.type === 'page') {
    tabs.push(params.targetInfo.targetId);
    // A link that opens a tab, or a new tab from the agent: the audience follows it.
    if (started) follow(params.targetInfo.targetId).catch(() => {});
  } else if (method === 'Target.targetDestroyed') {
    const at = tabs.indexOf(params.targetId);
    if (at >= 0) tabs.splice(at, 1);
    if (current?.targetId === params.targetId) {
      current = null;
      if (tabs.length) follow(tabs.at(-1)).catch(() => {});
    }
  }
};

// The tab on show: Chrome lists the most recently used tab first.
const shown = (await (await fetch(`${cdp}/json/list`)).json()).find((target) => target.type === 'page');
await send('Target.setDiscoverTargets', { discover: true });
if (!shown) {
  console.error('no tab open in the debug Chrome');
  process.exit(1);
}
if (tabs.includes(shown.id)) tabs.splice(tabs.indexOf(shown.id), 1);
tabs.push(shown.id);
await follow(shown.id);
started = true;

// DIR/focus holds part of a URL: the recorder switches to that tab and brings it to the front.
const timer = setInterval(async () => {
  if (!existsSync(focusFile)) return;
  const part = readFileSync(focusFile, 'utf8').trim();
  rmSync(focusFile, { force: true });
  const list = await (await fetch(`${cdp}/json/list`)).json();
  const target = list.find((t) => t.type === 'page' && t.url.includes(part));
  if (!target) {
    console.error(`no tab whose URL contains ${part}`);
    return;
  }
  await send('Target.activateTarget', { targetId: target.id }).catch(() => {});
  await follow(target.id).catch((error) => console.error(error.message));
}, 300);

function stop() {
  clearInterval(timer);
  socket.close();
  process.exit(0);
}
process.on('SIGTERM', stop);
process.on('SIGINT', stop);
