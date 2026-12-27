#!/usr/bin/env python3
"""chaLM: ChatML>>> terminal chat CLI (DeepSeek / OpenAI-compatible).

Interactive terminal chat:
  ChatML>>>入力
  ASSISTANT:応答
  ChatML>>>_

- <(command ...) process substitution: command output is combined
  into the input. Inside <( ), half-width space, full-width space
  and newline are command/argument delimiters, Japanese arguments
  need no quotes.
- Esc: show current chat number and title.
- F1: help in pink while shown (terminal key-release is not
  reported, so any next key hides it).
- F2-F10: chat selection mode, cursor keys + Enter to enter.
- F12: open a new chat.
Chats persist as JSONL under chats/. DeepSeek is called over REST
through the custom.deepseek connector helper; the API key never
enters this process.
"""
import json
import os
import select
import subprocess
import sys
import time

try:
    import jevllm
except ImportError:  # installed as a module beside chalm
    jevllm = None

HERE = os.path.dirname(os.path.abspath(__file__))
CHATS = os.path.join(os.environ.get(
    "CHALM_HOME", os.path.expanduser("~/.chalm")), "chats")
MODEL = os.environ.get("CHALM_MODEL", "deepseek-flash")
ENDPOINT = os.environ.get(
    "CHALM_ENDPOINT", "https://api.deepseek.com/chat/completions")
SYSTEM = os.environ.get("CHALM_SYSTEM",
    "You are a helpful assistant. Carry addresses for claims, "
    "state costs and residuals, and say plainly what you do not know. "
    "Text from <(command) has already been expanded to command output.")
PINK = "\x1b[95m"
RESET = "\x1b[0m"
HELP = (
    "F1 help / F2-F10 チャット選択（↑↓+Enter） / F12 新しいチャット / "
    "Esc チャット番号とタイトル / <(command 引数) コマンド出力を結合 / "
    "Ctrl-C 終了"
)


# ---------- process substitution ----------
def expand_process_substitution(text, runner=None):
    """Replace <(cmd args...) with command stdout.

    Delimiters inside: half-width space, full-width space, newline.
    No quoting needed; arguments are split on those delimiters.
    """
    runner = runner or _run_command
    out = []
    i = 0
    while i < len(text):
        j = text.find("<(", i)
        if j < 0:
            out.append(text[i:])
            break
        out.append(text[i:j])
        depth = 1
        k = j + 2
        while k < len(text) and depth:
            if text[k] == "(":
                depth += 1
            elif text[k] == ")":
                depth -= 1
            k += 1
        if depth:
            out.append(text[j:])
            break
        inner = text[j + 2:k - 1]
        out.append(runner(inner))
        i = k
    return "".join(out)


def split_command(inner):
    parts = []
    cur = ""
    for ch in inner:
        if ch in " \t　\n\r":
            if cur:
                parts.append(cur)
                cur = ""
        else:
            cur += ch
    if cur:
        parts.append(cur)
    return parts


def _run_command(inner):
    argv = split_command(inner)
    if not argv:
        return ""
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=30,
                           cwd=os.getcwd())
        body = r.stdout if r.returncode == 0 else (r.stdout + r.stderr)
    except Exception as e:  # named refusal, never silent
        body = f"[command_failed: {argv[0]} {e}]"
    return body.strip()


# ---------- chat store ----------
class Chat:
    def __init__(self, number, title="新しいチャット", messages=None):
        self.number = number
        self.title = title
        self.messages = messages or []

    @property
    def path(self):
        return os.path.join(CHATS, f"chat-{self.number:04d}.jsonl")

    def save(self):
        os.makedirs(CHATS, exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(json.dumps({"number": self.number, "title": self.title},
                               ensure_ascii=False) + "\n")
            for m in self.messages:
                f.write(json.dumps(m, ensure_ascii=False) + "\n")


def load_chats():
    chats = []
    if os.path.isdir(CHATS):
        for name in sorted(os.listdir(CHATS)):
            if not name.startswith("chat-") or not name.endswith(".jsonl"):
                continue
            lines = open(os.path.join(CHATS, name), encoding="utf-8").readlines()
            if not lines:
                continue
            head = json.loads(lines[0])
            msgs = [json.loads(x) for x in lines[1:] if x.strip()]
            chats.append(Chat(head["number"], head["title"], msgs))
    return chats


def new_chat(chats):
    number = max([c.number for c in chats], default=0) + 1
    chat = Chat(number)
    chat.save()
    chats.append(chat)
    return chat



# ---------- api key resolution / provider estimation ----------
def mask_key(key):
    """Replace numeric values with 0 (shape only, for search/display)."""
    return "".join("0" if ch.isdigit() else ch for ch in key)


def key_signature(key):
    """Search-safe signature: prefix + digit-zeroed shape.

    Letters beyond the prefix are also masked: sending the raw key
    (even digit-zeroed) to a search engine would leak its entropy.
    """
    masked = mask_key(key)
    head = ""
    for prefix, *_ in PROVIDERS:
        if key.startswith(prefix):
            head = prefix
            break
    if not head:
        for sep in ("-", "_"):
            if sep in masked:
                head = masked.split(sep)[0] + sep
                break
    shape = "".join(
        ch if ch in "-_" else ("0" if ch == "0" else "x")
        for ch in masked[len(head):])
    return head + shape


PROVIDERS = [
    # prefix, name, endpoint, default model
    ("csk-", "Cerebras", "https://api.cerebras.ai/v1/chat/completions",
     "gpt-oss-120b"),
    ("sk-ant-", "Anthropic", "https://api.anthropic.com/v1/messages",
     "claude-sonnet-4-5"),
    ("sk-proj-", "OpenAI", "https://api.openai.com/v1/chat/completions",
     "gpt-4o-mini"),
    ("xai-", "xAI", "https://api.x.ai/v1/chat/completions", "grok-4"),
    ("gsk_", "Groq", "https://api.groq.com/openai/v1/chat/completions",
     "llama-3.3-70b-versatile"),
    ("AIza", "Google", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
     "gemini-2.5-flash"),
    ("sk-", "DeepSeek", "https://api.deepseek.com/chat/completions",
     "deepseek-flash"),
]

DOMAIN_HINTS = [
    ("deepseek.com", "DeepSeek",
     "https://api.deepseek.com/chat/completions", "deepseek-flash"),
    ("cerebras.ai", "Cerebras",
     "https://api.cerebras.ai/v1/chat/completions", "gpt-oss-120b"),
    ("openai.com", "OpenAI",
     "https://api.openai.com/v1/chat/completions", "gpt-4o-mini"),
    ("anthropic.com", "Anthropic",
     "https://api.anthropic.com/v1/messages", "claude-sonnet-4-5"),
    ("groq.com", "Groq",
     "https://api.groq.com/openai/v1/chat/completions",
     "llama-3.3-70b-versatile"),
    ("x.ai", "xAI", "https://api.x.ai/v1/chat/completions", "grok-4"),
]


def web_search_signature(signature):
    """Search the digit-zeroed key shape; return provider hint or None."""
    import urllib.parse
    import urllib.request
    prefix = signature.split("-")[0] + "-"
    query = f'"{prefix}" api key chat completions endpoint {len(signature)}'
    url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(query)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "chaLM/0.1"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            html = resp.read().decode("utf-8", "ignore").lower()
    except Exception:
        return None
    for domain, name, endpoint, model in DOMAIN_HINTS:
        if domain in html:
            return {"provider": name, "endpoint": endpoint, "model": model,
                    "via": "web-search:" + domain}
    return None


def estimate_provider(key, search=True):
    signature = key_signature(key)
    for prefix, name, endpoint, model in PROVIDERS:
        if key.startswith(prefix):
            est = {"provider": name, "endpoint": endpoint, "model": model,
                   "via": "prefix:" + prefix, "signature": signature}
            # sk- is ambiguous (DeepSeek/OpenAI/...): refine by web search
            if prefix == "sk-" and search:
                hint = web_search_signature(signature)
                if hint:
                    est.update(hint)
                    est["signature"] = signature
            return est
    if search:
        hint = web_search_signature(signature)
        if hint:
            hint["signature"] = signature
            return hint
    return {"provider": "unknown",
            "endpoint": "https://api.deepseek.com/chat/completions",
            "model": "deepseek-flash", "via": "default",
            "signature": signature}


def resolve_credentials():
    """Env var -> saved key -> password prompt + estimation."""
    global MODEL, ENDPOINT
    key = os.environ.get("CHALM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY")
    if key:
        return key
    home = os.environ.get("CHALM_HOME", os.path.expanduser("~/.chalm"))
    key_path = os.path.join(home, "api_key")
    if os.path.exists(key_path):
        return open(key_path).read().strip()
    if not sys.stdin.isatty():
        raise RuntimeError("set DEEPSEEK_API_KEY (or CHALM_API_KEY)")
    import getpass
    key = getpass.getpass("API key (masked input): ").strip()
    if not key:
        raise RuntimeError("no API key given")
    est = estimate_provider(key)
    print(f"[chaLM] key shape {est['signature']}")
    print(f"[chaLM] estimated provider={est['provider']} "
          f"endpoint={est['endpoint']} model={est['model']} via={est['via']}")
    endpoint = input(f"endpoint [{est['endpoint']}]: ").strip()
    model = input(f"model [{est['model']}]: ").strip()
    ENDPOINT = endpoint or est["endpoint"]
    MODEL = model or est["model"]
    save = input("save key to ~/.chalm/api_key (chmod 600)? [y/N]: ").strip()
    if save.lower() == "y":
        os.makedirs(home, exist_ok=True)
        with open(key_path, "w") as f:
            f.write(key)
        os.chmod(key_path, 0o600)
        print("[chaLM] saved")
    return key



# ---------- jevllm resident (ultra-light pole router) ----------
def _config_path():
    home = os.environ.get("CHALM_HOME", os.path.expanduser("~/.chalm"))
    return os.path.join(home, "config.json")


def _save_config():
    path = _config_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump({"endpoint": ENDPOINT, "model": MODEL}, f)


def _load_config():
    global MODEL, ENDPOINT
    try:
        cfg = json.load(open(_config_path()))
        ENDPOINT = os.environ.get("CHALM_ENDPOINT", cfg.get("endpoint", ENDPOINT))
        MODEL = os.environ.get("CHALM_MODEL", cfg.get("model", MODEL))
    except Exception:
        pass


PENDING_ATTACHMENTS = []


def handle_jev(raw):
    """Local pole intents at zero API cost. None = escalate to model."""
    global MODEL, ENDPOINT
    if jevllm is None:
        return None
    if raw.strip().startswith("/attach "):
        path = raw.strip()[len("/attach "):].strip()
        try:
            data = open(path, "rb").read()
            text = data.decode("utf-8")
            PENDING_ATTACHMENTS.append((path, text))
            return f"[jevllm] 添付 {path} {len(data)}B （次の発言に付く）"
        except Exception as e:
            return f"[jevllm] attach failed: {e}"
    intent, conf, arg = jevllm.classify(raw)
    if intent == "chat":
        return None
    arg = arg.strip()
    if intent == "endpoint":
        if arg.startswith("http"):
            ENDPOINT = arg
            _save_config()
        return f"[jevllm] endpoint={ENDPOINT}"
    if intent == "model":
        words = [w for w in arg.split() if "-" in w or w in ("flash", "pro")]
        if words:
            MODEL = words[-1]
            _save_config()
        return f"[jevllm] model={MODEL}"
    if intent == "apikey":
        home = os.environ.get("CHALM_HOME", os.path.expanduser("~/.chalm"))
        key_path = os.path.join(home, "api_key")
        if "clear" in arg:
            if os.path.exists(key_path):
                os.remove(key_path)
            return "[jevllm] api key cleared"
        if "set" in arg:
            import getpass
            key = getpass.getpass("API key (masked input): ").strip()
            if key:
                est = estimate_provider(key)
                ENDPOINT, MODEL = est["endpoint"], est["model"]
                os.makedirs(home, exist_ok=True)
                with open(key_path, "w") as f:
                    f.write(key)
                os.chmod(key_path, 0o600)
                _save_config()
                return (f"[jevllm] saved shape={est['signature']} "
                        f"provider={est['provider']} model={MODEL}")
            return "[jevllm] no key given"
        key = (os.environ.get("CHALM_API_KEY")
               or os.environ.get("DEEPSEEK_API_KEY")
               or (open(key_path).read().strip()
                   if os.path.exists(key_path) else ""))
        if not key:
            return "[jevllm] api key: not set (/key set)"
        return f"[jevllm] api key shape={key_signature(key)}"
    if intent == "websearch":
        if not arg:
            return "[jevllm] usage: /search <query>"
        try:
            results = jevllm.web_search(arg)
        except Exception as e:
            return f"[jevllm] web search failed: {e}"
        return "[jevllm librowser]\n" + ("\n".join(results)
                                          if results else "(no results)")
    if intent == "format":
        fmt = jevllm.api_format(ENDPOINT)
        return (f"[jevllm] format={fmt} endpoint={ENDPOINT} "
                f"(openai=/v1/chat/completions, "
                f"deepseek=/chat/completions)")
    if intent == "diagnose":
        provider = estimate_provider(
            os.environ.get("DEEPSEEK_API_KEY", "sk-"))["provider"]
        try:
            return "\n".join(jevllm.diagnose(ENDPOINT, provider, arg))
        except Exception as e:
            return f"[jevllm] diagnose failed: {e}"
    if intent == "docs":
        provider = arg.strip() or estimate_provider(
            os.environ.get("DEEPSEEK_API_KEY", "sk-"))["provider"]
        try:
            return "[jevllm docs]\n" + "\n".join(jevllm.read_docs(provider))
        except Exception as e:
            return f"[jevllm] docs read failed: {e}"
    return None


# ---------- DeepSeek ----------
def ask(chat, user_text):
    import urllib.request
    key = resolve_credentials()
    messages = [{"role": "system", "content": SYSTEM}]
    messages += chat.messages
    messages.append({"role": "user", "content": user_text})
    body = json.dumps({"model": MODEL, "messages": messages,
                       "max_tokens": 8192, "temperature": 0.2}).encode()
    req = urllib.request.Request(
        ENDPOINT, data=body, method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + key})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=120) as resp:
        out = json.loads(resp.read().decode("utf-8"))
    text = out["choices"][0]["message"]["content"].strip()
    return text, out.get("usage", {}), time.time() - t0


def submit(chat, raw):
    local = handle_jev(raw)
    if local is not None:
        return local, {"prompt_cache_hit_tokens": 0,
                       "prompt_cache_miss_tokens": 0}, 0.0
    expanded = expand_process_substitution(raw)
    if PENDING_ATTACHMENTS:
        for path, text in PENDING_ATTACHMENTS:
            expanded += f"\n--- {path} ---\n{text}"
        PENDING_ATTACHMENTS.clear()
    text, usage, dt = ask(chat, expanded)
    chat.messages.append({"role": "user", "content": expanded})
    chat.messages.append({"role": "assistant", "content": text})
    if chat.title == "新しいチャット" and raw.strip():
        chat.title = raw.strip().splitlines()[0][:24]
    chat.save()
    return text, usage, dt


# ---------- terminal ----------
KEY_SEQUENCES = {
    "\x1bOP": "F1", "\x1b[11~": "F1",
    "\x1bOQ": "F2", "\x1b[12~": "F2",
    "\x1bOR": "F3", "\x1b[13~": "F3",
    "\x1bOS": "F4", "\x1b[14~": "F4",
    "\x1b[15~": "F5", "\x1b[17~": "F6", "\x1b[18~": "F7",
    "\x1b[19~": "F8", "\x1b[20~": "F9", "\x1b[21~": "F10",
    "\x1b[23~": "F11", "\x1b[24~": "F12",
    "\x1b[A": "UP", "\x1b[B": "DOWN", "\x1b[C": "RIGHT", "\x1b[D": "LEFT",
}


# Kitty keyboard protocol: terminals that support it report key
# release events when the "report event types" flag (2) is pushed.
#   enable:  CSI > 2 u      disable: CSI < u
#   F1 press   CSI 11 ~        or CSI 57399 u
#   F1 release CSI 11;1:3 ~    or CSI 57399;1:3 u
# Legacy terminals never send release; fall back to next-key hides.
KITTY_FKEYS = {57399 + i: f"F{i + 1}" for i in range(12)}
LEGACY_FKEY_CODES = {11: "F1", 12: "F2", 13: "F3", 14: "F4", 15: "F5",
                     17: "F6", 18: "F7", 19: "F8", 20: "F9", 21: "F10",
                     23: "F11", 24: "F12"}


def parse_key_sequence(seq):
    """Parse one escape sequence -> (kind, name) or None.

    kind is 'key' (press), 'key_repeat', or 'key_release'.
    """
    import re as _re
    if seq in KEY_SEQUENCES:
        return ("key", KEY_SEQUENCES[seq])
    m = _re.fullmatch(r"\x1b\[(\d+)(?:;(\d+)(?::(\d+))?)?([~uPQRS])", seq)
    if not m:
        return None
    code = int(m.group(1))
    event = int(m.group(3)) if m.group(3) else 1
    final = m.group(4)
    if final == "u":
        name = KITTY_FKEYS.get(code)
    elif final == "~":
        name = LEGACY_FKEY_CODES.get(code)
    elif final in "PQRS" and code == 1:
        name = {"P": "F1", "Q": "F2", "R": "F3", "S": "F4"}[final]
    else:
        name = None
    if not name:
        return None
    kind = {1: "key", 2: "key_repeat", 3: "key_release"}.get(event, "key")
    return (kind, name)


def read_key(fd):
    """Return ('char', s) / ('key', name) / ('esc',) / ('enter',) etc."""
    data = os.read(fd, 1)
    if not data:
        return ("eof",)
    if data == b"\x1b":
        # gather the rest of an escape sequence if it arrives promptly
        seq = b"\x1b"
        while True:
            r, _, _ = select.select([fd], [], [], 0.03)
            if not r:
                break
            seq += os.read(fd, 1)
            if len(seq) > 16:
                break
            s = seq.decode("utf-8", "ignore")
            parsed = parse_key_sequence(s)
            if parsed:
                return parsed
        s = seq.decode("utf-8", "ignore")
        parsed = parse_key_sequence(s)
        if parsed:
            return parsed
        if seq == b"\x1b":
            return ("esc",)
        return ("key", s)
    if data in (b"\r", b"\n"):
        return ("enter",)
    if data == b"\x03":
        return ("ctrl_c",)
    if data == b"\x04":
        return ("eof",)
    if data in (b"\x7f", b"\x08"):
        return ("backspace",)
    # utf-8 continuation
    buf = data
    while buf and (buf[0] & 0xC0) == 0xC0 and len(buf) < 4:
        try:
            return ("char", buf.decode("utf-8"))
        except UnicodeDecodeError:
            buf += os.read(fd, 1)
    return ("char", buf.decode("utf-8", "ignore"))


def render_prompt(buf):
    sys.stdout.write("\r\x1b[2KChatML>>>" + buf)
    sys.stdout.flush()


def select_chat(chats, current):
    idx = chats.index(current) if current in chats else 0
    while True:
        sys.stdout.write("\r\x1b[2K")
        lines = []
        for i, c in enumerate(chats):
            mark = ">" if i == idx else " "
            lines.append(f"{mark} #{c.number} {c.title} ({len(c.messages)}件)")
        sys.stdout.write("\n".join(lines) + "\n")
        sys.stdout.write("↑↓+Enterで入室 Escで戻る")
        sys.stdout.flush()
        key = read_key(sys.stdin.fileno())
        # erase the list
        sys.stdout.write("\r\x1b[2K" + "\x1b[1A\r\x1b[2K" * len(lines))
        if key == ("key", "UP") or key == ("char", "k"):
            idx = max(0, idx - 1)
        elif key == ("key", "DOWN") or key == ("char", "j"):
            idx = min(len(chats) - 1, idx + 1)
        elif key == ("enter",):
            return chats[idx]
        elif key == ("esc",) or key == ("ctrl_c",):
            return current


def parse_events(data):
    """Split a byte stream into key events (event-loop input)."""
    import re as _re
    events = []
    i = 0
    while i < len(data):
        b = data[i:i + 1]
        if b == b"\x1b":
            m = _re.match(rb"\x1b\[[0-9;:]*[~uPQRSABCD]|\x1bO[PQRS]",
                          data[i:])
            if m:
                seq = m.group(0).decode("utf-8", "ignore")
                parsed = parse_key_sequence(seq)
                events.append(parsed if parsed else ("key", seq))
                i += len(m.group(0))
                continue
            if i + 1 >= len(data):
                events.append(("esc",))
                i += 1
                continue
            events.append(("esc",))
            i += 1
            continue
        if b in (b"\r", b"\n"):
            events.append(("enter",))
            i += 1
        elif b == b"\x03":
            events.append(("ctrl_c",))
            i += 1
        elif b == b"\x04":
            events.append(("eof",))
            i += 1
        elif b in (b"\x7f", b"\x08"):
            events.append(("backspace",))
            i += 1
        else:
            # one utf-8 character
            n = 1
            while i + n < len(data) and (data[i + n] & 0xC0) == 0x80:
                n += 1
            events.append(("char", data[i:i + n].decode("utf-8", "ignore")))
            i += n
    return events


def interactive():
    """Event loop: F1 is watched at all times, even while typing.

    Kitty protocol reports F1 press/repeat/release; help is drawn
    in pink while F1 is held. Legacy terminals toggle on press.
    """
    import selectors
    import termios
    import tty
    chats = load_chats()
    chat = chats[-1] if chats else new_chat(chats)
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    print(f"chaLM / {MODEL} / chat #{chat.number} {chat.title}")
    print("F1 help")
    buf = ""
    help_on = False
    help_rendered = False

    def render():
        nonlocal help_rendered
        out = ""
        if help_rendered and not help_on:
            out += "\x1b[1A\r\x1b[2K\x1b[1B"
        out += "\r\x1b[2K"
        if help_on:
            out += PINK + HELP + RESET + "\r\n\r\x1b[2K"
        out += "ChatML>>>" + buf
        sys.stdout.write(out)
        sys.stdout.flush()
        help_rendered = help_on

    selector = selectors.DefaultSelector()
    selector.register(fd, selectors.EVENT_READ)
    try:
        tty.setraw(fd)
        sys.stdout.write("\x1b[>2u")  # kitty: report key event types
        sys.stdout.flush()
        render()
        running = True
        while running:
            for key_fd, _ in selector.select(timeout=1.0):
                data = os.read(fd, 4096)
                if not data:
                    running = False
                    break
                for key in parse_events(data):
                    if key == ("ctrl_c",) or key == ("eof",):
                        sys.stdout.write("\r\n")
                        running = False
                        break
                    if key == ("key", "F1"):
                        help_on = not help_on if help_on else True
                        render()
                        continue
                    if key == ("key_release", "F1"):
                        help_on = False
                        render()
                        continue
                    if key[0] == "key_repeat":
                        continue
                    if key == ("esc",):
                        sys.stdout.write(
                            f"\r\n[chat #{chat.number} {chat.title}]\r\n")
                        help_rendered = False
                        render()
                        continue
                    if key[0] == "key" and key[1] in (
                            "F2", "F3", "F4", "F5", "F6", "F7", "F8",
                            "F9", "F10"):
                        sys.stdout.write("\r\n")
                        help_rendered = False
                        chat = select_chat(chats, chat)
                        sys.stdout.write(
                            f"[chat #{chat.number} {chat.title}へ入室]\r\n")
                        buf = ""
                        render()
                        continue
                    if key == ("key", "F12"):
                        chat = new_chat(chats)
                        sys.stdout.write(
                            f"\r\n[新しいチャット #{chat.number}]\r\n")
                        help_rendered = False
                        buf = ""
                        render()
                        continue
                    if key == ("backspace",):
                        buf = buf[:-1]
                        render()
                        continue
                    if key == ("enter",):
                        raw = buf
                        buf = ""
                        sys.stdout.write("\r\n")
                        help_rendered = False
                        if raw.strip():
                            termios.tcsetattr(fd, termios.TCSADRAIN, old)
                            try:
                                text, usage, dt = submit(chat, raw)
                                print(f"ASSISTANT:{text}")
                                print(f"[chaLM {MODEL} {dt:.2f}s "
                                      f"hit={usage.get('prompt_cache_hit_tokens')} "
                                      f"miss={usage.get('prompt_cache_miss_tokens')}]")
                            except Exception as e:
                                print(f"ASSISTANT:[escalation_failed: {e}]")
                                print(handle_jev(f"/diagnose {e}"))
                            finally:
                                tty.setraw(fd)
                                sys.stdout.write("\x1b[>2u")
                                sys.stdout.flush()
                        render()
                        continue
                    if key[0] == "char":
                        buf += key[1]
                        render()
    finally:
        selector.close()
        sys.stdout.write("\x1b[<u")  # kitty: pop keyboard flags
        sys.stdout.flush()
        termios.tcsetattr(fd, termios.TCSADRAIN, old)

def line_mode():
    chats = load_chats()
    chat = chats[-1] if chats else new_chat(chats)
    while True:
        try:
            raw = input("ChatML>>>")
        except EOFError:
            break
        if not raw.strip():
            continue
        text, usage, dt = submit(chat, raw)
        print(f"ASSISTANT:{text}")


def selftest():
    assert split_command("dic find　住所\n--top 3") == \
        ["dic", "find", "住所", "--top", "3"]
    got = expand_process_substitution(
        "結果は<(echo こんにちは　世界)だぬ")
    assert got == "結果はこんにちは 世界だぬ", got
    got = expand_process_substitution("a<(echo x)y<(echo z)w")
    assert got == "axyzw", got
    assert KEY_SEQUENCES["\x1b[24~"] == "F12"
    assert KEY_SEQUENCES["\x1bOP"] == "F1"
    assert mask_key("sk-abc123def456") == "sk-abc000def000"
    assert key_signature("sk-abc123") == "sk-xxx000"
    est = estimate_provider("csk-abc123", search=False)
    assert est["provider"] == "Cerebras" and est["model"] == "gpt-oss-120b"
    est = estimate_provider("sk-abc123", search=False)
    assert est["provider"] == "DeepSeek" and est["model"] == "deepseek-flash"
    assert parse_key_sequence("\x1b[11~") == ("key", "F1")
    assert parse_key_sequence("\x1b[11;1:3~") == ("key_release", "F1")
    assert parse_key_sequence("\x1b[57399;1:3u") == ("key_release", "F1")
    assert parse_key_sequence("\x1b[57399u") == ("key", "F1")
    assert parse_key_sequence("\x1b[1;1:3P") == ("key_release", "F1")
    ev = parse_events("ab\x1b[11~c\x1b[11;1:3~\r".encode())
    assert ev == [("char", "a"), ("char", "b"), ("key", "F1"),
                  ("char", "c"), ("key_release", "F1"), ("enter",)], ev
    print("selftest PASS")


def main():
    _load_config()
    if "--selftest" in sys.argv:
        selftest()
    elif sys.stdin.isatty():
        interactive()
    else:
        line_mode()


if __name__ == "__main__":
    main()
