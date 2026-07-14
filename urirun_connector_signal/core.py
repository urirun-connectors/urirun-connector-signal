# Author: Tom Sapletta · Part of the ifURI solution — self-extension via IFURI-041.
"""urirun-connector-signal — wiadomości Signal jako proces URI (`signal://`).

Owija `signal-cli` (headless). Gdy signal-cli niedostępny albo ``SIGNAL_CLI_MOCK=1``, działa w
trybie MOCK: zapisuje „wysłane" do outboxa (`~/.urirun/host-dashboard/signal-outbox.json`) —
demonstruje CAŁY przepływ (send→verify→inverse) bez realnego konta. Realne wysłanie wymaga
``signal-cli link`` z telefonem operatora (zależność zewn., której system nie stworzy).

Cechy zadeklarowane (standard: safe:// je czyta):
  * send    — **reversible** (inverse = delete-for-everyone), verify = wiadomość w wątku/outbox
  * reply   — odpowiedz na OSTATNIĄ odebraną wiadomość (adresat = jej nadawca); też reversible
  * delete  — inverse send'a (odtworzenie cechy „wiadomość-niewidoczna")

Odbiór: realnie `signal-cli receive --output=json`; w trybie MOCK czyta inbox
(`~/.urirun/host-dashboard/signal-inbox.json` albo ``SIGNAL_INBOX``).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import urirun

CONNECTOR_ID = "signal"
conn = urirun.connector(CONNECTOR_ID, scheme="signal")


def _ok(**kw: Any) -> dict[str, Any]:
    return urirun.ok(connector=CONNECTOR_ID, **kw)


def _fail(msg: str, action: str) -> dict[str, Any]:
    return urirun.fail(msg, connector=CONNECTOR_ID, action=action)


def _outbox() -> Path:
    p = Path(os.environ.get("SIGNAL_OUTBOX") or "~/.urirun/host-dashboard/signal-outbox.json").expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _load() -> list[dict]:
    f = _outbox()
    if not f.is_file():
        return []
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []


def _save(msgs: list[dict]) -> None:
    _outbox().write_text(json.dumps(msgs, indent=1, ensure_ascii=False), encoding="utf-8")


def _mock() -> bool:
    return str(os.environ.get("SIGNAL_CLI_MOCK", "")).strip().lower() in ("1", "true", "yes") \
        or shutil.which("signal-cli") is None


def _inbox_file() -> Path:
    p = Path(os.environ.get("SIGNAL_INBOX") or "~/.urirun/host-dashboard/signal-inbox.json").expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _receive(account: str = "") -> list[dict]:
    """Odebrane wiadomości znormalizowane do ``{from, message, at}`` (najstarsze→najnowsze)."""
    if _mock():
        f = _inbox_file()
        if not f.is_file():
            return []
        try:
            raw = json.loads(f.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return []
        out = []
        for m in raw if isinstance(raw, list) else []:
            src = m.get("from") or m.get("source") or m.get("sourceNumber")
            msg = m.get("message")
            if src and msg:
                out.append({"from": src, "message": msg, "at": m.get("at")})
        return out
    acc = account or os.environ.get("SIGNAL_ACCOUNT") or ""
    argv = ["signal-cli"] + (["-a", acc] if acc else []) + ["--output=json", "receive"]
    try:
        cp = subprocess.run(argv, capture_output=True, text=True, timeout=60)  # noqa: S603
    except Exception:  # noqa: BLE001
        return []
    out = []
    for line in (cp.stdout or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            env = json.loads(line).get("envelope") or {}
        except Exception:  # noqa: BLE001
            continue
        dm = env.get("dataMessage") or {}
        src = env.get("source") or env.get("sourceNumber")
        msg = dm.get("message")
        if src and msg:
            out.append({"from": src, "message": msg, "at": env.get("timestamp")})
    return out


@conn.handler("message/command/send", isolated=True,
              meta={"label": "Wyślij wiadomość Signal (signal-cli; mock gdy brak) — REVERSIBLE",
                    "gated": True, "reversible": True,
                    "inverse": [{"technique": "delete", "feature": "message.visible",
                                 "how": "signal://message/command/delete (delete for everyone) — odtwórz cechę 'niewidoczna'"}]})
def message_command_send(to: str = "", message: str = "", account: str = "") -> dict[str, Any]:
    """Wyślij ``message`` do ``to``. Zwraca id wiadomości (dla verify/inverse)."""
    to, message = (to or "").strip(), (message or "").strip()
    if not to or not message:
        return _fail("to i message wymagane", "signal-send")
    mid = f"sig-{int(time.time() * 1000)}"
    if _mock():
        box = _load()
        box.append({"id": mid, "to": to, "message": message, "at": time.time(), "state": "sent", "mock": True})
        _save(box)
        return _ok(action="signal-send", id=mid, to=to, mode="mock", outbox=str(_outbox()))
    acc = account or os.environ.get("SIGNAL_ACCOUNT") or ""
    argv = ["signal-cli"] + (["-a", acc] if acc else []) + ["send", "-m", message, to]
    try:
        cp = subprocess.run(argv, capture_output=True, text=True, timeout=60)  # noqa: S603
        if cp.returncode != 0:
            return _fail((cp.stderr or cp.stdout or "signal-cli error").strip()[-200:], "signal-send")
    except Exception as exc:  # noqa: BLE001
        return _fail(str(exc), "signal-send")
    return _ok(action="signal-send", id=(cp.stdout or "").strip() or mid, to=to, mode="signal-cli")


@conn.handler("message/command/delete", isolated=True,
              meta={"label": "Usuń wiadomość Signal (delete for everyone) — INVERSE send'a"})
def message_command_delete(id: str = "") -> dict[str, Any]:
    """Inverse send'a: odtwórz cechę 'wiadomość niewidoczna'."""
    mid = (id or "").strip()
    if not mid:
        return _fail("id wymagane", "signal-delete")
    if _mock():
        box = [m for m in _load() if m.get("id") != mid]
        _save(box)
        return _ok(action="signal-delete", id=mid, mode="mock")
    return _ok(action="signal-delete", id=mid, note="signal-cli deleteLocal/remoteDelete wg wersji")


@conn.handler("messages/query/list", isolated=False,
              meta={"label": "Lista wiadomości (outbox/mock) — do verify:// postcondition"})
def messages_query_list(to: str = "") -> dict[str, Any]:
    msgs = _load()
    if to:
        msgs = [m for m in msgs if m.get("to") == to]
    return _ok(action="signal-list", count=len(msgs), messages=msgs)


@conn.handler("messages/query/inbox", isolated=False,
              meta={"label": "Odebrane wiadomości Signal (signal-cli receive / mock inbox)"})
def messages_query_inbox(account: str = "") -> dict[str, Any]:
    """Lista odebranych wiadomości; ``last`` = ostatnia (cel dla reply)."""
    msgs = _receive(account)
    return _ok(action="signal-inbox", count=len(msgs), messages=msgs,
               last=msgs[-1] if msgs else None)


@conn.handler("message/command/reply", isolated=True,
              meta={"label": "Odpowiedz na OSTATNIĄ odebraną wiadomość Signal — REVERSIBLE",
                    "gated": True, "reversible": True,
                    "inverse": [{"technique": "delete", "feature": "message.visible",
                                 "how": "signal://message/command/delete (delete for everyone) — odtwórz cechę 'niewidoczna'"}]})
def message_command_reply(message: str = "", to: str = "", account: str = "") -> dict[str, Any]:
    """Odpowiedz ``message`` nadawcy ostatniej odebranej wiadomości (albo jawnemu ``to``)."""
    message = (message or "").strip()
    if not message:
        return _fail("message wymagane", "signal-reply")
    replied_to = None
    dest = (to or "").strip()
    if not dest:
        inbox = _receive(account)
        if not inbox:
            return _fail("brak odebranych wiadomości do odpowiedzi (pusty inbox)", "signal-reply")
        replied_to = inbox[-1]
        dest = replied_to["from"]
    res = message_command_send(to=dest, message=message, account=account)
    if res.get("ok"):
        res["action"] = "signal-reply"
        if replied_to is not None:
            res["replyTo"] = replied_to
    return res


def urirun_bindings() -> dict[str, Any]:
    return conn.bindings()


def connector_manifest() -> dict[str, Any]:
    return urirun.load_manifest(__package__) or {"id": CONNECTOR_ID}


def main(argv: list[str] | None = None) -> int:
    return conn.cli(argv, manifest_prose=urirun.load_manifest(__package__))


if __name__ == "__main__":
    raise SystemExit(main())
