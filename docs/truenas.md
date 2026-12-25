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

WhatsApp and the other chat services aren't in this version. See below.

## Chat services

These take more work on TrueNAS. **Read [the risks](server.md#chat-services) first.** You need the data in a folder of your own instead
of the `data` volume, such as `/mnt/POOL/apps/quick-reply/data`. In the app's YAML that's
`volumes: ["/mnt/POOL/apps/quick-reply/data:/data"]`, with `user: "UID:GID"` set to the folder's owner.

1. Take a snapshot of that folder's dataset, in case you want to go back.
2. **Edit** the app and set Quick Reply's image to a version that has the service. An update installed from its page isn't enough here.
3. In **System**, **Shell**, name the services you want. This writes their settings, and changes nothing about any you already have:

   ```sh
   sudo docker exec ix-quick-reply-quick-reply-1 python -m quickreply.chats /data/chats telegram signal
   ```

   The names are `whatsapp`, `messenger`, `telegram`, `signal`, `instagram` and `discord`.

   If your app has another name, `sudo docker ps` shows what its container is called.
4. **Edit** the app and add each service's part from [`server/truenas-chats.yaml`](../server/truenas-chats.yaml), and `matrix` and the
   `chats` network if they aren't there. Put in your own folder and `UID:GID`. Quick Reply's own part needs `networks: [chats, default]`.
   Leave the parts you already have as they are.
5. Save, then **stop the app and start it again**. The message store reads its list of services only as it starts.
6. Connect the service under **Accounts** on Quick Reply's page.

## Later: the app catalog

[`truenas/quick-reply`](../truenas/quick-reply) is written for TrueNAS's community catalog, where it would install from a form
and offer updates by itself. It has no chat services: use the way above for those. Its tests run with TrueNAS's own scripts on every change here. It has been
[proposed to TrueNAS](https://github.com/truenas/apps/issues/7058), which may turn it down.

If they're interested, the folder goes to `ix-dev/community/quick-reply` in a fork of
[truenas/apps](https://github.com/truenas/apps) as a pull request. First check the ports are still free with
`.github/scripts/port_validation.py`. The pull request has a box to tick for work made with AI: this was.
