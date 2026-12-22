// Checks when the phone looks up where it is, and that the exact place never leaves it.
//   node tests/location.js
var assert = require('assert');
var secure = require('../src/pkjs/secure');
var KEY = 'ab'.repeat(32), told = [], lookups = 0, wanted = false, answer = null, handlers = {};

// Stands in for the encryption, to read what would be sent and choose the server's answer.
secure.seal = function (key, body) { return { wire: JSON.stringify(body), nonce: '' }; };
secure.open = function (key, text) { return JSON.parse(text); };
global.localStorage = {
  getItem: function (k) { return k === 'settings' ? JSON.stringify({ url: 'http://server', key: KEY }) : null; },
  setItem: function () {}
};
global.Pebble = {
  addEventListener: function (name, f) { handlers[name] = f; },
  sendAppMessage: function (m, done) { done(); }
};
global.XMLHttpRequest = class {
  open() {}
  setRequestHeader() {}
  send(wire) {
    var body = JSON.parse(wire);
    if (body.op === 'place') told.push(body.place);
    this.status = 200;
    this.responseText = JSON.stringify({ status: 200, body: { threads: [], canned: [], offline: [], locate: wanted } });
    this.onload();
  }
};
Object.defineProperty(global, 'navigator', { configurable: true, value: { geolocation: {
  getCurrentPosition: function (ok, no) { lookups++; answer ? ok({ coords: answer }) : no({ code: 1 }); }
} } });

function open(times) {
  delete require.cache[require.resolve('../src/pkjs/index.js')];
  require('../src/pkjs/index.js');
  told = []; lookups = 0;
  while (times--) handlers.appmessage({ payload: { CMD: 'threads', SEQ: 1, ID: '' } });
}

open(2);
assert.deepStrictEqual([lookups, told], [0, []], 'looked without being asked');
wanted = true;
answer = { latitude: -37.8136, longitude: 144.9631 };
open(2);
assert.deepStrictEqual([lookups, told], [1, ['-37.8,145']], 'should look once and round');
answer = null;
open(1);
assert.deepStrictEqual(told, [''], 'should say it was refused');
Object.defineProperty(global, 'navigator', { configurable: true, value: {} });
open(1);
assert.deepStrictEqual(told, [''], 'should cope without location');
console.log('Location is only used when asked for, and rounded first.');
