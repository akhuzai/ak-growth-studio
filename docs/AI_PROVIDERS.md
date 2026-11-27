# AI providers

Configure them in **System → AI Costs**. Keys are stored encrypted on the host and never sent to the browser. API usage is billed by each provider separately: a Claude Pro or ChatGPT Plus subscription doesn't include API credit.

| Provider | Setup | Notes |
|---|---|---|
| Anthropic (recommended) | console.anthropic.com → API keys → paste → Enable | Defaults: `claude-haiku-5-5` for comment classification and replies (fast and inexpensive); `claude-opus-5-5` for strategy, captions, vision and chat. Uses structured JSON output, plus server-side refusal fallback on Opus/Sonnet. |
| OpenAI | platform.openai.com key | Set routes, for example `openai:<model>`. Pricing for unknown models uses a conservative default; you can edit it. |
| Google Gemini | aistudio.google.com key | `gemini:<model>` |
| Ollama (local, free) | Install Ollama and pull a model; URL defaults to `http://127.0.0.1:11434` | `ollama:<model>`. Media can be analysed locally without the cloud-media consent. |

## Routing
Each task has its own `provider:model` route: strategy, summarization, comment_classification, comment_reply, caption, image_analysis, chat. If a route is empty or disabled, that task falls back to deterministic logic.

## Consent and budgets
- **Cloud text** (comment text, captions) is allowed by default once you enable a provider.
- **Cloud media** (video frames and thumbnails, used for vehicle recognition) is **off** by default. Enable it explicitly, or use a local Ollama vision model.
- Daily and monthly USD limits, plus per-agent daily budgets. Before each call the app estimates the cost and refuses if it would exceed a limit. Expensive jobs pause; deterministic work continues. Identical requests are cached, so unchanged videos are never re-analysed.
- The app never buys credits or upgrades plans.
