# Update Quick Reply

Open Quick Reply, go to **Settings**, and choose what happens **when there's a new version**:

| Choice | What it does |
|---|---|
| **Install automatically** | Checks once a day and installs it when your watch hasn't been used for 10 minutes |
| **Tell me** (the usual choice) | Checks once a day and tells you. **Install** is then one click |
| **Don't check** | Never looks by itself. **Check now** still works |

Your settings, accounts and pairing are kept.

> [!NOTE]
> **Version 0.6.0 and older can't do this.** Install the next version by hand once, and choose there.

## What happens on each

| You use | Automatic? | How you're told |
|---|---|---|
| Mac or Windows app | Yes. It closes and opens again | A notification, and the icon's panel and menu |
| Linux AppImage | Yes. It closes and opens again | A notification, and the icon's menu |
| Linux `.deb` or `.rpm` | No, as Linux asks for your password. You're told, with a button to install | A notification, and the icon's menu |
| Docker, TrueNAS or another app manager | Yes. It's away for a few seconds | On the management page, and in the log |
| Without Docker | Yes, the same way | On the management page, and in its window |

> [!IMPORTANT]
> On a Mac, macOS may ask again whether Quick Reply can find devices on your local network. Allow it.

## On a server

A server keeps the new version in its data folder and runs that instead of the one in its Docker image. So it needs no control over
Docker or TrueNAS, which will go on showing the image's own version. The management page shows the one that's running.

- **If a new version doesn't start**, the server goes back to the one before and doesn't try that version again by itself.
- **Some versions need a new image**, such as 0.8.0 and the one that adds Slack, Telegram, Signal, Instagram and Discord. The page says so.
  Update it by hand, as below.
- **Ollama and the bridges** to WhatsApp and the other chat services aren't included. Update those by hand.

To choose without opening the page, set `QR_UPDATES` to `auto`, `notify` or `off` in the app's environment. A choice made on the page
comes first.

### Update a server by hand

| You use | Do this |
|---|---|
| `./quick-reply` | `git pull`, then `./quick-reply update` |
| TrueNAS | **Edit**, then **Save**, or **Update** when TrueNAS offers it |
| Portainer, Synology and others | Pull the image again and restart the app |

## Is it safe?

- Every update is signed, and one that isn't signed by this project is never installed.
- Checking asks GitHub for the latest version number. GitHub sees your internet address, as it would for any download, and nothing else
  about you.
