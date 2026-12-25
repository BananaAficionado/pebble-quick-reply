# Set up Quick Reply on a Mac

Quick Reply runs in your Mac's menu bar and passes messages between your accounts and your watch. **About 20 minutes.**

> [!NOTE]
> Your watch can only reach the Mac while it's **awake and switched on**. A Mac mini or iMac is ideal. A MacBook works while
> its lid is open. If yours is often asleep, a [home server](server.md) suits you better.

## Before you start

You need:

- a Mac with **macOS 12 or later**
- an iPhone with the **Pebble app**, and a Pebble Time, Time 2, Round 2 or 2 Duo
- for iMessage, [BlueBubbles](imessage.md) on this Mac or another one

## 1. Install the app

1. Download the version for your Mac. Not sure which? Open the Apple menu, choose **About This Mac** and look at **Chip** or **Processor**.

   | Your Mac | Download |
   |---|---|
   | Apple Silicon (M1 or later) | [**Quick-Reply-Mac-Apple-Silicon.dmg**](https://github.com/BananaAficionado/pebble-quick-reply/releases/latest/download/Quick-Reply-Mac-Apple-Silicon.dmg) |
   | Intel | [**Quick-Reply-Mac-Intel.dmg**](https://github.com/BananaAficionado/pebble-quick-reply/releases/latest/download/Quick-Reply-Mac-Intel.dmg) |

2. Open the file and drag **Quick Reply** onto **Applications**.
3. Open **Quick Reply** from Applications. The first time, macOS says it can't check the app. Choose **Done**.
4. Open **System Settings → Privacy & Security** and scroll down to **Security**. Beside the line about Quick Reply, choose
   **Open Anyway**, then confirm.

> [!IMPORTANT]
> macOS shows that warning because the app isn't registered with Apple, which costs money each year. Only do this for a copy
> you downloaded from this project's [releases page](https://github.com/BananaAficionado/pebble-quick-reply/releases). Every
> release is built in the open by GitHub from the code here.

A speech bubble appears in the menu bar, and the Quick Reply window opens.

<p align="center"><img src="panel.png" width="300" alt="The panel that opens from the icon: whether the phone, accounts and AI model are working, buttons to open Quick Reply and send a test, and switches to open at login and keep the computer awake."></p>

> [!TIP]
> Click the speech bubble for a quick look at how things are. Right-click it for the menu. Turn on **Open at login** there, and
> **Keep this computer awake** if your Mac tends to fall asleep.

## 2. Let your iPhone reach the Mac

[Tailscale](https://tailscale.com/download) is free. It links your own devices privately, so the watch works when you're out.

1. Install **Tailscale** on the Mac and sign in.
2. Install **Tailscale** on the iPhone, sign in with the **same account**, and leave it on.

Without it, Quick Reply works on your home Wi-Fi only. Can't keep Tailscale on? [Use Cloudflare instead](cloudflare.md#with-the-desktop-app).

If macOS asks whether Quick Reply may **accept incoming connections** or **find devices on your local network**, allow it.

## 3. Connect your watch and phone

Carry on with **[Set up the watch and iPhone](phone.md)**. It takes you through the watch app, pairing, your accounts and the
shortcut.

## Suggested replies (optional)

Dictation and your own quick replies work straight away. To have an AI model suggest replies too, open **Suggestions**
and choose one. It can run on this Mac for free, or come from Claude, ChatGPT, Gemini and others. See
**[Choose an AI model](models.md)**.

## Look after it

| To | Do this |
|---|---|
| Update | It tells you when there's a new version. To have it install them by itself, or not check, see **[Update Quick Reply](updates.md)** |
| Back up | Right-click the icon, choose **Show the Data Folder**, and copy it somewhere private. It holds your keys and passwords |
| Pause it | Click the icon, then **Pause** |
| Remove it | Turn off **Open at login**, quit it, and drag it from Applications to the Bin. To delete your settings too, delete the data folder first |

## If something's wrong

<details>
<summary><b>The watch says it can't reach your computer</b></summary>

- Is the Mac awake, and is Quick Reply running? Look for the speech bubble in the menu bar.
- Is Tailscale on, on **both** the Mac and the iPhone?
- If the Mac's firewall is on, open **System Settings → Network → Firewall → Options** and allow **quick-reply-server**.
- If you paired on Wi-Fi and then installed Tailscale, pair again and choose **Tailscale, anywhere**.

</details>
<details>
<summary><b>It says another program is using port 8787</b></summary>

Another copy of Quick Reply may be running, such as one in Docker. Stop it, then press **Start Quick Reply**.

</details>
<details>
<summary><b>macOS says the app is damaged</b></summary>

The download was cut short or changed on the way. Delete it and download it again from the releases page.

</details>

Still stuck? [Open an issue](https://github.com/BananaAficionado/pebble-quick-reply/issues). Never include your pairing code.
