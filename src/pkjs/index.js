// Fetches from the reply server and packs each answer into one message for the watch.
// Rows are separated by \x1e and fields by \x1f; src/c/comm.h lists the fields.
var secure = require('./secure');
var defaults = require('./defaults');

var UNREACHABLE = "Can't reach your computer. Is it awake, and Tailscale on?";
var UNREACHABLE_ONLINE = "Can't reach your computer. In the Pebble app, allow Quick Reply its address.";
var ROW = '\x1e', FIELD = '\x1f';
var MAX_BYTES = 6000;
var NAMES = { imessage: 'iMessage', gmail: 'Gmail', whatsapp: 'WhatsApp', messenger: 'Messenger', telegram: 'Telegram', signal: 'Signal', instagram: 'Instagram', discord: 'Discord', slack: 'Slack', demo: 'Demo', test: 'Test' };

// A value cut off half-written counts as none.
function stored(name, otherwise) {
  try { return JSON.parse(localStorage.getItem(name)) || otherwise; } catch (e) { return otherwise; }
}

function settings() {
  var saved = stored('settings', {});
  return { url: saved.url || defaults.url, key: saved.key || defaults.key };
}

function save(changes) {
  var all = stored('settings', {});
  for (var k in changes) all[k] = changes[k];
  localStorage.setItem('settings', JSON.stringify(all));
}

// Chosen on the settings page, as apps can't see the watch's own accent colour.
function look() {
  return stored('settings', {}).look || { dark: false, accent: '0055aa' };
}

// How chats show which app they're in, as the STYLE_ bits in src/c/ui.h.
var STYLES = { group: 1, name: 2, icon: 4, colour: 8 };
function style() { return stored('settings', {}).style || { name: true }; }
// The order somebody put the apps' groups in, or none for the newest message first.
var APPS = ['imessage', 'whatsapp', 'messenger', 'gmail', 'slack', 'telegram', 'signal', 'instagram', 'discord'];
function order() { return stored('settings', {}).order || []; }
// The apps there have been chats from, so nobody has to arrange ones they don't use. All of them until there are any.
function used() {
  var seen = stored('settings', {}).used || [];
  return seen.length ? seen : APPS;
}
function noteUsed(threads) {
  var before = stored('settings', {}).used || [];
  var now = APPS.filter(function (app) {
    return before.indexOf(app) >= 0 || threads.some(function (t) { return t.service === app; });
  });
  if (now.length > before.length) save({ used: now });
}
// What a new message looks like when it opens: "full" for all of it, or "notice" for only who it's from.
function alertMode() { return stored('settings', {}).alert === 'notice' ? 'notice' : 'full'; }
// How many seconds one that nobody touches stays on the watch, or 0 for as long as it takes.
var CLOSES = [5, 10, 15, 20, 30, 0];
function closes() {
  var chosen = stored('settings', {}).closes;
  return CLOSES.indexOf(chosen) >= 0 ? chosen : 15;
}
function styleBits() {
  var bits = 0;
  for (var k in STYLES) if (style()[k]) bits |= STYLES[k];
  return bits;
}

function platform() {
  var watch = Pebble.getActiveWatchInfo && Pebble.getActiveWatchInfo();
  return watch ? watch.platform : '';
}
function mono() { return platform() === 'flint'; }

// Archived WhatsApp chats are left out unless this is on.
function archived() { return !!stored('settings', {}).archived; }

// What to show for a photo: "text" for only who sent it, "describe" for what it shows, which needs a model that may
// look at photos, on the computer, or "thumbnail" for a small picture.
// A black and white watch can't show one that anybody would recognise.
function photoMode() {
  var mode = stored('settings', {}).photoMode || 'text';
  return mode === 'thumbnail' && mono() ? 'text' : mode;
}
function describe() { return photoMode() === 'describe'; }

// Remembers whether the computer lets its model look at photos, for the settings page to say so.
function heard(r) {
  if (typeof r.photos === 'boolean' && r.photos !== stored('settings', {}).photos) save({ photos: r.photos });
}

function sendLook() {
  send({ CMD: 'look', SEQ: 0, ID: '', DATA: pack([[look().dark ? '1' : '0', String(parseInt(look().accent, 16) || 0), String(styleBits()), String(closes())]].concat(order().length ? [order()] : [])) });
}

// Tells one opening of the app from the next, so a test message goes when the app closes.
var OPENING = Date.now().toString(36) + Math.random().toString(36).slice(2, 8);

function isPaired() { return !!settings().url && secure.validKey(settings().key); }
var toldSetup = false;

// Every request goes through here, so nothing leaves the phone unencrypted.
function request(body, timeout, done) {
  var s = settings();
  if (!isPaired()) return done('Not set up yet. Follow the steps in its settings.');
  body.opening = OPENING;
  var sealed = secure.seal(s.key, body);
  var xhr = new XMLHttpRequest();
  var finished = false;
  function finish(error, data) {
    if (!finished) { finished = true; done(error, data); }
  }
  xhr.open('POST', s.url + '/v2');
  xhr.timeout = timeout;
  xhr.setRequestHeader('Content-Type', 'text/plain');
  xhr.onload = function () {
    if (xhr.status === 403) return finish("The server refused the key. Check it, and this phone's clock.");
    if (xhr.status !== 200) return finish('Server error ' + xhr.status);
    var answer;
    try {
      answer = secure.open(s.key, xhr.responseText, sealed.nonce);
    } catch (e) {
      return finish("That answer isn't from the server");
    }
    if (answer.status === 200) finish(null, answer.body);
    else finish(answer.body.error);
  };
  xhr.onerror = xhr.ontimeout = function () {
    finish(s.url.indexOf('https:') ? UNREACHABLE : UNREACHABLE_ONLINE);
  };
  try { xhr.send(sealed.wire); } catch (e) { xhr.onerror(); }
}

function clean(text, max) {
  text = String(text).replace(/[\x00-\x09\x0b-\x1f]/g, ' ').trim();
  var chars = Array.from(text);
  return chars.length > max ? chars.slice(0, max - 1).join('') + '…' : text;
}

function bytes(text) {
  return unescape(encodeURIComponent(text)).length;
}

function ago(ts) {
  var s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return 'now';
  if (s < 3600) return Math.floor(s / 60) + 'm';
  if (s < 86400) return Math.floor(s / 3600) + 'h';
  return Math.floor(s / 86400) + 'd';
}

// Drops rows from the least useful end until the rest fits.
function pack(rows, dropFirst) {
  rows = rows.map(function (r) { return r.join(FIELD); });
  while (rows.length && bytes(rows.join(ROW)) > MAX_BYTES) rows[dropFirst ? 'shift' : 'pop']();
  return rows.join(ROW);
}

var queue = [];
function send(message) {
  queue.push({ message: message, tries: 0 });
  if (queue.length === 1) next();
}
function next() {
  if (!queue.length) return;
  var item = queue[0];
  function advance() { queue.shift(); next(); }
  Pebble.sendAppMessage(item.message, advance, function () {
    if (++item.tries < 3) setTimeout(next, 300 * item.tries);
    else advance();
  });
}

function answer(cmd, seq, id, error, data) {
  var message = { CMD: cmd, SEQ: seq, ID: id };
  if (error) message.ERROR = clean(error, 90);
  else message.DATA = data;
  send(message);
}

function sendCanned(canned) {
  send({ CMD: 'canned', SEQ: 0, ID: '',
         DATA: pack(canned.slice(0, 10).map(function (c) { return [clean(c, 100)]; })) });
}

function seen() { return stored('seen', []); }

// Asks again once the server is still looking at a photo. Without an answer, "sent a photo" stays.
function described(id, done) {
  request({ op: 'described', id: id, describe: true }, 50000, function (error, r) {
    if (!error) done(r.messages);
  });
}

function fromBase64(text) {
  var letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/', out = [], held = 0, bits = 0;
  for (var i = 0; i < text.length; i++) {
    var value = letters.indexOf(text[i]);
    if (value < 0) continue;
    held = (held << 6 | value) & 0xffff;
    bits += 6;
    if (bits >= 8) { bits -= 8; out.push(held >> bits & 255); }
  }
  return out;
}

// The most room each watch has for one: see PHOTO_W in src/c/ui.h.
var ROOM = { basalt: [100, 76], emery: [144, 110], gabbro: [160, 120] };
function room() { return ROOM[platform()] || ROOM.basalt; }

// Every message shown gets a number, and so does each photo in it: the first has the message's, the others follow. The same
// message keeps its numbers, so that the watch can keep its photos.
var numbered = {}, photos = {}, numbers = 0;
var MOST_PHOTOS = 20;
function numberOf(chat, message, count) {
  var key = [chat, message, count].join('\n');
  if (!numbered[key]) {
    numbered[key] = numbers + 1;
    numbers += Math.max(1, count);
    for (var i = 0; i < count; i++) photos[numbered[key] + i] = { chat: chat, message: message, number: i };
  }
  return numbered[key];
}
// For the watch: the first one's number and how many there are, which is none unless they're to be shown.
function photosOf(chat, message, m) {
  // An older computer doesn't count them, and gives one.
  var count = m.photo && photoMode() === 'thumbnail' ? Math.min(m.photos || 1, MOST_PHOTOS) : 0;
  return numberOf(chat, message, count) + '/' + count;
}

// What somebody wrote, without the note about a photo that comes before it.
function words(m) { return m.note ? m.text.slice(m.note.length) : m.text; }

// Says who wrote without saying what.
function notice(t) {
  if (alertMode() !== 'notice') return '';
  // The server gives no more than the last 10.
  if (t.waiting > 1) return (t.waiting < 10 ? t.waiting : '10 or more') + ' new messages';
  return t.group && t.who ? clean(t.who, 20) + ' sent a message' : t.group ? 'New message' : 'Sent you a message';
}

// What the watch showed last from each chat, so that the server can be told exactly what was read.
var shown = stored('shown', {});
function noteShown(t) {
  delete shown[t.id];  // So that the oldest come first.
  shown[t.id] = { id: t.id, message: t.message, key: t.key };
  Object.keys(shown).slice(0, -20).forEach(function (id) { delete shown[id]; });
  localStorage.setItem('shown', JSON.stringify(shown));
}
// The watch says this as it opens too, as there's no time to when a button closes it.
var toTell = [];
function noteRead(id) { if (shown[id]) toTell.push(shown[id]); }

function popupRow(t, m) {
  return pack([[t.id, t.service, clean(t.name, 40), clean(words(m), 700), ago(t.ts), t.canReply ? '1' : '0',
                t.ts < newestShown ? '1' : '0', clean(m.note || '', 200), String(t.waiting || 1), notice(t), photosOf(t.id, t.message, t)]]);
}

// Shows the latest message as a popup, then keeps watching for more while the popup is open.
function watchForNew(seq, wait) {
  var read = toTell;
  request({ op: 'newest', read: read, seen: seen(), wait: wait, opened: !popupShown, archived: archived(), describe: describe() }, (wait + 25) * 1000, function (error, r) {
    // Tailscale or the phone's network may still be waking up.
    if ((error === UNREACHABLE || error === UNREACHABLE_ONLINE) && !popupShown && ++openTries < 5) {
      return setTimeout(function () { watchForNew(seq, wait); }, 700 * openTries);
    }
    if (error) return answer('popup', seq, '', error);
    toTell = toTell.slice(read.length);
    locate(r.locate);
    heard(r);
    var t = r.thread;
    if (!t) {
      // The settings page needs the app running, so it isn't told to close while that's open.
      if (!popupShown && Date.now() > settingsUntil) answer('popup', seq, '', null, '');
      else setTimeout(function () { watchForNew(seq, 20); }, 1000);
      return;
    }
    localStorage.setItem('seen', JSON.stringify(seen().concat(t.key).slice(-50)));
    if (!popupShown) sendCanned(r.canned);
    popupShown = true;
    noteShown(t);
    answer('popup', seq, t.id, null, popupRow(t, t));
    if (t.describing) described(t.id, function (messages) {
      messages.forEach(function (m) {
        if (m.id === t.message && m.text !== t.text) answer('described', seq, t.id, null, popupRow(t, m));
      });
    });
    newestShown = Math.max(newestShown, t.ts);
    watchForNew(seq, 20);
  });
}
var popupShown = false;
var watching = false;  // Opened by the phone, so new messages already come up by themselves.
var settingsUntil = 0;

// Tells the server roughly where the phone is, for the weather, if the server is set to follow it.
// The place is rounded to about 10 km here, so the exact one never leaves the phone.
var located = false;
function locate(wanted) {
  if (!wanted || located) return;
  located = true;
  function tell(place) { request({ op: 'place', place: place }, 15000, function () {}); }
  function round(degrees) { return Math.round(degrees * 10) / 10; }
  try {
    navigator.geolocation.getCurrentPosition(function (at) {
      tell(round(at.coords.latitude) + ',' + round(at.coords.longitude));
    }, function () { tell(''); }, { maximumAge: 30 * 60000, timeout: 15000, enableHighAccuracy: false });
  } catch (e) { tell(''); }
}
var openTries = 0;
var newestShown = 0;

// Says so on the watch, until a pairing code is saved.
function needsSetup(seq) {
  toldSetup = true;
  send({ CMD: 'setup', SEQ: seq, ID: '' });
}

var commands = {
  newest: function (seq, id, text) {
    if (!isPaired()) return needsSetup(seq);
    noteRead(text);
    watching = true; watchForNew(seq, 10);
  },
  read: function (seq, id) {
    if (shown[id]) request({ op: 'read', read: [shown[id]] }, 15000, function () {});
  },
  threads: function (seq, id, text) {
    if (!isPaired()) return needsSetup(seq);
    noteRead(text);
    var read = toTell;
    request({ op: 'threads', read: read, archived: archived(), describe: describe() }, 25000, function (error, r) {
      if (error) return answer('threads', seq, '', error);
      toTell = toTell.slice(read.length);
      locate(r.locate);
      heard(r);
      noteUsed(r.threads);
      var rows = r.threads.slice(0, 15).map(function (t) {
        return [t.id, t.service, clean(t.name, 40), clean(t.preview, 60).replace(/\n/g, ' '), ago(t.ts),
                t.unread ? '1' : '0', t.canReply ? '1' : '0'];
      });
      answer('threads', seq, '', null, pack(rows));
      sendCanned(r.canned);
      if (r.offline.length) {
        send({ CMD: 'offline', SEQ: seq, ID: '',
               DATA: r.offline.map(function (n) { return NAMES[n] || n; }).join(', ') + ' offline' });
      }
    });
  },
  messages: function (seq, id, text) {
    function show(messages) {
      answer('messages', seq, id, null, pack(messages.slice(-10).map(function (m) {
        return [m.me ? '1' : '0', clean(m.who, 20), clean(words(m), 500), ago(m.ts), clean(m.note || '', 200), photosOf(id, m.id, m)];
      }), true));
    }
    // One that opened by itself hasn't been read until somebody touches the watch.
    request({ op: 'messages', id: id, peek: text === 'peek', describe: describe() }, 25000, function (error, r) {
      if (error) return answer('messages', seq, id, error);
      show(r.messages);
      if (r.describing) described(id, show);
    });
  },
  // The watch asks for each photo as it's about to be seen, by its number.
  photo: function (seq, id, text) {
    var photo = photos[text];
    if (!photo) return send({ CMD: 'thumb', SEQ: seq, ID: id, DATA: String(text) });
    request({ op: 'thumbnail', id: photo.chat, message: photo.message, number: photo.number, width: room()[0], height: room()[1] }, 30000, function (error, r) {
      var answer = { CMD: 'thumb', SEQ: seq, ID: photo.chat, DATA: String(text) };
      if (!error && r.png) answer.IMAGE = fromBase64(r.png);
      send(answer);
    });
  },
  suggest: function (seq, id) {
    // As long as the server gives two models, one after the other.
    request({ op: 'suggestions', id: id }, 50000, function (error, r) {
      answer('suggest', seq, id, null, error ? '' : pack(r.suggestions.map(function (s) { return [clean(s, 120)]; })));
    });
  },
  reply: function (seq, id, text) {
    // The watch's number for this reply. Bluetooth or the network may deliver the request twice,
    // and the server sends each number once.
    var nonce = 'watch-' + seq;
    var tries = 0;
    (function attempt() {
      request({ op: 'reply', id: id, text: text, nonce: nonce }, 45000, function (error, r) {
        if (error && ++tries < 2) return setTimeout(attempt, 1000);
        if (error) return answer('reply', seq, id, error);
        if (r.status === 'sent') return answer('reply', seq, id, null, '');
        answer('reply', seq, id, r.status === 'failed' ? 'Not sent: ' + r.detail
                                                       : 'May not have sent. Check your phone.');
      });
    })();
  }
};

Pebble.addEventListener('appmessage', function (e) {
  var p = e.payload;
  if (commands[p.CMD]) commands[p.CMD](p.SEQ, p.ID, p.TEXT);
});

Pebble.addEventListener('ready', function () {
  sendLook();
  send({ CMD: 'ready', SEQ: 0, ID: '' });
});

Pebble.addEventListener('webviewclosed', function () { settingsUntil = 0; });

Pebble.addEventListener('configmessage', function (e) {
  var m = e.data || {};
  var s = settings();
  settingsUntil = Date.now() + 5 * 60000;
  if (m.type === 'load') return e.respond({ url: s.url, paired: isPaired(), look: look(), style: style(), order: order(), used: used(), mono: mono(), archived: archived(), photoMode: photoMode(), alert: alertMode(), closes: closes(), photos: stored('settings', {}).photos });
  if (m.type === 'look') {
    save({ look: { dark: !!m.dark, accent: String(m.accent) } });
    sendLook();
    return e.respond({});
  }
  if (m.type === 'style') {
    var chosen = {};
    for (var k in STYLES) chosen[k] = !!(m.style || {})[k];
    save({ style: chosen });
    sendLook();
    return e.respond({});
  }
  if (m.type === 'order') {
    // Each app once, and none that the watch doesn't know.
    var wanted = (m.order || []).filter(function (app, i, all) { return APPS.indexOf(app) >= 0 && all.indexOf(app) === i; });
    save({ order: wanted });
    sendLook();
    return e.respond({});
  }
  if (m.type === 'archived') {
    save({ archived: !!m.on });
    return e.respond({});
  }
  if (m.type === 'alert') {
    save({ alert: String(m.mode) });
    return e.respond({});
  }
  if (m.type === 'closes') {
    save({ closes: Number(m.seconds) });
    sendLook();
    return e.respond({});
  }
  if (m.type === 'photoMode') {
    save({ photoMode: String(m.mode) });
    return e.respond({});
  }
  if (m.type === 'test') {
    return request({ op: 'test' }, 20000, function (error) {
      e.respond({ message: error || 'Sent. It should be on your watch in a few seconds.' });
      if (!error && !watching) { watching = true; watchForNew(0, 10); }
    });
  }
  if (m.type !== 'save') return;
  // "address:port#key", or "https://address#key" through Cloudflare.
  var code = String(m.code).replace(/\s+/g, '').match(/^(https?:\/\/)?([^\/#]+)\/?#([0-9a-fA-F]{64})$/i);
  if (!code) return e.respond({ message: "That isn't a whole pairing code. Copy all of it, from the address to the end." });
  save({ url: (/^https/i.test(code[1]) ? 'https://' : 'http://') + code[2], key: code[3].toLowerCase() });
  request({ op: 'threads' }, 20000, function (error, r) {
    if (!error) heard(r);
    if (!error && toldSetup) {
      toldSetup = false;
      send({ CMD: 'ready', SEQ: 0, ID: '' });  // The watch starts afresh.
    }
    e.respond({ ok: !error, message: error || 'Connected and encrypted: ' + r.threads.length + ' conversations.' });
  });
});
