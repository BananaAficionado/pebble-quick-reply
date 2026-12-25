# Run Quick Reply on a home server

For a home server, NAS, Raspberry Pi or any computer that's always on. You set it up from a page in your browser.
**About 20 minutes.**

> [!TIP]
> Just want it on your everyday computer? The app for [Mac](macos.md), [Windows](windows.md) or [Linux](linux.md) is simpler.

## Which way?

| | Choose it for | [Chat services](#chat-services), such as WhatsApp |
|---|---|---|
| [**Docker, from a terminal**](#docker-from-a-terminal) | Linux, a Mac, or Windows with WSL | Yes |
| [**An app manager**](#an-app-manager) | Portainer, Synology, Unraid, CasaOS and the like | No |
| [**TrueNAS**](truenas.md) | TrueNAS 24.10 or later | [By hand](truenas.md#chat-services) |
| [**Without Docker**](#without-docker) | A computer with Python | No |

It needs about 256 MB of memory, plus about 3 GB if it runs the AI model too.

## Before you start: Tailscale

Your phone has to reach the server when you're out. [Tailscale](https://tailscale.com/download) is free, and links your own devices
privately.

1. Install it on the server and the iPhone, with the same account.
2. Note the server's Tailscale address. It starts with `100.` and is in the Tailscale app, or:

   ```sh
   tailscale ip -4
   ```

Can't keep Tailscale on? [Use Cloudflare instead](cloudflare.md).

> [!CAUTION]
> **Never forward Quick Reply's ports on your router.** Nothing here needs it.

## Docker, from a terminal

You need [Docker](https://docs.docker.com/get-started/get-docker/) with Compose, and `git`.

**1. Download it**

```sh
git clone https://github.com/BananaAficionado/pebble-quick-reply
cd pebble-quick-reply/server
```

**2. Set it up.** This finds the Tailscale address and makes a pairing code:

```sh
./quick-reply setup
```

**3. Start it.** From now on it also starts with the computer:

```sh
./quick-reply start
```

**4. Open the link it prints** and choose a password for the management page.

<details>
<summary><b>The server has no screen, so I can't open the link there</b></summary>

The page answers on the server itself only. To open it from your other devices, let it answer on Tailscale. In `.env`, set `QR_ADMIN` to the
server's Tailscale address, with the port:

```sh
QR_ADMIN=100.x.y.z:8788
```

Then start it again, and open the new link:

```sh
./quick-reply start
./quick-reply admin
```

</details>
<details>
<summary><b>I already run Ollama, or don't want an AI model on this server</b></summary>

In `.env`, empty this line before you start it:

```sh
COMPOSE_PROFILES=
```

Then choose a model, or none, under **Suggestions**. See [Choose an AI model](models.md).

</details>

Now go to [Finish on the phone](#finish-on-the-phone).

## An app manager

1. Make a new app, stack or project, and paste in [`server/simple.yaml`](../server/simple.yaml) as its compose file.
2. Fill in the top:

   | Setting | Enter |
   |---|---|
   | `QR_PASSWORD` | A password for the management page, of at least 10 characters |
   | `QR_ADDRESS` | The server's Tailscale address |
   | `TZ` | Your time zone, such as `Europe/London` |

3. Start it, open `http://YOUR-SERVER:8788` and sign in.
4. To have replies suggested, open **Suggestions** and press **Download**, or [choose another model](models.md).

Now go to [Finish on the phone](#finish-on-the-phone).

## Without Docker

With Python 3.11 or later:

```sh
git clone https://github.com/BananaAficionado/pebble-quick-reply
cd pebble-quick-reply/server
./quick-reply setup
./quick-reply run
```

It runs until you close the window. Use your system's own way to start it with the computer.

## Finish on the phone

Carry on with **[Set up the watch and iPhone](phone.md)**. It takes you through the watch app, pairing, your accounts and the shortcut.

## Chat services

> [!WARNING]
> None of these has an official way for a small app like this to answer from your personal account. **Your account could be locked or
> banned.** Read the risk of each one first.

Each is optional. Add the ones you want by name, then connect them under **Accounts**:

```sh
./quick-reply chats telegram
```

| Service | Name | How it connects | The risk |
|---|---|---|---|
| WhatsApp | `whatsapp` | As a linked device, with a QR code | Its terms don't allow unofficial apps. Bans are possible, most likely for new accounts |
| Messenger | `messenger` | With your Facebook sign-in | Meta's terms don't allow unofficial apps. It may lock the account until you confirm it's you |
| Telegram | `telegram` | As one more device, with a QR code, and [an ID you make](#telegram) | Allowed, but accounts that use other apps are watched. New ones are the most at risk |
| Signal | `signal` | As a linked device, with a QR code | Its terms forbid use it hasn't authorised, and it may end anyone's access. The bridge's guide doesn't mention bans |
| Instagram | `instagram` | With your Instagram sign-in | Meta's terms don't allow unofficial apps. It may lock the account until you confirm it's you or change your password |
| Discord | `discord` | As one more device, with a QR code | The clearest ban of them all: connecting an ordinary account to a program is forbidden, and can end it |

`./quick-reply chats` without a name adds WhatsApp and Messenger.

This needs the Docker version, and about 200 MB more memory for the first, and less for each one after. It runs the bridges that
[mautrix](https://github.com/mautrix) publishes, unmodified, and a private Matrix server between them and Quick Reply. That server
has no way to the internet, and keeps messages for 7 days.

What keeps the risk low, following the bridges' own [advice](https://docs.mau.fi/bridges/go/whatsapp/authentication.html):

- It signs in as an ordinary device, on your home connection.
- It sends only what you pick on the watch, and only in conversations that already exist. It can't start one, send in bulk, or reply by
  itself.
- Use an established account with your normal phone number. Don't connect a new one.
- Turn on two-factor authentication for Facebook first.
- Keep the bridges current. New versions come out monthly: change the version in `compose.yaml`, then run `./quick-reply update`.

To stop, choose **Disconnect** on the page, or remove it from the list of devices in the service's own app.

### Add one to a server you already have

Your sign-ins, settings and messages stay. The new service gets keys of its own, and nothing of the others is rewritten.

1. Copy the `data` folder and `.env` somewhere private, in case you want to go back.
2. Get the new version: `git pull`
3. Add the service: `./quick-reply chats telegram`
4. Quick Reply stops for about a minute while it restarts. Then connect the service under **Accounts**.

On TrueNAS, see [Chat services on TrueNAS](truenas.md#chat-services).

### What the watch shows

People and small groups work as they do in the service's own app. Busy places would fill the watch's list of 15, so there
you see only what's meant for you:

| Place | On the watch |
|---|---|
| Telegram groups of more than 20 people, and topics | Messages that mention you or answer you, as `Hiking · Sam`. Your reply answers that message, in the group |
| Telegram channels, and groups you can't write in | The same, without a way to reply |
| Discord servers you choose | Posts that mention you or answer you, as `#general · Sam`. Threads you're in, each as its own conversation |
| Requests from strangers, and people you've blocked | Nothing, where the service tells them apart. Discord doesn't |

### WhatsApp

Chats you've archived are left out, even when a new message arrives. If **Keep chats archived** is off in WhatsApp, a new
message can bring a chat back there but not here. To include them all, open Quick Reply's settings in the
Pebble app and turn on **Show archived chats** under **Connected apps**.

### Telegram

Telegram gives each person who asks an ID for their own app, and the bridge can't sign in without one. The page takes you through it:

1. Open [my.telegram.org/apps](https://my.telegram.org/apps) and sign in with your phone number.
2. Fill in the form. Any title and short name will do. For the platform, choose **Desktop**.
3. Copy `api_id` and `api_hash` to Quick Reply's page. Treat them like a password.
4. Scan the QR code, in Telegram under **Settings**, **Devices**, **Link Desktop Device**.

Telegram [says](https://core.telegram.org/api/obtaining_api_id) that accounts using other apps are "put under observation". The bridge's
authors [say](https://docs.mau.fi/bridges/go/telegram/authentication.html) a well-established account is safe.

**Suggested replies are off for Telegram** until you turn them on, because its [terms](https://core.telegram.org/api/terms) limit using
messages with AI. While they're off, no model sees its messages or photos. Quick replies and dictation still work.

### Signal

Quick Reply is one of your linked devices. If Signal offers to transfer your message history, choose not to.

**Messages that disappear** are gone from Quick Reply when their time is up:

- The time counts from when a message was sent, not from when you read it. So one with a short timer may be gone before you look, but it
  never stays longer than in Signal.
- They're deleted from memory, photos included, and from the message store within about 10 minutes. If the server is off at that moment, it
  happens when it's back on.
- A chat that's open on the watch keeps showing what it shows until you leave it. You can still answer.
- No AI model sees them, so nothing is suggested. Quick replies and dictation still work.
- For a photo or video that can be seen once, the watch only says that it came. Open it on your phone. Quick Reply's copy is deleted at once.

The same goes for timers in the other services.

### Instagram

Turn on two-factor authentication before you connect it. Meta may ask you to confirm it's you, or to change your password. The bridge's
authors [say more about this](https://docs.mau.fi/bridges/go/meta/authentication.html).

- Message requests aren't shown. Accept one on your phone, and the conversation appears.
- Creators' broadcast channels may be listed like any other conversation, as the bridge doesn't say which they are. If Instagram refuses a
  reply there, the watch says so.
- A photo or video that can be seen once is only named.

### Discord

Discord [forbids](https://support.discord.com/hc/en-us/articles/115002192352-Automated-User-Accounts-Self-Bots) running an ordinary account
from a program, and says it can end the account if it finds one. The bridge's authors
[say](https://docs.mau.fi/bridges/go/discord/authentication.html) it shouldn't look too suspicious by default. Quick Reply only sends what
you pick, and asks Discord for as little as it can. It's still your account at stake, so don't connect one you can't afford to lose.

**Direct messages** appear by themselves. The bridge refuses to write to people who aren't on your friends list, as Discord watches for that.
The watch then says it wasn't sent.

**Servers** are off until you choose them, under **Accounts**, **Discord**, **Choose servers**. A channel then counts from its next message.

- A post that mentions you or answers you is shown as `#general · Sam`. Your reply answers that post, in the channel. `@everyone` and roles
  don't count.
- Photos in that post are shown above its words. In direct messages and threads they come after the words, as in Discord.
- A photo or video marked as a spoiler is only named, and no model sees it.
- A thread you started, wrote in or were mentioned in is a conversation of its own. Your reply goes to the thread.
- A thread isn't shown if it hangs from a post older than the bridge knows, if you only joined it without writing, or if it's in a forum.
- Announcement channels have no way to reply. Discord doesn't tell the bridge where else you can't write. If it refuses a reply, the watch
  says so and stops offering one there.

If the QR code doesn't work, Discord may have asked for a CAPTCHA. The page has another way, with a computer's browser.

After you disconnect, also remove it in Discord under **Settings**, **Devices**.

## Look after it

The management page shows whether everything is connected, and lets you change it all. The command line does the rest:

| Command | Does |
|---|---|
| `./quick-reply status` | Says whether it's running and answering |
| `./quick-reply logs` | Shows what it prints |
| `./quick-reply update` | Rebuilds. Run `git pull` first |
| `./quick-reply chats NAME` | Adds a [chat service](#chat-services) |
| `./quick-reply cloudflare` | Uses a [Cloudflare Tunnel](cloudflare.md) instead of Tailscale |
| `./quick-reply pair` | Prints the pairing code |
| `./quick-reply new-key` | Locks out every paired phone, such as a lost one |
| `./quick-reply reset-password` | Lets you choose a new password for the page |

**To update it**, open **Settings** on the page. It can install new versions by itself, tell you, or not check. See
**[Update Quick Reply](updates.md)**.

**To back it up**, keep a copy of the `data` folder and `.env` somewhere private. They hold your keys and passwords.

**To move it**, stop it, copy the `server` folder to the new computer, then run these there and pair again:

```sh
./quick-reply setup NEW_ADDRESS
./quick-reply start
```

## If something's wrong

<details>
<summary><b>The watch says it can't reach your computer</b></summary>

- Run `./quick-reply status`. Is it answering?
- Is Tailscale on, on **both** the server and the iPhone?
- On the iPhone, with Tailscale on, open `http://100.x.y.z:8787/pair` in Safari, with the server's address. If a page about pairing
  appears, the phone can reach the server, so pair again.

</details>
<details>
<summary><b>I've forgotten the page's password</b></summary>

```sh
./quick-reply reset-password
```

In an app manager, open `settings.env` in the app's data folder and delete the line that starts `QR_ADMIN_PASSWORD`. Set `QR_PASSWORD` to
a new one and restart it.

</details>
