"""The page that a pairing QR code opens on the iPhone, with one button that copies the code.

The code is after the # in the address, which a browser keeps to itself: it's never sent, here or anywhere.
"""

import base64
import hashlib

STYLE = """:root { color-scheme: light dark; --page: #f2f2f7; --card: #fff; --dim: #6b6b70; font: 17px/1.45 -apple-system, system-ui, sans-serif; }
@media (prefers-color-scheme: dark) { :root { --page: #000; --card: #1c1c1e; --dim: #a0a0a6; } }
body { margin: 0 auto; padding: 32px 16px; max-width: 480px; background: var(--page); }
main { padding: 22px; background: var(--card); border-radius: 18px; }
h1 { margin: 0 0 6px; font-size: 26px; } p { margin: 0 0 16px; color: var(--dim); }
button { width: 100%; padding: 15px; font: inherit; font-weight: 600; color: #fff; background: #0055aa; border: 0; border-radius: 12px; }
button:disabled { opacity: .5; } ol { margin: 20px 0 0; padding-left: 22px; } li { margin-bottom: 8px; }"""

SCRIPT = """var key = location.hash.slice(1), button = document.querySelector('button'), told = document.querySelector('#told');
history.replaceState(null, '', location.pathname);
if (!/^[0-9a-f]{64}$/.test(key)) {
  told.textContent = 'There is no pairing code here. Scan the QR code again.';
} else {
  var code = (location.protocol === 'https:' ? location.origin : location.host) + '#' + key;
  button.disabled = false;
  button.onclick = function () {
    var box = document.createElement('textarea');
    box.value = code; box.readOnly = true;
    document.body.appendChild(box);
    box.select(); box.setSelectionRange(0, code.length);
    var done = document.execCommand('copy');
    box.remove();
    button.textContent = done ? 'Copied' : 'Try again';
    if (done) told.textContent = 'Now paste it in the Pebble app.';
  };
}"""

PAGE = ("""<!DOCTYPE html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pair Quick Reply</title>
<style>%s</style>
<main>
<h1>Pair Quick Reply</h1>
<p id="told">This phone can reach your computer. Copy the code, then paste it in the Pebble app.</p>
<button disabled>Copy the pairing code</button>
<ol>
<li>Open the <b>Pebble</b> app and find <b>Quick Reply</b> among your apps.</li>
<li>Open its <b>settings</b>.</li>
<li>Paste into <b>Pairing code</b> and tap <b>Pair</b>.</li>
</ol>
</main>
<script>%s</script>
</html>
""" % (STYLE, SCRIPT)).encode()


def _hash(text):
    return "'sha256-%s'" % base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()


HEADERS = (("Content-Type", "text/html; charset=utf-8"), ("Referrer-Policy", "no-referrer"), ("X-Content-Type-Options", "nosniff"),
           ("Content-Security-Policy", "default-src 'none'; style-src %s; script-src %s; base-uri 'none'; form-action 'none'; "
                                       "frame-ancestors 'none'" % (_hash(STYLE), _hash(SCRIPT))))
