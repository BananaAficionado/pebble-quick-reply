// Checks how a new message opens on the watch, when it closes, and what the computer is told was read.
//   node tests/alerts.js
var assert = require('assert');
var secure = require('../src/pkjs/secure');
var store = { settings: JSON.stringify({ url: 'http://server', key: 'ab'.repeat(32) }) }, asked = [], sent = [], handlers = {}, next;

// Stands in for the encryption, to read what would be sent and choose the server's answers.
secure.seal = function (key, body) { return { wire: JSON.stringify(body), nonce: '' }; };
secure.open = function (key, text) { return JSON.parse(text); };
global.localStorage = { getItem: function (k) { return k in store ? store[k] : null; }, setItem: function (k, v) { store[k] = v; } };
global.Pebble = { addEventListener: function (name, f) { handlers[name] = f; }, sendAppMessage: function (m, done) { sent.push(m); done(); } };
global.XMLHttpRequest = class {
  open() {}
  setRequestHeader() {}
  send(wire) {
    var body = JSON.parse(wire);
    asked.push(body);
    var thread = next;
    next = null;
    if (body.op === 'newest' && !thread) return;  // Nothing more arrives.
    this.status = 200;
    this.responseText = JSON.stringify({ status: 200, body: { threads: [], messages: [], canned: [], offline: [], thread: thread } });
    this.onload();
  }
};
function start() {
  delete require.cache[require.resolve('../src/pkjs/index.js')];
  require('../src/pkjs/index.js');
  asked = []; sent = [];
  handlers.ready();
}
function page(message) {
  var answer;
  handlers.configmessage({ data: message, respond: function (r) { answer = r; } });
  return answer;
}
function ask(cmd, id, text) { handlers.appmessage({ payload: { CMD: cmd, SEQ: 1, ID: id || '', TEXT: text } }); }
function closes() { return sent.filter(function (m) { return m.CMD === 'look'; }).pop().DATA.split('\x1e')[0].split('\x1f')[3]; }
// What the watch gets for a message: how many are unread, and what it says instead of the text.
function popup(more) {
  next = Object.assign({ id: 'demo-1', key: 'k1', service: 'demo', name: 'Sam', who: 'Sam', text: 'Hi', message: 'm1', ts: 1, canReply: true }, more);
  start();
  ask('newest');
  var fields = sent.filter(function (m) { return m.CMD === 'popup'; })[0].DATA.split('\x1f');
  assert.strictEqual(fields.length, 11);
  return fields.slice(8, 10);
}

start();
assert.strictEqual(closes(), '15', 'should close after 15 seconds at first');
assert.deepStrictEqual([page({ type: 'load' }).alert, page({ type: 'load' }).closes], ['full', 15]);
[5, 10, 20, 30, 0].forEach(function (seconds) {
  page({ type: 'closes', seconds: seconds });
  assert.strictEqual(closes(), String(seconds), 'should reach the watch at once');
  start();
  assert.strictEqual(closes(), String(seconds), 'should be remembered');
});
page({ type: 'closes', seconds: 7 });
assert.strictEqual(closes(), '15', 'should only take what the page offers');

assert.deepStrictEqual(popup({ waiting: 3 }), ['3', ''], 'should show it all at first');
assert.deepStrictEqual(popup({}), ['1', ''], 'should work with an older server');
page({ type: 'alert', mode: 'notice' });
assert.strictEqual(page({ type: 'load' }).alert, 'notice');
assert.deepStrictEqual(popup({ waiting: 1 }), ['1', 'Sent you a message']);
assert.deepStrictEqual(popup({ waiting: 1, group: true, who: 'Ana' }), ['1', 'Ana sent a message']);
assert.deepStrictEqual(popup({ waiting: 1, group: true, who: '' }), ['1', 'New message']);
assert.deepStrictEqual(popup({ waiting: 2, group: true }), ['2', '2 new messages']);
assert.deepStrictEqual(popup({ waiting: 10 }), ['10', '10 or more new messages']);

var read = [{ id: 'demo-1', message: 'm1', key: 'k1' }];
asked = [];
ask('messages', 'demo-1', 'peek');
ask('messages', 'demo-1');
assert.deepStrictEqual(asked.map(function (b) { return b.peek; }), [true, false], 'should only look when it opened by itself');
asked = [];
ask('read', 'demo-1');
ask('read', 'other');
assert.deepStrictEqual(asked.map(function (b) { return [b.op, b.read]; }), [['read', read]]);
['newest', 'threads'].forEach(function (cmd) {
  start();
  ask(cmd, '', 'demo-1');
  assert.deepStrictEqual(asked[0].read, read, 'should pass on what was read as the app last closed');
  asked = [];
  ask('threads', '', '');
  if (cmd === 'threads') assert.deepStrictEqual(asked[0].read, [], 'should say it once');
});
console.log('New messages open and close the way that was chosen, and count as read once somebody has seen them.');
process.exit();
