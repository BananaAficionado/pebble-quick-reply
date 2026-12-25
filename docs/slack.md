# Set up Slack

Quick Reply connects through a small Slack app that you make in your own workspace. The page fills it in for you. It needs no Mac, and
nothing has to be reachable from the internet. **About 5 minutes.**

> [!NOTE]
> **This is new.** It was built from Slack's documentation and tested against a made-up Slack, but not yet tried with a real account. If
> something doesn't match these steps, [say so](https://github.com/BananaAficionado/pebble-quick-reply/issues).

> [!IMPORTANT]
> In a workplace, ask whether you may. The app lets Quick Reply read what you can read and post as you, and some workspaces need an
> administrator to approve it.

## 1. Make the app

1. On your computer, open Quick Reply, go to **Accounts** and find **Slack**.
2. Choose **Make the Slack app**. Slack opens with everything filled in. Sign in if it asks, choose your workspace, then press **Next**
   and **Create**.
3. Open **Install App**, press **Install to Workspace**, then **Allow**. If it says **Request to Install** instead, an administrator has to
   approve it first.

<details>
<summary><b>The link doesn't fill it in</b></summary>

Open [your Slack apps](https://api.slack.com/apps), choose **Create New App**, then **From a manifest**. Choose your workspace, and paste in
[this file](../server/quickreply/static/slack-manifest.json) as JSON.

</details>

## 2. Copy the two tokens

| Token | Starts with | Where |
|---|---|---|
| **User OAuth Token** | `xoxp-` | **Install App**, once it's installed |
| **App-Level Token** | `xapp-` | **Basic Information**, under **App-Level Tokens**. Press **Generate Token and Scopes**, name it anything, add `connections:write` and press **Generate** |

Paste both into Quick Reply and press **Test and connect**.

> [!CAUTION]
> Whoever has these tokens can read your Slack and post as you. Paste them only into Quick Reply's page. If one gets out, open the app on
> Slack's site and revoke it there.

## 3. Open it when a message arrives

Add **Slack** to the apps in your [iPhone shortcut](phone.md#4-open-it-when-a-message-arrives): tap the list of apps after **notification
from**, and choose it.

The list on the watch starts empty. Conversations appear as messages arrive, so have somebody send you one to try it.

## What it shows, and where a reply goes

Each thread is a conversation of its own, apart from its channel.

| In Slack | On the watch | Your reply goes |
|---|---|---|
| A direct message | `Sam Lee` | To Sam, as a normal message |
| A group message | `Group: Sam, Priya` | To the group, as a normal message |
| A thread inside either | `Sam · thread` | In that thread |
| A channel post that mentions you | `#general · Sam` | In a thread under that post |
| A reply in a channel thread you're in | `#general · Sam`, for who started it, or who answered if that was you | In that thread |

- **You're in a thread** if you started it, replied in it or were mentioned in it.
- **Other channel posts aren't shown.** The watch lists 15 conversations, and a busy channel would fill them.
- **`@here`, `@channel` and groups** such as `@design` don't count as mentioning you.
- **It never makes a new post in a channel**, and never ticks "Also send to" the channel for a reply in a thread.

## AI models

**No model sees anything from Slack until you say so**, not even one on your own computer. You still have dictation and your own quick
replies.

To change that, tick **Suggest replies to Slack messages** under **Accounts**. Then Slack is treated like your other accounts: a message
you open goes to the model you chose, and so do photos if you've [allowed those](models.md#photos).

> [!WARNING]
> With a company's model, your colleagues' messages go to that company. Check that your workplace allows it, and avoid services that may
> learn from what they're sent, such as [Gemini's free tier](models.md#claude-chatgpt-gemini-and-openrouter).

## What it keeps

Messages and names are only in memory, and gone when Quick Reply stops. Two files are kept in its data folder:

- the settings, with both tokens. The page never gives them back
- `slack.json`, with Slack's IDs of the conversations it has seen and when each was last active. No names, and nothing anybody said.
  It's how Quick Reply knows which threads you're in after a restart

## Good to know

- **One app for each Quick Reply.** Slack gives each message to only one listener. If two people or two computers use the same tokens,
  each gets only some of the messages. Make another app for the second.
- **While it's off,** it misses messages. When it's back it catches up on the 15 latest conversations it already knows from the last 7
  days. It can't find a new mention or a new conversation from while it was away.
- **Reading a message in Slack** doesn't mark it as read on the watch until Quick Reply next connects. Answering it does.
- **One workspace** at a time.
- **On Slack's free plan,** it counts as one of the apps your workspace may have.

<details>
<summary><b>It says it can't connect</b></summary>

| It says | Do this |
|---|---|
| Those two are the wrong way round | Swap them: `xoxp-` goes first |
| Slack doesn't know that token | Copy it again, to the end |
| Slack signed it out | The app was removed or its token revoked. Install it again and copy the new **User OAuth Token** |
| The Slack app is missing a permission | Under **OAuth & Permissions**, add it to **User Token Scopes**. Install the app again and copy the new token |
| Socket Mode is off | Turn it on under **Socket Mode** in the app's settings |

</details>
<details>
<summary><b>It's connected, but nothing arrives</b></summary>

- Have somebody else send you a direct message. Posts in a channel show only if they mention you.
- In the app's settings on Slack's site, check that **Event Subscriptions** is on, with four events under **Subscribe to events on behalf
  of users**: `message.channels`, `message.groups`, `message.im` and `message.mpim`.
- Check that nothing else uses the same tokens.

</details>
<details>
<summary><b>Settings for servers without the page</b></summary>

These can be set as environment variables instead. What's saved on the page wins.

| Name | Is |
|---|---|
| `SLACK_USER_TOKEN` | The User OAuth Token |
| `SLACK_APP_TOKEN` | The App-Level Token |
| `QR_SLACK_AI` | `1` to let the AI model see Slack messages |

</details>

## Stop using it

Choose **Disconnect** under **Accounts**. That deletes the tokens and `slack.json`. To remove the app from Slack as well, open it under
[your Slack apps](https://api.slack.com/apps) and choose **Delete App** at the bottom of **Basic Information**.
