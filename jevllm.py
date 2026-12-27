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
    "diagnose": {"diagnose", "down", "error", "billing", "ping",
                 "status", "stopped", "fail"},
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
                 "search": "websearch", "web": "websearch",
                 "diagnose": "diagnose", "ping": "diagnose"}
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


def list_models(endpoint, api_key):
    """Latest truth: ask the provider /models endpoint directly."""
    import json
    import re
    import urllib.request
    url = re.sub(r"/(chat/completions|messages)$", "/models", endpoint)
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {api_key}",
        "User-Agent": "Mozilla/5.0 chaLM-jevllm"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8", "ignore"))
    return [item.get("id") for item in data.get("data", []) if item.get("id")]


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



STATUS_PAGES = {
    "DeepSeek": "https://status.deepseek.com",
    "OpenAI": "https://status.openai.com",
    "Anthropic": "https://status.anthropic.com",
    "Cerebras": "https://status.cerebras.ai",
    "Groq": "https://status.groq.com",
    "xAI": "https://status.x.ai",
}


def ping_world(host, nodes=10):
    """Ping from 10 worldwide nodes via check-host.net."""
    import json
    import time
    import urllib.parse
    import urllib.request
    url = ("https://check-host.net/check-ping?host="
           + urllib.parse.quote(host) + f"&max_nodes={nodes}")
    req = urllib.request.Request(
        url, headers={"Accept": "application/json",
                      "User-Agent": "Mozilla/5.0 (chaLM jevllm)"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        started = json.loads(resp.read().decode())
    request_id = started.get("request_id")
    node_info = started.get("nodes", {})
    if not request_id:
        return ["ping: could not start"]
    time.sleep(4)
    req = urllib.request.Request(
        f"https://check-host.net/check-result/{request_id}",
        headers={"Accept": "application/json",
                 "User-Agent": "Mozilla/5.0 (chaLM jevllm)"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        result = json.loads(resp.read().decode())
    lines = []
    for node, info in node_info.items():
        place = f"{info[1]}/{info[2]}" if len(info) > 2 else node
        pings = (result.get(node) or [None])[0]
        if pings:
            times = [round(p[1] * 1000) for p in pings if p and p[0] == "OK"]
            lines.append(f"- ping {place}: "
                         + (f"{min(times)}ms" if times else "no reply"))
        else:
            lines.append(f"- ping {place}: pending/no reply")
    return lines


def diagnose(endpoint, provider, error_text=""):
    """API stopped? Billing, server down, hosting, X/web search, ping."""
    import urllib.parse
    import urllib.request
    lines = [f"[jevllm diagnose] provider={provider} endpoint={endpoint}"]
    err = error_text.lower()
    if any(w in err for w in ("402", "insufficient", "balance", "billing",
                              "quota", "payment")):
        lines.append("- likely billing shortage: top up / check balance")
    if any(w in err for w in ("401", "unauthorized", "invalid api key")):
        lines.append("- likely key problem: /key set again")
    if any(w in err for w in ("429", "rate limit")):
        lines.append("- likely rate limit: wait, or check quota/billing")
    if any(w in err for w in ("500", "502", "503", "504", "timeout")):
        lines.append("- likely server side: check status page + ping")
    status_url = STATUS_PAGES.get(provider)
    if status_url:
        try:
            req = urllib.request.Request(
                status_url, method="HEAD",
                headers={"User-Agent": "Mozilla/5.0 (chaLM jevllm)"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                lines.append(f"- hosting status {status_url}: HTTP {resp.status}")
        except Exception as e:
            lines.append(f"- hosting status {status_url}: {e}")
    host = urllib.parse.urlparse(endpoint).hostname or ""
    try:
        lines += ping_world(host, nodes=10)
    except Exception as e:
        lines.append(f"- ping world failed: {e}")
    queries = [f"{provider} api down status"]
    if error_text:
        queries.append(error_text[:120])
    queries.append(f"site:x.com {provider} api down")
    for q in queries:
        try:
            found = web_search(q, limit=3)
            lines.append(f"- web search: {q}")
            lines += ["  " + x for x in found] or ["  (no results)"]
        except Exception as e:
            lines.append(f"- web search failed ({q}): {e}")
    return lines


def selftest():
    assert mask_key("sk-abc123def456") == "sk-xxx000xxx000"
    assert mask_key("csk-xyz987") == "csk-xxx000"
    assert api_format("https://api.deepseek.com/chat/completions") == "deepseek"
    assert api_format("https://api.openai.com/v1/chat/completions") == "openai"
    assert classify("/format")[0] == "format"
    assert classify("/docs")[0] == "docs"
    assert classify("api key mask")[0] == "apikey"
    assert classify("今日は良い天気ですね")[0] == "chat"
    assert classify("/diagnose")[0] == "diagnose"
    print("jevllm selftest PASS")


if __name__ == "__main__":
    selftest()
