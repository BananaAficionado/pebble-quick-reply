'use strict';

// The little manager that opens from the menu bar or tray icon.
const { invoke } = window.__TAURI__.core;
const app = document.getElementById('app');

function el(tag, props, ...children) {
  const [name, ...classes] = tag.split('.');
  const node = document.createElement(name || 'div');
  if (classes.length) node.className = classes.join(' ');
  for (const [k, v] of Object.entries(props || {})) {
    if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
    else if (k in node) node[k] = v;
    else node.setAttribute(k, v);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}
const act = (what) => invoke('act', { what });
const nf = (n) => Math.round(n).toLocaleString();
function ago(s, t) {
  const gone = Math.max(0, s.now - t);
  return gone < 60 ? 'just now' : gone < 3600 ? Math.floor(gone / 60) + ' min ago' : gone < 86400 ? Math.floor(gone / 3600) + ' h ago' : Math.floor(gone / 86400) + ' d ago';
}

function rows(s) {
  const on = Object.values(s.accounts).filter((a) => a.on), broken = on.filter((a) => !a.ok), ai = s.ai;
  const p = ai.providers[ai.kind], week = s.stats.periods['7'].total;
  const local = ai.kind === 'ollama' && s.model;
  const model = p ? (!p.ready || ai.problem ? ['bad', p.title + ' is having trouble'] : ['good', p.title])
    : local ? (s.servers.some((v) => v.up && v.models.includes(s.model)) ? ['good', 'On this computer'] : ['bad', 'Not ready']) : ['', 'Off'];
  return [
    ['phone', 'Phone', s.phone_seen && s.now - s.phone_seen < 86400 ? ['good', 'Seen ' + ago(s, s.phone_seen)] : ['warn', s.phone_seen ? 'Not seen today' : 'Not paired yet']],
    ['accounts', 'Accounts', broken.length ? ['bad', broken.length + ' offline'] : on.length ? ['good', on.length + ' connected'] : ['warn', s.demo ? 'Demo only' : 'None yet']],
    ['suggestions', 'AI model', model],
    ai.limit && p ? ['usage', 'AI usage', [100 * (ai.month.in + ai.month.out) / ai.limit >= 90 ? 'bad' : 'plain', (100 * (ai.month.in + ai.month.out) / ai.limit).toFixed(0) + '% of this month’s limit']]
      : ['usage', 'AI usage', ['plain', week.n ? nf(week.in + week.out) + ' tokens this week' : 'None this week']],
  ];
}

function toggle(name, text, on) {
  return el('label.toggle', null, el('span', null, text), el('input', { type: 'checkbox', checked: on, onchange: (e) => invoke('choose', { what: name, on: e.target.checked }) }), el('i'));
}

let told = '', drawn = '';
function draw(now) {
  const s = now.state;
  const status = now.starting ? ['warn', 'Starting…'] : !now.running ? (now.error ? ['bad', 'Stopped'] : ['', 'Paused']) : !s ? ['warn', 'Busy'] : ['good', 'Running'];
  const body = s ? el('nav', null, rows(s).map(([view, title, [look, text]]) => el('button.row', { type: 'button', onclick: () => act(view) },
    el('b', null, title), el('span.says' + (look && look !== 'plain' ? '.' + look : ''), null, text))))
    : el('.empty', null, now.error || (now.running || now.starting ? 'One moment…' : 'Your watch can’t reach this computer until you start it.'));
  app.replaceChildren(...[
    el('header', null, el('.grow', null, el('b', null, 'Quick Reply'), el('span.now' + (status[0] ? '.' + status[0] : ''), null, status[1])),
      el('button.power', { type: 'button', disabled: !!now.starting, onclick: async (e) => { e.currentTarget.disabled = true; drawn = ''; await act('power'); setTimeout(refresh, 300); } }, now.running ? 'Pause' : 'Start')),
    body,
    el('.buttons', null, el('button.main', { type: 'button', onclick: () => act('open') }, 'Open'), el('button', { type: 'button', disabled: !s, onclick: async () => {
      try { await invoke('send_test'); told = 'Sent. Open Quick Reply on your watch.'; } catch (e) { told = String(e); }
      drawn = '';
      refresh();
      setTimeout(() => { told = ''; drawn = ''; refresh(); }, 5000);
    } }, 'Send a test')),
    told && el('p.told', { role: 'status' }, told),
    el('.toggles', null, toggle('login', now.mac ? 'Open at login' : 'Start when you sign in', now.prefs.login), toggle('awake', 'Keep this computer awake', now.prefs.awake), now.mac && toggle('dock', 'Show in the Dock', now.prefs.dock)),
    el('footer', null, s && s.updates.available ? el('button.link.new', { type: 'button', onclick: () => act('updates') }, 'Update to ' + s.updates.latest) : el('small', null, 'Version ' + now.version), el('button.link', { type: 'button', onclick: () => act('quit') }, 'Quit')),
  ].filter(Boolean));
}

async function refresh() {
  const now = await invoke('glance'), key = JSON.stringify([now.running, now.starting, now.error, now.prefs, now.state && [rows(now.state), now.state.updates.latest]]);
  if (key !== drawn) { drawn = key; draw(now); }
}
// The app also calls refresh() when the server starts or stops.
addEventListener('focus', refresh);
setInterval(() => { if (document.hasFocus()) refresh(); }, 4000);
refresh();
