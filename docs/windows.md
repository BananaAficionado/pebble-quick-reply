# Set up Quick Reply on Windows

Quick Reply runs beside the clock and passes messages between your accounts and your watch. **About 20 minutes.**

> [!NOTE]
> Your watch can only reach the PC while it's **awake and switched on**. If yours is often asleep, a
> [home server](server.md) suits you better.

> [!WARNING]
> The Windows version is new. It's built and tested automatically, but hasn't had much use on real PCs yet. Please
> [report](https://github.com/BananaAficionado/pebble-quick-reply/issues) anything that goes wrong.

## Before you start

You need:

- a PC with **Windows 10 or 11**
- an iPhone with the **Pebble app**, and a Pebble Time, Time 2, Round 2 or 2 Duo
- for iMessage, a **Mac that stays on**, with [BlueBubbles](imessage.md). Gmail and [Slack](slack.md) need no Mac

## 1. Install the app

1. Download [**Quick-Reply-Windows.exe**](https://github.com/BananaAficionado/pebble-quick-reply/releases/latest/download/Quick-Reply-Windows.exe) and open it.
2. If Windows says **Windows protected your PC**, choose **More info**, then **Run anyway**.
3. Follow the installer. It doesn't need an administrator.
4. When **Windows Security** asks about public and private networks, choose **Allow**. Your phone can't get through without it.

> [!IMPORTANT]
> Windows shows the first warning because the app has no paid-for certificate. Only do this for a copy you downloaded from this
> project's [releases page](https://github.com/BananaAficionado/pebble-quick-reply/releases). Every release is built in the
> open by GitHub from the code here.

A speech bubble appears beside the clock, and the Quick Reply window opens.

<p align="center"><img src="panel.png" width="300" alt="The panel that opens from the icon: whether the phone, accounts and AI model are working, buttons to open Quick Reply and send a test, and switches to open at login and keep the computer awake."></p>

> [!TIP]
> Can't see the icon? Choose the **^** beside the clock and drag it out. Click it for a quick look at how things are, or
> right-click it for the menu. Turn on **Start when you sign in** there.

## 2. Let your iPhone reach the PC

[Tailscale](https://tailscale.com/download) is free. It links your own devices privately, so the watch works when you're out.

1. Install **Tailscale** on the PC and sign in.
2. Install **Tailscale** on the iPhone, sign in with the **same account**, and leave it on.

Without it, Quick Reply works on your home Wi-Fi only. Can't keep Tailscale on? [Use Cloudflare instead](cloudflare.md#with-the-desktop-app).

## 3. Connect your watch and phone

Carry on with **[Set up the watch and iPhone](phone.md)**. It takes you through the watch app, pairing, your accounts and the
shortcut.

## Suggested replies (optional)

Dictation and your own quick replies work straight away. To have an AI model suggest replies too, open **Suggestions**
and choose one. It can run on this PC for free, or come from Claude, ChatGPT, Gemini and others. See
**[Choose an AI model](models.md)**.

## Look after it

| To | Do this |
|---|---|
| Update | It tells you when there's a new version. To have it install them by itself, or not check, see **[Update Quick Reply](updates.md)** |
| Back up | Right-click the icon, choose **Show the Data Folder**, and copy it somewhere private. It holds your keys and passwords |
| Pause it | Click the icon, then **Pause** |
| Remove it | **Settings → Apps → Installed apps → Quick Reply → Uninstall** |

## If something's wrong

<details>
<summary><b>The watch says it can't reach your computer</b></summary>

- Is the PC awake, and is Quick Reply running? Look for the speech bubble beside the clock.
- Is Tailscale on, on **both** the PC and the iPhone?
- Open **Windows Security → Firewall & network protection → Allow an app through firewall** and tick both boxes for
  **quick-reply-server**.
- If you paired on Wi-Fi and then installed Tailscale, pair again and choose **Tailscale, anywhere**.

</details>
<details>
<summary><b>The window is blank</b></summary>

It needs Microsoft's **WebView2**, which Windows 11 has and the installer adds to Windows 10. Install it from
[Microsoft](https://developer.microsoft.com/microsoft-edge/webview2/) and open Quick Reply again.

</details>

Still stuck? [Open an issue](https://github.com/BananaAficionado/pebble-quick-reply/issues). Never include your pairing code.
