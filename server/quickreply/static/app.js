'use strict';

// Everything shown is put in as text, never as HTML, so a name or an error can't become part of the page.
const ICONS = {
  overview: 'M4 4h7v7H4zM13 4h7v4h-7zM13 11h7v9h-7zM4 14h7v6H4z',
  phone: 'M8 2h8a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2zM11 18h2',
  accounts: 'M21 12a8 8 0 0 1-8 8H4l2-3a8 8 0 1 1 15-5z',
  suggestions: 'M12 3l1.900 5.100L19 10l-5.100 1.900L12 17l-1.900-5.100L5 10l5.100-1.900zM19 16l.8 2.200L22 19l-2.200.8L19 22l-.8-2.200L16 19l2.200-.8z',
  activity: 'M3 12h4l3-8 4 16 3-8h4',
  settings: 'M4 7h10M18 7h2M4 17h2M10 17h10M14 7a2 2 0 1 0 4 0a2 2 0 1 0-4 0M6 17a2 2 0 1 0 4 0a2 2 0 1 0-4 0',
  server: 'M4 4h16v6H4zM4 14h16v6H4zM8 7h.01M8 17h.01',
  mail: 'M3 5h18v14H3zM3 6l9 7 9-7',
  calendar: 'M4 5h16v16H4zM4 10h16M8 3v4M16 3v4',
  weather: 'M7 18a4 4 0 1 1 .7-7.900A5.500 5.500 0 0 1 18 11.500a3.300 3.300 0 0 1-.5 6.500z',
  out: 'M15 4h4v16h-4M10 8l-4 4 4 4M6 12h9',
};
const VIEWS = [['overview', 'Overview'], ['phone', 'Phone'], ['accounts', 'Accounts'], ['suggestions', 'Suggestions'], ['activity', 'Activity'], ['settings', 'Settings']];
const KINDS = { yes_no: 'a yes or no question', choice: 'a choice', question: 'a question', forecast: 'a question about the weather', known: 'a question about your plans', check_in: 'a check-in', upset: 'someone upset', good_news: 'good news', thanks: 'thanks', bad_news: 'bad news', update: 'an update' };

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
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}
function icon(name) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg'), path = document.createElementNS(ns, 'path');
  svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('class', 'i'); svg.setAttribute('aria-hidden', 'true');
  path.setAttribute('d', ICONS[name]);
  svg.append(path);
  return svg;
}
const pill = (text, look) => el('span.pill' + (look ? '.' + look : ''), null, text);
const card = (name, title, about, status, ...body) => el('section.card', null,
  el('header', null, el('.badge', null, icon(name)), el('div', null, el('h2', null, title), about && el('p.dim.small', null, about)), status), ...body);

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
  const node = el('fieldset.choose', null, el('legend', null, label), options.map(([, text], i) => el('label', null, inputs[i], el('span', null, text))));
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
// WhatsApp and Messenger: the bridge decides each step of signing in, and this shows whatever it asks for.
const RISK = {
  whatsapp: 'WhatsApp’s terms don’t allow unofficial apps. The people who make this bridge say using it shouldn’t get you banned by itself, but nobody can promise that. New accounts and internet phone numbers are the most at risk.',
  messenger: 'Meta’s terms don’t allow unofficial apps. It may lock your Facebook account until you confirm it’s you, so turn on two-factor authentication first.',
};
const RISK_KEEP = ' Quick Reply only sends a reply you pick, in a conversation that already exists.';
const WAYS = {
  qr: ['Scan a QR code', 'main'], phone: ['Use a phone number', ''],
  'messenger-lite-android': ['Sign in with Facebook', 'main'], facebook: ['Use a computer’s browser', ''],
};
const ASKS = {
  'fi.mau.meta.messengerlite.email_password': 'Your usual Facebook sign-in. If you use two-factor authentication, the code comes next. It goes to Facebook through your own server, and your password isn’t kept.',
};
function chat(name, title, about) {
  const a = state.accounts[name], error = problem(), panel = el('.signin'), agree = el('input', { type: 'checkbox' });
  let current = 0;  // Goes up when something else is started, so an old wait can't draw over it.
  const send = (step, fields) => call('chat_next', { name, login: step.login, step: step.step, txn: step.txn, kind: step.kind, fields });
  const stop = (step) => action('Cancel', '', async () => { current++; panel.replaceChildren(ways); await call('chat_cancel', { name, login: step.login }).catch(() => {}); }, error);
  const fail = (e) => {
    panel.replaceChildren(ways);
    // The bridge's own words for this don't say what to do next.
    const stuck = /this bridge doesn.t support yet/.test(e.message), other = ways.querySelector('details');
    error.textContent = stuck ? 'Facebook asked for a security check that can’t be done here. Open the Facebook app, approve anything it asks, then try once more. If it still refuses, use a computer’s browser instead.' : e.message;
    if (stuck && other) other.open = true;
  };
  const show = async (step, mine) => {
    if (mine !== current) return;
    if (step.done) return changed(step.state, 'Connected.');
    if (step.kind === 'display_and_wait') {
      panel.replaceChildren(el('p', null, step.text || 'Waiting…'), step.qr ? qr(step.qr) : step.code ? el('code.code.big', null, step.code) : '', el('.row', null, stop(step)));
      if (step.qr || step.code) panel.firstChild.after(el('p.dim.small', null, 'On your phone: WhatsApp, Settings, Linked Devices, Link a Device' + (step.code ? ', Link with phone number instead.' : '.')));
      try { await show(await send(step), mine); } catch (e) { if (mine === current) fail(e); }
      return;
    }
    const cookies = step.kind === 'cookies';
    const ask = (f) => {
      const options = (f.options || []).map((o) => (typeof o === 'string' ? [o, o] : [o.value, o.label || o.value]));
      if (f.type === 'select' && options.length) return choose(f.name, options, options.some(([v]) => v === f.default_value) ? f.default_value : options[0][0], () => {});
      const made = field(f.name, { type: f.type === 'password' ? 'password' : f.type === 'phone_number' ? 'tel' : 'text', autocomplete: { '2fa_code': 'one-time-code', username: 'username', password: 'current-password' }[f.type] || 'off', autocapitalize: 'off', placeholder: f.type === 'phone_number' ? '+61 400 000 000' : '' }, f.type === 'password' ? '' : f.description);
      return { node: made.node, value: () => (f.type === 'phone_number' ? made.input.value.replace(/[^+\d]/g, '') : made.input.value) };
    };
    const inputs = cookies ? [] : step.fields.map((f) => [f.id, ask(f)]);
    const paste = cookies && field('What you copied', { rows: 3, autocapitalize: 'off' });
    panel.replaceChildren(...[step.text && !cookies && el('p', null, ASKS[step.step] || step.text),
      cookies && el('ol.steps', null, el('li', null, 'In Chrome on a computer, open a new Incognito window and sign in at ', el('b', null, 'facebook.com'), '.'),
        el('li', null, 'Press F12, or Option-Command-I on a Mac. In the panel that opens, choose ', el('b', null, 'Network'), ' at the top.'),
        el('li', null, 'Reload the page, then type ', el('b', null, 'graphql'), ' in the panel’s Filter box.'),
        el('li', null, 'Right-click any row, then choose Copy, then ', el('b', null, 'Copy as cURL'), '.'),
        el('li', null, 'Paste it below. Then close the window, without signing out of Facebook.')),
      cookies && el('p.dim.small', null, 'What you copied works like your password, so only paste it here.'),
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
    show(await call('chat_start', { name, way }), mine);
  }, error);
  const ways = el('div', null, el('p.small', null, RISK[name] + RISK_KEEP), el('label.check', null, agree, ' I understand, and it’s my own account'),
    ...(name === 'whatsapp' ? [el('.row', null, begin('qr'), begin('phone'))]
      : [el('.row', null, begin('messenger-lite-android')), el('details', null, el('summary.small', null, 'Password not working?'),
        el('p.small', null, 'Facebook sometimes refuses it. First look for a “Was this you?” message from Facebook, approve it, and try again. If it still won’t, a computer’s browser can do it in about five steps.'), begin('facebook'))]));
  panel.append(ways);
  return card('accounts', title, about, accountStatus(a), a.connecting ? el('p', null, 'Connecting. This can take a minute, and this page will update.') : a.on && !a.ok ? el('p.error', null, 'Can’t connect: ' + a.error + '.') : null,
    !a.ready ? el('p', null, 'On the server, run ', el('code', null, './quick-reply chats'), ' to add this.') : a.on ? el('.row', null, action('Disconnect', 'danger', async () => { if (confirm('Disconnect ' + title + '?')) changed(await call('chat_remove', { name }), 'Disconnected.'); }, error)) : panel, error);
}
// Only the cookies that were asked for leave the browser, from whatever way they were copied.
function pickCookies(text, fields) {
  const out = {};
  for (const { id } of fields) {
    const found = new RegExp('(?:^|[\\s;\'"{,])' + id + '["\']?\\s*[=:]\\s*["\']?([^;\\s\'",}]+)').exec(text);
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
const modelReady = () => state.servers.some((s) => s.up && s.models.includes(state.model));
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
  return card('out', 'Send a test message', 'A made-up message, to try the watch. Your answer isn’t sent to anyone.', null,
    el('.row', null, action('Send a test', 'main', async () => { follow(await call('send_test'), ++round); }, error)), told, error);
}

// The iPhone's part. config.html has the same steps, for the Pebble app.
function opening() {
  const steps = (...items) => el('ol.steps', null, items.map((parts) => el('li', null, [parts].flat().map((p, i) => (i % 2 ? el('b', null, p) : p)))));
  const part = (title, list) => [el('h3', null, title), list];
  const more = (title, ...body) => el('details', null, el('summary', null, title), ...body);
  return card('activity', 'Open it when a message arrives', 'A shortcut on your iPhone opens Quick Reply on the watch. It needs iOS 27, and takes about three minutes.', null,
    el('p', null, 'When it’s done, it should look like this:'), el('img.phone', { src: '/shortcut.svg', alt: 'The finished shortcut. When I receive a notification from Messages, Messenger or WhatsApp. Launch Quick Reply on watch. Marker A is the arrow after the apps, B is the i at the bottom, and C is the play button.' }),
    part('Make the shortcut', steps(
      ['Install Quick Reply on the watch and open it once. Then open Apple’s ', 'Shortcuts', ' app on the iPhone.'],
      ['Tap ', '+', '. If it asks what the shortcut should do, tap ', 'Edit', ' at the top right.'],
      ['In the list of actions, tap ', 'Automation', ', then ', 'Notification', '.'],
      ['Tap ', 'App', ' and choose a messaging app, then tap ', '+', ' to add the others. You don’t need a filter.'],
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

const pages = {
  overview() {
    const a = state.accounts, on = Object.values(a).filter((x) => x.on), broken = on.filter((x) => !x.ok);
    const services = on.length ? (broken.length ? ['bad', broken.length + ' offline'] : ['good', on.length + ' connected']) : state.demo ? ['warn', 'Demo only'] : ['bad', 'None yet'];
    const model = !state.model ? ['', 'Off'] : modelReady() ? ['good', 'Ready'] : ['bad', 'Not ready'];
    const phone = paired() ? ['good', 'Seen ' + ago(state.phone_seen).toLowerCase()] : ['warn', state.phone_seen ? 'Not seen today' : 'Not seen yet'];
    const stop = (name, title, [look, text], to) => el('a.stop', { href: '#' + to }, el('.badge' + (look ? '.' + look : ''), null, icon(name)), el('b', null, title), el('span.dim.small', null, text));
    const link = (s) => el('.link' + (s[0] === 'good' ? '.live' : ''));
    const todo = [
      !state.phone_seen && ['Pair your phone', 'Copy the pairing code into the Pebble app.', 'phone'],
      !on.length && ['Connect an account', state.demo ? 'You’re seeing made-up conversations until you do.' : 'Nothing to show on the watch until you do.', 'accounts'],
      state.model && !modelReady() && ['Get the AI model working', 'Until then the watch offers dictation and your quick replies.', 'suggestions'],
    ].filter(Boolean);
    return [
      head('Overview', 'How your messages get to the watch and back.'),
      el('section.card', null, el('.path', null,
        stop('phone', 'Phone and watch', phone, 'phone'), link(phone),
        stop('server', 'This server', ['good', 'Up ' + lasting(state.uptime)], 'settings'), link(services),
        stop('accounts', 'Accounts', services, 'accounts'), link(model),
        stop('suggestions', 'AI model', model, 'suggestions'))),
      todo.length ? card('overview', 'Next', null, null, el('ul.list', null, todo.map(([t, d, to]) => el('li', null,
        el('.grow', null, el('b', null, t), el('p.dim.small', null, d)), el('span.end', null, action('Open', '', () => { location.hash = to; })))))) : null,
      el('.stats', null, [['Replies sent', state.replies], ['Conversations', state.conversations], ['Calendars', state.calendars.length], ['Weather', state.place ? 'On' : 'Off']]
        .map(([t, n]) => el('.card', null, el('span.dim.small', null, t), el('b', null, String(n))))),
      card('activity', 'Lately', null, null, eventList(state.events.slice(0, 5))),
    ];
  },

  phone() {
    const box = el('div'), error = problem();
    const pass = field('This page’s password', { type: 'password', autocomplete: 'current-password' });
    const renew = el('div', { hidden: true }, pass.node, el('.row', null, action('Make a new code', 'danger', async () => {
      reveal((await call('new_key', { password: pass.input.value })).code);
      pass.input.value = '';
      renew.hidden = true;
      toast('Done. Phones paired with the old code are locked out.');
    }, error)));
    function reveal(code) {
      box.replaceChildren(el('span.code', null, code), el('.row', null, action('Copy', 'main', () => copy(code)), action('Hide', '', () => box.replaceChildren(show()))),
        el('p.dim.small', null, 'Whoever has this can read and answer your messages. Treat it like a password.'));
    }
    const show = () => el('.row', null, action('Show the pairing code', 'main', async () => reveal((await call('pairing_code')).code), error));
    box.append(show());
    return [
      head('Phone', 'Links the Pebble app on your iPhone to this server.'),
      el('.two', null,
        card('phone', 'Pair', null, paired() ? pill('Seen ' + ago(state.phone_seen).toLowerCase(), 'good') : pill('Not seen yet', 'warn'),
          el('ol.steps', null, el('li', null, 'Open this page on your iPhone, with Tailscale connected.'), el('li', null, 'Copy the pairing code.'), el('li', null, 'Paste it into Quick Reply’s settings in the Pebble app.')),
          box, error),
        card('settings', 'Lost a phone?', 'Make a new code to lock it out. You’ll need to pair again.', null,
          el('.row', null, action('Make a new code…', '', () => { renew.hidden = false; pass.input.focus(); })), renew)),
      trial(),
      opening(),
    ];
  },

  accounts() {
    const account = (name, title, about, ic, where, secret, help) => {
      const a = state.accounts[name], error = problem();
      const w = field(where[0], { value: a.where, placeholder: where[1], type: where[2], autocapitalize: 'off' });
      const s = field(secret, { type: 'password', autocomplete: 'new-password', placeholder: a.saved ? 'Saved. Leave empty to keep it' : '' });
      return card(ic, title, about, accountStatus(a), a.on && !a.ok ? el('p.error', null, 'Can’t connect: ' + a.error + '.') : null, w.node, s.node, error,
        el('.row', null, action(a.saved ? 'Test and save' : 'Test and connect', 'main', async () => changed(await call('save_account', { name, where: w.input.value, secret: s.input.value }), 'Saved.'), error),
          a.saved && action('Disconnect', 'danger', async () => { if (confirm('Disconnect ' + title + '? Its saved password is deleted.')) changed(await call('remove_account', { name }), 'Disconnected.'); }, error)), help);
    };
    return [
      head('Accounts', 'Where messages come from. Nothing is saved until it has connected.'),
      el('.two', null,
        account('imessage', 'iMessage', 'Through BlueBubbles, on a Mac that stays on', 'accounts', ['BlueBubbles address', 'http://100.x.y.z:1234', 'text'], 'BlueBubbles password',
          [el('p.dim.small', null, 'Use the Mac’s Tailscale address, so the password never crosses a network unprotected.'),
            state.accounts.imessage.on && el('label.check', null, el('input', { type: 'checkbox', checked: state.accounts.imessage.filtered,
              onchange: async (e) => { try { changed(await call('show_filtered', { on: e.target.checked }), 'Saved.'); } catch (x) { e.target.checked = !e.target.checked; toast(x.message); } } }),
              el('span', null, 'Show chats that Messages filters', el('span.dim.small', null, 'Such as verification codes, deliveries and unknown senders. They stay in Messages either way.')))]),
        account('gmail', 'Gmail', 'Your primary inbox', 'mail', ['Gmail address', 'you@gmail.com', 'email'], 'App password',
          el('p.dim.small', null, 'Not your Google password. Turn on 2-step verification, then make one at myaccount.google.com/apppasswords.'))),
      el('.two', null, chat('whatsapp', 'WhatsApp', 'As a linked device, like WhatsApp Web'), chat('messenger', 'Messenger', 'As one more place you’re signed in')),
      card('suggestions', 'Demo conversations', 'Made-up people, to try the watch app safely', state.demo ? pill('On', 'warn') : pill('Off'),
        el('.row', null, action(state.demo ? 'Turn off' : 'Turn on', '', async () => changed(await call('demo', { on: !state.demo }), state.demo ? 'Demo off.' : 'Demo on.')),
          state.demo && action('Send a demo message', '', async () => changed(await call('demo_message'), 'A new demo message has arrived.')))),
    ];
  },

  suggestions() {
    const e1 = problem(), e2 = problem(), e3 = problem(), e4 = problem(), e5 = problem(), result = el('div');
    const model = field('Model', { value: state.model, placeholder: 'qwen3:1.7b', autocapitalize: 'off' });
    const servers = field('Ollama servers', { value: state.servers.map((s) => s.url).join('\n'), rows: 2, autocapitalize: 'off' }, 'one per line, tried in order');
    servers.input.style.minHeight = '64px';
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
        el('p.dim.small', null, r.why.kind === 'secret' ? 'It’s about a password or code, so nothing is suggested.' : 'Read as ' + (KINDS[r.why.kind] || 'a message') + '. ' + used + ' Took ' + (r.ms / 1000).toFixed(1) + ' s.'));
    }, e1);
    say.input.addEventListener('keydown', (e) => { if (e.key === 'Enter') go.click(); });
    const pull = state.pull;
    return [
      head('Suggestions', 'The three replies offered for each message.'),
      card('suggestions', 'Try it', 'Only the model and your settings are used. Nothing is sent to anyone.', null, say.node, e1, el('.row', null, go), result),
      el('.two', null,
        card('server', 'AI model', 'Runs in Ollama on your own computers', !state.model ? pill('Off') : modelReady() ? pill('Ready', 'good') : pill('Not ready', 'bad'),
          el('ul.list', null, state.servers.map((s) => el('li', null, el('span.dot' + (s.up ? '' : '.bad')), el('.grow', null, s.url, el('p.dim.small', null, !s.up ? 'Not answering' : s.models.includes(state.model) ? 'Has the model' : 'Doesn’t have ' + state.model)),
            s.up && !s.models.includes(state.model) && state.model && !(pull && !pull.error) ? el('span.end', null, action('Download', '', async () => changed(await call('download_model', { url: s.url }), 'Downloading.'), e2)) : null))),
          pull ? (pull.error ? el('p.error', null, 'Download failed: ' + pull.error) : el('div', null, el('p.dim.small', null, 'Downloading ' + pull.model + ': ' + pull.percent + '%'), bar(pull.percent))) : null,
          servers.node, model.node, e2, el('.row', null, action('Save', 'main', async () => changed(await call('save_model', { servers: servers.input.value, model: model.input.value }), 'Saved.'), e2))),
        el('div', null,
          card('calendar', 'Calendars', 'Used only when a message is about a day or time', pill(state.calendars.length ? state.calendars.length + ' added' : 'None', state.calendars.length ? 'good' : ''),
            el('ul.list', null, state.calendars.map((name, index) => el('li', null, el('.grow', null, name), el('span.end', null, action('Remove', 'danger', async () => changed(await call('remove_calendar', { index }), 'Removed.'), e3))))),
            cal.node, el('p.dim.small', null, 'Google: Settings, your calendar, Integrate calendar, Secret address in iCal format. Outlook: Settings, Shared calendars, Publish a calendar. iPhone: in Calendar, tap Calendars, the ⓘ beside an iCloud calendar, Public Calendar, Share Link. Replies only ever say busy or free.'), e3,
            el('.row', null, action('Add calendar', 'main', async () => changed(await call('add_calendar', { url: cal.input.value }), 'Added.'), e3))),
          card('weather', 'Weather', 'From Open-Meteo, which gets your position to about 10 km', state.weather === 'auto' && !state.phone_place ? pill('Waiting') : state.weather === 'off' ? pill('Off') : pill('On', 'good'),
            where.node, place.node, about, e4, el('.row', null, action('Save', 'main', async () => changed(await call('save_weather', { mode: where.value(), place: place.input.value }), 'Saved.'), e4))))),
      state.demo && !state.calendars.length && state.weather === 'off' && el('p.dim.small', null, 'The demo uses a made-up calendar and forecast until you add your own.'),
      card('accounts', 'Quick replies', 'Always offered on the watch, below the suggestions', null, canned.node, e5,
        el('.row', null, action('Save', 'main', async () => changed(await call('save_canned', { canned: canned.input.value.split('\n') }), 'Saved.'), e5))),
    ];
  },

  activity() {
    return [head('Activity', 'Since the server last started. It never says who wrote, or what.'), el('section.card', null, eventList(state.events))];
  },

  settings() {
    const e1 = problem(), e2 = problem();
    const address = field('This server’s address', { value: state.address, placeholder: '100.x.y.z', autocapitalize: 'off' }, 'as your phone reaches it, or https://… through Cloudflare');
    const zone = field('Time zone', { value: state.timezone, placeholder: Intl.DateTimeFormat().resolvedOptions().timeZone });
    const old = field('Current password', { type: 'password', autocomplete: 'current-password' });
    const next = field('New password', { type: 'password', autocomplete: 'new-password' }, 'at least 10 characters');
    return [
      head('Settings', 'Changes take effect straight away.'),
      el('.two', null,
        card('server', 'Server', 'Version ' + state.version, pill('Running', 'good'), address.node, zone.node, e1,
          el('.row', null, action('Save', 'main', async () => changed(await call('save_basics', { address: address.input.value, timezone: zone.input.value }), 'Saved.'), e1)),
          el('p.dim.small', null, 'Changing the address changes the pairing code, so pair again afterwards.')),
        card('settings', 'This page’s password', 'Signs out everywhere when it changes', null, old.node, next.node, e2,
          el('.row', null, action('Change password', 'main', async () => { await call('change_password', { old: old.input.value, new: next.input.value }); toast('Changed. Sign in again.'); gate(true); }, e2)))),
      card('activity', 'Moving, backing up, updating', null, null,
        el('p', null, 'All settings are in the ', el('code', null, 'data'), ' folder beside the server. Copy the whole folder to move it to another computer, then run ', el('code', null, './quick-reply setup NEW_ADDRESS'), '. In TrueNAS or another app manager, move the app’s data storage instead. Messages are never stored.'),
        el('p', null, 'To update, replace the program’s files and run ', el('code', null, './quick-reply update'), ', or use your app manager’s update button.')),
    ];
  },
};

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
  const nav = VIEWS.map(([id, name]) => { const a = el('a', { href: '#' + id }, icon(id), name); if (id === view) a.setAttribute('aria-current', 'page'); return a; });
  app.replaceChildren(el('.shell', null,
    el('aside.side', null, el('.brand', null, el('img', { src: '/icon.svg', alt: '' }), 'Quick Reply'), el('nav', { 'aria-label': 'Main' }, nav),
      el('button.out', { type: 'button', onclick: async () => { await call('logout').catch(() => {}); gate(true); } }, icon('out'), 'Sign out'), el('span.version.dim.small', null, 'Version ' + state.version)),
    el('main', null, pages[view]().filter(Boolean))));
}

const filling = () => document.activeElement?.matches('input, textarea') || !!app.querySelector('.qr, .code.big') || [...app.querySelectorAll('input[type=password], textarea')].some((i) => i.value);

// Pages without a form to disturb keep themselves up to date.
async function refresh() {
  clearTimeout(timer);
  const live = view === 'overview' || view === 'activity' || (state && state.pull && !state.pull.error);
  // Accounts has forms, so it's only redrawn when an account has changed and nothing is being filled in.
  const watched = view === 'accounts' && state && Object.values(state.accounts).some((a) => a.on && !a.ok);
  if ((live || watched) && !document.hidden) {
    try {
      const before = state && JSON.stringify(state.accounts);
      state = await call('state');
      if (state && (live || (view === 'accounts' && JSON.stringify(state.accounts) !== before && !filling()))) draw();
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
  state = null;
  clearTimeout(timer);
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
async function enter() {
  state = await call('state');
  await route();
  refresh();
}

addEventListener('hashchange', route);
document.addEventListener('visibilitychange', () => { if (!document.hidden && state) refresh(); });
fetch('/api/session').then((r) => r.json()).then((s) => {
  if (s.error) throw new Error(s.error);
  return s.inside ? enter() : gate(s.set_up);
}).catch((e) => app.replaceChildren(el('.gate', null, el('p', null, e.message || 'The server isn’t answering.'))));
