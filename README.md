signal:// — wiadomości Signal (send/reply/delete/list/inbox), signal-cli lub mock.

- `signal://message/command/send` — wyślij (reversible: inverse = delete-for-everyone)
- `signal://message/command/reply` — odpowiedz na OSTATNIĄ odebraną wiadomość (adresat = jej nadawca)
- `signal://message/command/delete` — inverse send'a
- `signal://messages/query/inbox` — odebrane (signal-cli receive / mock `SIGNAL_INBOX`), `last` = cel reply
- `signal://messages/query/list` — outbox (verify:// postcondition)
