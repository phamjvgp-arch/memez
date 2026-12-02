"""Sends messages to your private Telegram bot. The token is read from the environment and never printed."""
import json
import urllib.error
import urllib.parse
import urllib.request

LIMIT = 3900  # Telegram's hard limit is 4096 characters per message


class TelegramError(Exception):
    pass


def _call(token, method, params):
    data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", data=data)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:200]
        raise TelegramError(f"Telegram {method} failed: HTTP {e.code} {body}") from None
    except Exception as e:
        raise TelegramError(f"Telegram {method} failed: {type(e).__name__}") from None


def pack(sections, limit=LIMIT):
    """Join sections into as few messages as possible without splitting a section."""
    msgs, cur = [], ""
    for sec in sections:
        if not sec:
            continue
        while len(sec) > limit:                      # a single oversized section: cut on a line break
            cut = sec.rfind("\n", 0, limit)
            cut = cut if cut > 0 else limit
            if cur:
                msgs.append(cur)
                cur = ""
            msgs.append(sec[:cut])
            sec = sec[cut:].lstrip("\n")
        if cur and len(cur) + 2 + len(sec) > limit:
            msgs.append(cur)
            cur = sec
        else:
            cur = f"{cur}\n\n{sec}" if cur else sec
    if cur:
        msgs.append(cur)
    return msgs


def send(token, chat_id, sections, silent=False):
    """silent=True delivers without a sound or buzz (used for 'nothing worth your money' notes)."""
    for text in pack(sections):
        _call(token, "sendMessage", {"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                                     "disable_web_page_preview": "true", "disable_notification": "true" if silent else "false"})


def setup_reply(token):
    """Reply to everyone who messaged the bot in the last day with their chat ID. Returns how many chats."""
    res = _call(token, "getUpdates", {"timeout": 0})
    chats = {}
    for u in res.get("result", []):
        chat = ((u.get("message") or {}).get("chat")) or {}
        if chat.get("id") is not None and chat.get("type") == "private":
            chats[chat["id"]] = chat.get("first_name") or ""
    for cid in chats:
        _call(token, "sendMessage", {"chat_id": cid, "parse_mode": "HTML", "text": (
            f"Your chat ID is <code>{cid}</code>\n\nAdd it in GitHub as a repository secret named "
            "<code>TELEGRAM_CHAT_ID</code>, then run the workflow again with mode <b>test</b>.")})
    return len(chats)
