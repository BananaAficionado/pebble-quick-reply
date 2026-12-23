// Fetches from the reply server and packs each answer into one message for the watch.
// Rows are separated by \x1e and fields by \x1f; src/c/comm.h lists the fields.
var secure = require('./secure');
var defaults = require('./defaults');

var UNREACHABLE = "Can't reach your computer. Is it awake, and Tailscale on?";
var UNREACHABLE_ONLINE = "Can't reach your computer. In the Pebble app, allow Quick Reply its address.";
var ROW = '\x1e', FIELD = '\x1f';
var MAX_BYTES = 6000;
var NAMES = { imessage: 'iMessage', gmail: 'Gmail', whatsapp: 'WhatsApp', messenger: 'Messenger', demo: 'Demo', test: 'Test' };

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

// Archived WhatsApp chats are left out unless this is on.
function archived() { return !!stored('settings', {}).archived; }

function sendLook() {
  send({ CMD: 'look', SEQ: 0, ID: '', DATA: pack([[look().dark ? '1' : '0', String(parseInt(look().accent, 16) || 0)]]) });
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

// Shows the latest message as a popup, then keeps watching for more while the popup is open.
function watchForNew(seq, wait) {
  request({ op: 'newest', seen: seen(), wait: wait, opened: !popupShown, archived: archived() }, (wait + 25) * 1000, function (error, r) {
    // Tailscale or the phone's network may still be waking up.
    if ((error === UNREACHABLE || error === UNREACHABLE_ONLINE) && !popupShown && ++openTries < 5) {
      return setTimeout(function () { watchForNew(seq, wait); }, 700 * openTries);
    }
    if (error) return answer('popup', seq, '', error);
    locate(r.locate);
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
    answer('popup', seq, t.id, null, pack([[t.id, t.service, clean(t.name, 40), clean(t.text, 700),
                                            ago(t.ts), t.canReply ? '1' : '0',
                                            t.ts < newestShown ? '1' : '0']]));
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
  newest: function (seq) {
    if (!isPaired()) return needsSetup(seq);
    watching = true; watchForNew(seq, 10);
  },
  threads: function (seq) {
    if (!isPaired()) return needsSetup(seq);
    request({ op: 'threads', archived: archived() }, 25000, function (error, r) {
      if (error) return answer('threads', seq, '', error);
      locate(r.locate);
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
  messages: function (seq, id) {
    request({ op: 'messages', id: id }, 25000, function (error, r) {
      if (error) return answer('messages', seq, id, error);
      answer('messages', seq, id, null, pack(r.messages.slice(-10).map(function (m) {
        return [m.me ? '1' : '0', clean(m.who, 20), clean(m.text, 500), ago(m.ts)];
      }), true));
    });
  },
  suggest: function (seq, id) {
    request({ op: 'suggestions', id: id }, 30000, function (error, r) {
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
  if (m.type === 'load') return e.respond({ url: s.url, paired: isPaired(), look: look(), archived: archived() });
  if (m.type === 'look') {
    save({ look: { dark: !!m.dark, accent: String(m.accent) } });
    sendLook();
    return e.respond({});
  }
  if (m.type === 'archived') {
    save({ archived: !!m.on });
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
    if (!error && toldSetup) {
      toldSetup = false;
      send({ CMD: 'ready', SEQ: 0, ID: '' });  // The watch starts afresh.
    }
    e.respond({ ok: !error, message: error || 'Connected and encrypted: ' + r.threads.length + ' conversations.' });
  });
});
