#!/usr/bin/env python3
"""jevllm: an ultra-light pole router attached to chaLM.

A small Siri-like resident with only a few English poles:
endpoint, model, api key, web search (librowser), help, chat.
It classifies an input by pole-token overlap; high confidence is
handled locally at zero API cost, low confidence escalates to the
main model. No weights file: the poles below are the whole model.
"""
import re

# intent -> pole tokens (few English poles, by design)
POLES = {
    "endpoint": {"endpoint", "url", "host", "api", "address"},
    "model": {"model", "models", "flash", "pro", "switch", "change"},
    "apikey": {"key", "apikey", "password", "token", "secret", "save",
               "clear", "status"},
    "websearch": {"search", "web", "google", "find", "look", "lookup",
                  "browse"},
    "help": {"help", "usage", "commands", "how"},
    "newchat": {"new", "chat", "fresh", "start"},
    "balance": {"balance", "cost", "price", "money", "spent"},
}
THRESHOLD = 0.34


def tokens(text):
    return set(re.findall(r"[a-z]+", text.lower()))


def classify(text):
    """Return (intent, confidence, arg). Slash commands are certain."""
    stripped = text.strip()
    if stripped.startswith("/"):
        parts = stripped[1:].split(None, 1)
        cmd = parts[0].lower() if parts else ""
        arg = parts[1] if len(parts) > 1 else ""
        alias = {"endpoint": "endpoint", "model": "model", "key": "apikey",
                 "apikey": "apikey", "search": "websearch",
                 "web": "websearch", "help": "help", "new": "newchat",
                 "balance": "balance"}
        if cmd in alias:
            return alias[cmd], 1.0, arg
        return "chat", 0.0, text
    toks = tokens(text)
    best, best_score = "chat", 0.0
    for intent, poles in POLES.items():
        hit = len(toks & poles)
        if not hit:
            continue
        score = hit / max(1, len(toks))
        # a single strong pole in a short command-like input counts
        if hit >= 2:
            score = max(score, 0.6)
        if score > best_score:
            best, best_score = intent, score
    if best_score < THRESHOLD:
        return "chat", best_score, text
    arg = text
    for word in ("search", "web", "find", "lookup", "browse", "look up"):
        if arg.lower().startswith(word + " "):
            arg = arg[len(word) + 1:]
            break
    return best, best_score, arg


def web_search(query, limit=5):
    """librowser-lite: DuckDuckGo HTML search, titles + snippets."""
    import html as html_mod
    import urllib.parse
    import urllib.request
    url = "https://lite.duckduckgo.com/lite/?q=" + urllib.parse.quote(query)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (chaLM jevllm librowser)"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        page = resp.read().decode("utf-8", "ignore")
    results = []
    for m in re.finditer(
            r"class=.result-link.[^>]*>(.*?)</a>.*?"
            r"class=.result-snippet.[^>]*>(.*?)</td>",
            page, re.S):
        title = html_mod.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip()
        snippet = html_mod.unescape(
            re.sub(r"<[^>]+>", "", m.group(2))).strip()
        if title:
            results.append(f"- {title}: {snippet[:160]}")
        if len(results) >= limit:
            break
    return results


def selftest():
    assert classify("/model deepseek-v4-pro") == \
        ("model", 1.0, "deepseek-v4-pro")
    assert classify("/search deepseek cache")[0] == "websearch"
    assert classify("change model")[0] == "model"
    assert classify("api key status")[0] == "apikey"
    assert classify("endpoint url")[0] == "endpoint"
    assert classify("今日は良い天気ですね、散歩したい")[0] == "chat"
    assert classify("tell me a long story about the sea and ships")[0] == "chat"
    print("jevllm selftest PASS")


if __name__ == "__main__":
    selftest()
