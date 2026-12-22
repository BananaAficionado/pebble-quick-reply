// Pairs the phone's own code with a running server and sends a reply.
//   node tests/phone.js "100.x.y.z:8787#key"
var assert = require('assert');
var code = process.argv[2];
var store = {}, handlers = {}, waiting = {};

global.localStorage = {
  getItem: function (k) { return k in store ? store[k] : null; },
  setItem: function (k, v) { store[k] = v; }
};
global.Pebble = {
  addEventListener: function (name, f) { handlers[name] = f; },
  sendAppMessage: function (m, done) {
    if (done) done();
    if (waiting[m.CMD]) waiting[m.CMD](m);
  }
};
global.XMLHttpRequest = class {
  open(method, url) { this.url = url; }
  setRequestHeader() {}
  send(body) {
    fetch(this.url, { method: 'POST', body: body }).then(async (r) => {
      this.status = r.status;
      this.responseText = await r.text();
      this.onload();
    }).catch(() => this.onerror());
  }
};
require('../src/pkjs/index.js');

function pair(code) {
  return new Promise(function (respond) {
    handlers.configmessage({ data: { type: 'save', code: code }, respond: respond });
  });
}

function ask(cmd, id, text) {
  return new Promise(function (done) {
    waiting[cmd] = done;
    handlers.appmessage({ payload: { CMD: cmd, SEQ: 7, ID: id, TEXT: text } });
  });
}

(async function () {
  assert(!(await pair(code.slice(0, -10))).ok, 'took part of a code');
  assert(!(await pair(code.replace(/#.*/, '#' + 'ab'.repeat(32)))).ok, 'took the wrong key');
  var r = await pair(code);
  assert(r.ok, r.message);
  var threads = await ask('threads', '', '');
  assert(/Sam Lee/.test(threads.DATA), 'no demo conversations');
  var cells = threads.DATA.split(/[\x00-\x1f]/);  // Each row starts: id, service, name.
  var sent = await ask('reply', cells[cells.indexOf('Sam Lee') - 2], 'On my way');
  assert(!sent.ERROR, sent.ERROR);
  console.log('Paired, listed conversations and sent a reply.');
  process.exit();
})().catch(function (e) { console.error(e.message); process.exit(1); });
