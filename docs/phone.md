# Set up the watch and iPhone

Do this once Quick Reply is running on your [Mac](macos.md), [Windows PC](windows.md), [Linux computer](linux.md) or
[server](server.md). **About 10 minutes.**

## 1. Add the watch app

On the iPhone, open [Quick Reply in the Pebble store](https://apps.repebble.com/3160ae8272a64c4c95c9cb3c) and add it.

<details>
<summary>Or install it from a file</summary>

Download [`quick-reply.pbw`](https://github.com/BananaAficionado/pebble-quick-reply/releases/latest/download/quick-reply.pbw) on
the iPhone and open it with the Pebble app: tap **Share**, then **Pebble**.

</details>

## 2. Pair

1. On your computer, open Quick Reply and go to **Phone**.
2. If it offers a choice, pick **Tailscale, anywhere**. Then choose **Show the pairing code**.
3. Get the code onto the iPhone. Point its **camera** at the QR code, tap the link and then **Copy**. No QR code? Copy the text
   and send it to yourself somewhere private.
4. In the **Pebble app**, open Quick Reply's **settings**. Paste the code and tap **Pair**.

It should say it's paired. If the Pebble app asks whether Quick Reply may reach an address, allow it.

> [!CAUTION]
> Whoever has the pairing code can read and answer your messages. Don't post it, and don't include it in a screenshot. If it gets
> out, choose **Make a new code** on the same page.

**Try it:** open Quick Reply on the watch. It shows made-up conversations until you connect an account.

## 3. Connect your accounts

On your computer, go to **Accounts**. Each one is tested before it's saved.

| Account | What you need |
|---|---|
| **iMessage** | A Mac that stays on, with BlueBubbles. See [Set up iMessage](imessage.md) |
| **Gmail** | An [app password](https://myaccount.google.com/apppasswords), not your normal one. Turn on 2-step verification first |
| **Slack** | A small Slack app of your own, which the page fills in for you. See [Set up Slack](slack.md) |
| **WhatsApp, Messenger, Telegram, Signal, Instagram, Discord** | The [server version](server.md#chat-services). Read the risks there first |

## 4. Open it when a message arrives

A shortcut on the iPhone opens Quick Reply on the watch each time a message arrives. It needs **iOS 27**.

<img src="../server/quickreply/static/shortcut.svg" width="300" alt="The finished shortcut. When I receive a notification from Messages, Messenger or WhatsApp. Launch Quick Reply on watch. Marker A is the arrow after the apps, B is the i at the bottom, and C is the play button.">

**Make it**

1. Open Quick Reply on the watch once. Then open Apple's **Shortcuts** app on the iPhone.
2. Tap **+**, then **Edit** if it asks what the shortcut should do.
3. Tap **Automation**, then **Notification**, and choose your messaging apps under **App**, with Slack if you
   connected it.
4. Search for **Launch Watch App on Watch**, add it and choose **Quick Reply**.

**Make it run silently**

5. Tap **›** after your apps (**A** in the picture). Turn **Automation** on and **Notify** off, so no banner shows when it runs.
6. Tap **ⓘ** (**B**), then **Privacy**, and turn on **Allow Running When Locked**.

**Try it**

7. On your computer, choose **Send a test** under **Phone**. Then tap **▶** (**C**) in the shortcut. Choose **Always Allow** if the
   iPhone asks. A made-up message opens on the watch.

> [!TIP]
> In the Pebble app, open **Notifications** and mute the same messaging apps, so each message shows once on the watch. They still
> alert you on the iPhone.

<details>
<summary><b>On iOS 26 or earlier</b></summary>

Only Messages can open Quick Reply by itself. In Shortcuts, tap **Automation**, then **+**, then **Message**. Set **Message
Contains** to a single space, choose **Run Immediately** and turn **Notify When Run** off. Then add **Launch Watch App on Watch**.

</details>
<details>
<summary><b>A banner shows on every message, or nothing opens</b></summary>

- **A banner:** open the shortcut, tap **›** beside the trigger and check that **Notify** is off.
- **Nothing opens:** check that **Automation** is on in the same place, and that the messaging app may send notifications in the
  iPhone's Settings.
- **Only works unlocked:** check **Allow Running When Locked**.

</details>
<details>
<summary><b>It opens for some Slack messages, but not others</b></summary>

- **Nothing opens:** Slack may not notify the iPhone while you're using it on a computer. Its notification settings decide that.
- **It opens, but the message isn't there:** Quick Reply leaves out channel posts that don't mention you. If Slack notifies you about
  those as well, choose only direct messages, mentions and threads in Slack's settings.

</details>

## 5. Choose how messages open

In the **Pebble app**, open Quick Reply's **settings** and look under **New messages**:

- **What it shows:** the whole message, or only who it's from, such as "Sam Lee sent you a message". Press select or tap to read it.
- **Close it if you don't touch the watch:** after 5, 10, 15, 20 or 30 seconds, or never. It starts at 15. The message stays unread.

If there are several you haven't read from the same person or group, the conversation opens at the first of them. This needs the same
version of Quick Reply on your computer; an older one shows only the latest message.

<details>
<summary><b>Prefer the watch's own notifications?</b></summary>

Quick Reply can't add a Reply button to those, as Pebble doesn't let apps do that. But you can use both:

1. In the Pebble app, open **Notifications** and leave your messaging apps on. Skip the shortcut above, or turn its **Automation** off.
2. On the watch, set a **Quick Launch** button to Quick Reply. After a notification, close it and hold that button: the newest
   conversation opens, ready to answer.

</details>

## Next

- [Choose an AI model](models.md) to have replies suggested.
- Write your own quick replies, and connect a calendar, under **Suggestions**.
- Group chats by messaging app, in the order you like, or show each app by its name, icon or colour, under **Messaging apps** in the same settings.
- Match the watch's dark mode and colour (dark mode only on the Pebble 2 Duo) in Quick Reply's settings in the Pebble app. Apps can't read those from the watch yet.
- Archived WhatsApp chats are left out. To see them on the watch, turn on **Show archived chats** under **Connected apps** in the same place.
