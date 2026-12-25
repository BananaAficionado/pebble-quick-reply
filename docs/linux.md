# Set up Quick Reply on Linux

This is the app for a **computer with a desktop**. It has an icon in the tray and its own window. **About 20 minutes.**

> [!NOTE]
> For a machine without a screen, a NAS or a Raspberry Pi, use the [server](server.md) instead. It also adds WhatsApp
> and other chat services.

> [!WARNING]
> The Linux version is new. It's built and tested automatically, but hasn't had much use on real computers yet. Please
> [report](https://github.com/BananaAficionado/pebble-quick-reply/issues) anything that goes wrong.

## Before you start

You need:

- a 64-bit Intel or AMD computer with a desktop from **2022 or later**, such as Ubuntu 22.04
- an iPhone with the **Pebble app**, and a Pebble Time, Time 2, Round 2 or 2 Duo
- for iMessage, a **Mac that stays on**, with [BlueBubbles](imessage.md). Gmail and [Slack](slack.md) need no Mac

## 1. Install the app

<details open>
<summary><b>Ubuntu, Debian, Mint, Pop!_OS</b></summary>

Download the package and install it:

```sh
curl -LO https://github.com/BananaAficionado/pebble-quick-reply/releases/latest/download/Quick-Reply-Linux.deb
sudo apt install ./Quick-Reply-Linux.deb
```

</details>
<details>
<summary><b>Fedora</b></summary>

```sh
curl -LO https://github.com/BananaAficionado/pebble-quick-reply/releases/latest/download/Quick-Reply-Linux.rpm
sudo dnf install ./Quick-Reply-Linux.rpm
```

</details>
<details>
<summary><b>Anything else</b></summary>

The AppImage runs without installing. Keep it somewhere permanent, such as `~/Applications`:

```sh
curl -LO https://github.com/BananaAficionado/pebble-quick-reply/releases/latest/download/Quick-Reply-Linux.AppImage
chmod +x Quick-Reply-Linux.AppImage
./Quick-Reply-Linux.AppImage
```

</details>

Open **Quick Reply** from your applications. A speech bubble appears in the tray, and the window opens.

> [!TIP]
> **No icon?** GNOME hides tray icons on some systems, such as Fedora. Install the
> [AppIndicator extension](https://extensions.gnome.org/extension/615/appindicator-support/). Everything also works without the
> icon: open Quick Reply again to bring its window back.

Choose **Start when you sign in** from the icon's menu.

## 2. Let your iPhone reach the computer

[Tailscale](https://tailscale.com/download) is free. It links your own devices privately, so the watch works when you're out.

1. Install **Tailscale** as [its guide](https://tailscale.com/download/linux) says, then sign in:

   ```sh
   sudo tailscale up
   ```

2. Install **Tailscale** on the iPhone, sign in with the **same account**, and leave it on.

If you use a firewall, let the phone's port through on Tailscale only. With `ufw`:

```sh
sudo ufw allow in on tailscale0 to any port 8787 proto tcp
```

Can't keep Tailscale on? [Use Cloudflare instead](cloudflare.md#with-the-desktop-app).

## 3. Connect your watch and phone

Carry on with **[Set up the watch and iPhone](phone.md)**. It takes you through the watch app, pairing, your accounts and the
shortcut.

## Suggested replies (optional)

Dictation and your own quick replies work straight away. To have an AI model suggest replies too, open **Suggestions**
and choose one. It can run on this computer for free, or come from Claude, ChatGPT, Gemini and others. See
**[Choose an AI model](models.md)**.

## Look after it

| To | Do this |
|---|---|
| Update | It tells you when there's a new version. To have it install them by itself, or not check, see **[Update Quick Reply](updates.md)** |
| Back up | Choose **Show the Data Folder** from the icon's menu, and copy it somewhere private. It holds your keys and passwords |
| Pause it | Choose **Pause Quick Reply** from the icon's menu |
| Remove it | `sudo apt remove quick-reply`, `sudo dnf remove quick-reply`, or delete the AppImage |

## If something's wrong

<details>
<summary><b>The watch says it can't reach your computer</b></summary>

- Is the computer awake, and is Quick Reply running?
- Is Tailscale on, on **both** the computer and the iPhone?
- Does your firewall let port 8787 through? See step 2.
- If you paired on Wi-Fi and then installed Tailscale, pair again and choose **Tailscale, anywhere**.

</details>
<details>
<summary><b>The AppImage doesn't start</b></summary>

Some systems need FUSE for AppImages. This runs it without:

```sh
./Quick-Reply-Linux.AppImage --appimage-extract-and-run
```

</details>

Still stuck? [Open an issue](https://github.com/BananaAficionado/pebble-quick-reply/issues). Never include your pairing code.
