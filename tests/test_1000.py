#!/usr/bin/env python3
"""1000-pattern test: jevllm classify/mask/format + chaLM estimate/split."""
import itertools
import os
import random
import string
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import chalm
import jevllm

random.seed(20261228)
cases = []  # (name, got, want)

# 1. mask_key: 200 patterns
prefixes = ["sk-", "csk-", "sk-ant-", "sk-proj-", "xai-", "gsk_", ""]
for i in range(200):
    prefix = prefixes[i % len(prefixes)]
    body = "".join(random.choice(string.ascii_letters + string.digits + "-_")
                   for _ in range(random.randint(4, 40)))
    key = prefix + body
    masked = jevllm.mask_key(key)
    want = prefix + "".join(
        "0" if c.isdigit() else ("x" if c.isalpha() else c) for c in body)
    cases.append((f"mask {key[:12]}", masked, want))

# 2. api_format: 100 patterns
for i in range(100):
    host = f"api{i}.example.com"
    if i % 3 == 0:
        cases.append((f"format ds {i}",
                      jevllm.api_format(f"https://{host}/chat/completions"),
                      "deepseek"))
    elif i % 3 == 1:
        cases.append((f"format oa {i}",
                      jevllm.api_format(f"https://{host}/v1/chat/completions"),
                      "openai"))
    else:
        cases.append((f"format unk {i}",
                      jevllm.api_format(f"https://{host}/other"), "unknown"))

# 3. classify slash commands: 140 patterns
slash = [("/key", "apikey"), ("/apikey", "apikey"), ("/mask", "apikey"),
         ("/endpoint", "endpoint"), ("/model", "model"),
         ("/format", "format"), ("/docs", "docs"),
         ("/search", "websearch"), ("/web", "websearch"),
         ("/diagnose", "diagnose"), ("/ping", "diagnose"),
         ("/unknown", "chat"), ("/chat", "chat"), ("/help", "chat")]
for i in range(140):
    cmd, want = slash[i % len(slash)]
    arg = f" arg{i}" if i % 2 else ""
    cases.append((f"slash {cmd}{arg}",
                  jevllm.classify(cmd + arg)[0], want))

# 4. classify phrases: 210 patterns
phrases = [("api key", "apikey"), ("key mask", "apikey"),
           ("endpoint url", "endpoint"), ("host address", "endpoint"),
           ("model flash", "model"), ("models pro", "model"),
           ("openai format", "format"), ("deepseek compatible", "format"),
           ("docs guide", "docs"), ("read documentation", "docs"),
           ("search web", "websearch"), ("find lookup", "websearch"),
           ("api down", "diagnose"), ("billing error", "diagnose"),
           ("ping status", "diagnose"),
           ("今日は良い天気ですね", "chat"),
           ("tell me a story about ships", "chat"),
           ("散歩に行きたいな", "chat"),
           ("what is the meaning of life", "chat"),
           ("ありがとう、助かったよ", "chat"),
           ("write a poem about autumn leaves", "chat")]
for i in range(210):
    text, want = phrases[i % len(phrases)]
    cases.append((f"phrase {text} #{i}", jevllm.classify(text)[0], want))

# 5. estimate_provider prefixes: 150 patterns
estimates = [("csk-", "Cerebras"), ("sk-ant-", "Anthropic"),
             ("sk-proj-", "OpenAI"), ("xai-", "xAI"),
             ("gsk_", "Groq"), ("sk-", "DeepSeek")]
for i in range(150):
    prefix, want = estimates[i % len(estimates)]
    body = "".join(random.choice(string.ascii_letters + string.digits)
                   for _ in range(16))
    est = chalm.estimate_provider(prefix + body, search=False)
    cases.append((f"estimate {prefix}#{i}", est["provider"], want))

# 6. key_signature shape: 100 patterns
for i in range(100):
    body = "".join(random.choice(string.ascii_letters + string.digits)
                   for _ in range(random.randint(4, 32)))
    sig = chalm.key_signature("sk-" + body)
    ok = sig.startswith("sk-") and all(c in "x0" for c in sig[3:]) \
        and len(sig) == 3 + len(body)
    cases.append((f"signature #{i}", ok, True))

# 7. process substitution split: 100 patterns
for i in range(100):
    sep = [" ", "　", "\n", "\t"][i % 4]
    cmd = f"echo{sep}たぬ{i}{sep}abc"
    parts = chalm.split_command(cmd)
    cases.append((f"split #{i}", parts, ["echo", f"たぬ{i}", "abc"]))

assert len(cases) == 1000, len(cases)
fails = [(n, g, w) for n, g, w in cases if g != w]
print(f"1000 patterns: pass={1000 - len(fails)} fail={len(fails)}")
for name, got, want in fails[:20]:
    print(f"FAIL {name}: got={got!r} want={want!r}")
sys.exit(1 if fails else 0)
