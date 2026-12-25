// Checks how chats show which app they're in: only the name unless somebody chooses otherwise.
//   node tests/style.js
var assert = require('assert');
var store = {}, handlers = {}, sent = [];
global.localStorage = {
  getItem: function (k) { return k in store ? store[k] : null; },
  setItem: function (k, v) { store[k] = v; }
};
global.Pebble = {
  addEventListener: function (name, f) { handlers[name] = f; },
  sendAppMessage: function (m, done) { sent.push(m); done(); }
};
function start() {
  delete require.cache[require.resolve('../src/pkjs/index.js')];
  require('../src/pkjs/index.js');
  handlers.ready();
}
function page(data) {
  var answer;
  handlers.configmessage({ data: data, respond: function (r) { answer = r; } });
  return answer;
}
function look() { return sent.filter(function (m) { return m.CMD === 'look'; }).pop().DATA.split('\x1e')[0].split('\x1f'); }
function order() {
  var row = sent.filter(function (m) { return m.CMD === 'look'; }).pop().DATA.split('\x1e')[1];
  return row ? row.split('\x1f') : [];
}

start();
assert.strictEqual(look()[2], '2', 'should name the app and nothing else at first');
assert.deepStrictEqual(page({ type: 'load' }).style, { name: true });
page({ type: 'look', dark: true, accent: 'ff0000' });
page({ type: 'style', style: { group: true, icon: true, colour: true, other: true } });
assert.deepStrictEqual(look(), ['1', String(0xff0000), '13'], 'should reach the watch at once, and keep the look');
assert.deepStrictEqual(page({ type: 'load' }).style, { group: true, name: false, icon: true, colour: true });
start();
assert.strictEqual(look()[2], '13', 'should be remembered');
page({ type: 'style', style: {} });
assert.strictEqual(look()[2], '0', 'should be able to turn everything off');

assert.deepStrictEqual(order(), [], 'should leave the order to the newest message at first');
page({ type: 'order', order: ['gmail', 'whatsapp', 'gmail', 'other', 'imessage', 'messenger'] });
assert.deepStrictEqual(order(), ['gmail', 'whatsapp', 'imessage', 'messenger'], 'should send each known app once, in order');
start();
assert.deepStrictEqual(page({ type: 'load' }).order, ['gmail', 'whatsapp', 'imessage', 'messenger'], 'should be remembered');
page({ type: 'order', order: [] });
assert.deepStrictEqual(order(), [], 'should be able to go back');

assert.strictEqual(page({ type: 'load' }).used.length, 9, 'should offer every app until there are chats');
var settings = JSON.parse(store.settings);
settings.used = ['imessage', 'signal'];
store.settings = JSON.stringify(settings);
start();
assert.deepStrictEqual(page({ type: 'load' }).used, ['imessage', 'signal'], 'should then offer only the ones in use');
page({ type: 'order', order: ['signal', 'gmail', 'imessage'] });
assert.deepStrictEqual(page({ type: 'load' }).used, ['imessage', 'gmail', 'signal'], 'should keep an app that was put in order');
console.log('Chats show their app the way that was chosen.');
