// Checks that the archived chats setting is off to begin with, is kept, and goes with what the watch asks for.
//   node tests/archived.js
var assert = require('assert');
var secure = require('../src/pkjs/secure');
var store = { settings: JSON.stringify({ url: 'http://server', key: 'ab'.repeat(32) }) }, asked = [], handlers = {};

// Stands in for the encryption, to read what would be sent.
secure.seal = function (key, body) { return { wire: JSON.stringify(body), nonce: '' }; };
secure.open = function (key, text) { return JSON.parse(text); };
global.localStorage = { getItem: function (k) { return k in store ? store[k] : null; }, setItem: function (k, v) { store[k] = v; } };
global.Pebble = { addEventListener: function (name, f) { handlers[name] = f; }, sendAppMessage: function (m, done) { done(); } };
global.XMLHttpRequest = class {
  open() {}
  setRequestHeader() {}
  send(wire) {
    var body = JSON.parse(wire);
    asked.push([body.op, body.archived]);
    this.status = 200;
    this.responseText = JSON.stringify({ status: 200, body: { threads: [], canned: [], offline: [], thread: null } });
    this.onload();
  }
};

function start() {
  delete require.cache[require.resolve('../src/pkjs/index.js')];
  require('../src/pkjs/index.js');
}
function page(message) {
  var answer;
  handlers.configmessage({ data: message, respond: function (r) { answer = r; } });
  return answer;
}
function lists() {
  asked = [];
  ['threads', 'newest'].forEach(function (cmd) { handlers.appmessage({ payload: { CMD: cmd, SEQ: 1, ID: '' } }); });
  return asked;
}

start();
assert.deepStrictEqual(lists(), [['threads', false], ['newest', false]]);
assert.strictEqual(page({ type: 'load' }).archived, false);
page({ type: 'archived', on: true });
start();  // As when the app is next opened.
assert.deepStrictEqual(lists(), [['threads', true], ['newest', true]]);
var loaded = page({ type: 'load' });
assert.deepStrictEqual([loaded.archived, loaded.url], [true, 'http://server'], 'should keep the pairing too');
page({ type: 'archived', on: false });
assert.deepStrictEqual(lists(), [['threads', false], ['newest', false]]);
console.log('Archived chats are only asked for when the setting is on.');
process.exit();
