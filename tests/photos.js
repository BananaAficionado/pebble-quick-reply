// Checks that photos are only described or sent as pictures when that's chosen, and that each goes to the right message.
//   node tests/photos.js
var assert = require('assert');
var secure = require('../src/pkjs/secure');
var store = { settings: JSON.stringify({ url: 'http://server', key: 'ab'.repeat(32) }) }, asked = [], sent = [], handlers = {}, opened = 0;

// Stands in for the encryption, to read what would be sent and choose the server's answers.
secure.seal = function (key, body) { return { wire: JSON.stringify(body), nonce: '' }; };
secure.open = function (key, text) { return JSON.parse(text); };
global.localStorage = { getItem: function (k) { return k in store ? store[k] : null; }, setItem: function (k, v) { store[k] = v; } };
global.Pebble = { addEventListener: function (name, f) { handlers[name] = f; }, sendAppMessage: function (m, done) { sent.push(m); done(); } };
var PHOTO = 'Sam sent a photo', MORE = PHOTO + ': a dog on a beach';
function row(note) { return { id: 'm1', me: false, who: 'Sam', text: note + '\nLook!', note: note, photo: true, ts: 1 }; }
var answers = {
  threads: function () { return { threads: [], canned: [], offline: [], photos: true }; },
  newest: function (b) {
    if (opened++) return null;  // Nothing more arrives.
    return { canned: [], photos: true, thread: { id: 'demo-1', key: 'k', service: 'demo', name: 'Sam', text: PHOTO + '\nLook!', note: PHOTO, message: 'm1', photo: true, ts: 1, canReply: true, describing: b.describe } };
  },
  messages: function (b) { return { messages: [row(PHOTO)], describing: b.describe }; },
  thumbnail: function (b) { return { png: b.message === 'm1' ? 'iVBORw0KGgo=' : '' }; },
  described: function () { return { messages: [{ id: 'm0', text: 'Hi', ts: 0 }, row(MORE)], describing: false }; }
};
global.XMLHttpRequest = class {
  open() {}
  setRequestHeader() {}
  send(wire) {
    var body = JSON.parse(wire), answer = answers[body.op](body);
    asked.push([body.op, body.describe]);
    if (!answer) return;
    this.status = 200;
    this.responseText = JSON.stringify({ status: 200, body: answer });
    this.onload();
  }
};
function start() {
  delete require.cache[require.resolve('../src/pkjs/index.js')];
  require('../src/pkjs/index.js');
  opened = 0;
}
function page(message) {
  var answer;
  handlers.configmessage({ data: message, respond: function (r) { answer = r; } });
  return answer;
}
function ask(cmd, id) {
  asked = []; sent = [];
  handlers.appmessage({ payload: { CMD: cmd, SEQ: 1, ID: id || '' } });
  return sent.filter(function (m) { return m.CMD !== 'canned' && m.CMD !== 'thumb'; }).map(function (m) { return [m.CMD, m.DATA.split(/[\x1e\x1f]/)]; });
}

start();
var loaded = page({ type: 'load' });
assert.deepStrictEqual([loaded.photoMode, loaded.photos], ['text', undefined]);
assert.strictEqual(ask('messages', 'demo-1').length, 1);
assert.deepStrictEqual(asked, [['messages', false]]);
assert.strictEqual(ask('newest').length, 1);

page({ type: 'photoMode', mode: 'describe' });
start();  // As when the app is next opened.
loaded = page({ type: 'load' });
assert.deepStrictEqual([loaded.photoMode, loaded.photos, loaded.url], ['describe', true, 'http://server']);
var chat = ask('messages', 'demo-1');
assert.deepStrictEqual(asked, [['messages', true], ['described', true]]);
assert(chat[0][1].includes(PHOTO) && !chat[0][1].includes(MORE) && chat[1][1].includes(MORE), 'should show it at once, then describe it');
var popup = ask('newest');
assert.deepStrictEqual(popup.map(function (m) { return m[0]; }), ['popup', 'described']);
assert.deepStrictEqual([popup[0][1][7], popup[1][1][7]], [PHOTO, MORE]);
assert.deepStrictEqual([popup[0][1][3], popup[1][1][3], chat[1][1][8]], ['Look!', 'Look!', 'Look!'], 'should keep what was written apart');
assert.strictEqual(popup[0][1][10], popup[1][1][10], 'should carry the same number');
assert(!sent.some(function (m) { return m.CMD === 'thumb'; }));

page({ type: 'photoMode', mode: 'thumbnail' });
start();
function thumb() { return sent.filter(function (m) { return m.CMD === 'thumb'; }); }
var PNG = [137, 80, 78, 71, 13, 10, 26, 10];
chat = ask('messages', 'demo-1');
assert.deepStrictEqual(asked, [['messages', false], ['thumbnail', undefined]], 'should not ask the model');
assert.deepStrictEqual([thumb().length, thumb()[0].IMAGE, thumb()[0].DATA], [1, PNG, chat[0][1][5]], 'should carry the number of its message');
popup = ask('newest');
assert.deepStrictEqual([popup.length, thumb().length, thumb()[0].IMAGE, thumb()[0].DATA], [1, 1, PNG, popup[0][1][10]]);

Pebble.getActiveWatchInfo = function () { return { platform: 'flint' }; };
start();
loaded = page({ type: 'load' });
assert.deepStrictEqual([loaded.mono, loaded.photoMode], [true, 'text'], 'should not offer pictures in black and white');
ask('messages', 'demo-1');
assert.deepStrictEqual([asked, thumb().length], [[['messages', false]], 0], 'should neither fetch one nor ask the model instead');
Pebble.getActiveWatchInfo = function () { return { platform: 'emery' }; };
assert.deepStrictEqual([page({ type: 'load' }).mono, page({ type: 'load' }).photoMode], [false, 'thumbnail'], 'should keep the choice for a colour watch');
console.log('Photos are described or sent as pictures only when chosen.');
process.exit();
