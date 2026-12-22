<img src="docs/icon.png" width="72" alt="">

# Quick Reply for Pebble

**Answer iPhone messages from a Pebble Time, Time 2 or Round 2.** A message opens on the watch like a normal
notification. Pick a suggested reply or dictate one, and it's sent.

<p align="center">
<img src="docs/demo.gif" width="300" alt="A message opens on the watch. Three dots appear, then three suggested replies type themselves in. One is picked and sent. For the next message, a reply is dictated and sent.">
<br><sub>A suggested reply, then a dictated one. Recorded in the Pebble emulator with made-up messages.</sub>
</p>

- **Replies that fit.** A small AI model on your own server suggests three. It uses your calendar and
  the weather only when the message is about them.
- **Dictation.** Uses the watch's own, with the speech setting you chose in the Pebble app.
- **Private.** Everything between phone and server is encrypted. The server doesn't store messages, except that
  WhatsApp and Messenger, if you add them, keep the last 7 days.
- **Touch and buttons.** Scroll, tap and swipe on the Time 2 and Round 2, or use the buttons on any of them.
- **Self-hosted.** It runs on your own computer, and a page in your browser sets it up.

![The management page](docs/page.jpg)

> [!IMPORTANT]
> **This is for iPhone only. On Android you don't need it.** Android lets the Pebble app use the Reply
> button of a notification directly, so replies and dictation already work there, with no server. iOS
> gives watches no such access, which is why this takes a server and an automation.

## How it works

```
iPhone gets a message  →  a shortcut opens Quick Reply on the watch
watch  ⇄  Pebble app on the iPhone  ⇄  your server  ⇄  iMessage, WhatsApp, Messenger, Gmail
                                             └─ the AI model, on the same computer
```

Four things to set up, about 30 minutes in all: the server, a way for your phone to reach it, the watch app, and the
shortcut.

## Status

An early version. It works with the demo conversations it starts with.

| Service | State |
|---|---|
| iMessage | Connects to a real account; replying is still being tested. Needs an always-on Mac with [BlueBubbles](https://bluebubbles.app) |
| Gmail | Built, not yet tried with a real account |
| WhatsApp, Messenger | Built on [mautrix](https://docs.mau.fi)'s bridges. Both connect to a real account; replying is still being tested. Against Meta's terms: read [the risks](#whatsapp-and-messenger) |

Opening by itself relies on an iPhone automation, which is still being tested. So are the
[Cloudflare](docs/cloudflare.md) and [TrueNAS](docs/truenas.md) guides. For iMessage alone, look
at **Set up messaging** in the Pebble app first: it may be all you need.

## Set it up

You need:

- a Pebble Time, Time 2 or Round 2, and an iPhone with the Pebble app
- a computer that stays on: a home server, NAS, Mac or PC. The AI model wants about 3 GB of memory, and is optional
- for iMessage, a Mac that stays on, with [BlueBubbles](https://bluebubbles.app)

**1. Choose how your phone reaches the server.** Nothing needs a port opened on your router.

| | Choose it if |
|---|---|
| [Tailscale](https://tailscale.com/download) | You want the simplest and most private way. Install it on the server and the iPhone, and sign in to both |
| [Cloudflare](docs/cloudflare.md) | You can't keep Tailscale on. It's free, with your own domain or a free Worker address |

**2. Start the server.** Pick one:

<details open>
<summary><b>Linux, Mac or Windows (WSL), with Docker.</b> Has everything, including WhatsApp and Messenger</summary>

```sh
git clone https://github.com/BananaAficionado/pebble-quick-reply
cd pebble-quick-reply/server
./quick-reply setup
./quick-reply start
```

It prints a link to the management page, where you choose a password. The page answers on the server
itself only. To open it from your phone or another computer, set `QR_ADMIN` in `.env` to the server's
Tailscale address first, as explained there.

</details>
<details>
<summary><b>TrueNAS</b></summary>

Paste one file into **Apps**. See [Run it on TrueNAS](docs/truenas.md).

</details>
<details>
<summary><b>Portainer, Synology, Unraid or another app manager</b></summary>

Use [`server/simple.yaml`](server/simple.yaml) as the compose file. Fill in the password and address at the top, start it, and
open port 8788. It doesn't include WhatsApp and Messenger.

</details>
<details>
<summary><b>Without Docker</b></summary>

With Python 3.11 or later, use `./quick-reply run` instead of `start`. Install [Ollama](https://ollama.com) yourself and
enter `http://127.0.0.1:11434` under **Suggestions**.

</details>

**3. Install the watch app.** On the iPhone, open its [page in the Pebble store](https://apps.repebble.com/3160ae8272a64c4c95c9cb3c) and add it.
Searching the store won't find it yet. You can also download `quick-reply.pbw` from the
[latest release](https://github.com/BananaAficionado/pebble-quick-reply/releases/latest) and open it with the Pebble app: tap
**Share**, then **Pebble**. To build it yourself instead, see [Develop](#develop).

**4. Pair.** Copy the pairing code from the page's **Phone** section into Quick Reply's settings in the
Pebble app. If you use Cloudflare, the Pebble app may ask whether Quick Reply can reach your address: allow it.

**5. Open it when a message arrives.** This needs iOS 27. In Apple's Shortcuts app:

<img src="server/quickreply/static/shortcut.svg" width="300" alt="The finished shortcut. When I receive a notification from Messages, Messenger or WhatsApp. Launch Quick Reply on watch. Marker A is the arrow after the apps, B is the i at the bottom, and C is the play button.">

1. Tap **+**, then **Edit** if it asks what the shortcut should do.
2. Tap **Automation**, then **Notification**, and choose your messaging apps under **App**.
3. Search for **Launch Watch App on Watch**, add it and choose **Quick Reply**.
4. Tap **›** after your apps. Turn **Automation** on and **Notify** off, so no banner shows when it runs.
5. Tap **ⓘ**, then **Privacy**, and turn on **Allow Running When Locked**.
6. Tap **▶** once and choose **Always Allow** if asked.

To check it, press **Send a test** on the management page's **Phone** section, then **▶** on the shortcut. A
made-up message opens on the watch, and the page shows when it arrives and when you answer.

Then mute those messaging apps under **Notifications** in the Pebble app, so each message shows once. The
management page and Quick Reply's settings have the full steps, with help for when it doesn't work.

**6. Connect your accounts** under **Accounts**. Each is tested before it's saved. Chats that Messages filters, such as
verification codes, are left out unless you turn them on there.

## WhatsApp and Messenger

Neither has an official way for an app to answer from a personal account, and Meta's terms don't allow
unofficial ones. **Your account could be locked or banned.** To add them anyway:

```sh
./quick-reply chats
```

Then connect each under **Accounts**. This needs Docker and about 200 MB more memory. It runs the bridges
that [mautrix](https://github.com/mautrix) publishes, unmodified, and a private Matrix server between them
and Quick Reply. That server has no way to the internet, and keeps messages for 7 days.

What keeps the risk low, following the bridges' own
[advice](https://docs.mau.fi/bridges/go/whatsapp/authentication.html):

- It signs in as an ordinary linked device, on your home connection.
- It sends only what you pick on the watch, and only in conversations that already exist. It can't start
  one, send in bulk, or reply by itself.
- Use an established account with your normal phone number. Don't connect a new one.
- Turn on two-factor authentication for Facebook first.
- Keep the bridges current. They must match what WhatsApp and Messenger expect, and new versions come out
  monthly: change the version in `compose.yaml`, then run `./quick-reply update`.

To stop, choose **Disconnect** on the page, or remove it under **Linked Devices** in WhatsApp.

## Look after the server

The management page shows whether everything is connected and lets you change it all: accounts, the AI
model, calendars, weather, quick replies, the pairing code. Changes take effect straight away.

The command line does the rest:

| Command | Does |
|---|---|
| `./quick-reply status` | Says whether it's running and answering |
| `./quick-reply logs` | Shows what it prints |
| `./quick-reply chats` | Adds WhatsApp and Messenger |
| `./quick-reply cloudflare` | Uses a [Cloudflare Tunnel](docs/cloudflare.md) instead of Tailscale |
| `./quick-reply update` | Rebuilds. Run `git pull` first |
| `./quick-reply pair` | Prints the pairing code |
| `./quick-reply new-key` | Locks out every paired phone, such as a lost one |
| `./quick-reply reset-password` | Lets you choose a new password for the page |

**To move it**, stop it, copy the `server` folder to the new computer, and run
`./quick-reply setup NEW_ADDRESS` and `./quick-reply start` there. Then pair again. **To back it up**, keep
a copy of the `data` folder and `.env` somewhere safe.

Never forward its ports on your router. Use Tailscale or Cloudflare.

## Who can read the messages

| Link | Protection |
|---|---|
| Watch to phone | Bluetooth's encrypted pairing |
| Phone to server | Sealed with a key only the two hold, inside Tailscale's or Cloudflare's own encryption |
| Browser to management page | A password, inside Tailscale's encryption or on the server itself |
| Server to AI model | Stays on your computers. Models that Ollama runs in its cloud are refused |

- The seal holds even with Tailscale off, and against Cloudflare. A network in between sees only when messages pass and roughly
  how big they are. The server rejects anything altered, repeated or more than two minutes old.
- The watch app asks for `LocalNetwork`, and for `Location` only if you have the weather follow your
  phone. `LocalNetwork` covers
  Tailscale addresses (100.64.0.0/10), but not Tailscale names. The phone asks you before it contacts anywhere else, which
  with Cloudflare is your own address.
- The management page never shows a message, and never gives back a password you've saved.
- Asked if you're free, a suggestion says busy or free, never what the plans are.
- The weather comes from [Open-Meteo](https://open-meteo.com), which gets your position rounded to
  about 10 km. It is off until you choose a place, or have it follow your phone. Your phone rounds its
  location before sending it, and the server keeps only the latest.
- With cloud dictation on in the Pebble app, that service hears your recording. Choose local with no
  fallback to keep it on your devices.

## Several messages and groups

- Suggestions cover everything one person has sent since your last message, not just the latest.
- In a group, they answer an earlier question while others are still answering it. Once somebody says
  something else, they answer that instead.
- A group question that names someone else gets no suggestions, only dictation and your quick replies.
- A reply goes to the whole conversation, never to one message in it.

## Dark mode and colours

Apps can't read the watch's dark mode or accent colour yet, so choose both in the Pebble app, under Quick
Reply's settings. WhatsApp, Messenger and iMessage keep their own colours.

## A model tuned for replies

`tuning/` has what it takes to teach the model this one job: 782 example messages, written by Claude Opus 5.6,
and the scripts to train and judge. No real messages were used. Training takes about 15 minutes on an M3 Mac.

Claude judged the result against the untuned model on 75 new messages, without being told whose answers were
whose. The tuned model was better on 48, worse on 22, and level on 5. On an old Xeon it took 2.2 seconds
instead of 6.2, because it no longer needs instructions. It was worse with calendars and weather, so those
still go to the untuned model.

1. `python tuning/prepare.py data`, then `mlx_lm.lora -c tuning/lora.yaml --model mlx-community/Qwen3-1.7B-8bit
   --data data --adapter-path trained`. The version that was judged stopped at 300 steps.
2. Copy `Qwen/Qwen3-1.7B` and run `python tuning/merge.py COPY trained/0000300_adapters.safetensors 10`.
3. With llama.cpp, run `convert_hf_to_gguf.py COPY --outtype f16`, then `llama-quantize` to `Q4_K_M`, naming
   the result `quick-reply.gguf`.
4. Beside `tuning/Modelfile`, run `ollama create quick-reply:1.7b`. Any name starting `quick-reply` gets the
   short prompt.
5. Set `OLLAMA_MODEL=quick-reply:1.7b` and `OLLAMA_FACTS_MODEL=qwen3:1.7b`, and let Ollama keep two models loaded.

## Develop

```
src/c/      the watch app
src/pkjs/   its part on the phone
server/     the server, in Python, and its management page
cloudflare/ the optional Worker
truenas/    the app for TrueNAS's catalog
store/      the Pebble store listing
```

With the [Pebble SDK](https://developer.repebble.com), and Developer Connection on in the Pebble app while you install:

```sh
pebble build && pebble install --phone IPHONE_ADDRESS
pebble install --emulator gabbro
cd server && ./quick-reply setup && ./quick-reply run
.venv/bin/python -m unittest test_server      # in server/
node tests/phone.js "ADDRESS:8787#KEY"        # the phone's code against a running demo server
```

- **Services.** Write a class with `name`, `threads()`, `messages(thread)` and `send(thread, text)`; see
  `quickreply/demo.py`. `send` raises `Offline` when nothing was sent and `Uncertain` when it may have
  been, which is never retried.
- **Suggestions.** `suggest.py` sorts each message into a kind (yes or no, a choice, bad news...) and
  asks for three replies that suit it. `context.py` decides whether the calendar or weather matters. That
  is code, not the model, so unrelated messages never see either.
- **Screens.** Sizes for each watch are in `sizes.h` and at the top of each file, as `FIT(round, large, small)`.
- **Touch.** Scrolling and swipes are the system's; `touch.c` adds the taps it leaves out.
- **Animations.** Raise `FX_SLOW` in `fx.h` to watch them frame by frame.

**To release,** set the same version in `package.json`, `server/quickreply/__init__.py` and `truenas/quick-reply`, then push a tag
such as `v0.5.0`. GitHub builds the watch app and the server's image.

## Licence

[MIT](LICENSE). Encryption on the phone is [TweetNaCl.js](https://tweetnacl.js.org), in the public domain.
Not made or endorsed by Pebble, Apple or Meta.
