'use strict';

// Everything shown is put in as text, never as HTML, so a name or an error can't become part of the page.
const VIEWS = [['overview', 'Overview'], ['phone', 'Phone'], ['accounts', 'Accounts'], ['suggestions', 'Suggestions'], ['usage', 'AI usage'], ['activity', 'Activity'], ['settings', 'Settings']];
const KINDS = { yes_no: 'a yes or no question', choice: 'a choice', question: 'a question', forecast: 'a question about the weather', known: 'a question about your plans', check_in: 'a check-in', upset: 'someone upset', good_news: 'good news', thanks: 'thanks', bad_news: 'bad news', update: 'an update' };

const GUIDE = 'https://github.com/BananaAficionado/pebble-quick-reply/blob/main/docs/';

let state = null, view = 'overview', timer = null;
const app = document.getElementById('app');

function el(tag, props, ...children) {
  const [name, ...classes] = tag.split('.');
  const node = document.createElement(name || 'div');
  if (classes.length) node.className = classes.join(' ');
  for (const [k, v] of Object.entries(props || {})) {
    if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
    else if (k in node && k !== 'list') node[k] = v;
    else node.setAttribute(k, v);
  }
  node.append(...children.flat(9).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}
const pill = (text, look) => el('span.pill' + (look ? '.' + look : ''), null, text);
// One part of a page: what it is on the left, and what to do on the right.
const card = (title, about, status, ...body) => el('section', null,
  el('header', null, el('h2', null, title), status, about && el('p.dim.small', null, about)), el('.body', null, ...body));
// The same with its body below, for what needs the width.
const wide = (...parts) => { const node = card(...parts); node.classList.add('wide'); return node; };

function ago(t) {
  if (!t) return 'Never';
  const s = Math.max(0, state.now - t);
  if (s < 60) return 'Just now';
  if (s < 3600) return Math.floor(s / 60) + ' min ago';
  if (s < 86400) return Math.floor(s / 3600) + ' h ago';
  return Math.floor(s / 86400) + ' d ago';
}
function lasting(s) {
  if (s < 3600) return Math.max(1, Math.floor(s / 60)) + ' min';
  if (s < 172800) return Math.floor(s / 3600) + ' h';
  return Math.floor(s / 86400) + ' days';
}

const nf = (n) => Math.round(n).toLocaleString();
const secs = (ms) => (ms / 1000).toFixed(1) + ' s';
const money = (n) => '$' + (n && n < 0.1 ? n.toFixed(4) : n.toFixed(2));
// The desktop app opens these in the browser.
const out = (url, text) => el('a.ext', { href: url, target: '_blank', rel: 'noopener noreferrer' }, text);
// Asks before something that can't be undone. Not confirm(), which an app's window may not have.
function sure(text, yes) {
  return new Promise((done) => {
    const d = el('dialog.ask', { onclose: () => { d.remove(); done(d.returnValue === 'yes'); } }, el('p', null, text),
      el('.row', null, el('button.b.danger', { type: 'button', onclick: () => d.close('yes') }, yes), el('button.b', { type: 'button', onclick: () => d.close('') }, 'Cancel')));
    document.body.append(d);
    d.showModal();
  });
}

let toastTimer;
function toast(text) {
  const t = document.getElementById('toast');
  t.textContent = text;
  t.classList.add('on');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove('on'), 4000);
}

async function call(name, fields) {
  let r;
  try {
    r = await fetch('/api/' + name, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Quick-Reply': '1' }, body: JSON.stringify(fields || {}) });
  } catch (e) { throw new Error("The server isn't answering."); }
  const body = await r.json().catch(() => ({}));
  if (r.status === 401) { gate(true); throw new Error('Signed out.'); }
  if (!r.ok) throw new Error(body.error || 'That didn’t work.');
  return body;
}

// A button that runs something, shows it's busy, and says what went wrong beside it.
function action(text, look, run, error) {
  const b = el('button.b' + (look ? '.' + look : ''), { type: 'button' }, text);
  b.addEventListener('click', async () => {
    if (error) error.textContent = '';
    b.disabled = true;
    try { await run(b); } catch (e) { if (error && error.isConnected) error.textContent = e.message; else toast(e.message); }
    b.disabled = false;
  });
  return b;
}
function field(label, props, hint) {
  const input = el(props.rows ? 'textarea' : 'input', Object.assign({ id: 'f' + Math.random().toString(36).slice(2), autocomplete: 'off', spellcheck: false }, props));
  return { input, node: el('div', null, el('label', { htmlFor: input.id }, label, hint && el('span.dim', null, ' ' + hint)), input) };
}
// A row of choices, of which one is always picked.
function choose(label, options, picked, onpick) {
  const name = 'c' + Math.random().toString(36).slice(2);
  const inputs = options.map(([value]) => el('input', { type: 'radio', name, value, checked: value === picked, onchange: () => onpick(value) }));
  const node = el('fieldset.choose' + (options.some((o) => o[2]) ? '.long' : ''), null, el('legend', null, label), options.map(([, text, about], i) => el('label', null, inputs[i], el('span', null, text, about && el('small', null, about)))));
  onpick(picked);
  return { node, value: () => inputs.find((i) => i.checked).value };
}
function whereabouts() {
  const how = ' Your iPhone only shares it while the Pebble app is on screen, so the last place is kept for up to 3 days.';
  if (state.weather !== 'auto') return 'Your phone sends it to about 10 km, and asks your permission first.' + how;
  if (state.phone_place) return 'Your phone was last near ' + state.phone_place.replace(',', ', ') + '.' + how;
  if (state.place_refused) return 'Your phone didn’t share its location. Open the Pebble app, then Quick Reply on your watch. If that doesn’t help, allow location for both Pebble in iPhone Settings and Quick Reply in the Pebble app.';
  return 'Waiting for your phone. Open the Pebble app, then Quick Reply on your watch.';
}
// WhatsApp, Messenger and the like: the bridge decides each step of signing in, and this shows whatever it asks for.
const RISK = {
  whatsapp: 'WhatsApp’s terms don’t allow unofficial apps. The people who make this bridge say using it shouldn’t get you banned by itself, but nobody can promise that. New accounts and internet phone numbers are the most at risk.',
  messenger: 'Meta’s terms don’t allow unofficial apps. It may lock your Facebook account until you confirm it’s you, so turn on two-factor authentication first.',
  telegram: 'Telegram lets other apps sign in, but watches the accounts that use them and can ban one that looks automated. An account you’ve used for a while is safest. Don’t connect a new one. Its terms also limit using messages with AI, so suggested replies are off for Telegram unless you turn them on.',
  instagram: 'Meta’s terms don’t allow unofficial apps. It may lock your Instagram account until you confirm it’s you or change your password, so turn on two-factor authentication first. Don’t connect a new account, or one you can’t afford to lose.',
  discord: 'Discord forbids connecting an ordinary account to another program, and says it can end the account for it. The people who make this bridge say it shouldn’t look suspicious, but Discord may see it differently. Don’t connect an account you can’t afford to lose.',
  signal: 'Signal has no official way for other apps to connect. Its terms forbid using it in ways it hasn’t authorised, and it may end anyone’s access. The bridge’s guide doesn’t mention bans, but nobody can promise there are none.',
};
const RISK_KEEP = ' Quick Reply only sends a reply you pick, in a conversation that already exists.';
const WAYS = {
  qr: ['Scan a QR code', 'main'], phone: ['Use a phone number', ''],
  'messenger-lite-android': ['Sign in with Facebook', 'main'], facebook: ['Use a computer’s browser', ''],
  android: ['Sign in with Instagram', 'main'], instagram: ['Use a computer’s browser', ''], token: ['Use a computer’s browser', ''],
};
const ASKS = {
  'fi.mau.meta.messengerlite.email_password': 'Your usual Facebook sign-in. If you use two-factor authentication, the code comes next. It goes to Facebook through your own server, and your password isn’t kept.',
  'discord.token': [
    ['In Chrome on a computer, open a new Incognito window and sign in at ', 'discord.com/login', '.'],
    ['Press F12, or Option-Command-I on a Mac. In the panel that opens, choose ', 'Network', ' at the top.'],
    ['Type ', 'library', ' in the panel’s Filter box, then reload the page and click the row that appears.'],
    ['Under Request Headers, find ', 'authorization', '. Right-click its value and copy it.'],
    ['Paste it below. Then close the window, without signing out of Discord.']],
  'fi.mau.meta.instagram.credentials': 'Your usual Instagram sign-in. If you use two-factor authentication, the code comes next. It goes to Instagram through your own server, and your password isn’t kept.',
};
// Whose app and website a sign-in is for.
const META = { messenger: ['Facebook', 'facebook.com'], instagram: ['Instagram', 'instagram.com'] };
const CHATS = [['whatsapp', 'WhatsApp', 'As a linked device, like WhatsApp Web'], ['messenger', 'Messenger', 'As one more place you’re signed in'],
  ['telegram', 'Telegram', 'As one more device'], ['signal', 'Signal', 'As a linked device, like Signal Desktop'], ['instagram', 'Instagram', 'As one more place you’re signed in'],
  ['discord', 'Discord', 'As one more device']];
// Where each app has its scanner.
const SCAN = {
  whatsapp: 'WhatsApp, Settings, Linked Devices, Link a Device', telegram: 'Telegram, Settings, Devices, Link Desktop Device',
  signal: 'Signal, Settings, Linked devices, Link new device', discord: 'Discord, your picture, Scan QR Code',
};
// Those not set up on the server yet, each with the command that adds it.
function moreChats() {
  const rest = CHATS.filter(([name]) => !state.accounts[name].ready);
  return rest.length ? [card('More chat services', 'Each is optional', null, state.desktop
    ? el('p', null, rest.map(([, title]) => title).join(', ') + ': these need the server version, which runs in Docker. ', out(GUIDE + 'server.md', 'See how'), '. This computer can be the server.')
    : [el('p', null, 'Read ', out(GUIDE + 'server.md#chat-services', 'the risks'), ' first. To add one, run its command on the server:'), ...rest.map(([name, title]) => el('p', null, title, ': ', el('code', null, './quick-reply chats ' + name)))])] : [];
}
// Telegram gives each person who asks their own ID for an app, and the bridge can't start without one.
function telegramApp(error) {
  const id = field('api_id', { inputMode: 'numeric', placeholder: '12345678' }), hash = field('api_hash', { type: 'password', autocomplete: 'off', autocapitalize: 'off' });
  return [el('ol.steps', null, el('li', null, 'Open ', out('https://my.telegram.org/apps', 'my.telegram.org/apps'), ' and sign in with your phone number.'),
    el('li', null, 'Fill in the form. Any title and short name will do, such as Quick Reply and quickreply. Choose Desktop.'),
    el('li', null, 'Copy the two values below. They stay on your server.')), id.node, hash.node,
  el('.row', null, action('Save', 'main', async () => changed(await call('telegram_app', { app: id.input.value, secret: hash.input.value }), 'Saved.'), error))];
}
function chat(name, title, about) {
  const a = state.accounts[name], error = problem(), panel = el('.signin'), agree = el('input', { type: 'checkbox' });
  const [owner, site] = META[name] || [];
  let last = '';  // The step before, which is asked again when something was wrong with it.
  let current = 0;  // Goes up when something else is started, so an old wait can't draw over it.
  const send = (step, fields) => call('chat_next', { name, login: step.login, step: step.step, txn: step.txn, kind: step.kind, fields });
  const stop = (step) => action('Cancel', '', async () => { current++; panel.replaceChildren(ways); await call('chat_cancel', { name, login: step.login }).catch(() => {}); }, error);
  const fail = (e) => {
    panel.replaceChildren(ways);
    // The bridge's own words for this don't say what to do next.
    const stuck = owner && /this bridge doesn.t support yet|this bridge cannot safely complete|cannot display that check yet/.test(e.message), other = ways.querySelector('details');
    error.textContent = stuck ? owner + ' asked for a security check that can’t be done here. Open the ' + owner + ' app, approve anything it asks, then try once more. If it still refuses, use a computer’s browser instead.' : e.message;
    if (stuck && other) other.open = true;
  };
  const show = async (step, mine) => {
    if (mine !== current) return;
    if (step.done) return changed(step.state, 'Connected.');
    if (step.kind === 'display_and_wait') {
      panel.replaceChildren(el('p', null, step.text || 'Waiting…'), step.qr ? qr(step.qr) : step.code ? el('code.code.big', null, step.code) : '', el('.row', null, stop(step)));
      if (step.qr || step.code) panel.firstChild.after(el('p.dim.small', null, 'On your phone: ' + SCAN[name] + (step.code ? ', Link with phone number instead.' : '.')));
      try { await show(await send(step), mine); } catch (e) { if (mine === current) fail(e); }
      return;
    }
    const cookies = step.kind === 'cookies', again = step.step === last;
    last = step.step;
    const ask = (f) => {
      const options = (f.options || []).map((o) => (typeof o === 'string' ? [o, o] : [o.value, o.label || o.value]));
      if (f.type === 'select' && options.length) return choose(f.name, options, options.some(([v]) => v === f.default_value) ? f.default_value : options[0][0], () => {});
      const made = field(f.name, { type: f.type === 'password' ? 'password' : f.type === 'phone_number' ? 'tel' : 'text', autocomplete: { '2fa_code': 'one-time-code', username: 'username', password: 'current-password' }[f.type] || 'off', autocapitalize: 'off', placeholder: f.type === 'phone_number' ? '+61 400 000 000' : '' }, f.type === 'password' ? '' : f.description);
      return { node: made.node, value: () => (f.type === 'phone_number' ? made.input.value.replace(/[^+\d]/g, '') : made.input.value) };
    };
    const inputs = cookies ? [] : step.fields.map((f) => [f.id, ask(f)]);
    const paste = cookies && field('What you copied', { rows: 3, autocapitalize: 'off' });
    const asks = !again && ASKS[step.step];
    panel.replaceChildren(...[Array.isArray(asks) ? el('ol.steps', null, asks.map((parts) => el('li', null, parts.map((p, i) => (i % 2 ? el('b', null, p) : p))))) : (asks || step.text) && !cookies && el('p', null, asks || step.text),
      cookies && el('ol.steps', null, el('li', null, 'In Chrome on a computer, open a new Incognito window and sign in at ', el('b', null, site), '.'),
        el('li', null, 'Press F12, or Option-Command-I on a Mac. In the panel that opens, choose ', el('b', null, 'Network'), ' at the top.'),
        el('li', null, 'Reload the page, then type ', el('b', null, 'graphql'), ' in the panel’s Filter box.'),
        el('li', null, 'Right-click any row, then choose Copy, then ', el('b', null, 'Copy as cURL'), '.'),
        el('li', null, 'Paste it below. Then close the window, without signing out of ' + owner + '.')),
      (cookies || Array.isArray(asks)) && el('p.dim.small', null, 'What you copied works like your password, so only paste it here.'),
      ...(step.pictures || []).map((src) => el('img.captcha', { src, alt: 'The characters to type' })),
      ...inputs.map(([, f]) => f.node), paste && paste.node,
      el('.row', null, action('Continue', 'main', async () => {
        const fields = cookies ? pickCookies(paste.input.value, step.fields) : Object.fromEntries(inputs.map(([id, f]) => [id, f.value()]));
        let next;
        try { next = await send(step, fields); } catch (e) { return fail(e); }
        show(next, mine);
      }, error), stop(step))].filter(Boolean));
  };
  const begin = (way) => action(...WAYS[way], async () => {
    if (!agree.checked) throw new Error('Tick the box first.');
    const mine = ++current;
    last = '';
    show(await call('chat_start', { name, way }), mine);
  }, error);
  const ways = el('div', null, el('p.small', null, RISK[name] + RISK_KEEP),
    name === 'signal' && el('p.small', null, 'Messages that disappear are deleted here when their time is up, counted from when they were sent. If Signal offers to transfer your message history, choose not to.'),
    el('label.check', null, agree, ' I understand, and it’s my own account'),
    ...(name === 'signal' ? [el('.row', null, begin('qr'))]
      : name === 'discord' ? [el('.row', null, begin('qr')), el('details', null, el('summary.small', null, 'QR code not working?'),
        el('p.small', null, 'Discord sometimes asks for a CAPTCHA, which can’t be shown here. A computer’s browser can do it in five steps.'), begin('token'))]
      : name === 'whatsapp' ? [el('.row', null, begin('qr'), begin('phone'))]
      : name === 'telegram' ? [el('.row', null, begin('qr'), begin('phone')), el('details', null, el('summary.small', null, 'Wrong api_id or api_hash?'), telegramApp(error))]
      : [el('.row', null, begin(name === 'instagram' ? 'android' : 'messenger-lite-android')), el('details', null, el('summary.small', null, 'Password not working?'),
        el('p.small', null, owner + ' sometimes refuses it. First look for a “Was this you?” message from ' + owner + ', approve it, and try again. If it still won’t, a computer’s browser can do it in about five steps.'), begin(name === 'instagram' ? 'instagram' : 'facebook'))]));
  panel.append(ways);
  return card(title, about, accountStatus(a), a.connecting ? el('p', null, 'Connecting. This can take a minute, and this page will update.') : a.on && !a.ok ? el('p.error', null, 'Can’t connect: ' + a.error + '.') : null,
    a.on && 'suggest' in a && maySuggest(name, title, title + '’s terms limit using its messages with AI, so read them first.'),
    name === 'discord' && a.on && servers(),
    a.waits ? el('div', null, el('p.small', null, RISK[name] + RISK_KEEP), telegramApp(error)) : a.on ? el('.row', null, action('Disconnect', 'danger', async () => { if (await sure('Disconnect ' + title + '?', 'Disconnect')) changed(await call('chat_remove', { name }), 'Disconnected.'); }, error)) : panel, error);
}
// For a service that no model sees until this is ticked.
function maySuggest(name, title, note) {
  const companies = [...new Set([state.ai.kind, state.ai.fallback.kind].map((k) => (state.ai.providers[k] || {}).company).filter(Boolean))].join(' and ');
  const box = el('input', { type: 'checkbox', checked: state.accounts[name].suggest, onchange: async (e) => {
    try { changed(await call('chat_suggestions', { name, on: e.target.checked }), 'Saved.'); } catch (x) { e.target.checked = !e.target.checked; toast(x.message); }
  } });
  return el('label.check', null, box, el('span', null, 'Suggest replies to ' + title + ' messages', el('div.dim.small', null, 'Until you turn this on, no AI model sees anything from ' + title + '. '
    + (companies ? 'Once it’s on, the ' + title + ' messages you open go to ' + companies + ', and photos too if you’ve allowed those. ' : 'With a model on your own computer, they stay there. With a company’s model, they go to that company. ') + note)));
}
// Direct messages come by themselves. A server's channels only do once it's chosen.
function servers() {
  const error = problem(), list = el('.servers');
  const draw = (all) => list.replaceChildren(...(all.length ? all.map((s) => el('label.check', null, el('input', { type: 'checkbox', checked: s.on,
    onchange: async (e) => { error.textContent = ''; e.target.disabled = true; try { draw((await call('servers', { server: s.id, on: e.target.checked })).servers); toast('Saved.'); } catch (x) { e.target.checked = s.on; e.target.disabled = false; error.textContent = x.message; } } }), ' ' + s.name))
    : [el('p.small', null, 'None yet. Discord may still be connecting, so try again in a minute.')]));
  return [el('p.small', null, 'Direct messages appear by themselves. From a server you choose, you get posts that mention you or answer you, and threads you’re in.'),
    list, el('.row', null, action('Choose servers', '', async () => draw((await call('servers')).servers), error)), error];
}
// Slack: an app of your own, made from a manifest that says what it may do, and the two tokens it gives you.
function slack() {
  const a = state.accounts.slack, error = problem(), kept = a.saved && 'Saved. Leave empty to keep it';
  const user = field('User OAuth Token', { type: 'password', autocomplete: 'new-password', placeholder: kept || 'xoxp-…' });
  const listen = field('App-Level Token', { type: 'password', autocomplete: 'new-password', placeholder: kept || 'xapp-…' });
  const make = out('https://api.slack.com/apps?new_app=1', 'Make the Slack app'), b = (text) => el('b', null, text);
  // Slack fills the app in from its own address, which holds the whole manifest.
  fetch('/slack-manifest.json').then((r) => r.json()).then((m) => { make.href += '&manifest_json=' + encodeURIComponent(JSON.stringify(m)); }).catch(() => {});
  const steps = el('ol.steps', null,
    el('li', null, make, '. Sign in if it asks, choose your workspace, then press ', b('Next'), ' and ', b('Create'), '.'),
    el('li', null, 'Open ', b('Install App'), ', press ', b('Install to Workspace'), ', then ', b('Allow'), '. Copy the ', b('User OAuth Token'), '.'),
    el('li', null, 'Open ', b('Basic Information'), '. Under ', b('App-Level Tokens'), ', press ', b('Generate Token and Scopes'), ', name it anything, add ', b('connections:write'), ' and press ', b('Generate'), '. Copy that token.'),
    el('li', null, 'Paste both here.'));
  return card('Slack', 'Direct messages, mentions and threads you’re in', accountStatus(a), a.connecting ? el('p', null, 'Connecting. This page will update.') : a.on && !a.ok ? el('p.error', null, 'Can’t connect: ' + a.error + '.') : null,
    a.on ? el('details', null, el('summary', null, 'How to get the tokens'), steps) : steps, user.node, listen.node, error,
    el('.row', null, action(a.saved ? 'Test and save' : 'Test and connect', 'main', async () => changed(await call('save_slack', { user: user.input.value, app: listen.input.value }), 'Saved.'), error),
      a.saved && action('Disconnect', 'danger', async () => { if (await sure('Disconnect Slack? Its saved tokens are deleted.', 'Disconnect')) changed(await call('remove_slack'), 'Disconnected.'); }, error)),
    el('p.dim.small', null, a.on ? '' : 'Some workspaces need an administrator to approve the app. ', out(GUIDE + 'slack.md', 'What it shows, and where a reply goes'), '.'),
    a.on && maySuggest('slack', 'Slack', 'Check that your workplace allows it.'));
}
// Only the cookies that were asked for leave the browser, from whatever way they were copied.
function pickCookies(text, fields) {
  const out = {};
  for (const { id, required } of fields) {
    const found = new RegExp('(?:^|[\\s;\'"{,])' + id + '["\']?\\s*[=:]\\s*["\']?([^;\\s\'",}]+)').exec(text);
    if (!found && required === false) continue;
    if (!found) throw new Error('That doesn’t include ' + id + '. Copy it again once you’re signed in.');
    try { out[id] = decodeURIComponent(found[1]); } catch (e) { out[id] = found[1]; }
  }
  return out;
}
function qr(rows) {
  const ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns, 'svg'), path = document.createElementNS(ns, 'path'), size = rows.length + 8;
  svg.setAttribute('viewBox', '0 0 ' + size + ' ' + size); svg.setAttribute('class', 'qr'); svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', 'QR code');
  path.setAttribute('d', rows.map((row, y) => [...row].map((on, x) => (on === '1' ? 'M' + (x + 4) + ' ' + (y + 4) + 'h1v1h-1z' : '')).join('')).join(''));
  svg.append(path);
  return svg;
}
const problem = () => el('p.error', { role: 'alert' });
function changed(next, message) {
  state = next;
  draw();
  toast(next.message || message);
}

// What each account and model is up to, in one word.
function accountStatus(a) {
  if (!a.on) return pill('Not set up');
  if (a.connecting) return pill('Connecting', 'warn');
  return a.ok ? pill('Connected', 'good') : pill('Offline', 'bad');
}
const cloudAi = () => state.ai.providers[state.ai.kind];
const aiName = (kind) => (kind === 'ollama' ? 'Ollama' : (state.ai.providers[kind] || {}).title || kind);
function aiStatus() {
  if (state.ai.kind === 'off' || (state.ai.kind === 'ollama' && !state.model)) return ['', 'Off'];
  if (state.ai.kind === 'ollama') return state.servers.some((s) => s.up && s.models.includes(state.model)) ? ['good', 'Ready'] : ['bad', 'Not ready'];
  return !cloudAi().ready ? ['bad', 'Not ready'] : state.ai.problem ? ['bad', 'Having trouble'] : ['good', aiName(state.ai.kind)];
}
const paired = () => state.phone_seen && state.now - state.phone_seen < 86400;

// A made-up message, and how far it has got.
function trial() {
  const error = problem(), told = el('p.small', { role: 'status', hidden: true });
  const SAYS = {
    sent: 'Waiting for the watch. Open Quick Reply on it, or tap ▶ on your iPhone shortcut. It waits for 10 minutes.',
    shown: 'It’s on the watch. Now answer it.',
    closed: 'The watch app was closed before you answered, so the test is gone. Send another when you’re ready.',
    answered: 'Your answer came back. Everything from the watch to this server works.',
  };
  let round = 0;
  const follow = async (now, mine) => {
    while (mine === round) {
      told.hidden = false;
      const over = now.step === 'answered' || now.step === 'closed';
      told.textContent = !over && !now.left ? 'It timed out. Send another when you’re ready.' : SAYS[now.step];
      if (over || !now.left) return;
      await new Promise((r) => setTimeout(r, 1500));
      if (!told.isConnected) return;
      try { now = await call('test_step'); } catch (e) { return; }
    }
  };
  return card('Send a test message', 'A made-up message, to try the watch. Your answer isn’t sent to anyone.', null,
    el('.row', null, action('Send a test', 'main', async () => { follow(await call('send_test'), ++round); }, error)), told, error);
}

// The iPhone's part. config.html has the same steps, for the Pebble app.
function opening() {
  const steps = (...items) => el('ol.steps', null, items.map((parts) => el('li', null, [parts].flat().map((p, i) => (i % 2 ? el('b', null, p) : p)))));
  const part = (title, list) => [el('h3', null, title), list];
  const more = (title, ...body) => el('details', null, el('summary', null, title), ...body);
  return card('Open it when a message arrives', 'A shortcut on your iPhone opens Quick Reply on the watch. It needs iOS 27, and takes about three minutes.', null,
    el('p', null, 'When it’s done, it should look like this:'), el('img.phone', { src: '/shortcut.svg', alt: 'The finished shortcut. When I receive a notification from Messages, Messenger or WhatsApp. Launch Quick Reply on watch. Marker A is the arrow after the apps, B is the i at the bottom, and C is the play button.' }),
    part('Make the shortcut', steps(
      ['Install Quick Reply on the watch and open it once. Then open Apple’s ', 'Shortcuts', ' app on the iPhone.'],
      ['Tap ', '+', '. If it asks what the shortcut should do, tap ', 'Edit', ' at the top right.'],
      ['In the list of actions, tap ', 'Automation', ', then ', 'Notification', '.'],
      ['Tap ', 'App', ' and choose a messaging app, then tap ', '+', ' to add the others, such as WhatsApp or Slack. You don’t need a filter.'],
      ['Tap the search bar at the bottom, search for ', 'Launch Watch App', ' and add ', 'Launch Watch App on Watch', ', from Pebble.'],
      ['Tap ', 'Watch App', ' in that action and choose ', 'Quick Reply', '.'])),
    part('Make it run silently', steps(
      ['Tap the ', '›', ' after your apps, marked ', 'A', ' in the picture.'],
      ['Turn ', 'Automation', ' on.'],
      ['Turn ', 'Notify', ' off. This stops the banner each time the shortcut runs.'],
      ['If you see ', 'Confirm Before Run', ', turn it off too, or the iPhone asks you every time.'],
      ['Tap ', 'ⓘ', ' at the bottom, marked ', 'B', '. Then tap ', 'Privacy', ', and turn on ', 'Allow Running When Locked', '.'])),
    part('Try it', steps(
      ['Press ', 'Send a test', ' on this page, then tap ', '▶', ' in the shortcut, marked ', 'C', '. The test should open on the watch. If the iPhone asks for permission, choose ', 'Always Allow', '.'],
      ['Tap back. It saves by itself.'],
      ['In the Pebble app, open ', 'Notifications', ' and mute the same messaging apps, so each message shows once. They still alert you on the iPhone.'],
      ['Lock the iPhone and have someone message you.'])),
    more('Still getting a banner, or nothing opens?', el('ul', null,
      el('li', null, 'A banner on every message: open the shortcut, tap › beside the trigger and check that Notify is off. Each shortcut has its own switch.'),
      el('li', null, 'Nothing opens: check that Automation is on in the same place, and that the messaging app is allowed to send notifications in the iPhone’s Settings.'),
      el('li', null, 'Works unlocked only: check Allow Running When Locked.'),
      el('li', null, 'Leave notifications on for the messaging app itself. Without them there is nothing to start the shortcut.'))),
    more('On iOS 26 or earlier', el('p', null, 'Only Messages can open Quick Reply by itself. In Shortcuts, tap Automation, then +, then Message. Set Message Contains to a single space, choose Run Immediately and turn Notify When Run off. Tap Next and add Launch Watch App on Watch. For other apps, open Quick Reply on the watch yourself.')));
}

const RELEASES = 'https://github.com/BananaAficionado/pebble-quick-reply/releases/latest';
function updatesCard() {
  const u = state.updates, error = problem(), hint = el('p.dim.small'), byHand = state.desktop ? 'Install the new version over this one. Your settings are kept.' : 'This version needs more than its own files. In Docker, TrueNAS or another app manager, pull the image again and restart it.';
  const says = {
    auto: u.silent ? 'Checks once a day, and installs when your watch hasn’t been used for 10 minutes. Quick Reply is away for a few seconds.' : u.how ? 'Installing needs this computer’s password, so you’ll be told instead, with a button to install.' : 'This copy can’t replace itself, so you’ll be told instead.',
    notify: 'Checks once a day. ' + (state.desktop ? 'You’ll get a notification.' : 'This page will say so.'), off: 'Never checks by itself. You can still check here.' };
  const pick = choose('When there’s a new version', [['auto', 'Install automatically'], ['notify', 'Tell me'], ['off', 'Don’t check']], u.mode, async (mode) => {
    hint.textContent = says[mode];
    if (mode === state.updates.mode) return;
    error.textContent = '';
    try { state = await call('save_updates', { mode }); toast('Saved.'); } catch (e) { error.textContent = e.message; }
  });
  const status = u.installing ? pill('Installing', 'warn') : u.available ? pill(u.latest + ' is out', 'warn') : u.checked ? pill('Up to date', 'good') : null;
  return card('Updates', 'You have version ' + state.version + (u.checked ? '. Checked ' + ago(u.checked).toLowerCase() : ''), status, pick.node, hint,
    u.installing ? el('p', null, 'Installing version ' + u.latest + '. ' + (state.desktop ? 'Quick Reply will close and open again.' : 'You’ll need to sign in again.')) : u.problem && !u.by_hand && el('p.error', null, u.problem + '.'), u.available && u.by_hand && el('p', null, byHand), error,
    !u.installing && el('.row', null, u.available && !u.by_hand && action('Install ' + u.latest, 'main', async () => { changed(await call('install_update'), 'Installing…'); returning(); }, error),
      action('Check now', '', async () => { const next = await call('check_updates'); changed(next, next.updates.available ? 'Version ' + next.updates.latest + ' is out.' : 'You have the latest version.'); }, error),
      out(RELEASES, u.available && u.by_hand ? 'Get it' : 'What’s new')),
    !state.desktop && el('p.dim.small', null, 'This updates Quick Reply itself. Ollama and the bridges to WhatsApp and other chat services are updated separately.'));
}
// A server is gone for a moment while it starts as the new version. This page has to come from that one too.
async function returning() {
  if (state.desktop) return;
  const was = state.version;
  for (let i = 0; i < 90; i++) {
    await new Promise((done) => setTimeout(done, 2000));
    try {
      const next = await call('state');
      if (!next.updates.installing || next.version !== was) return state && changed(next, next.updates.problem ? 'That didn’t work.' : 'Done.');
    } catch (e) { if (!state) return location.reload(); }
  }
}

const pages = {
  overview() {
    const a = state.accounts, on = Object.values(a).filter((x) => x.on), broken = on.filter((x) => !x.ok);
    const services = on.length ? (broken.length ? ['bad', broken.length + ' offline'] : ['good', on.length + ' connected']) : state.demo ? ['warn', 'Demo only'] : ['bad', 'None yet'];
    const model = aiStatus();
    const phone = paired() ? ['good', 'Seen ' + ago(state.phone_seen).toLowerCase()] : ['warn', state.phone_seen ? 'Not seen today' : 'Not seen yet'];
    const todo = [
      state.updates.available && ['Update to version ' + state.updates.latest, state.updates.installing ? 'Installing now.' : 'You have ' + state.version + '. Your settings are kept.', 'settings'],
      state.desktop && !state.found.tailscale && !state.address && ['Get Tailscale', 'It’s free, and lets your phone reach this computer when you’re out. Without it, Quick Reply works on your home Wi-Fi only.', 'phone'],
      !state.phone_seen && ['Pair your phone', 'Copy the pairing code into the Pebble app.', 'phone'],
      !on.length && ['Connect an account', state.demo ? 'You’re seeing made-up conversations until you do.' : 'Nothing to show on the watch until you do.', 'accounts'],
      model[0] === 'bad' && ['Get the AI model working', state.ai.problem ? state.ai.problem + '.' : 'Until then the watch offers dictation and your quick replies.', 'suggestions'],
      model[1] === 'Off' && !state.stats.periods['90'].total.n && ['Choose an AI model, if you want one', 'It suggests three replies to each message. Dictation and quick replies work without it.', 'suggestions'],
    ].filter(Boolean);
    const link = (to, title, about, look) => el('li', null, el('a.go', { href: '#' + to }, el('span.grow', null, el('b', null, title), about && el('span.dim.small', null, about)), look));
    const works = paired() && on.length && !broken.length;
    return [
      el('.hero', null, el('div', null, el('h1', null, works ? 'Your watch can reply' : on.length ? 'Something needs a look' : 'Reply from your wrist'),
        el('p', null, works ? 'Messages reach the watch, and your answers go back.' : on.length ? 'The watch can’t show every message until it’s sorted out.' : 'Each message opens on the watch with replies to pick from. A few steps are left.')),
        el('.watch', { 'aria-hidden': 'true' }, el('i'), el('img', { src: '/watch.png', alt: '' }))),
      todo.length ? card('To do', null, null, el('ul.links', null, todo.map(([t, d, to]) => link(to, t, d)))) : null,
      card('Connections', 'Everything a message passes through', null, el('ul.links', null, [
        link('phone', 'Phone and watch', null, pill(phone[1], phone[0])), link('settings', state.desktop ? 'This computer' : 'This server', null, pill('Running for ' + lasting(state.uptime), 'good')),
        link('accounts', 'Accounts', null, pill(services[1], services[0])), link('suggestions', 'AI model', null, pill(model[1], model[0]))])),
      card('Lately', 'It never says who wrote, or what', null, eventList(state.events.slice(0, 5)),
        el('p.dim.small', null, nf(state.replies) + (state.replies === 1 ? ' reply' : ' replies') + ' sent since it started. ' + nf(state.conversations) + ' conversations in view.')),
    ];
  },

  phone() {
    const box = el('div'), error = problem();
    const found = [state.found.tailscale && ['tailscale', 'Tailscale, anywhere'], state.found.home && ['home', 'Home Wi-Fi only']].filter(Boolean);
    const saved = state.address && ![state.found.tailscale, state.found.home].includes(state.address);
    const ways = (saved ? [['saved', state.address.startsWith('https:') ? 'Your web address' : state.address]] : []).concat(found);
    let by = '';
    const pass = field('This page’s password', { type: 'password', autocomplete: 'current-password' });
    const renewed = async () => {
      await call('new_key', { password: pass.input.value });
      reveal(await call('pairing_code', { by }));
      pass.input.value = '';
      renew.hidden = true;
      toast('Done. Phones paired with the old code are locked out.');
    };
    const renew = el('div', { hidden: true }, pass.node, el('.row', null, action('Make a new code', 'danger', renewed, error)));
    function reveal(made) {
      box.replaceChildren(...[made.qr && qr(made.qr), made.qr && el('p.small', null, 'Point the iPhone’s camera at this and tap the link. It opens a page with a button that copies the code.' + (by === 'tailscale' || !made.code.startsWith('https:') ? ' Tailscale has to be on.' : '')),
        !made.qr && el('p.small', null, 'Copy this to your iPhone. If it’s signed in to the same Apple Account as a Mac, copy here and paste there. A QR code isn’t offered for Wi-Fi, where others on the network could tamper with it.'),
        el('details', { open: !made.qr }, el('summary', null, 'The code itself'), el('span.code', null, made.code)),
        el('.row', null, action('Copy', 'main', () => copy(made.code)), action('Hide', '', () => box.replaceChildren(show()))),
        el('p.dim.small', null, 'Whoever has this can read and answer your messages. Treat it like a password.')].filter(Boolean));
    }
    const show = () => el('.row', null, action('Show the pairing code', 'main', async () => reveal(await call('pairing_code', { by })), error));
    const reach = ways.length > 1 && choose('How the phone gets here', ways, ways[0][0], (v) => { by = v; box.replaceChildren(show()); });
    if (!reach) { by = ways.length ? ways[0][0] : ''; box.append(show()); }
    return [
      head('Phone', 'Links the Pebble app on your iPhone to this ' + (state.desktop ? 'computer.' : 'server.')),
      state.desktop && !state.found.tailscale && !saved && card('Reach it from anywhere', 'Free, and your phone needs it to reach this computer away from home', pill('Recommended', 'warn'),
        el('ol.steps', null, el('li', null, 'Install ', out('https://tailscale.com/download', 'Tailscale'), ' on this computer and sign in.'), el('li', null, 'Install Tailscale on your iPhone, with the same account, and leave it on.'), el('li', null, 'Come back here. A Tailscale choice appears below.')),
        el('p.dim.small', null, 'Can’t use Tailscale? ', out(GUIDE + 'cloudflare.md', 'Cloudflare works too'), '.')),
      [card('Pair', null, paired() ? pill('Seen ' + ago(state.phone_seen).toLowerCase(), 'good') : pill('Not seen yet', 'warn'),
          el('ol.steps', null, el('li', null, 'Show the pairing code and get it onto your iPhone.'), el('li', null, 'In the Pebble app, open Quick Reply’s settings.'), el('li', null, 'Paste the code and tap Pair.')),
          reach && reach.node, box, error),
        card('Lost a phone?', 'Make a new code to lock it out. You’ll need to pair again.', null,
          el('.row', null, action('Make a new code…', '', async () => {
            if (!state.desktop) { renew.hidden = false; pass.input.focus(); } else if (await sure('Make a new pairing code? Every paired phone is locked out until you pair it again.', 'Make a new code')) await renewed();
          }, error)), renew)],
      trial(),
      opening(),
    ];
  },

  accounts() {
    const account = (name, title, about, where, secret, help) => {
      const a = state.accounts[name], error = problem();
      const w = field(where[0], { value: a.where, placeholder: where[1], type: where[2], autocapitalize: 'off' });
      const s = field(secret, { type: 'password', autocomplete: 'new-password', placeholder: a.saved ? 'Saved. Leave empty to keep it' : '' });
      return card(title, about, accountStatus(a), a.on && !a.ok ? el('p.error', null, 'Can’t connect: ' + a.error + '.') : null, w.node, s.node, error,
        el('.row', null, action(a.saved ? 'Test and save' : 'Test and connect', 'main', async () => changed(await call('save_account', { name, where: w.input.value, secret: s.input.value }), 'Saved.'), error),
          a.saved && action('Disconnect', 'danger', async () => { if (await sure('Disconnect ' + title + '? Its saved password is deleted.', 'Disconnect')) changed(await call('remove_account', { name }), 'Disconnected.'); }, error)), help);
    };
    return [
      head('Accounts', 'Where messages come from. Nothing is saved until it has connected.'),
      [account('imessage', 'iMessage', 'Through BlueBubbles, on a Mac that stays on', ['BlueBubbles address', state.desktop ? 'http://127.0.0.1:1234' : 'http://100.x.y.z:1234', 'text'], 'BlueBubbles password',
          [el('p.dim.small', null, state.desktop ? ['If BlueBubbles is on this Mac, use http://127.0.0.1:1234. For another Mac, use its Tailscale address. ', out(GUIDE + 'imessage.md', 'How to set up BlueBubbles')] : 'Use the Mac’s Tailscale address, so the password never crosses a network unprotected.'),
            state.accounts.imessage.on && el('label.check', null, el('input', { type: 'checkbox', checked: state.accounts.imessage.filtered,
              onchange: async (e) => { try { changed(await call('show_filtered', { on: e.target.checked }), 'Saved.'); } catch (x) { e.target.checked = !e.target.checked; toast(x.message); } } }),
              el('span', null, 'Show chats that Messages filters', el('div.dim.small', null, 'Such as verification codes, deliveries and unknown senders. They stay in Messages either way.')))]),
        account('gmail', 'Gmail', 'Your primary inbox', ['Gmail address', 'you@gmail.com', 'email'], 'App password',
          el('p.dim.small', null, 'Not your Google password. Turn on 2-step verification, then make one at myaccount.google.com/apppasswords.'))],
      slack(), ...CHATS.filter(([name]) => state.accounts[name].ready).map((one) => chat(...one)), ...moreChats(),
      card('Demo conversations', 'Made-up people, to try the watch app safely', state.demo ? pill('On', 'warn') : pill('Off'),
        el('.row', null, action(state.demo ? 'Turn off' : 'Turn on', '', async () => changed(await call('demo', { on: !state.demo }), state.demo ? 'Demo off.' : 'Demo on.')),
          state.demo && action('Send a demo message', '', async () => changed(await call('demo_message'), 'A new demo message has arrived.')))),
    ];
  },

  suggestions() {
    const e1 = problem(), e3 = problem(), e4 = problem(), e5 = problem(), result = el('div');
    const cal = field('Private iCal address', { type: 'password', placeholder: 'https://…/basic.ics' });
    const place = field('Town', { value: state.place, placeholder: 'Melbourne' }, 'or latitude, longitude');
    const about = el('p.dim.small');
    const where = choose('Where', [['auto', 'My phone'], ['manual', 'Set place'], ['off', 'Off']], state.weather, (mode) => {
      place.node.hidden = mode !== 'manual';
      about.textContent = mode === 'auto' ? whereabouts() : mode === 'manual' ? 'The name goes to Open-Meteo to find the place.' : 'Suggestions won’t mention the weather.';
    });
    const canned = field('One per line, up to 10', { rows: 6, value: state.canned.join('\n'), spellcheck: true });
    const say = field('A message someone might send', { placeholder: 'Are you free for dinner tonight?', spellcheck: true });
    const go = action('Try it', 'main', async () => {
      result.replaceChildren(el('p.dim', null, 'Thinking…'));
      let r;
      try { r = await call('try_message', { text: say.input.value }); } catch (e) { result.replaceChildren(); throw e; }
      const used = r.why.facts && r.why.facts.length ? 'Used: ' + r.why.facts.join(' ') : r.why.plans ? 'Checked your calendar or the weather.' : 'Didn’t need your calendar or the weather.';
      result.replaceChildren(el('.replies', null, r.replies.map((t) => el('div', null, t))),
        el('p.dim.small', null, r.why.kind === 'secret' ? 'It looks like it’s about a password or code, so nothing is suggested.' : 'Read as ' + (KINDS[r.why.kind] || 'a message') + '. ' + used + (r.why.fallback ? ' Answered by the fallback model: ' + r.why.fallback + '.' : '') + ' Took ' + secs(r.ms) + (r.why.tokens ? ' and ' + nf(r.why.tokens) + ' tokens.' : '.')));
    }, e1);
    say.input.addEventListener('keydown', (e) => { if (e.key === 'Enter') go.click(); });
    return [
      head('Suggestions', 'The three replies offered for each message.'),
      aiCard(),
      aiStatus()[1] !== 'Off' && aiCard(true),
      card('Try it', cloudAi() || state.ai.providers[state.ai.fallback.kind] ? 'Goes to the same models as a real message would. No one else gets it.' : 'Only tries the suggestions. No message is sent.', null, say.node, e1, el('.row', null, go), result),
      [card('Calendars', 'Used only when a message is about a day or time', pill(state.calendars.length ? state.calendars.length + ' added' : 'None', state.calendars.length ? 'good' : ''),
            el('ul.list', null, state.calendars.map((name, index) => el('li', null, el('.grow', null, name), el('span.end', null, action('Remove', 'danger', async () => changed(await call('remove_calendar', { index }), 'Removed.'), e3))))),
            cal.node, el('p.dim.small', null, 'Google: Settings, your calendar, Integrate calendar, Secret address in iCal format. Outlook: Settings, Shared calendars, Publish a calendar. iPhone: in Calendar, tap Calendars, the ⓘ beside an iCloud calendar, Public Calendar, Share Link. Replies only ever say busy or free.'), e3,
            el('.row', null, action('Add calendar', 'main', async () => changed(await call('add_calendar', { url: cal.input.value }), 'Added.'), e3))),
          card('Weather', 'From Open-Meteo, which gets your position to about 10 km', state.weather === 'auto' && !state.phone_place ? pill('Waiting') : state.weather === 'off' ? pill('Off') : pill('On', 'good'),
            where.node, place.node, about, e4, el('.row', null, action('Save', 'main', async () => changed(await call('save_weather', { mode: where.value(), place: place.input.value }), 'Saved.'), e4)))],
      state.demo && !state.calendars.length && state.weather === 'off' && el('p.dim.small', null, 'The demo uses a made-up calendar and forecast until you add your own.'),
      card('Quick replies', 'Always offered on the watch, below the suggestions', null, canned.node, e5,
        el('.row', null, action('Save', 'main', async () => changed(await call('save_canned', { canned: canned.input.value.split('\n') }), 'Saved.'), e5))),
    ];
  },

  activity() {
    return [head('Activity', 'Since the server last started. It never says who wrote, or what.'), el('section.wide', null, eventList(state.events))];
  },

  usage() {
    const { periods, daily } = state.stats, ai = state.ai, cloud = cloudAi();
    const box = el('div'), models = el('div'), plan = el('div'), e1 = problem(), e2 = problem();
    const per = (m) => (m.n ? (m.in + m.out) / (m.n + m.failed) : 0);
    const range = (least, most, say) => (least === null ? '' : least === most ? '' : say(least) + ' to ' + say(most));
    const tile = (title, value, about) => el('div', null, el('dt.small', null, title), el('dd', null, value), el('dd.dim.small', null, about));
    const pick = choose('Over', [['1', 'Today'], ['7', '7 days'], ['30', '30 days'], ['90', '90 days']], usagePeriod, (days) => {
      usagePeriod = days;
      const { total: t, models: list } = periods[days];
      box.replaceChildren(el('dl.stats', null,
        tile('Messages answered', nf(t.n), t.failed ? nf(t.failed) + ' got no suggestions' : ''),
        tile('Average time', t.n ? secs(t.ms / t.n) : '–', range(t.ms_min, t.ms_max, secs)),
        tile('Tokens per message', t.n ? nf(per(t)) : '–', range(t.tokens_min, t.tokens_max, nf)),
        tile('Tokens in all', nf(t.in + t.out), t.in + t.out ? nf(t.in) + ' read, ' + nf(t.out) + ' written' : '')));
      models.replaceChildren(list.length ? el('.scroll', null, el('table', null, el('thead', null, el('tr', null, ['Model', 'Answered', 'Failed', 'Fastest', 'Average', 'Slowest', 'Tokens', 'Most in one'].map((h) => el('th', { scope: 'col' }, h)))),
        el('tbody', null, list.map((m) => el('tr', null, el('th', { scope: 'row' }, m.model, el('div.dim.small', null, aiName(m.provider))),
          [nf(m.n), nf(m.failed), m.n ? secs(m.ms_min) : '–', m.n ? secs(m.ms / m.n) : '–', m.n ? secs(m.ms_max) : '–', nf(m.in + m.out), m.tokens_max === null ? '–' : nf(m.tokens_max)].map((v) => el('td', null, v)))))))
        : el('p.dim', null, 'Nothing yet. This fills in as messages are answered.'));
    });
    const limit = field('Most tokens a month', { value: ai.limit ? nf(ai.limit) : '', inputMode: 'numeric', placeholder: 'No limit' });
    const admin = field('Admin key', { type: 'password', autocomplete: 'off', placeholder: cloud && cloud.admin ? 'Saved. Leave empty to keep it' : '' });
    const savePlan = (on) => action(on ? 'Show it' : 'Stop showing it', on ? 'main' : '', async () => changed(await call('save_plan', { on, key: admin.input.value }), 'Saved.'), e2);
    if (cloud && ai.usage && cloud.plan) {
      plan.append(el('p.dim', null, 'Asking ' + cloud.title + '…'));
      call('plan').then((r) => plan.replaceChildren(...planUsage(r.plan, cloud)), (e) => plan.replaceChildren(el('p.error', null, e.message)));
    }
    const WHERE = {
      claude: ['Needs an Admin API key, which organizations can make in the ', out('https://platform.claude.com/settings/admin-keys', 'Claude Console'), '. Accounts for one person don’t have them.'],
      openai: ['Needs an Admin key, from ', out('https://platform.openai.com/settings/organization/admin-keys', 'OpenAI’s settings'), '. Give it read access to usage only.'],
      openrouter: ['Uses the key you already saved.'],
      cloudflare: ['Uses the token you already saved, if it also has the permission ', el('b', null, 'Account Analytics: Read'), '.'],
      gemini: ['Google doesn’t tell apps this. See it in ', out('https://aistudio.google.com/usage', 'AI Studio'), '.'],
      custom: ['There’s no standard way to ask a server this. Look on its own website.'],
    };
    return [
      head('AI usage', 'How quick the model is, and what it uses. Only numbers are kept, for 90 days: never a message, a reply or a name.'),
      pick.node, box,
      wide('Tokens each day', 'The last 30 days', null, bars(daily)),
      wide('By model', null, null, models),
      cloud ? [card('Your ' + cloud.title + ' plan', 'How much is used, and how much of that is Quick Reply', null, plan,
          !(ai.usage && cloud.plan) && el('p.small', null, WHERE[ai.kind]), cloud.plan === 'admin' && !ai.usage && admin.node, e2, cloud.plan && el('.row', null, savePlan(!ai.usage))),
        card('Monthly limit', 'Quick Reply stops asking ' + cloud.title + ' once it gets here', null,
          ai.limit ? [meter(100 * (ai.month.in + ai.month.out) / ai.limit), el('p.small', null, nf(ai.month.in + ai.month.out) + ' of ' + nf(ai.limit) + ' tokens this month (' + (100 * (ai.month.in + ai.month.out) / ai.limit).toFixed(1) + '%)')] : el('p.small', null, nf(ai.month.in + ai.month.out) + ' tokens so far this month.'),
          limit.node, el('p.dim.small', null, 'Months are counted in UTC. Dictation and quick replies carry on.'), e1,
          el('.row', null, action('Save', 'main', async () => changed(await call('save_limit', { tokens: limit.input.value }), 'Saved.'), e1)))] : null,
      el('.row', null, action('Clear these figures', 'danger', async () => { if (await sure('Clear all the figures on this page? They can’t be brought back.', 'Clear')) changed(await call('clear_stats'), 'Cleared.'); })),
    ];
  },

  settings() {
    const e1 = problem(), e2 = problem();
    const address = state.desktop ? field('Web address', { value: state.address, placeholder: 'https://reply.example.com', autocapitalize: 'off' }, 'only if you use Cloudflare')
      : field('This server’s address', { value: state.address, placeholder: '100.x.y.z', autocapitalize: 'off' }, 'as your phone reaches it, or https://… through Cloudflare');
    const zone = field('Time zone', { value: state.timezone, placeholder: Intl.DateTimeFormat().resolvedOptions().timeZone });
    const old = field('Current password', { type: 'password', autocomplete: 'current-password' });
    const next = field('New password', { type: 'password', autocomplete: 'new-password' }, 'at least 10 characters');
    return [
      head('Settings', 'Changes take effect straight away.'),
      [card(state.desktop ? 'This computer' : 'Server', 'Version ' + state.version, pill('Running', 'good'), address.node, !state.desktop && zone.node, e1,
          el('.row', null, action('Save', 'main', async () => changed(await call('save_basics', { address: address.input.value, timezone: zone.input.value }), 'Saved.'), e1)),
          el('p.dim.small', null, state.desktop ? ['Leave this empty unless you use ', out(GUIDE + 'cloudflare.md', 'Cloudflare'), '. The computer’s own addresses are found by themselves. After changing it, pair again.'] : 'Changing the address changes the pairing code, so pair again afterwards.')),
        !state.desktop && card('This page’s password', 'Signs out everywhere when it changes', null, old.node, next.node, e2,
          el('.row', null, action('Change password', 'main', async () => { await call('change_password', { old: old.input.value, new: next.input.value }); toast('Changed. Sign in again.'); gate(true); }, e2)))],
      updatesCard(),
      state.desktop ? card('Backing up', null, null,
        el('p', null, 'Everything you’ve set is in one folder. To see it, choose ', el('b', null, 'Show the Data Folder'), ' from the menu of Quick Reply’s icon (right-click it). It holds your keys and passwords, so keep any copy private. Messages are never stored.'))
      : card('Moving and backing up', null, null,
        el('p', null, 'All settings are in the ', el('code', null, 'data'), ' folder beside the server. Copy the whole folder to move it to another computer, then run ', el('code', null, './quick-reply setup NEW_ADDRESS'), '. In TrueNAS or another app manager, move the app’s data storage instead. Messages are never stored.')),
    ];
  },
};

let usagePeriod = '7';
// What each provider needs, and where to get it.
const AI_HELP = {
  claude: ['Make a key in the ', ['https://platform.claude.com/settings/keys', 'Claude Console'], '. It’s paid for by use: a Claude Pro or Max plan doesn’t cover it.'],
  openai: ['Make a key in ', ['https://platform.openai.com/api-keys', 'OpenAI’s settings'], '. It’s paid for by use: a ChatGPT plan doesn’t cover it.'],
  gemini: ['Make a key in ', ['https://aistudio.google.com/apikey', 'Google AI Studio'], '. If you use the free tier, Google may use what’s sent to improve its products. With billing on, it doesn’t.'],
  openrouter: ['Make a key in ', ['https://openrouter.ai/settings/keys', 'OpenRouter’s settings'], '. Quick Reply asks it to use only companies that don’t keep or train on what’s sent.'],
  cloudflare: ['Everyone gets 10,000 neurons free each day, enough for hundreds of messages with this model. Make a token in the ', ['https://dash.cloudflare.com/?to=/:account/api-tokens', 'Cloudflare dashboard'], ' with the permission Workers AI: Read. Add Account Analytics: Read to see your usage here.'],
  custom: ['Any server that speaks OpenAI’s chat API: Groq, Mistral, LM Studio, llama.cpp and others. On your own network it can do without a key.'],
};
// Which of the services that ask first have been let in, for the warning about cloud models.
function included() {
  const names = [['slack', 'Slack'], ...CHATS].filter(([n]) => state.accounts[n].on && state.accounts[n].suggest).map(([, title]) => title);
  return names.length ? ' ' + names.join(' and ') + (names.length > 1 ? ' are' : ' is') + ' included, as you chose under Accounts.' : '';
}
// The main model, or with `spare` the one that steps in for it.
function aiCard(spare) {
  const panel = el('div'), error = problem(), ai = state.ai, pull = state.pull, main = ai.kind, now = spare ? ai.fallback.kind || 'off' : main;
  const ABOUT = { claude: 'Anthropic. Pay for use', openai: 'OpenAI. Pay for use', gemini: 'Google. Has a free tier', openrouter: 'Many companies’ models', cloudflare: 'Some free use each day', custom: 'Any that speaks OpenAI’s API' };
  const options = [['off', 'None', spare ? 'Only the main model' : 'Dictation and quick replies'], ['ollama', state.desktop ? 'This computer' : 'Your own server', spare && main === 'ollama' ? 'A different model' : 'Ollama. Free and private'],
    ...Object.entries(ai.providers).filter(([k]) => !spare || k !== main).map(([k, p]) => [k, p.title, ABOUT[k]])];
  const off = () => spare ? [el('p', null, 'If the main model fails, nothing is suggested for that message.'), error,
    now !== 'off' && el('.row', null, action('Turn the fallback off', 'main', async () => changed(await call('no_fallback'), 'Off.'), error))] : [el('p', null, 'No suggestions. Dictation and your quick replies still work.'), error,
    ai.kind !== 'off' && el('.row', null, action('Turn suggestions off', 'main', async () => changed(await call('ai_off'), 'Off.'), error))];
  const local = () => {
    const wanted = spare ? ai.fallback.model : state.model, using = now === 'ollama';
    const model = field('Model', { value: wanted || (spare && main === 'ollama' ? '' : state.model || 'qwen3:1.7b'), autocapitalize: 'off' }, spare && main === 'ollama' ? 'not ' + state.model + ', which is the main one' : '');
    const urls = state.servers.map((s) => s.url).join('\n') || (state.desktop ? 'http://127.0.0.1:11434' : '');
    const servers = field('Ollama servers', { value: urls, rows: 2, autocapitalize: 'off' }, 'one per line, tried in order');
    servers.input.style.minHeight = '64px';
    const photos = el('input', { type: 'checkbox', checked: spare ? ai.fallback.pictures : ai.pictures });
    return [el('p', null, 'The model runs in ', out('https://ollama.com/download', 'Ollama'), ', which is free, and nothing leaves your own computers. The one suggested here needs about 3 GB of memory.'),
      state.desktop && !state.servers.some((s) => s.up) && el('ol.steps.top', null, el('li', null, 'Install ', out('https://ollama.com/download', 'Ollama'), ' and open it once.'), el('li', null, 'Press Save below.'), el('li', null, 'Press Download, which appears once Ollama answers. It’s about 1.4 GB.')),
      using && el('ul.list', null, state.servers.map((s) => el('li', null, el('span.dot' + (s.up ? '' : '.bad')), el('.grow', null, s.url, el('p.dim.small', null, !s.up ? 'Not answering' : s.models.includes(wanted) ? 'Has the model' : 'Doesn’t have ' + wanted)),
        s.up && !s.models.includes(wanted) && wanted && !(pull && !pull.error) ? el('span.end', null, action('Download', 'main', async () => changed(await call('download_model', { url: s.url, spare }), 'Downloading.'), error)) : null))),
      pull && using ? (pull.error ? el('p.error', null, 'Download failed: ' + pull.error) : el('div', null, el('p.dim.small', null, 'Downloading ' + pull.model + ': ' + pull.percent + '%'), bar(pull.percent))) : null,
      servers.node, model.node,
      el('label.check', null, photos, el('span', null, 'Let it look at photos', el('div.dim.small', null, 'Only for models that can, such as qwen3-vl. They stay on your own computers. Slow without a graphics card.'))),
      error, el('.row', null, action(using ? 'Save' : spare ? 'Save as fallback' : 'Save and use', 'main', async () => changed(await call('save_model', { servers: servers.input.value, model: model.input.value, pictures: photos.checked, spare }), 'Saved.'), error))];
  };
  const remote = (name) => {
    const p = ai.providers[name], listed = spare ? 'models2' : 'models', list = el('datalist', { id: listed }), using = now === name, both = spare && main !== 'ollama';
    const url = name === 'custom' && field('Address', { value: p.url, placeholder: 'https://api.groq.com/openai/v1', autocapitalize: 'off' });
    const account = name === 'cloudflare' && field('Account ID', { value: p.account, autocapitalize: 'off' }, 'the 32 characters after dash.cloudflare.com/');
    const key = field(name === 'cloudflare' ? 'API token' : 'API key', { type: 'password', autocomplete: 'off', placeholder: p.saved ? 'Saved. Leave empty to keep it' : '' }, name === 'custom' ? 'if it needs one' : '');
    const model = field('Model', { value: p.model, autocapitalize: 'off', list: listed });
    const facts = el('input', { type: 'checkbox', checked: ai.facts }), agree = el('input', { type: 'checkbox', checked: using }), photos = el('input', { type: 'checkbox', checked: p.pictures });
    const typed = () => ({ name, key: key.input.value, url: url ? url.input.value : '', account: account ? account.input.value : '', model: model.input.value });
    return [using && !spare && ai.problem ? el('p.error', null, 'The latest message got no suggestions: ' + ai.problem + '.') : null,
      el('p', null, AI_HELP[name].map((x) => (Array.isArray(x) ? out(...x) : x))),
      url && url.node, account && account.node, key.node, model.node, list,
      el('.row', null, action('List its models', '', async () => {
        const found = (await call('ai_models', typed())).models;
        list.replaceChildren(...found.map((m) => el('option', { value: m })));
        toast(found.length + ' found. Clear the Model box to see them.');
        model.input.focus();
      }, error)),
      el('.warning', null, el('b', null, 'Your messages leave your own computers.'), el('p.small', null, (spare ? 'When the main model fails on one that you’ve opened, it and the few before it go to ' : 'Each time one opens on the watch, it and the few before it go to ') + p.company + '. Names of the people are left out, but not what they wrote. Messages that look like they hold a password or code are left out, but it can’t spot every one.' + included()),
        el('label.check', null, agree, el('span', null, 'I understand')), both ? el('p.dim.small', null, ai.facts ? 'What your calendar and the weather say goes too, as you chose for the main model.' : 'What your calendar and the weather say stays here, as you chose for the main model.')
          : el('label.check', null, facts, el('span', null, 'Also send what my calendar and the weather say', el('div.dim.small', null, 'Only when a message is about them, and only busy or free, or the time of an event it names.' + (!spare && ai.providers[ai.fallback.kind] ? ' Counts for your fallback model too.' : '')))),
        el('label.check', null, photos, el('span', null, 'Also send photos people send me', el('div.dim.small', null, 'The newest one in a message you open goes to ' + p.company + '. ' + (spare ? 'If the Pebble app is set to describe photos, so do those that the main model may look at and couldn’t describe.' : 'If the Pebble app is set to describe photos, so do the last 3 in a chat you open.') + ' Photos can show faces, homes, documents and codes, and nothing is hidden first. Turns itself off if the model can’t look at them.')))),
      error,
      el('.row', null, action(using ? 'Test and save' : spare ? 'Test and use as fallback' : 'Test and use', 'main', async () => changed(await call('save_ai', { ...typed(), agree: agree.checked, facts: facts.checked, pictures: photos.checked, spare }), 'Saved.'), error),
        p.saved && action('Remove', 'danger', async () => { if (await sure('Remove ' + p.title + ' and its saved key?', 'Remove')) changed(await call('forget_ai', { name }), 'Removed.'); }, error))];
  };
  const pick = choose(spare ? 'If that fails, use' : 'Suggest replies with', options, now, (kind) => {
    error.textContent = '';
    panel.replaceChildren(...(kind === 'off' ? off() : kind === 'ollama' ? local() : remote(kind)).filter(Boolean));
  });
  if (spare) {
    const ready = now === 'ollama' ? state.servers.some((s) => s.up && s.models.includes(ai.fallback.model)) : now !== 'off' && ai.providers[now].ready;
    return card('Fallback model', 'Optional. Steps in if the main model fails, or says nothing for ' + ai.fallback.after + ' seconds', now === 'off' ? pill('Off') : ready ? pill('Ready', 'good') : pill('Not ready', 'bad'),
      ai.fallback.used && el('p', null, 'It answered the latest message: ' + ai.fallback.used + '.'), pick.node, panel);
  }
  const [look, text] = aiStatus();
  return card('AI model', 'Optional. Reads each message and offers three replies', pill(text, look), pick.node, panel);
}
function meter(percent) {
  const b = bar(Math.min(100, percent));
  if (percent >= 90) b.classList.add('high');
  return b;
}
// How much of a plan is used, and Quick Reply's part of it.
function planUsage(p, cloud) {
  if (!p) return [];
  const say = (n) => (p.unit === '$' ? money(n) : nf(n) + ' ' + p.unit), out = [];
  if (p.limit) out.push(meter(100 * p.used / p.limit), el('p', null, el('b', null, (100 * p.used / p.limit).toFixed(1) + '%'), ' used: ' + (p.unit === '$' ? money(p.used) + ' of ' + money(p.limit) : nf(p.used) + ' of ' + nf(p.limit) + ' ' + p.unit) + ' ' + p.limit_period + '.'));
  out.push(el('ul.list', null, [
    ['All of ' + cloud.title + ', ' + p.period, say(p.month) + (p.cost === undefined ? '' : ' · ' + money(p.cost))],
    ['Quick Reply, ' + p.period, say(p.ours)],
    ['Quick Reply’s share', p.share === null ? '–' : p.share < 0.1 && p.share > 0 ? 'Under 0.1%' : p.share.toFixed(1) + '%'],
  ].map(([k, v]) => el('li', null, el('.grow', null, k), el('b.end', null, v)))));
  if (p.more.length) out.push(el('p.dim.small', null, p.more.join(' ')));
  return out;
}
// One bar a day. Hovering, tapping or tabbing to one says what it is, and the table has them all.
function bars(days) {
  const ns = 'http://www.w3.org/2000/svg', W = 720, H = 150, top = Math.max(...days.map((d) => d.tokens)), step = W / days.length, w = Math.min(24, step - 2);
  if (!top) return el('p.dim', null, 'Nothing in the last 30 days.');
  const make = (tag, props) => { const n = document.createElementNS(ns, tag); for (const [k, v] of Object.entries(props)) n.setAttribute(k, v); return n; };
  const nice = (d) => new Date(d.day + 'T12:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
  const told = (d) => nice(d) + ': ' + nf(d.tokens) + ' tokens, ' + nf(d.n) + (d.n === 1 ? ' message' : ' messages');
  const svg = make('svg', { viewBox: '0 0 ' + W + ' ' + (H + 4), class: 'bars', role: 'group', 'aria-label': 'Tokens each day' }), tip = el('p.small.tip', { role: 'status' }, 'The most in a day was ' + nf(top) + ' tokens.');
  svg.append(make('line', { x1: 0, x2: W, y1: H + 0.5, y2: H + 0.5, class: 'base' }));
  days.forEach((d, i) => {
    const h = d.tokens ? Math.max(3, (H - 8) * d.tokens / top) : 0, x = i * step + (step - w) / 2, r = Math.min(4, h), g = make('g', { tabindex: 0, role: 'img', 'aria-label': told(d) });
    g.append(make('rect', { x: i * step, y: 0, width: step, height: H, class: 'hit' }));
    if (h) g.append(make('path', { d: 'M' + x + ' ' + H + 'v' + -(h - r) + 'a' + r + ' ' + r + ' 0 0 1 ' + r + ' ' + -r + 'h' + (w - 2 * r) + 'a' + r + ' ' + r + ' 0 0 1 ' + r + ' ' + r + 'v' + (h - r) + 'z', class: 'mark' }));
    for (const e of ['pointerenter', 'focus', 'click']) g.addEventListener(e, () => { tip.textContent = told(d); });
    svg.append(g);
  });
  return el('div', null, tip, svg, el('.ends.dim.small', null, el('span', null, nice(days[0])), el('span', null, 'Today')),
    el('details', null, el('summary.small', null, 'Show as a table'), el('.scroll', null, el('table', null, el('thead', null, el('tr', null, ['Day', 'Messages', 'Tokens'].map((h) => el('th', { scope: 'col' }, h)))),
      el('tbody', null, days.filter((d) => d.n || d.tokens).reverse().map((d) => el('tr', null, el('th', { scope: 'row' }, nice(d)), el('td', null, nf(d.n)), el('td', null, nf(d.tokens)))))))));
}
function head(title, about) { return el('.head', null, el('h1', null, title), el('p', null, about)); }
function bar(percent) { const fill = el('div'); fill.style.width = percent + '%'; return el('.bar', null, fill); }
function eventList(events) {
  if (!events.length) return el('p.dim', null, 'Nothing yet.');
  return el('ul.list', null, events.map((e) => el('li', null, el('span.dot' + (e.bad ? '.bad' : '')), el('.grow', null, e.text, e.times > 1 && el('span.dim', null, ' × ' + e.times)), el('span.end.dim.small', null, ago(e.t)))));
}
async function copy(text) {
  // The clipboard needs https or localhost, so elsewhere this falls back to the older way.
  try { await navigator.clipboard.writeText(text); } catch (e) {
    const t = el('textarea', { value: text });
    document.body.append(t);
    t.select();
    const done = document.execCommand('copy');
    t.remove();
    if (!done) throw new Error('Select the code and copy it.');
  }
  toast('Copied.');
}

function draw() {
  const nav = VIEWS.map(([id, name]) => { const a = el('a', { href: '#' + id }, name); if (id === view) a.setAttribute('aria-current', 'page'); return a; });
  app.replaceChildren(el('.shell', null,
    el('aside.side', null, el('.brand', null, 'Quick Reply'), el('nav', { 'aria-label': 'Main' }, nav),
      !state.desktop && el('button.out', { type: 'button', onclick: async () => { await call('logout').catch(() => {}); gate(true); } }, 'Sign out'), el('span.version.small', null, 'Version ' + state.version)),
    el('main', null, pages[view]().filter(Boolean))));
  const list = app.querySelector('nav'), here = list.querySelector('[aria-current]');
  if (here) list.scrollLeft = here.offsetLeft - (list.clientWidth - here.offsetWidth) / 2;
}

const filling = () => document.activeElement?.matches('input, textarea') || !!app.querySelector('.qr, .code.big') || [...app.querySelectorAll('input[type=password], textarea')].some((i) => i.value);

// Pages without a form to disturb keep themselves up to date.
async function refresh() {
  clearTimeout(timer);
  const live = view === 'overview' || view === 'activity' || (state && state.pull && !state.pull.error);
  // Accounts has forms, so it's only redrawn when an account has changed and nothing is being filled in.
  const watched = view === 'accounts' && state && Object.values(state.accounts).some((a) => a.on && !a.ok);
  const usage = view === 'usage' && state, settings = view === 'settings' && state;
  if ((live || watched || usage || settings) && !document.hidden) {
    try {
      const part = () => JSON.stringify(usage ? state.stats.periods : settings ? [state.updates.latest, state.updates.installing, state.updates.problem] : state.accounts), before = state && part();
      state = await call('state');
      if (state && (live || (['accounts', 'usage', 'settings'].includes(view) && part() !== before && !filling()))) draw();
    } catch (e) { if (!state) return; toast(e.message); }
  }
  if (state) timer = setTimeout(refresh, 5000);
}
async function route() {
  if (!state) return;
  const to = location.hash.slice(1);
  view = pages[to] ? to : 'overview';
  draw();
  scrollTo(0, 0);
  try { state = await call('state'); draw(); } catch (e) { if (state) toast(e.message); }
}

function gate(setUp) {
  const desktop = state && state.desktop;
  state = null;
  clearTimeout(timer);
  if (desktop) return closed('Quick Reply stopped or restarted. Open it again from its icon.');
  const link = /^#setup=([0-9a-f]+)$/.exec(location.hash), error = problem();
  const code = field('Setup code', { value: link ? link[1] : '' }, 'from ./quick-reply admin');
  const pass = field(setUp ? 'Password' : 'Choose a password', { type: 'password', autocomplete: setUp ? 'current-password' : 'new-password' }, setUp ? '' : 'at least 10 characters');
  const again = field('Again', { type: 'password', autocomplete: 'new-password' });
  const go = action(setUp ? 'Sign in' : 'Get started', 'main', async () => {
    if (!setUp && pass.input.value !== again.input.value) throw new Error('Those passwords don’t match.');
    await call(setUp ? 'login' : 'setup', setUp ? { password: pass.input.value } : { code: code.input.value, password: pass.input.value });
    if (link) history.replaceState(null, '', '/');
    await enter();
  }, error);
  const form = el('.card', { onkeydown: (e) => { if (e.key === 'Enter' && e.target.tagName === 'INPUT') go.click(); } },
    el('img', { src: '/icon.svg', alt: '' }), el('h1', null, setUp ? 'Quick Reply' : 'Welcome to Quick Reply'),
    el('p.dim', null, setUp ? 'Sign in to manage the server.' : 'Choose a password for managing this server.'),
    setUp || link ? null : code.node, pass.node, setUp ? null : again.node, error, go);
  app.replaceChildren(el('.gate', null, form));
  pass.input.focus();
}
const closed = (text) => app.replaceChildren(el('.gate', null, el('.card', null, el('img', { src: '/icon.svg', alt: '' }), el('p', null, text))));
async function enter() {
  state = await call('state');
  await route();
  refresh();
}

addEventListener('hashchange', route);
document.addEventListener('visibilitychange', () => { if (!document.hidden && state) refresh(); });
// The desktop app opens its window with #app=SECRET, or #app=SECRET&PAGE.
const appLink = /^#app=([\w-]+)(?:&(\w+))?$/.exec(location.hash);
if (appLink) history.replaceState(null, '', '/' + (appLink[2] ? '#' + appLink[2] : ''));
(appLink ? call('app', { token: appLink[1] }) : Promise.resolve()).then(() => fetch('/api/session')).then((r) => r.json()).then((s) => {
  if (s.error) throw new Error(s.error);
  if (s.desktop && !s.inside) return closed('Open this from the Quick Reply icon.');
  return s.inside ? enter() : gate(s.set_up);
}).catch((e) => app.replaceChildren(el('.gate', null, el('p', null, e.message || 'The server isn’t answering.'))));
