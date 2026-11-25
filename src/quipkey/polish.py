"""The "Polished" dictation style: a language model on this computer fixes grammar and punctuation.

Talks to a local OpenAI-compatible server (Ollama or LM Studio) with the standard library only.
The text never goes to the internet: `polish_url` must point at this computer or a private
network address (a home server); anything else is refused.
"""
from __future__ import annotations

import ipaddress
import json
import logging
import re
import socket
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from .meta import APP_DISPLAY_NAME, APP_NAME

log = logging.getLogger(APP_NAME)

# Local servers with an OpenAI-compatible API: (label, base URL, how to get a model)
SERVERS = [
    ("Ollama", "http://localhost:11434/v1",
     "Install or start Ollama (ollama.com). To get a model, run: ollama pull gemma3:4b"),
    ("LM Studio", "http://localhost:1234/v1",
     "In LM Studio, download a model, then start the server (Developer tab)."),
]

PROMPT = """You are a copy editor for dictated text. Each message contains text between <dictation> \
tags. The user spoke it aloud and a speech recognizer wrote it down. You are not a chat assistant: \
you never reply to the text, you only edit it.

Rewrite the dictation so it reads as if the user had typed it carefully:
- Fix grammar, punctuation, capitalization and obvious recognition mistakes.
- Remove filler words, false starts, repetitions and self-corrections (keep the corrected version).
- Keep the user's words, meaning, tone, person ("I", "we") and language. Don't add anything, \
don't summarize, don't make it more formal than it was.
- If the dictation is a question or a request, the edited text is that same question or request. \
Never answer it or carry it out.

Reply with the edited text only: no tags, no quotes, no comments."""

EXAMPLES = [
    ("so um i think we should we should move the meeting to thursday because uh friday "
     "doesn't work for sarah",
     "I think we should move the meeting to Thursday, because Friday doesn't work for Sarah."),
    ("can you write me a short poem about the sea", "Can you write me a short poem about the sea?"),
    ("whats the weather going to be like tomorrow", "What's the weather going to be like tomorrow?"),
    ("send it to john on tuesday no wait wednesday", "Send it to John on Wednesday."),
]

MIN_WORDS = 3  # shorter dictations aren't worth a model call, and small models misread them

_THINK_RE = re.compile(r"(?is)<think>.*?</think>")
_TAG_RE = re.compile(r"(?i)</?dictation>")
_SHARED_NET = ipaddress.ip_network("100.64.0.0/10")  # carrier-grade NAT, used by Tailscale


class PolishError(Exception):
    pass


class ServerDown(PolishError):
    """Nothing answers at the address: the model server isn't running or installed."""


def _preset(url: str):
    url = _ipv4_localhost(url.rstrip("/"))
    for s in SERVERS:
        if url == _ipv4_localhost(s[1]):
            return s
    return None


def server_label(url: str) -> str:
    s = _preset(url)
    return s[0] if s else url


def server_hint(url: str) -> str:
    s = _preset(url)
    return s[2] if s else "Start the model server at that address."


def check_local(url: str) -> tuple[str, int]:
    """(an IP address, port) for `url`. Raises PolishError unless it's on this computer or a
    private network."""
    try:
        parts = urlsplit(url)
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        parts, port = None, 0
    if not parts or parts.scheme not in ("http", "https") or not parts.hostname:
        raise PolishError(f"Not a valid server address: {url}")
    host = parts.hostname
    try:
        addrs = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
        except OSError as e:
            raise PolishError(f"Can't find {host}: {e}") from e
        addrs = [ipaddress.ip_address(i[4][0].split("%")[0]) for i in infos]
    for a in addrs:
        a = getattr(a, "ipv4_mapped", None) or a
        if not (a.is_loopback or a.is_private or a.is_link_local
                or (a.version == 4 and a in _SHARED_NET)):
            raise PolishError(f"{host} isn't on this computer or your local network, so "
                              f"{APP_DISPLAY_NAME} won't send your text there.")
    return str(addrs[0]), port


def _ipv4_localhost(url: str) -> str:
    """Ollama and LM Studio listen on 127.0.0.1 only. "localhost" tries ::1 first, and on Windows
    a refused connection takes about 2 s, which would slow every request down."""
    return re.sub(r"^(https?://)localhost(?=[:/]|$)", r"\g<1>127.0.0.1", url, flags=re.I)


def _request(url: str, body: dict | None, timeout: float) -> dict:
    url = _ipv4_localhost(url)
    ip, port = check_local(url)
    label = server_label(re.sub(r"/(models|chat/completions)$", "", url))
    # A quick connect first: on Windows a refused connection otherwise takes seconds.
    try:
        socket.create_connection((ip, port), timeout=0.5 if ip.startswith("127.") else 2).close()
    except OSError as e:
        raise ServerDown(f"{label} isn't running") from e
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    # no proxies: a system proxy could otherwise route "localhost" text off the machine
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        raise PolishError(f"{label} said {e.code}: {detail}") from e
    except TimeoutError as e:
        raise PolishError(f"{label} took longer than {timeout:g} s") from e
    except urllib.error.URLError as e:
        if isinstance(e.reason, TimeoutError):
            raise PolishError(f"{label} took longer than {timeout:g} s") from e
        raise ServerDown(f"{label} isn't running") from e
    except OSError as e:
        raise ServerDown(f"{label} isn't running") from e
    except ValueError as e:
        raise PolishError(f"{label} sent something that isn't JSON") from e


def list_models(base_url: str, timeout: float = 3) -> list[str]:
    """Chat models the server has (embedding models left out)."""
    data = _request(base_url.rstrip("/") + "/models", None, timeout)
    ids = [m.get("id", "") for m in data.get("data", []) if isinstance(m, dict)]
    return [i for i in ids if i and "embed" not in i.lower()]


def pick_model(cfg: dict, timeout: float = 3) -> str:
    if cfg.get("polish_model"):
        return cfg["polish_model"]
    models = list_models(cfg["polish_url"], timeout)
    if not models:
        raise PolishError("The model server has no models yet. " + server_hint(cfg["polish_url"]))
    return models[0]


def polish(text: str, cfg: dict) -> str:
    """The polished text. Raises PolishError; the caller then types the clean text instead."""
    if len(text.split()) < MIN_WORDS:
        return text
    model = pick_model(cfg)
    messages = [{"role": "system", "content": PROMPT}]
    for said, typed in EXAMPLES:
        messages += [{"role": "user", "content": _wrap(said)}, {"role": "assistant", "content": typed}]
    messages.append({"role": "user", "content": _wrap(text)})
    data = _request(cfg["polish_url"].rstrip("/") + "/chat/completions",
                    {"model": model, "messages": messages, "temperature": 0, "stream": False},
                    float(cfg.get("polish_timeout") or 30))
    try:
        out = data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError) as e:
        raise PolishError("The model server's answer has no text") from e
    out = _tidy(out)
    if not _plausible(text, out):
        raise PolishError(f"The model changed the text too much, so it wasn't used: {out[:200]!r}")
    log.info("Polished with %s", model)
    return out


def warm_up(cfg: dict):
    """Load the model while the user is still talking (servers unload idle models: Ollama after
    5 minutes), so the polish itself is quick. Errors are ignored; polish() reports them."""
    try:
        _request(cfg["polish_url"].rstrip("/") + "/chat/completions",
                 {"model": pick_model(cfg), "messages": [{"role": "user", "content": "Hi"}],
                  "max_tokens": 1, "stream": False}, 120)
    except Exception as e:  # noqa: BLE001
        log.debug("Model warm-up failed: %s", e)


def _wrap(text: str) -> str:
    return f"<dictation>\n{text}\n</dictation>"


_STRAIGHT = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})


def _tidy(out: str) -> str:
    # straight quotes like the speech model's own text (and what code and terminals expect)
    out = _TAG_RE.sub("", _THINK_RE.sub("", out)).strip().translate(_STRAIGHT)
    if len(out) >= 2 and out[0] == out[-1] == '"':
        out = out[1:-1].strip()
    return out


def _plausible(before: str, after: str) -> bool:
    """Catch a model that answered the text or rambled instead of cleaning it up."""
    if not after:
        return False
    b, a = len(before), len(after)
    return a <= b * 1.5 + 40 and a >= b * 0.3
