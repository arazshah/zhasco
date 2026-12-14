"""Company mailbox helpers: IMAP sync into MailMessage and SMTP sending."""
import imaplib
import logging
import re
from html import unescape
from datetime import timezone as dt_timezone
from email import message_from_bytes, policy
from email.utils import parseaddr, parsedate_to_datetime

import nh3
from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection
from django.db import transaction
from django.utils import timezone
from django.utils.html import strip_tags

from core import secrets as secretbox
from core.models import MailAttachment, MailMessage, MailSettings, MailSync

log = logging.getLogger(__name__)
FIRST_SYNC_LIMIT = 100
MAX_BODY = 200_000
# no <img>/<style>/<script>/forms: avoids tracking pixels and active content in received mail
SAFE_TAGS = {"p", "br", "b", "strong", "i", "em", "u", "ul", "ol", "li", "blockquote", "a", "div", "span",
             "table", "thead", "tbody", "tr", "td", "th", "h1", "h2", "h3", "h4", "pre", "hr"}


class MailError(Exception):
    pass


def conf():
    """Mailbox settings: values saved in the dashboard win; environment variables are the fallback."""
    db = MailSettings.load()
    return {
        "user": db.user or settings.MAIL_USER,
        "password": secretbox.decrypt(db.password_encrypted) or settings.MAIL_PASSWORD,
        "from_name": db.from_name or settings.MAIL_FROM_NAME,
        "imap_host": db.imap_host or settings.MAIL_IMAP_HOST, "imap_port": db.imap_port or settings.MAIL_IMAP_PORT,
        "smtp_host": db.smtp_host or settings.EMAIL_HOST, "smtp_port": db.smtp_port or settings.EMAIL_PORT,
    }


def configured():
    c = conf()
    return bool(c["user"] and c["password"])


def test_connection():
    """Try IMAP and SMTP logins. Returns (ok, message)."""
    import smtplib
    c = conf()
    if not configured():
        return False, "رمز ایمیل هنوز وارد نشده است."
    try:
        box = imaplib.IMAP4_SSL(c["imap_host"], c["imap_port"], timeout=15)
        box.login(c["user"], c["password"])
        box.logout()
    except (imaplib.IMAP4.error, OSError) as exc:
        return False, f"ورود به سرور دریافت (IMAP) ناموفق بود: {exc}"
    try:
        srv = smtplib.SMTP(c["smtp_host"], c["smtp_port"], timeout=15)
        srv.starttls()
        srv.login(c["user"], c["password"])
        srv.quit()
    except (smtplib.SMTPException, OSError) as exc:
        return False, f"ورود به سرور ارسال (SMTP) ناموفق بود: {exc}"
    return True, "اتصال به سرور دریافت و ارسال ایمیل موفق بود."


def _clean(html):
    return nh3.clean(html[:MAX_BODY], tags=SAFE_TAGS, attributes={"a": {"href"}, "*": {"dir"}}, link_rel="noopener noreferrer",
                     url_schemes={"http", "https", "mailto"})


def _parse(raw, uid):
    msg = message_from_bytes(raw, policy=policy.default)
    name, addr = parseaddr(str(msg.get("From", "")))
    try:
        when = parsedate_to_datetime(str(msg.get("Date")))
        if when.tzinfo is None:
            when = when.replace(tzinfo=dt_timezone.utc)
    except Exception:
        when = timezone.now()
    text_part = msg.get_body(preferencelist=("plain",))
    html_part = msg.get_body(preferencelist=("html",))
    text = text_part.get_content() if text_part else ""
    html = _clean(html_part.get_content()) if html_part else ""
    if not text and html:
        text = re.sub(r"<[^>]+>", " ", html)
    attachments = any(True for _ in msg.iter_attachments())
    return MailMessage(
        direction="in", uid=uid, from_name=name[:200], from_addr=addr[:254],
        to_addrs=str(msg.get("To", ""))[:1000], subject=str(msg.get("Subject", ""))[:500],
        body_text=text[:MAX_BODY], body_html=html, has_attachments=attachments, sent_at=when)


def sync_inbox():
    """Fetch mails newer than the last stored UID. Returns the number of new messages."""
    state = MailSync.load()
    if not configured():
        raise MailError("رمز صندوق ایمیل هنوز در «تنظیمات ایمیل» وارد نشده است.")
    c = conf()
    last = (MailMessage.objects.filter(direction="in", uid__isnull=False)
            .order_by("-uid").values_list("uid", flat=True).first() or 0)
    new = 0
    try:
        box = imaplib.IMAP4_SSL(c["imap_host"], c["imap_port"], timeout=20)
        try:
            box.login(c["user"], c["password"])
            box.select("INBOX", readonly=True)
            typ, data = box.uid("SEARCH", None, f"UID {last + 1}:*")
            uids = [int(u) for u in (data[0] or b"").split() if int(u) > last]
            if not last:
                uids = uids[-FIRST_SYNC_LIMIT:]
            for uid in uids:
                typ, parts = box.uid("FETCH", str(uid), "(BODY.PEEK[])")
                raw = next((p[1] for p in parts if isinstance(p, tuple)), None)
                if raw:
                    _save(_parse(raw, uid))
                    new += 1
        finally:
            try:
                box.logout()
            except Exception:
                pass
    except (imaplib.IMAP4.error, OSError) as exc:
        state.last_error = f"{type(exc).__name__}: {exc}"[:300]
        state.save()
        raise MailError("اتصال به سرور ایمیل ناموفق بود. تنظیمات و رمز را بررسی کنید.") from exc
    state.last_sync, state.last_error = timezone.now(), ""
    state.save()
    return new


def _save(obj):
    if not MailMessage.objects.filter(direction="in", uid=obj.uid).exists():
        obj.save()


def stale(minutes=5):
    s = MailSync.load()
    return not s.last_sync or (timezone.now() - s.last_sync).total_seconds() > minutes * 60


def validate_attachments(files):
    if len(files) > settings.MAIL_ATTACHMENT_MAX_COUNT:
        raise MailError(f"حداکثر {settings.MAIL_ATTACHMENT_MAX_COUNT} فایل قابل پیوست است.")
    if sum(f.size for f in files) > settings.MAIL_ATTACHMENT_MAX_MB * 1024 * 1024:
        raise MailError(f"مجموع حجم پیوست‌ها نباید بیشتر از {settings.MAIL_ATTACHMENT_MAX_MB} مگابایت باشد.")
    for f in files:
        if not f.size or not f.name or len(f.name) > 255 or any(ord(c) < 32 or ord(c) == 127 for c in f.name):
            raise MailError("نام یا محتوای فایل پیوست معتبر نیست.")


def send(to, subject, body, cc="", reply_to_msg=None, attachments=()):
    """Send via SMTP and keep a copy in the 'sent' list."""
    if not configured():
        raise MailError("رمز صندوق ایمیل هنوز در «تنظیمات ایمیل» وارد نشده است.")
    files = list(attachments)
    validate_attachments(files)
    payloads = []
    for f in files:
        f.seek(0)
        content = f.read(f.size + 1)
        if len(content) != f.size:
            raise MailError("خواندن فایل پیوست ناموفق بود.")
        payloads.append((f.name, content))
    c = conf()
    to_list = [a.strip() for a in re.split(r"[,;\s]+", to) if a.strip()]
    cc_list = [a.strip() for a in re.split(r"[,;\s]+", cc) if a.strip()]
    conn = get_connection(host=c["smtp_host"], port=c["smtp_port"], username=c["user"], password=c["password"],
                          use_tls=True, timeout=20)
    body_html = ""
    if re.match(r"^<(div|p|ul|ol|h[1-4]|blockquote|strong|br)\b", body, re.IGNORECASE):
        body_html = _clean(f'<div dir="rtl">{body}</div>')
        plain_html = re.sub(r"<br>|</(?:div|p|li|h[1-4]|blockquote)>", "\n", body_html)
        body = unescape(strip_tags(plain_html)).strip()
    mail = EmailMultiAlternatives(
        subject=subject, body=body, to=to_list, cc=cc_list,
        from_email=f"{c['from_name']} <{c['user']}>", connection=conn,
    )
    if body_html:
        mail.attach_alternative(body_html, "text/html")
    error = ""
    try:
        for name, content in payloads:
            # Preserve original bytes, including non-UTF-8 text files.
            mail.attach(name, content, "application/octet-stream")
        if mail.send(fail_silently=False) != 1:
            raise MailError("SMTP did not accept the message")
    except Exception as exc:  # smtplib.* / OSError
        log.warning("mail send failed: %s", exc)
        error = f"{type(exc).__name__}: {exc}"[:300]
    with transaction.atomic():
        message = MailMessage.objects.create(
            direction="out", from_name=c["from_name"], from_addr=c["user"],
            to_addrs=", ".join(to_list), subject=subject[:500], body_text=body, body_html=body_html, sent_at=timezone.now(),
            is_read=True, error=error, has_attachments=bool(payloads) and not error)
        if not error:
            MailAttachment.objects.bulk_create([
                MailAttachment(message=message, filename=name, size=len(content), content=content)
                for name, content in payloads
            ])
    if error:
        raise MailError("ارسال ایمیل ناموفق بود. تنظیمات SMTP و رمز را بررسی کنید.")
