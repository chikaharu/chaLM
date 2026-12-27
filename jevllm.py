#!/usr/bin/env python3
"""jevllm: setup-only resident for chaLM.

Its whole job is easy setup, nothing more:
- mask an API key (letters -> x, digits -> 0) into a search shape
- web-search that shape to estimate provider / endpoint / model
- tell whether the API is OpenAI format (/v1/chat/completions)
  or DeepSeek format (/chat/completions, no /v1)
- read the provider documentation for base_url and model names
Few English poles only: key, endpoint, model, format, docs, search.
Everything else escalates to the main model.
"""
import re

POLES = {
    "apikey": {"key", "apikey", "password", "token", "secret", "mask"},
    "endpoint": {"endpoint", "url", "host", "address"},
    "model": {"model", "models", "flash", "pro"},
    "format": {"format", "openai", "deepseek", "compatible"},
    "docs": {"docs", "documentation", "read", "guide"},
    "websearch": {"search", "web", "find", "lookup", "browse"},
}
THRESHOLD = 0.34

DOCS = {
    "DeepSeek": "https://api-docs.deepseek.com/",
    "OpenAI": "https://platform.openai.com/docs/api-reference/chat",
    "Cerebras": "https://inference-docs.cerebras.ai/",
    "Groq": "https://console.groq.com/docs/openai",
    "xAI": "https://docs.x.ai/",
    "Anthropic": "https://docs.anthropic.com/en/api/messages",
}


def mask_key(key):
    """Letters -> x, digits -> 0. Prefix kept for estimation."""
    head = ""
    for prefix in ("sk-ant-", "sk-proj-", "csk-", "xai-", "gsk_", "sk-"):
        if key.startswith(prefix):
            head = prefix
            break
    rest = key[len(head):]
    return head + "".join(
        "0" if ch.isdigit() else ("x" if ch.isalpha() else ch)
        for ch in rest)


def api_format(endpoint):
    """OpenAI format carries /v1/, DeepSeek format does not."""
    if "/v1/chat/completions" in endpoint or "/v1/messages" in endpoint:
        return "openai"
    if endpoint.rstrip("/").endswith("/chat/completions"):
        return "deepseek"
    return "unknown"


def classify(text):
    stripped = text.strip()
    if stripped.startswith("/"):
        parts = stripped[1:].split(None, 1)
        cmd = parts[0].lower() if parts else ""
        arg = parts[1] if len(parts) > 1 else ""
        alias = {"key": "apikey", "apikey": "apikey", "mask": "apikey",
                 "endpoint": "endpoint", "model": "model",
                 "format": "format", "docs": "docs",
                 "search": "websearch", "web": "websearch"}
        if cmd in alias:
            return alias[cmd], 1.0, arg
        return "chat", 0.0, text
    toks = set(re.findall(r"[a-z]+", text.lower()))
    best, best_score = "chat", 0.0
    for intent, poles in POLES.items():
        hit = len(toks & poles)
        if not hit:
            continue
        score = hit / max(1, len(toks))
        if hit >= 2:
            score = max(score, 0.6)
        if score > best_score:
            best, best_score = intent, score
    if best_score < THRESHOLD:
        return "chat", best_score, text
    arg = text
    for word in ("search", "web", "find", "lookup", "browse"):
        if arg.lower().startswith(word + " "):
            arg = arg[len(word) + 1:]
            break
    return best, best_score, arg


def web_search(query, limit=5):
    """librowser-lite: DuckDuckGo lite, titles + snippets."""
    import html as html_mod
    import urllib.parse
    import urllib.request
    url = "https://lite.duckduckgo.com/lite/?q=" + urllib.parse.quote(query)
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (chaLM jevllm librowser)"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        page = resp.read().decode("utf-8", "ignore")
    results = []
    for m in re.finditer(
            r"class=.result-link.[^>]*>(.*?)</a>.*?"
            r"class=.result-snippet.[^>]*>(.*?)</td>", page, re.S):
        title = html_mod.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip()
        snippet = html_mod.unescape(
            re.sub(r"<[^>]+>", "", m.group(2))).strip()
        if title:
            results.append(f"- {title}: {snippet[:160]}")
        if len(results) >= limit:
            break
    return results


def read_docs(provider):
    """Read provider docs; extract base_url / model lines."""
    import html as html_mod
    import urllib.request
    url = DOCS.get(provider)
    if not url:
        return [f"(no docs address for {provider})"]
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (chaLM jevllm librowser)"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        page = resp.read().decode("utf-8", "ignore")
    text = html_mod.unescape(re.sub(r"<[^>]+>", " ", page))
    text = re.sub(r"\s+", " ", text)
    lines = []
    for pat in (r"https://api\.[a-z0-9.-]+(?:/[a-z0-9/_-]*)?",
                r"base_url[^.]{0,60}",
                r"deepseek-[a-z0-9-]+", r"gpt-[a-z0-9.-]+"):
        for m in re.finditer(pat, text):
            item = m.group(0).strip()
            if item not in lines:
                lines.append(item)
            if len(lines) >= 8:
                break
    return [f"docs {url}"] + ["- " + x for x in lines]


def selftest():
    assert mask_key("sk-abc123def456") == "sk-xxx000xxx000"
    assert mask_key("csk-xyz987") == "csk-xxx000"
    assert api_format("https://api.deepseek.com/chat/completions") == "deepseek"
    assert api_format("https://api.openai.com/v1/chat/completions") == "openai"
    assert classify("/format")[0] == "format"
    assert classify("/docs")[0] == "docs"
    assert classify("api key mask")[0] == "apikey"
    assert classify("今日は良い天気ですね")[0] == "chat"
    print("jevllm selftest PASS")


if __name__ == "__main__":
    selftest()
