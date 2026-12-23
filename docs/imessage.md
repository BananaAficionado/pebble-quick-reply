# Set up iMessage

Apple only lets a Mac send iMessages from outside an iPhone. [BlueBubbles](https://bluebubbles.app) is a free, open-source app
that lets other programs use Messages on that Mac. Quick Reply talks to it.

> [!NOTE]
> The Mac has to stay **on and awake**. It can be the one that runs Quick Reply, or another. The BlueBubbles phone app isn't needed.

## 1. Get Messages ready

1. On the Mac, open **Messages** and sign in with the same Apple Account as your iPhone.
2. In **Messages → Settings → iMessage**, turn on **Messages in iCloud**.
3. For green-bubble messages too, on the iPhone open **Settings → Apps → Messages → Text Message Forwarding** and turn the Mac on.

## 2. Install BlueBubbles

1. Download **BlueBubbles Server** from [bluebubbles.app](https://bluebubbles.app/downloads/) and open it.
2. Give it **Full Disk Access** when it asks, so it can read Messages. It can also ask for **Accessibility**, which Quick Reply doesn't need.
3. **Skip the Google and Firebase steps.** They're for BlueBubbles' own phone app.
4. Choose a long **password** that you don't use anywhere else.
5. Set **Proxy Service** to **LAN URL**. The others put BlueBubbles on the internet, which Quick Reply doesn't need.
6. In its settings, set **Auto Start Method** so it opens with the Mac.

You don't need its **Private API**, or to turn off any of the Mac's protections.

> [!CAUTION]
> Anyone with the BlueBubbles password who can reach the Mac can read your messages. Never forward its port on your router.

## 3. Connect it to Quick Reply

In Quick Reply, open **Accounts**. Under **iMessage**, enter:

| Where BlueBubbles runs | Address |
|---|---|
| On the same Mac as the Quick Reply **app** | `http://127.0.0.1:1234` |
| On the same Mac as Quick Reply **in Docker** | `http://host.docker.internal:1234` |
| On another Mac | `http://100.x.y.z:1234`, with that Mac's Tailscale address |

Then enter the BlueBubbles password and choose **Test and connect**.

If macOS asks whether Quick Reply may find devices on your local network, allow it. It's how it reaches another Mac.

## 4. Allow the first reply

The first time you send a reply, the Mac asks whether **BlueBubbles** may control **Messages**. Nothing is sent until someone
clicks **Allow** on that Mac, so do this once while you're sitting at it: send yourself a message, answer it from the watch, and
click **Allow**.

## If something's wrong

<details>
<summary><b>It can't connect</b></summary>

Open BlueBubbles and check that it says it's running, and on which port. If it isn't 1234, use its number in the address.

</details>
<details>
<summary><b>Messages arrive but replies don't send</b></summary>

Look for a window on the Mac asking whether BlueBubbles may control **Messages**, on every screen, and click **Allow**. A reply that
was already waiting may go out when you do, or it may have expired, so check the chat before you send it again.

If there's no window, open **System Settings → Privacy & Security → Automation** and turn on **Messages** under BlueBubbles. Then
send one message by hand from Messages on the Mac to be sure it's signed in.

</details>
<details>
<summary><b>Some chats are missing</b></summary>

Chats that Messages filters, such as verification codes and unknown senders, are left out. To include them, turn on **Show chats
that Messages filters** under **Accounts**.

</details>
