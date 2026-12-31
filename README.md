<div align="center">

<img src="docs/icon.png" width="88" alt="">

# Quick Reply for Pebble

**Answer iPhone messages from a Pebble Time, Time 2, Round 2 or 2 Duo.**

[Get started](#get-started) · [Watch app](https://apps.repebble.com/3160ae8272a64c4c95c9cb3c) · [Downloads](https://github.com/BananaAficionado/pebble-quick-reply/releases/latest) · [Help](https://github.com/BananaAficionado/pebble-quick-reply/issues)

<img src="docs/demo.gif" width="300" alt="A black Pebble Time 2. A message from Sam opens, three suggested replies type themselves in, and one is picked and sent. Next, a group chat is opened from the list and answered with a suggestion. Then Mum sends a photo of a dog, and a reply is dictated and sent.">

<sub>A suggested reply, a group chat, and a dictated answer to a photo. Recorded in the Pebble emulator with made-up messages.</sub>

</div>

## Get started

iPhones don't let watches answer messages. A free app on **your own computer** makes it possible. Choose where to run it, and follow
its guide:

| Where | Step by step | Download |
|---|---|---|
| **Mac** | **[Set up on a Mac](docs/macos.md)** | [Apple Silicon](https://github.com/BananaAficionado/pebble-quick-reply/releases/latest/download/Quick-Reply-Mac-Apple-Silicon.dmg) · [Intel](https://github.com/BananaAficionado/pebble-quick-reply/releases/latest/download/Quick-Reply-Mac-Intel.dmg) |
| **Windows** | **[Set up on Windows](docs/windows.md)** | [Installer](https://github.com/BananaAficionado/pebble-quick-reply/releases/latest/download/Quick-Reply-Windows.exe) |
| **Linux desktop** | **[Set up on Linux](docs/linux.md)** | [.deb](https://github.com/BananaAficionado/pebble-quick-reply/releases/latest/download/Quick-Reply-Linux.deb) · [.rpm](https://github.com/BananaAficionado/pebble-quick-reply/releases/latest/download/Quick-Reply-Linux.rpm) · [AppImage](https://github.com/BananaAficionado/pebble-quick-reply/releases/latest/download/Quick-Reply-Linux.AppImage) |
| **Home server or NAS** | **[Set up a server](docs/server.md)** · [TrueNAS](docs/truenas.md) | Docker |

Then, for all of them:

1. **[Set up the watch and iPhone](docs/phone.md)**: add the watch app, pair, and make the shortcut
2. **[Set up iMessage](docs/imessage.md)**, if you want it. It needs a Mac that stays on
3. **[Set up Slack](docs/slack.md)**, if you want it. It needs no Mac
4. **[Choose an AI model](docs/models.md)**, if you want replies suggested

> [!TIP]
> **Which should I choose?** The computer has to be on and awake for the watch to reach it. If you have one that always is, use that. A
> server also adds WhatsApp, Messenger, Telegram, Signal, Instagram and Discord.

> [!IMPORTANT]
> **On Android you don't need this.** Android lets the Pebble app use a notification's Reply button, so replies and dictation already work
> there. iOS gives watches no such access.

## What it does

- **Suggests replies that fit.** An AI model reads the message and offers three. It can run on your own computer, or come from Claude,
  ChatGPT, Gemini, Cloudflare and others, with a second model for when the first one fails. It's optional.
- **Takes dictation**, using the watch's own.
- **Opens your way.** A new message shows in full, or only who it's from until you ask. If you don't touch the watch, it goes back to
  your watch face after 5 to 30 seconds, or stays. Several unread messages open as a conversation.
- **Shows photos** as a small picture, with several in one message to swipe through, or as a description from an AI model that can
  look at them. Both are off until you choose one. The black and white Pebble 2 Duo has descriptions only. [More](docs/models.md#photos)
- **Sorts chats your way.** Group them by messaging app, in the order you like, and tell apps apart by name, icon or colour.
- **Keeps messages private.** Everything between phone and computer is encrypted. Messages aren't stored, except that WhatsApp and
  the other chat services, if you add them, keep the last 7 days. If you choose a cloud model, messages you open are sent to that company, and
  photos only if you turn that on. Slack and Telegram messages are left out until you choose otherwise.
- **Shows what the AI uses.** Response times, tokens, and how much of your plan is Quick Reply.
- **Works by touch or buttons.** Scroll, tap and swipe on the Time 2 and Round 2, or use the buttons on any of them.
- **Updates as you like.** It installs new versions by itself, tells you about them, or doesn't check. [More](docs/updates.md)

<table><tr>
<td width="70%"><img src="docs/page.jpg" alt="Quick Reply's window: whether the phone, computer, accounts and AI model are connected, and what to do next"></td>
<td><img src="docs/panel.png" alt="The panel that opens from the menu bar or tray icon"></td>
</tr><tr><td align="center"><sub>The window, which servers show in a browser</sub></td><td align="center"><sub>From the menu bar or tray</sub></td></tr></table>

## How it works

```
iPhone gets a message  →  a shortcut opens Quick Reply on the watch
watch  ⇄  Pebble app on the iPhone  ⇄  your computer  ⇄  iMessage, Gmail, Slack, WhatsApp and others
                                             └─ the AI model, there or in the cloud
```

Nothing needs a port opened on your router. Your phone reaches the computer through [Tailscale](https://tailscale.com), or
[Cloudflare](docs/cloudflare.md) if you can't keep Tailscale on.

## Status

An early version. It works with the demo conversations it starts with.

| | State |
|---|---|
| iMessage | Connects to a real account; replying is still being tested. Needs an always-on Mac with [BlueBubbles](docs/imessage.md) |
| Gmail | Built, not yet tried with a real account |
| Slack | New. Built from Slack's documentation and tested against a made-up Slack, not yet tried with a real account. [What it shows](docs/slack.md#what-it-shows-and-where-a-reply-goes) |
| WhatsApp, Messenger | Server only. Both connect to a real account; replying is still being tested. Against Meta's terms: read [the risks](docs/server.md#chat-services) |
| Telegram, Signal, Instagram, Discord | Server only. New: not yet tried with a real account. Read [the risks](docs/server.md#chat-services) |
| Pebble 2 Duo | New. Tried in the emulator, not yet on a real watch |
| Mac app | New. Tried on a Mac with Apple Silicon |
| Windows and Linux apps | New. Built and tested automatically, but not yet used on real computers |
| Cloud AI models | New. Built from each provider's documentation, not yet tried with paid accounts |

Opening by itself relies on an iPhone automation, which is still being tested. So are the [Cloudflare](docs/cloudflare.md) and
[TrueNAS](docs/truenas.md) guides. For iMessage alone, look at **Set up messaging** in the Pebble app first: it may be all you need.

## Who can read the messages

| Link | Protection |
|---|---|
| Watch to phone | Bluetooth's encrypted pairing |
| Phone to your computer | Sealed with a key only the two hold, inside Tailscale's or Cloudflare's own encryption |
| Management page | In the app, only that window can open it. On a server, a password, inside Tailscale's encryption or on the server itself |
| To your own AI model | Stays on your computers. Models that Ollama runs in its cloud are refused |
| To a cloud AI model, if you choose one | HTTPS, but that company can read what it's sent. See [what is sent](docs/models.md#which-one) |

- The seal holds even with Tailscale off, and against Cloudflare. A network in between sees only when messages pass and roughly
  how big they are. The server rejects anything altered, repeated or more than two minutes old.
- The watch app asks for `LocalNetwork`, and for `Location` only if you have the weather follow your
  phone. `LocalNetwork` covers
  Tailscale addresses (100.64.0.0/10), but not Tailscale names. The phone asks you before it contacts anywhere else, which
  with Cloudflare is your own address.
- The usage figures are only counts, times and totals: never a message, a reply or a name.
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
- In Slack, each thread is a conversation of its own, apart from its channel. So a reply to a thread goes to that thread, and a reply
  to a channel post that mentions you starts a thread under it. It never makes a new post in a channel. [More](docs/slack.md)
- In Discord, threads work the same way, but a reply to a channel post goes in the channel, as an answer to that post.
  [More](docs/server.md#discord)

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
desktop/    the Mac, Windows and Linux app around that server, in Rust
docs/       the guides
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
- **AI models.** `cloud.py` has the providers. Most speak OpenAI's chat API, so a new one is a line in `PROVIDERS`.
- **Suggestions.** `suggest.py` sorts each message into a kind (yes or no, a choice, bad news...) and
  asks for three replies that suit it. `context.py` decides whether the calendar or weather matters. That
  is code, not the model, so unrelated messages never see either.
- **Screens.** Sizes for each watch are in `sizes.h` and at the top of each file, as `FIT(round, large, small)`.
- **Touch.** Scrolling and swipes are the system's; `touch.c` adds the taps it leaves out, and takes over
  while there are photos to swipe through. `photos.c` keeps those.
- **Animations.** Raise `FX_SLOW` in `fx.h` to watch them frame by frame.

**The desktop app** is a [Tauri](https://tauri.app) window and tray icon that starts the same server, made into a program that needs no Python.
With [Rust](https://rustup.rs) and [Node.js](https://nodejs.org):

```sh
pip install -r server/requirements.txt pyinstaller==6.22.3
python desktop/freeze.py
cd desktop && npx @tauri-apps/cli@2.11 build
```

**To release,** set the same version in `package.json`, `server/quickreply/__init__.py`, `truenas/quick-reply`, `desktop/Cargo.toml` and
`desktop/tauri.conf.json`, then push a tag such as `v0.6.0`. GitHub builds the watch app, the desktop apps and the server's image.

## Licence

[MIT](LICENSE). Encryption on the phone is [TweetNaCl.js](https://tweetnacl.js.org), in the public domain.
Not made or endorsed by Pebble, Apple, Meta, Slack, Telegram, Signal or Discord.
