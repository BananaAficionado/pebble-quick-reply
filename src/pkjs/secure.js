// The phone's half of server/quickreply/secure.py: seals requests and opens answers with the key
// both sides hold. The phone's JavaScript has no crypto of its own, hence tweetnacl.
var nacl = require('./vendor/nacl-fast');

var PAD = 512;
var count = 0;

function utf8(text) {
  var s = unescape(encodeURIComponent(text));
  var out = new Uint8Array(s.length);
  for (var i = 0; i < s.length; i++) out[i] = s.charCodeAt(i);
  return out;
}

function text(bytes) {
  var s = '';
  for (var i = 0; i < bytes.length; i++) s += String.fromCharCode(bytes[i]);
  return decodeURIComponent(escape(s));
}

function hex(bytes) {
  var s = '';
  for (var i = 0; i < bytes.length; i++) s += (bytes[i] < 16 ? '0' : '') + bytes[i].toString(16);
  return s;
}

function unhex(s) {
  if (!/^([0-9a-f]{2})*$/.test(s)) throw new Error('not hex');
  var out = new Uint8Array(s.length / 2);
  for (var i = 0; i < out.length; i++) out[i] = parseInt(s.substr(2 * i, 2), 16);
  return out;
}

function join(a, b) {
  var out = new Uint8Array(a.length + b.length);
  out.set(a);
  out.set(b, a.length);
  return out;
}

function derive(key, purpose) {
  return nacl.hash(join(utf8('quick-reply/2/' + purpose + '/'), unhex(key))).subarray(0, 32);
}

exports.validKey = function (key) { return /^[0-9a-f]{64}$/.test(key); };

// Returns { wire, nonce }. The nonce is a keyed hash of the message, which holds the time and a
// counter, so it never repeats and needs no random numbers from the phone.
exports.seal = function (key, request) {
  request.t = Date.now() / 1000;
  request.n = ++count + '-' + Math.random();
  var message = JSON.stringify(request);
  var bytes = utf8(message);
  var padded = new Uint8Array(Math.ceil(bytes.length / PAD) * PAD);
  for (var i = 0; i < padded.length; i++) padded[i] = 32;
  padded.set(bytes);
  var nonce = nacl.hash(join(derive(key, 'request-nonce'), padded)).subarray(0, 24);
  return { wire: hex(join(nonce, nacl.secretbox(padded, nonce, derive(key, 'request')))), nonce: hex(nonce) };
};

// Throws unless our server wrote this in answer to that request.
exports.open = function (key, wire, requestNonce) {
  var raw = unhex(wire);
  var plain = nacl.secretbox.open(raw.subarray(24), raw.subarray(0, 24), derive(key, 'answer'));
  if (!plain) throw new Error('unreadable');
  var answer = JSON.parse(text(plain));
  if (answer.re !== requestNonce) throw new Error('not for this request');
  return answer;
};
