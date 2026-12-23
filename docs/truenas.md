# Run it on TrueNAS

For TrueNAS 24.10 or later. You need the [Tailscale app](https://apps.truenas.com/catalog/tailscale) or
[Cloudflare](cloudflare.md), so your phone can reach it.

## Now: Install via YAML

1. In TrueNAS, go to **Apps**, **Discover Apps**, then the **⋮** menu and **Install via YAML**.
2. Name it `quick-reply` and paste in [`server/simple.yaml`](../server/simple.yaml).
3. Fill in `QR_PASSWORD`, `QR_ADDRESS` (the server's Tailscale address) and `TZ`, then choose **Save**.
4. Open `http://YOUR-SERVER:8788`, sign in, and choose **Download** under **Suggestions** to fetch the AI model. Or
   [choose another](models.md), such as Claude or Cloudflare.
5. Carry on with **[Set up the watch and iPhone](phone.md)**.

Already running the Ollama app? Delete the `ollama` part and its volume, and put that app's address in `OLLAMA_URLS`.

**To update**, open **Settings** on Quick Reply's page. It can install new versions by itself, tell you, or not check. See
**[Update Quick Reply](updates.md)**.

WhatsApp and Messenger aren't in this version. They need the [full setup](server.md#docker-from-a-terminal) from a shell.

## Later: the app catalog

[`truenas/quick-reply`](../truenas/quick-reply) is written for TrueNAS's community catalog, where it would install from a form
and offer updates by itself. Its tests run with TrueNAS's own scripts on every change here. It has been
[proposed to TrueNAS](https://github.com/truenas/apps/issues/7058), which may turn it down.

If they're interested, the folder goes to `ix-dev/community/quick-reply` in a fork of
[truenas/apps](https://github.com/truenas/apps) as a pull request. First check the ports are still free with
`.github/scripts/port_validation.py`. The pull request has a box to tick for work made with AI: this was.
