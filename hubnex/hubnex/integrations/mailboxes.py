"""Two mailboxes behaving as one MailClient.

A uid says which mailbox it belongs to: box * BOX + the server's own uid, so the first
mailbox keeps its plain uids and everything that stores a uid (drafts, Telegram buttons)
works unchanged.
"""

from __future__ import annotations

import logging
from datetime import datetime
from email.message import EmailMessage
from email.utils import parseaddr

from hubnex.integrations.mail import MailClient

log = logging.getLogger("hubnex.mail")

BOX = 10**10  # above any IMAP uid (32 bit)


class Mailboxes:
    def __init__(self, clients: list[MailClient]):
        self.boxes = clients

    @staticmethod
    def uid(box: int, uid: int) -> int:
        return box * BOX + uid

    def _split(self, uid: int) -> tuple[int, int]:
        box, own = divmod(int(uid), BOX)
        if not 0 <= box < len(self.boxes):
            raise ValueError(f"uid {uid}")
        return box, own

    def _tag(self, box: int, rows: list[dict]) -> list[dict]:
        return [{**r, "uid": self.uid(box, r["uid"]), "casella": self.boxes[box].cfg.user} for r in rows]

    def _merged(self, method: str, *args, limit: int = 10) -> list[dict]:
        rows, errors = [], []
        for i, client in enumerate(self.boxes):
            try:
                rows += self._tag(i, getattr(client, method)(*args))
            except Exception as exc:  # one mailbox down must not hide the other
                log.warning("casella %s: %s", client.cfg.user, exc)
                errors.append(exc)
        if errors and len(errors) == len(self.boxes):
            raise errors[0]

        def when(row: dict) -> datetime:
            try:
                return datetime.strptime(row["data"], "%d/%m/%Y %H:%M")
            except (KeyError, ValueError):
                return datetime.min

        return sorted(rows, key=when, reverse=True)[: max(1, min(limit, 30))]

    def list_emails(self, only_unread: bool = False, limit: int = 10) -> list[dict]:
        return self._merged("list_emails", only_unread, limit, limit=limit)

    def search(self, text: str, limit: int = 10) -> list[dict]:
        return self._merged("search", text, limit, limit=limit)

    def unanswered(self, days: int = 7, limit: int = 20) -> list[dict]:
        return self._merged("unanswered", days, limit, limit=limit)

    def get_email(self, uid: int) -> dict:
        box, own = self._split(uid)
        return {**self.boxes[box].get_email(own), "uid": int(uid), "casella": self.boxes[box].cfg.user}

    def build_reply(self, original: dict, body: str, reply_all: bool = False) -> EmailMessage:
        return self.boxes[self._split(original["uid"])[0]].build_reply(original, body, reply_all)

    def build_new(self, to: str, subject: str, body: str, box: int = 0) -> EmailMessage:
        return self.boxes[box].build_new(to, subject, body)

    def _of(self, msg: EmailMessage) -> MailClient:
        sender = parseaddr(str(msg["From"]))[1].lower()
        return next((c for c in self.boxes if c.cfg.user.lower() == sender), self.boxes[0])

    def send(self, msg: EmailMessage) -> None:
        self._of(msg).send(msg)

    def save_draft(self, msg: EmailMessage) -> str:
        return self._of(msg).save_draft(msg)

    def handled(self, uids: list[int]) -> set[int]:
        done: set[int] = set()
        for i, client in enumerate(self.boxes):
            own = [self._split(u)[1] for u in uids if int(u) // BOX == i]
            if own:
                done |= {self.uid(i, u) for u in client.handled(own)}
        return done

    def mark_answered(self, uid: int) -> None:
        box, own = self._split(uid)
        self.boxes[box].mark_answered(own)

    def test_login(self) -> str:
        out = []
        for client in self.boxes:
            try:
                out.append(f"{client.cfg.user}: {client.test_login()}")
            except Exception as exc:
                out.append(f"{client.cfg.user}: {exc}")
        return "; ".join(out)
