<img src="docs/icon.png" width="72" alt="">

# Quick Reply for Pebble

**Answer iPhone messages from a Pebble Round 2.** A message opens on the watch like a normal
notification. Pick a suggested reply or dictate one, and it's sent.

![A message, its suggested replies, the send screen and the inbox](docs/screens.png)

- **Replies that fit.** A small AI model on your own server suggests three. It uses your calendar and
  the weather only when the message is about them.
- **Dictation.** Uses the watch's own, with the speech setting you chose in the Pebble app.
- **Private.** Everything between phone and server is encrypted, and messages are never stored.
- **Touch and buttons.** Scroll, tap and swipe, or never touch the screen.

> [!IMPORTANT]
> **This is for iPhone only. On Android you don't need it.** Android lets the Pebble app use the Reply
> button of a notification directly, so replies and dictation already work there, with no server. iOS
> gives watches no such access, which is why this takes a server and an automation.

## Status

An early version. It works with the demo conversations it starts with.

| Service | State |
|---|---|
| iMessage | Built, not yet tried with a real account. Needs an always-on Mac with [BlueBubbles](https://bluebubbles.app) |
| Gmail | Built, not yet tried with a real account |
| WhatsApp, Messenger | Not built. Neither has an official way to do this for personal accounts |

Opening by itself relies on an iPhone automation, which is still being tested. For iMessage alone, look
at **Set up messaging** in the Pebble app first: it may be all you need.

## Set it up

You need:

- a Pebble Round 2 and an iPhone with the Pebble app
- a computer that stays on, with [Docker](https://docs.docker.com/get-docker/) or Python 3.11 or later
- [Tailscale](https://tailscale.com) on that computer and on the iPhone

**1. Start the server**

```sh
cd server
./setup.sh              # makes the settings file and prints a pairing code
docker compose up -d    # or ./run.sh without Docker
```

Without Docker, install [Ollama](https://ollama.com) yourself, run `ollama pull qwen3:1.7b`, and set
`OLLAMA_URLS=http://127.0.0.1:11434` in `server/.env`.

**2. Install the watch app.** With the [Pebble SDK](https://developer.repebble.com) and Developer
Connection on in the Pebble app:

```sh
pebble build && pebble install --phone IPHONE_ADDRESS
```

Developer Connection is only for installing. Turn it off afterwards.

**3. Pair.** Open Quick Reply's settings in the Pebble app and paste the pairing code.

**4. Open it when a message arrives.** In Apple's Shortcuts app, add an automation for notifications
from your messaging app, set to run immediately, with Pebble's **Launch Watch App on Watch** action and
Quick Reply. Then mute that messaging app in Pebble's notification settings, so each message shows once.

**5. Connect real accounts.** Fill them in in `server/.env`, remove `QR_DEMO=1`, and start the server
again. Each setting is explained there.

## Look after the server

| To | Do |
|---|---|
| Update | Replace the files, keep `.env`, then `docker compose up -d --build` |
| Move to another computer | Copy the folder with `.env`, run `./setup.sh NEW_ADDRESS`, start it, pair again |
| Back up | Keep `.env` somewhere safe. There is no other data |
| Lock out a lost phone | `./setup.sh --new-key`, restart, pair again |
| Use an Ollama you already run | Empty `COMPOSE_PROFILES` in `.env` and set `OLLAMA_URLS` |

It has no web page of its own. A Docker manager such as [Dockge](https://github.com/louislam/dockge)
can start, stop and update it, and edit its settings.

Never forward its port on your router.

## Who can read the messages

| Link | Protection |
|---|---|
| Watch to phone | Bluetooth's encrypted pairing |
| Phone to server | Sealed with a key only the two hold, inside Tailscale's own encryption |
| Server to AI model | Stays on your computers. Models that Ollama runs in its cloud are refused |

- The seal holds even with Tailscale off. A network in between sees only when messages pass and roughly
  how big they are. The server rejects anything altered, repeated or more than two minutes old.
- The watch app asks for the `LocalNetwork` permission only, so the phone won't let it contact the wider
  internet. That covers Tailscale addresses (100.64.0.0/10), but not Tailscale names.
- Asked if you're free, a suggestion says busy or free, never what the plans are.
- The weather comes from [Open-Meteo](https://open-meteo.com), which gets your position rounded to
  about 10 km. It is off until you set one.
- With cloud dictation on in the Pebble app, that service hears your recording. Choose local with no
  fallback to keep it on your devices.

## Develop

```
src/c/      the watch app
src/pkjs/   its part on the phone
server/     the server, in Python
```

```sh
pebble build && pebble install --emulator gabbro
cd server && ./setup.sh && ./run.sh
.venv/bin/python -m unittest test_server      # in server/
node tests/phone.js "ADDRESS:8787#KEY"        # the phone's code against a running demo server
```

- **Services.** Write a class with `name`, `threads()`, `messages(thread)` and `send(thread, text)`; see
  `quickreply/demo.py`. `send` raises `Offline` when nothing was sent and `Uncertain` when it may have
  been, which is never retried.
- **Suggestions.** `suggest.py` sorts each message into a kind (yes or no, a choice, bad news...) and
  asks for three replies that suit it. `context.py` decides whether the calendar or weather matters. That
  is code, not the model, so unrelated messages never see either.
- **Touch.** Scrolling and swipes are the system's; `touch.c` adds the taps it leaves out.
- **Animations.** Raise `FX_SLOW` in `fx.h` to watch them frame by frame.

## Licence

[MIT](LICENSE). Encryption on the phone is [TweetNaCl.js](https://tweetnacl.js.org), in the public domain.
Not made or endorsed by Pebble or Apple.
