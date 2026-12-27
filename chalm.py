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


# ---------- DeepSeek ----------
def ask(chat, user_text):
    import urllib.request
    key = os.environ.get("CHALM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY")
    if not key:
        raise RuntimeError("set DEEPSEEK_API_KEY (or CHALM_API_KEY)")
    messages = [{"role": "system", "content": SYSTEM}]
    messages += chat.messages
    messages.append({"role": "user", "content": user_text})
    body = json.dumps({"model": MODEL, "messages": messages,
                       "max_tokens": 1024, "temperature": 0.2}).encode()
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
    expanded = expand_process_substitution(raw)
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
            if len(seq) > 8:
                break
            s = seq.decode("utf-8", "ignore")
            if s in KEY_SEQUENCES:
                return ("key", KEY_SEQUENCES[s])
        s = seq.decode("utf-8", "ignore")
        if s in KEY_SEQUENCES:
            return ("key", KEY_SEQUENCES[s])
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


def interactive():
    import termios
    import tty
    chats = load_chats()
    chat = chats[-1] if chats else new_chat(chats)
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    print(f"chaLM / {MODEL} / chat #{chat.number} {chat.title}")
    print("F1 help")
    buf = ""
    try:
        tty.setraw(fd)
        render_prompt(buf)
        while True:
            key = read_key(fd)
            if key == ("ctrl_c",) or key == ("eof",):
                sys.stdout.write("\r\n")
                break
            if key == ("esc",):
                sys.stdout.write(f"\r\n[chat #{chat.number} {chat.title}]\r\n")
                render_prompt(buf)
                continue
            if key[0] == "key" and key[1] == "F1":
                sys.stdout.write("\r\n" + PINK + HELP + RESET + "\r\n")
                read_key(fd)  # held-help approximation: next key hides
                render_prompt(buf)
                continue
            if key[0] == "key" and key[1] in (
                    "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10"):
                sys.stdout.write("\r\n")
                chat = select_chat(chats, chat)
                sys.stdout.write(f"[chat #{chat.number} {chat.title}へ入室]\r\n")
                buf = ""
                render_prompt(buf)
                continue
            if key == ("key", "F12"):
                chat = new_chat(chats)
                sys.stdout.write(f"\r\n[新しいチャット #{chat.number}]\r\n")
                buf = ""
                render_prompt(buf)
                continue
            if key == ("backspace",):
                buf = buf[:-1]
                render_prompt(buf)
                continue
            if key == ("enter",):
                raw = buf
                buf = ""
                sys.stdout.write("\r\n")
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
                    finally:
                        tty.setraw(fd)
                render_prompt(buf)
                continue
            if key[0] == "char":
                buf += key[1]
                render_prompt(buf)
    finally:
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
    print("selftest PASS")


def main():
    if "--selftest" in sys.argv:
        selftest()
    elif sys.stdin.isatty():
        interactive()
    else:
        line_mode()


if __name__ == "__main__":
    main()
