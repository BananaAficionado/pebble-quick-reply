# Choose an AI model

A model reads each message and offers three replies. **It's optional.** Without one, you still have dictation and your own
quick replies.

You choose it under **Suggestions**, in every version of Quick Reply.

## Which one?

| | Cost | Your messages go to | Good for |
|---|---|---|---|
| **[Your own computer](#on-your-own-computer)** | Free | Nobody | Privacy. Needs about 3 GB of memory |
| **[Cloudflare](#cloudflare)** | 10,000 neurons free each day | Cloudflare | Free, without a powerful computer |
| **[Gemini](#claude-chatgpt-gemini-and-openrouter)** | A free tier, or by use | Google | Quick, natural replies |
| **[Claude](#claude-chatgpt-gemini-and-openrouter)** | By use | Anthropic | Quick, natural replies |
| **[ChatGPT](#claude-chatgpt-gemini-and-openrouter)** | By use | OpenAI | Quick, natural replies |
| **[OpenRouter](#claude-chatgpt-gemini-and-openrouter)** | By use | OpenRouter and the model's provider | Trying many models with one key |
| **[Another server](#another-server)** | Up to you | Whoever runs it | Groq, Mistral, LM Studio, llama.cpp and others |

> [!IMPORTANT]
> With anything but your own computer, **messages leave your home**. Each time a message opens on the watch, it and the few before
> it are sent to that company, which has its own rules about what it keeps. Quick Reply asks you to agree before it's turned on.

What Quick Reply does to limit that:

- **Names are swapped** for made-up labels. What people wrote isn't changed, so it can still name somebody.
- **Messages that look like they hold a password or code** are left out, yours as well as other people's. If the message you're
  answering is one, nothing is sent and nothing is suggested. It goes by words such as "password", "OTP" and "code", and by the look
  of card numbers and one-time codes. **It can't spot every one**, above all in other languages or when a password is sent without
  saying so.
- **Your calendar and the weather** are sent only if you tick that box, only when a message is about them, and only as busy or free,
  or the time of an event it names.
- **Photos** are never sent unless you [turn that on](#photos).
- **Slack and Telegram** are left out, words and photos, until you turn on suggestions for each under **Accounts**. That goes for a
  model on your own computer too. See [Slack and AI models](slack.md#ai-models) and [Telegram](server.md#telegram).
- It asks only when you open a message, never in the background, so you don't pay for ones you don't read.

## On your own computer

[Ollama](https://ollama.com) runs models for free.

1. Install [Ollama](https://ollama.com/download) and open it once. The Docker version of the server already includes it.
2. In Quick Reply, open **Suggestions**, choose **This computer** (or **Your own server**) and press **Save and use**.
3. Press **Download**. It fetches `qwen3:1.7b`, about 1.4 GB.
4. Under **Try it**, type a message and see what it suggests.

A recent Mac takes a few seconds for each message. To use Ollama on a faster computer of yours, put its address under **Ollama
servers**. Several can be listed, and the first that answers is used.

> [!NOTE]
> Models that Ollama runs in its own cloud are refused here, so choosing this always means your own computers.

## Cloudflare

1. Make a free account at [dash.cloudflare.com](https://dash.cloudflare.com/sign-up).
2. Copy your **account ID**: the 32 characters after `dash.cloudflare.com/` in the address bar.
3. Open [API tokens](https://dash.cloudflare.com/?to=/:account/api-tokens) and make a token with these permissions:

   | Permission | Needed for |
   |---|---|
   | **Workers AI: Read** | Suggesting replies |
   | **Account Analytics: Read** | Showing how many neurons you've used. Optional |

4. In Quick Reply, choose **Cloudflare**, paste both, and press **Test and use**.

A neuron is Cloudflare's measure of work. The free amount starts again at midnight UTC, and is enough for hundreds of messages a
day with the model chosen here. On Cloudflare's free plan it stops there, and never charges you.

## Claude, ChatGPT, Gemini and OpenRouter

1. Make an API key:

   | | Where |
   |---|---|
   | Claude | [Claude Console](https://platform.claude.com/settings/keys) |
   | ChatGPT | [OpenAI's settings](https://platform.openai.com/api-keys) |
   | Gemini | [Google AI Studio](https://aistudio.google.com/apikey) |
   | OpenRouter | [OpenRouter's settings](https://openrouter.ai/settings/keys) |

2. In Quick Reply, choose the provider and paste the key.
3. Keep the suggested model, or press **List its models** to choose another. Small, quick ones suit this best.
4. Read what's sent, tick **I understand**, and press **Test and use**.

> [!WARNING]
> **A subscription doesn't cover this.** Claude Pro and Max, ChatGPT Plus and the like don't include API use, which is paid for
> separately. A message usually takes a few hundred tokens. Set a spending limit with the provider as well as
> [in Quick Reply](#set-a-limit).

> [!NOTE]
> On Gemini's **free tier**, Google may use what's sent to improve its products. With billing on, it doesn't.

## Another server

Choose **Another server** for anything that speaks OpenAI's chat API, and enter its address up to `/v1`:

| | Address |
|---|---|
| LM Studio, on the same computer | `http://127.0.0.1:1234/v1` |
| llama.cpp, on the same computer | `http://127.0.0.1:8080/v1` |
| Groq | `https://api.groq.com/openai/v1` |
| Mistral | `https://api.mistral.ai/v1` |

Then enter its key, if it needs one, and the model's name. LM Studio and BlueBubbles both use port 1234, so change one of them if you
run both.

## A fallback model

A second model can step in when the first one fails. Choose it under **Suggestions**, in **Fallback model**. It can be on your own
computer, another model there, or a cloud one. For example, Gemini first, and your own computer when Gemini has a problem.

It steps in when the main model:

- can't be reached, or gives an error
- gives nothing usable
- has reached its [monthly limit](#set-a-limit)
- hasn't answered after **15 seconds**. The main model can still finish, and the first answer is used

If neither has answered after 40 seconds, the watch offers dictation and your quick replies, as it does without a model.

> [!TIP]
> A fallback on your own computer is loaded when it's needed, so its first answer can be slow. Quick Reply starts loading it after
> 5 seconds of waiting.

> [!IMPORTANT]
> With a cloud fallback, a message goes to that company only when your main model fails on one that you've opened. You're asked to agree
> first, as with any cloud model. [Photos](#photos) are a separate choice for each model.

**Suggestions** says when the fallback answered the latest message, and why. **AI usage** counts each model separately.

## Photos

Some models can look at a photo somebody sends you and suggest replies that fit it. **This is off until you turn it on**, separately for
each provider. Until then a photo is only the word `[Photo]` to the model.

To turn it on, tick **Also send photos people send me** (or **Let it look at photos** for your own server) and save. Quick Reply first
checks that the model can. If it can't, or you change to another model, photos stay off.

| | How it checks |
|---|---|
| Your own server | Asks Ollama whether the model has vision, each time. `qwen3:1.7b` and the tuned `quick-reply` model don't. `qwen3-vl` does |
| Everything else | Shows the model a made-up picture of two colours and asks which they are |

> [!WARNING]
> With a cloud model, **the photo goes to that company**. It can show faces, homes, documents or codes, and Quick Reply can't tell what's
> in it. The people in it haven't agreed to that.

What limits it:

- Only the newest photo in the message you're answering goes, and with a cloud model only once you open that message. If you turn on
  [descriptions](#photos-on-the-watch), so do the last 3 photos from others in a chat you open. Your own never do.
- It's a smaller copy, made by BlueBubbles or your own message store, without the place and time it was taken.
- Quick Reply doesn't keep it.
- If a provider refuses a photo, it answers from the words alone, and gets no more photos until you save the settings or restart.

Photos from iMessage, Slack and the chat services work, those from Slack and Telegram once you've turned on suggestions for each. GIFs, stickers, videos and Gmail attachments don't. Replies are still only text.

### Photos on the watch

In the Pebble app, open Quick Reply's settings and choose under **Photos** what the watch shows when somebody sends one:

| | Shows | Who sees the photo |
|---|---|---|
| **Text only**, until you choose | Sam sent a photo | Nobody |
| **Thumbnail** | The same, with a small picture below it. Not on the Pebble 2 Duo, as photos aren't recognisable in black and white at that size | Only your own computer, phone and watch |
| **Description** | Sam sent a photo: a dog on a beach | The model you use, so a company if it's theirs |

When one iMessage or Slack message has several photos, swipe left and right on them, or press down and up to go through them. The other
services send each photo as a message of its own.

A **thumbnail** comes a moment after the words, as you scroll to it. It's good enough to recognise somebody, not
to read a screenshot. It works with any model or none, and whether or not the model may look at photos.

A **description** needs photos turned on for your model, as above. It comes when the model has looked, and the list of conversations shows
it too. Each is one more call to the model, counted under **AI usage**. It can be wrong. A photo sent within two messages of one that looks
like it holds a password or code isn't described.

Both are kept in memory only, until the server restarts.

## See what it uses

![The AI usage page, with made-up figures](usage.jpg)

**AI usage** shows, for today and the last 7, 30 or 90 days:

- how many messages were answered, and how many got no suggestions
- the fastest, average and slowest answer
- tokens for each message, the most in one, and the total
- the same for each model you've used, so you can compare them

> [!NOTE]
> **Only numbers are kept**: counts, times and totals for each day and model, on your own computer, for about 90 days. Never a message, a
> reply or a name. **Clear these figures** deletes them.

### How much of your plan is used

It can also show what you've used across the whole account, and **Quick Reply's share** of it. Choose **Show it** on the same page.

| | Shows | Needs |
|---|---|---|
| **Cloudflare** | Neurons used of today's free 10,000, and this month | The permission **Account Analytics: Read** |
| **OpenRouter** | Money spent this month, and how much of the key's limit is used | Nothing more |
| **Claude** | Tokens and cost this month | An [Admin key](https://platform.claude.com/settings/admin-keys). Accounts for one person can't make one |
| **ChatGPT** | Tokens and cost this month | An [Admin key](https://platform.openai.com/settings/organization/admin-keys), with access to usage only |
| **Gemini** | Not available. Google doesn't tell apps | See it in [AI Studio](https://aistudio.google.com/usage) |

> [!CAUTION]
> An Admin key can do more than read figures. Give it the least access the provider allows, and leave this off if you don't need it.

### Set a limit

Under **Monthly limit**, enter the most tokens Quick Reply may use in a month. It stops asking the model when it gets there. Dictation
and quick replies carry on.

<details>
<summary><b>Settings for servers without the page</b></summary>

These can be set as environment variables instead. What's saved on the page wins.

| Name | Is |
|---|---|
| `QR_AI` | `off`, `ollama`, `claude`, `openai`, `gemini`, `openrouter`, `cloudflare` or `custom` |
| `QR_CLAUDE_KEY`, `QR_CLAUDE_MODEL` | The key and model. The same for `OPENAI`, `GEMINI`, `OPENROUTER`, `CLOUDFLARE` and `CUSTOM` |
| `QR_CLOUDFLARE_ACCOUNT` | The account ID |
| `QR_CUSTOM_URL` | The other server's address |
| `QR_AI_FACTS` | `1` to send what the calendar and weather say |
| `QR_CLAUDE_PICTURES` | The model's name, to let it see photos. It has to match the model in use. The same for the other providers. Not checked first |
| `OLLAMA_PICTURES` | The same for your own Ollama servers |
| `QR_SLACK_AI`, `QR_TELEGRAM_AI` | `1` to let the model see messages from Slack, or from Telegram |
| `QR_AI_LIMIT` | The most tokens in a month, for each provider |
| `QR_AI_FALLBACK` | The model that steps in: any of the values for `QR_AI`, except `off` |
| `OLLAMA_FALLBACK_MODEL`, `OLLAMA_FALLBACK_PICTURES` | The model on your own Ollama servers when that's `ollama`, and the same name again to let it see photos |
| `OLLAMA_URLS`, `OLLAMA_MODEL` | Your own Ollama servers and model |

</details>
