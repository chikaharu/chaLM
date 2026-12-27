# chaLM

![chaLM merry-go-round](docs/merry_go_round.jpg)

Web app: https://chikaharu.github.io/chaLM/ (single HTML, message-field-only setup, jevllm resident)

A terminal chat CLI with a ChatML-style interface, built for
DeepSeek (any OpenAI-compatible endpoint works).

```
ChatML>>>入力
ASSISTANT:応答
ChatML>>>_
```

## Why

DeepSeek has a 1M-token context window and automatic prefix
caching: cache hits cost about 2% of a normal input token.
chaLM keeps the conversation prefix stable (append-only chat
ledger), so the cache grows as the chat grows. In one evening of
real use — chat, search-by-process-substitution, rewrites,
verification — the bill was $0.27.

## Dokodemo-door method （どこでもドア法）

AIのAPI keyを平文保存したくない。暗文のまま、APIを叩きたいという、強いニーズに応えて、どこでもドア法が開発されました。

You do not want to store an AI API key in plaintext. You want to
call the API while the key stays ciphertext. The dokodemo-door
method was developed for exactly that need: assume the provider
opening entrance exists, send semi-ciphertext first, carry the
residual as readable columns, and fall back to device-side opening
plus Bearer over TLS when refused. When a provider ships the
entrance, the same driver rides it automatically and the residual
closes. Measured: ambiguous-shape plaintext guessing leaked 24.5%
in 10,000 synthetic keys; the envelope form leaked 0 at 1.49 sends.
Cost, honestly: without a provider entrance, fallback still opens
the key inside the user device for a moment. See
[SEMI_DRIVER.md](SEMI_DRIVER.md) and `semi_driver.py`.

## Features

- `<(command args)` process substitution: command output is
  combined into your input. Half-width space, full-width space
  and newline are delimiters; Japanese arguments need no quotes.
  Example: `summarize this <(grep -n TODO notes.md)`
- `Esc` shows the current chat number and title.
- `F1` shows help in pink (next key hides it; terminals do not
  report key release).
- `F2`-`F10` open chat selection: arrow keys + Enter to enter.
- `F12` opens a new chat.
- Chats persist as JSONL under `~/.chalm/chats/`; the title comes
  from the first input.
- Each reply shows seconds and cache hit/miss tokens, so you can
  watch the prefix cache grow.

## jevllm resident (setup only)

chaLM carries jevllm, an ultra-light pole router whose whole job
is easy setup, nothing more:

- mask an API key (letters -> x, digits -> 0) into a search shape
- web-search that shape to estimate provider / endpoint / model
- tell OpenAI format (`/v1/chat/completions`) from DeepSeek
  format (`/chat/completions`, no `/v1`): `/format`
- read the provider documentation for base_url and model
  names: `/docs`
- `/model`, `/endpoint`, `/key status|set|clear`, `/search`
- when the API stops, diagnose it: billing shortage vs server
  down vs key problem, hosting status page, ping from 10
  worldwide nodes, web search of the error message, and X
  search for outage reports (`/diagnose`, also automatic on
  API failure)

Few English poles only. Anything else escalates to the main model.

## lsh

`lsh.py` is a bash-like Link shell: `lsh>>>` prompt, builtins
(cd/pwd/echo/ls/cat/head/wc/grep/history/help), pipes, redirects,
`&&`/`||`/`;`, `$VAR`, `~`, external command fallback, and
`<(command)` process substitution. `python3 lsh.py -c 'echo hi | wc'`

## Usage

```sh
export DEEPSEEK_API_KEY=...   # from platform.deepseek.com
python3 chalm.py
```

No environment variable? chaLM prompts for the API key with masked
(password) input, replaces its numeric values with 0 to form a key
shape, web-searches that shape, and estimates the provider,
endpoint and model name (prefix table first: `csk-` Cerebras,
`sk-ant-` Anthropic, `sk-proj-` OpenAI, `xai-` xAI, `gsk_` Groq,
`sk-` DeepSeek). You confirm or edit the estimate, and may save
the key to `~/.chalm/api_key` (chmod 600). Letters beyond the
prefix are masked in the search query too, so the raw key never
leaves the machine.

Environment:

- `CHALM_MODEL` (default `deepseek-flash`; try `deepseek-v4-pro`)
- `CHALM_ENDPOINT` (default `https://api.deepseek.com/chat/completions`)
- `CHALM_API_KEY` (alternative to `DEEPSEEK_API_KEY`)
- `CHALM_HOME` (default `~/.chalm`)
- `CHALM_SYSTEM` (system prompt override)

## Costs and limits / 代金と限界

代金: API料金は利用者負担です。キャッシュヒットは通常入力の約2%ですが、
出力トークンは通常単価で課金されます。実測では一晩の実走で0.27ドルでした。

- You pay your API provider per token. Cache hits are cheap but
  not free; output tokens are billed at the full output rate.
- The cache expires after hours to days, and changing the prefix
  turns the rest into misses.
- Process substitution runs local commands you type. Only type
  commands you trust; their output is sent to the API endpoint.

## License

MIT OR Apache-2.0, at your option.
