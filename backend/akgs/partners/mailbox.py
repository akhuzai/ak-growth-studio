"""His own mailbox, with an app password he types himself: sends a letter he approved, and reads only mail from companies he wrote to.
The mailbox is opened read-only; nothing in it is changed, and other people's mail is never fetched."""
from __future__ import annotations

import email
import email.policy
import imaplib
import re
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr, parsedate_to_datetime

from sqlalchemy.orm import Session

from .. import settings
from ..security.core import secret_store
from .web import registrable, text_of

K, SECRET = "partners.mail", "partners:mail"
KNOWN = {"gmail.com": ("smtp.gmail.com", "imap.gmail.com"), "googlemail.com": ("smtp.gmail.com", "imap.gmail.com"), "icloud.com": ("smtp.mail.me.com", "imap.mail.me.com"), "me.com": ("smtp.mail.me.com", "imap.mail.me.com"),
         "mac.com": ("smtp.mail.me.com", "imap.mail.me.com"), "yahoo.com": ("smtp.mail.yahoo.com", "imap.mail.yahoo.com"), "zoho.com": ("smtp.zoho.com", "imap.zoho.com")}
SMTP = lambda host: smtplib.SMTP_SSL(host, 465, timeout=40, context=ssl.create_default_context())       # noqa: E731 - replaced in tests
IMAP = lambda host: imaplib.IMAP4_SSL(host, 993, timeout=40, ssl_context=ssl.create_default_context())   # noqa: E731


class MailError(Exception):
    """sent_maybe: the connection broke at a point where the letter may already be out. It is then never sent again by itself."""
    def __init__(self, msg: str, sent_maybe: bool = False):
        super().__init__(msg)
        self.sent_maybe = sent_maybe


def _smtp(host: str):
    if host == "smtp.mail.me.com":                                # iCloud offers STARTTLS only
        s = smtplib.SMTP(host, 587, timeout=40)
        s.starttls(context=ssl.create_default_context())
        return s
    return SMTP(host)


def state(db: Session) -> dict:
    m = settings.get(db, K) or {}
    return {"connected": bool(m.get("address")) and secret_store.has(db, SECRET), "address": m.get("address"), "checked_at": m.get("checked_at"), "error": m.get("error")}


def connect(db: Session, address: str, password: str, smtp: str | None = None, imap: str | None = None) -> dict:
    address, password = address.strip().lower(), password.strip()
    if not re.fullmatch(r"[\w.+\-]+@[\w\-]+(\.[\w\-]+)+", address):
        raise ValueError("الايميل مو مكتوب صح")
    d = address.split("@")[1]
    if d in ("outlook.com", "hotmail.com", "live.com"):
        raise ValueError("Outlook و Hotmail ما يقبلون هالطريقة. استخدم Gmail أو iCloud")
    hosts = (smtp, imap) if smtp and imap else KNOWN.get(d)
    if not hosts:
        raise ValueError("ما أعرف سيرفر هالايميل. اكتب SMTP و IMAP")
    if "gmail" in hosts[0]:
        password = password.replace(" ", "")
    try:
        s = _smtp(hosts[0])
        s.login(address, password)
        s.quit()
        i = IMAP(hosts[1])
        i.login(address, password)
        i.logout()
    except (smtplib.SMTPAuthenticationError, imaplib.IMAP4.error) as e:
        raise ValueError("الايميل رفض الدخول. لازم App Password، مو الباسورد العادي") from e
    except (OSError, smtplib.SMTPException) as e:
        raise ValueError(f"ما قدرت أوصل للايميل ({type(e).__name__})") from e
    secret_store.put(db, SECRET, password)
    settings.set_(db, K, {"address": address, "smtp": hosts[0], "imap": hosts[1]})
    return state(db)


def disconnect(db: Session) -> dict:
    secret_store.delete(db, SECRET)
    settings.set_(db, K, {})
    return state(db)


def _cfg(db: Session) -> tuple[dict, str]:
    m, p = settings.get(db, K) or {}, secret_store.get(db, SECRET)
    if not m.get("address") or not p:
        raise MailError("الايميل مو مربوط")
    return m, p


def new_id(db: Session) -> str:
    return make_msgid(domain=(settings.get(db, K) or {}).get("address", "x@akhuzai").split("@")[1])


def send(db: Session, *, to: str, subject: str, body: str, message_id: str, reply_to: str | None) -> None:
    m, p = _cfg(db)
    if any(c in to + subject for c in "\r\n") or not re.fullmatch(r"[\w.+\-]+@[\w\-]+(\.[\w\-]+)+", to):
        raise MailError("عنوان الشركة مو صحيح")
    e = EmailMessage()
    e["From"], e["To"], e["Subject"], e["Message-ID"] = formataddr(("Ali Al-Ramadhan", m["address"])), to, subject, message_id
    e["Date"] = datetime.now(timezone.utc)
    if reply_to:
        e["In-Reply-To"] = e["References"] = reply_to
    e.set_content(body)
    try:
        s = _smtp(m["smtp"])
        s.login(m["address"], p)
    except (OSError, smtplib.SMTPException) as x:
        raise MailError(f"ما قدرت أدخل الايميل ({type(x).__name__})") from x
    try:
        s.send_message(e)
    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError) as x:
        raise MailError(f"الايميل ما قبل الرسالة: {str(x)[:120]}") from x
    except (OSError, smtplib.SMTPException) as x:
        raise MailError(f"انقطع الاتصال وقت الإرسال ({type(x).__name__})", sent_maybe=True) from x
    try:
        s.quit()
    except (OSError, smtplib.SMTPException):
        pass


def _plain(msg) -> str:
    p = msg.get_body(preferencelist=("plain", "html"))
    if p is None:
        return ""
    t = p.get_content()
    return (t if p.get_content_type() == "text/plain" else text_of(re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", t)))[:12000]


class Box:
    def __init__(self, db: Session):
        m, p = _cfg(db)
        try:
            self.i = IMAP(m["imap"])
            self.i.login(m["address"], p)
        except (OSError, imaplib.IMAP4.error) as e:
            raise MailError(f"ما قدرت أقرا الايميل ({type(e).__name__})") from e

    def close(self):
        try:
            self.i.logout()
        except (OSError, imaplib.IMAP4.error):
            pass

    def _sent(self) -> str | None:
        ok, rows = self.i.list()
        for r in rows or []:
            r = r.decode(errors="ignore") if isinstance(r, bytes) else str(r)
            if "\\Sent" in r:
                return r.split('"')[-2] if r.endswith('"') else r.split()[-1]
        return None

    def _search(self, folder: str, *crit: str) -> list[bytes]:
        if self.i.select(f'"{folder}"', readonly=True)[0] != "OK":
            return []
        ok, d = self.i.search(None, *crit)
        return d[0].split() if ok == "OK" and d and d[0] else []

    def before(self, domain: str) -> int:
        """How many mails he and this company already exchanged: only counted, not read."""
        n = len(self._search("INBOX", "FROM", f'"@{domain}"'))
        s = self._sent()
        return n + (len(self._search(s, "TO", f'"@{domain}"')) if s else 0)

    def answers(self, domains: set[str], since: datetime) -> list[dict]:
        """New mail from exactly these companies."""
        out = []
        for d in sorted(domains):
            for n in self._search("INBOX", "SINCE", (since - timedelta(days=1)).strftime("%d-%b-%Y"), "FROM", f'"{d}"')[-20:]:
                ok, raw = self.i.fetch(n, "(BODY.PEEK[])")
                if ok != "OK" or not raw or not isinstance(raw[0], tuple):
                    continue
                m = email.message_from_bytes(raw[0][1], policy=email.policy.default)
                a = parseaddr(str(m.get("From", "")))[1].lower()
                if registrable(a.split("@")[-1]) != d:
                    continue
                try:
                    at = parsedate_to_datetime(str(m["Date"])).astimezone(timezone.utc).replace(tzinfo=None)
                except (TypeError, ValueError):
                    at = datetime.utcnow()
                auto = str(m.get("Auto-Submitted", "no")).lower() != "no" or bool(m.get("List-Unsubscribe"))
                out.append({"domain": d, "from": a, "id": str(m.get("Message-ID", "")).strip()[:300], "subject": str(m.get("Subject", ""))[:300], "at": at, "text": _plain(m), "auto": auto})
        return out
