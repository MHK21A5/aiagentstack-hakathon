# Hosted advisory-model providers

D1 uses the existing `openai_compat` adapter for all three hosted providers.
The backend keeps `AGENT_COUNCIL_INCLUDE_RULES=true`; provider votes remain
untrusted suggestions, and strict local Pydantic validation is still required
even when a provider advertises structured output.

## Selected configuration

| Provider ID | Kind | Base URL | Model ID | Key environment-variable name |
| --- | --- | --- | --- | --- |
| `freemodel-main` | `openai_compat` | `https://freemodel.in/v1` | `deepseek-v4.1-flash-1017` | `FREEMODEL_API_KEY` |
| `groq-main` | `openai_compat` | `https://api.groq.com/openai/v1` | `openai/gpt-oss-20b` | `GROQ_API_KEY` |
| `gemini-main` | `openai_compat` | `https://generativelanguage.googleapis.com/v1beta/openai/` | `gemini-4-hydrogen` | `GEMINI_API_KEY` |
| `deepseek-main` | `openai_compat` | `https://api.deepseek.com` | `deepseek-chat` (override `DEEPSEEK_MODEL`) | `DEEPSEEK_API_KEY` |
| `kimi-main` | `openai_compat` | `https://api.moonshot.ai/v1` | `kimi-k2-0905-preview` (override `KIMI_MODEL`) | `KIMI_API_KEY` |

The adapter appends `/chat/completions`, puts the API key only in an HTTP
Bearer header, sends the proposal JSON Schema with `strict: true`, and never
adds keys to model messages. Timeouts, a 64-KiB response cap, no redirects, and
no client retries remain enabled. All output is validated locally; invalid
responses become fixed failure codes. FreeModel documents that an upstream
route may drop `response_format`, so its model-level structured-output claim is
not a substitute for local validation.

## Documentation checks

- **FreeModel:** its official catalog currently shows
  `deepseek-v4.1-flash-1017` as operational and labels it “JSON mode”; its
  JSON-schema guide uses that exact ID in an OpenAI-compatible
  `response_format` example. The API base is `https://freemodel.in/v1`, with a
  Bearer key. Account-specific access still requires a valid replacement key.
  [Model page](https://freemodel.in/models/deepseek-v4-1-flash-1017),
  [JSON-mode guide](https://freemodel.in/docs/json-mode),
  [quickstart](https://freemodel.in/docs/getting-started).
- **Groq:** the official model list includes `openai/gpt-oss-20b`; Groq lists
  it as supporting strict JSON-Schema structured outputs. The OpenAI-compatible
  base is `https://api.groq.com/openai/v1`, and the quickstart uses
  `GROQ_API_KEY` with Bearer authentication.
  [Supported models](https://console.groq.com/docs/models),
  [structured outputs](https://console.groq.com/docs/structured-outputs),
  [OpenAI compatibility](https://console.groq.com/docs/openai),
  [quickstart](https://console.groq.com/docs/quickstart).
- **Gemini:** Google’s official OpenAI-compatibility guide uses
  `https://generativelanguage.googleapis.com/v1beta/openai/`, Bearer-key
  authentication, and `gemini-4-hydrogen` in chat examples. Its structured
  output section demonstrates a schema response through the OpenAI-compatible
  chat-completions parse API. The selected model is listed as a text-capable
  Gemini 4 model.
  [OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai),
  [structured outputs](https://ai.google.dev/gemini-api/docs/structured-output),
  [models](https://ai.google.dev/gemini-api/docs/models).

- **DeepSeek:** official docs use OpenAI-compatible `https://api.deepseek.com`
  and `DEEPSEEK_API_KEY`. Current documented chat models are `deepseek-flash`
  and `deepseek-v4-pro`. The env default `deepseek-chat` was scheduled for
  discontinuation on 2026-07-24; override `DEEPSEEK_MODEL` if the account no
  longer accepts that name.
  [First API call](https://api-docs.deepseek.com/quick_start/your_first_api_call/),
  [change log](https://api-docs.deepseek.com/updates/).
- **Kimi (Moonshot):** official OpenAI-compatible base is
  `https://api.moonshot.ai/v1`. Platform docs currently use `MOONSHOT_API_KEY`
  and models such as `kimi-k3.1-pro` / `kimi-k3`. `kimi-k2-0905-preview` was
  listed as retired in May 2026; override `KIMI_MODEL` if that ID is rejected.
  This integration still reads `KIMI_API_KEY` as requested.
  [API overview](https://platform.kimi.ai/docs/api/overview),
  [changelog](https://platform.kimi.ai/docs/platform-changelog).

Live compatibility, account access, and each account’s available model set
remain unverified until the operator supplies replacement credentials and the
small synthetic-evidence smoke tests succeed. No real provider request has
been made by this task.

## Local credential file

Enter replacement values only in the Git-ignored file
`infra/.env.providers`, under these names:

```dotenv
FREEMODEL_API_KEY=
GROQ_API_KEY=
GEMINI_API_KEY=
DEEPSEEK_API_KEY=
KIMI_API_KEY=
```

The file is ignored and is not tracked. Compose explicitly forwards these
three names only to the backend. Keep the API key values out of Git, frontend
bundles, provider configuration JSON, documentation, model prompts, and the
gateway. The active `AGENT_PROVIDERS_JSON` contains provider IDs, public base
URLs, selected model IDs, and key-variable names only. Ollama is not included
in the active provider configuration in this task. When launching Compose,
provide `.env.providers` after `.env.example` as a later interpolation file so
the private values override the empty placeholders; Compose processes multiple
`--env-file` inputs in order. See the [Docker Compose environment-file
documentation](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/).

## Separate integrations—not council providers

| Integration | Existing AgentShield support | What it would require | D3 status |
| --- | --- | --- | --- |
| BoxLite | No code integration found. | A separately approved BoxLite Cloud or locally hosted BoxLite sandbox integration; Cloud uses its own API endpoint and API key. | Not configured; no calls or resources created. |
| Sandcovery | `docs/PROJECT_STATE.md` notes it is missing; no code integration found. | Its own API key, provider account credentials, sandbox API, lifecycle/TTL handling, and cost limits. | Not configured; no calls or sandboxes created. |
| Wellknown | Only the D2 listing draft exists; no registry client or publication integration. | An approved public card URL or inline manifest, a decision about ownership/claiming, and a public endpoint/protocol if the listing should be callable. | Draft only; no submission or publication. |

These integrations must remain separate from `AGENT_PROVIDERS_JSON`. No BoxLite,
Sandcovery, or Wellknown credentials are forwarded to AgentShield services.
