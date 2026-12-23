"""The page that a pairing QR code opens on the iPhone, with one button that copies the code.

The code is after the # in the address, which a browser keeps to itself: it's never sent, here or anywhere.
"""

import base64
import hashlib

STYLE = """:root { color-scheme: light dark; --page: #fff; --text: #16191d; --dim: #5c6370; --field: #0055aa; --blue: #0055aa; --on-blue: #fff; font: 17px/1.45 -apple-system, system-ui, sans-serif; }
@media (prefers-color-scheme: dark) { :root { --page: #15171a; --text: #eceef1; --dim: #a0a7b2; --field: #003d7a; --blue: #7ab8f5; --on-blue: #06203a; } }
* { box-sizing: border-box; }
body { margin: 0; color: var(--text); background: var(--page); }
header { padding: 40px 20px 28px; color: #fff; background: var(--field); } h1, main, header p { max-width: 480px; margin: 0 auto; }
h1 { font-size: 30px; line-height: 1.15; letter-spacing: -.015em; } header p { margin-top: 8px; } main { padding: 24px 20px; }
button { width: 100%; padding: 15px; font: inherit; font-weight: 600; color: var(--on-blue); background: var(--blue); border: 0; border-radius: 6px; }
button:disabled { opacity: .45; } :focus-visible { outline: 3px solid var(--blue); outline-offset: 2px; }
ol { margin: 28px 0 0; padding-left: 24px; } li { margin-bottom: 10px; padding-left: 4px; } li::marker { font-weight: 700; color: var(--blue); }"""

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
<header>
<h1>Pair Quick Reply</h1>
<p id="told">This phone can reach your computer. Copy the code, then paste it in the Pebble app.</p>
</header>
<main>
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
