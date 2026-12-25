# Reach your server through Cloudflare

Your phone has to reach your server when you're out. [Tailscale](https://tailscale.com) is the simplest way,
and nothing is open to the internet. Use Cloudflare instead if you can't keep Tailscale on, for example
because you use another VPN. Both are free.

| | Tailscale | Cloudflare Tunnel | Tunnel with a Worker |
|---|---|---|---|
| Cost | Free | Free, plus a domain you own | Free |
| Needs on the iPhone | The Tailscale app, connected | Nothing | Nothing |
| Open to the internet | No | The phone's port only | The phone's port only |
| Good for | Most people | People with a domain | People without one |

Either way Quick Reply stays at home. Cloudflare only passes sealed messages along: it can see when they pass
and how big they are, but can't read or change them. Only someone with your pairing code can.

> [!NOTE]
> Both Cloudflare ways follow Cloudflare's documentation and pass this project's own tests, but haven't yet been tried
> with a real Cloudflare account and phone. Please open an issue if a step is wrong.

> [!WARNING]
> Only ever point Cloudflare at port **8787**. Port 8788 is the management page, which should stay on your own network.
> It refuses anything that comes through Cloudflare, in case of a mistake.

## With the desktop app

For the [Mac](macos.md), [Windows](windows.md) or [Linux](linux.md) app. You need your own domain.

1. [Add your domain](https://developers.cloudflare.com/fundamentals/manage-domains/add-site/) to a free Cloudflare account.
2. In the dashboard, go to **Networking**, then **Tunnels**, and choose **Create a tunnel**. Name it and pick your computer's system.
3. Run the commands it shows. They install `cloudflared`, which then starts with the computer.
4. Open the tunnel's **Routes**, choose **Add route**, then **Published application**. Enter the address you want, such as
   `reply.example.com`, and `http://localhost:8787` as the **Service URL**.
5. In Quick Reply, open **Settings**, enter `https://reply.example.com` and choose **Save**.
6. Open **Phone**, choose **Your web address**, and [pair](phone.md#2-pair) with the new code.

> [!NOTE]
> If port 8787 was taken when you first opened Quick Reply, it uses the next free one. It's the number after the colon in the pairing
> code for Tailscale or home Wi-Fi. Use that in step 4 instead.

## With a server and a domain

1. [Add your domain](https://developers.cloudflare.com/fundamentals/manage-domains/add-site/) to a free Cloudflare account.
2. In the dashboard, go to **Networking**, then **Tunnels**, and choose **Create a tunnel**. Name it and pick **Docker**.
3. Copy the token: the long code at the end of the command it shows. Treat it like a password. You don't need to run the command.
4. On your server, run this and paste the address you want, such as `https://reply.example.com`, and the token:

   ```sh
   ./quick-reply cloudflare
   ```

5. Back in Cloudflare, open the tunnel's **Routes**, choose **Add route**, then **Published application**. Enter the same
   address, and `http://quick-reply:8787` as the **Service URL**.
6. Pair again with the code the command printed. If the Pebble app asks whether Quick Reply may reach that address, allow it.

Don't put a Cloudflare Access sign-in in front of it. The watch can't sign in, and the pairing code already does that job.

Not using `./quick-reply`? Run cloudflared however you like, such as from the TrueNAS catalog. Point it at your server's
address and the phone port, then set the `https://` address on the management page, under **Settings**.

## With a server and no domain, using a Worker

A [Worker](https://developers.cloudflare.com/workers/) gives you a free `workers.dev` address and hands requests to
your tunnel. The free plan allows 100,000 requests a day, far more than a watch makes. It uses
[Workers VPC](https://developers.cloudflare.com/workers-vpc/), which is in beta and free for now.

1. In the dashboard, open **Workers VPC**. Under **Tunnels**, create a tunnel for Docker and copy its token, as in step 3 above.
2. Under **VPC Services**, create one with your tunnel, the host `quick-reply` and HTTP port `8787`, using the tunnel as the resolver. Copy its ID.
3. With [Node.js](https://nodejs.org) installed, put that ID in [`cloudflare/wrangler.jsonc`](../cloudflare/wrangler.jsonc), then:

   ```sh
   cd cloudflare
   npx wrangler deploy
   ```

   It prints your address, such as `https://quick-reply.you.workers.dev`.
4. On your server, run `./quick-reply cloudflare` with that address and the token, then pair again.

## Can the whole server run on Cloudflare?

No, and it's better that it doesn't. The server keeps connections open to your Mac and to services like WhatsApp, which
Workers can't do. It would also put your messages on somebody else's computers.

Cloudflare can run just the AI model for you, free for most people. That does send it your messages: see
[Choose an AI model](models.md#cloudflare).

`cloudflared tunnel --url` gives a temporary address without an account. It changes each time it starts, so it's only
good for a quick try.
