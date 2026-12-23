# Run Quick Reply on a home server

For a home server, NAS, Raspberry Pi or any computer that's always on. You set it up from a page in your browser.
**About 20 minutes.**

> [!TIP]
> Just want it on your everyday computer? The app for [Mac](macos.md), [Windows](windows.md) or [Linux](linux.md) is simpler.

## Which way?

| | Choose it for | WhatsApp and Messenger |
|---|---|---|
| [**Docker, from a terminal**](#docker-from-a-terminal) | Linux, a Mac, or Windows with WSL | Yes |
| [**An app manager**](#an-app-manager) | Portainer, Synology, Unraid, CasaOS and the like | No |
| [**TrueNAS**](truenas.md) | TrueNAS 24.10 or later | No |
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

## WhatsApp and Messenger

> [!WARNING]
> Neither has an official way for an app to answer from a personal account, and Meta's terms don't allow unofficial ones.
> **Your account could be locked or banned.**

To add them anyway:

```sh
./quick-reply chats
```

Then connect each under **Accounts**. This needs the Docker version and about 200 MB more memory. It runs the bridges that
[mautrix](https://github.com/mautrix) publishes, unmodified, and a private Matrix server between them and Quick Reply. That server
has no way to the internet, and keeps messages for 7 days.

What keeps the risk low, following the bridges' own [advice](https://docs.mau.fi/bridges/go/whatsapp/authentication.html):

- It signs in as an ordinary linked device, on your home connection.
- It sends only what you pick on the watch, and only in conversations that already exist. It can't start one, send in bulk, or reply by
  itself.
- Use an established account with your normal phone number. Don't connect a new one.
- Turn on two-factor authentication for Facebook first.
- Keep the bridges current. New versions come out monthly: change the version in `compose.yaml`, then run `./quick-reply update`.

Chats you've archived in WhatsApp are left out, even when a new message arrives. If **Keep chats archived** is off in WhatsApp, a new
message can bring a chat back there but not here. To include them all, open Quick Reply's settings in the
Pebble app and turn on **Show archived chats** under **Connected apps**.

To stop, choose **Disconnect** on the page, or remove it under **Linked Devices** in WhatsApp.

## Look after it

The management page shows whether everything is connected, and lets you change it all. The command line does the rest:

| Command | Does |
|---|---|
| `./quick-reply status` | Says whether it's running and answering |
| `./quick-reply logs` | Shows what it prints |
| `./quick-reply update` | Rebuilds. Run `git pull` first |
| `./quick-reply chats` | Adds WhatsApp and Messenger |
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
