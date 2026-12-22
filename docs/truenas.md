# Run it on TrueNAS

For TrueNAS 24.10 or later. You need the [Tailscale app](https://apps.truenas.com/catalog/tailscale) or
[Cloudflare](cloudflare.md), so your phone can reach it.

## Now: Install via YAML

1. In TrueNAS, go to **Apps**, **Discover Apps**, then the **⋮** menu and **Install via YAML**.
2. Name it `quick-reply` and paste in [`server/simple.yaml`](../server/simple.yaml).
3. Fill in `QR_PASSWORD`, `QR_ADDRESS` (the server's Tailscale address) and `TZ`, then choose **Save**.
4. Open `http://YOUR-SERVER:8788`, sign in, and choose **Download** under **Suggestions** to fetch the AI model.

Already running the Ollama app? Delete the `ollama` part and its volume, and put that app's address in `OLLAMA_URLS`.

**To update**, choose **Edit** and **Save**, or use **Update** when TrueNAS offers it. Your settings are kept.

WhatsApp and Messenger aren't in this version. They need the [full setup](../README.md#set-it-up) from a shell.

## Later: the app catalog

[`truenas/quick-reply`](../truenas/quick-reply) is ready for TrueNAS's community catalog, where it would install from a form
and offer updates by itself. Its tests run with TrueNAS's own scripts on every change here. To submit it:

1. Publish a release here, so the image exists and is public.
2. [Open an issue](https://github.com/truenas/apps/issues) to propose it, which TrueNAS asks for first.
3. Copy the folder to `ix-dev/community/quick-reply` in a fork of [truenas/apps](https://github.com/truenas/apps), check the
   ports are still free with `.github/scripts/port_validation.py`, and open a pull request. It has a box to tick for
   work made with AI: this was.

After that TrueNAS picks up new releases itself. It can turn an app down for any reason, so this may not be accepted.
