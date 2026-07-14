from __future__ import annotations
import json
import os
from urirun_connector_signal import core

def test_bindings():
    b=core.urirun_bindings()["bindings"]
    for r in ("signal://host/message/command/send","signal://host/message/command/reply",
              "signal://host/message/command/delete","signal://host/messages/query/list",
              "signal://host/messages/query/inbox"):
        assert r in b

def test_send_verify_inverse_mock(tmp_path,monkeypatch):
    monkeypatch.setenv("SIGNAL_CLI_MOCK","1"); monkeypatch.setenv("SIGNAL_OUTBOX",str(tmp_path/"out.json"))
    r=core.message_command_send(to="+48123",message="OK, potwierdzam")
    assert r["ok"] and r["mode"]=="mock"
    mid=r["id"]
    # verify: wiadomość w outboxie
    lst=core.messages_query_list(to="+48123")
    assert lst["count"]==1 and lst["messages"][0]["message"]=="OK, potwierdzam"
    # inverse: delete → znika (cecha 'niewidoczna' odtworzona)
    core.message_command_delete(id=mid)
    assert core.messages_query_list()["count"]==0

def test_declared_reversible():
    b=core.urirun_bindings()["bindings"]
    send=b["signal://host/message/command/send"]
    assert send["meta"]["reversible"] is True and send["meta"]["inverse"][0]["technique"]=="delete"

def _seed_inbox(tmp_path, monkeypatch, msgs):
    monkeypatch.setenv("SIGNAL_CLI_MOCK","1"); monkeypatch.setenv("SIGNAL_OUTBOX",str(tmp_path/"out.json"))
    inbox=tmp_path/"in.json"; inbox.write_text(json.dumps(msgs),encoding="utf-8")
    monkeypatch.setenv("SIGNAL_INBOX",str(inbox))

def test_reply_to_last_incoming_mock(tmp_path,monkeypatch):
    # IFURI-039: odpowiedz na OSTATNIĄ odebraną wiadomość
    _seed_inbox(tmp_path,monkeypatch,[
        {"from":"+48111","message":"Cześć","at":1},
        {"from":"+48999","message":"Możesz potwierdzić?","at":2},
    ])
    inbox=core.messages_query_inbox()
    assert inbox["count"]==2 and inbox["last"]["from"]=="+48999"
    r=core.message_command_reply(message="OK, potwierdzam")
    assert r["ok"] and r["action"]=="signal-reply" and r["to"]=="+48999"
    assert r["replyTo"]["message"]=="Możesz potwierdzić?"
    lst=core.messages_query_list(to="+48999")
    assert lst["count"]==1 and lst["messages"][0]["message"]=="OK, potwierdzam"

def test_reply_empty_inbox_fails(tmp_path,monkeypatch):
    _seed_inbox(tmp_path,monkeypatch,[])
    r=core.message_command_reply(message="OK, potwierdzam")
    assert not r["ok"] and "inbox" in r.get("error","").lower()

def test_reply_requires_message(tmp_path,monkeypatch):
    _seed_inbox(tmp_path,monkeypatch,[{"from":"+48999","message":"hej","at":1}])
    r=core.message_command_reply(message="")
    assert not r["ok"]

def test_reply_reversible_declared():
    reply=core.urirun_bindings()["bindings"]["signal://host/message/command/reply"]
    assert reply["meta"]["reversible"] is True and reply["meta"]["inverse"][0]["technique"]=="delete"
