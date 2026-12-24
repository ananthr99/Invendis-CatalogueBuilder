"""Approval emails: who gets which email, and what it says. Delivery is api/mailer.py (outbox + background sender).

  Sent for approval     To: the category's approvers (management if none)   Cc: management + the editor(s)
  Approved              To: the editor who sent it                           Cc: management + other editor(s)
  Changes requested     To: the editor who sent it                           Cc: management + other editor(s)
  Withdrawn             To: the category's approvers                         Cc: management + the editor(s)
"The editor(s)": whoever sent it, plus anyone else who edited this version since it was last approved (audit log).
The person doing the action is never emailed about it, except the editor's own copy of "Sent for approval".
No email when an approver or management approves their own edits (nobody is waiting; the audit log has it).
Approvers' links open that product's review screen; the editor's links open the product.

The layout is tables with inline styles (what Outlook desktop, Outlook on the web and phone mail apps all render),
no images (often blocked), and a VML button so Outlook desktop shows it with rounded corners too."""
from datetime import datetime, timedelta, timezone
from html import escape

from . import audit, mailer, roles

IST = timezone(timedelta(hours=5, minutes=30))
SECTION_LABELS = {"header": "Header", "tiles": "Tiles & highlights", "hardware": "Hardware", "software": "Software",
                  "ordering": "Ordering", "physical": "Physical & use cases", "compliance": "Compliance",
                  "footer": "Footer", "layout": "Page layout"}

# colour of each kind of email: (text / accent, light background)
TONES = {"action": ("#b93d0b", "#ffe9dc"), "ok": ("#1b7a3d", "#e5f5eb"), "err": ("#b42318", "#fde8e7"),
         "muted": ("#4a5165", "#eceff5"), "info": ("#000099", "#ebebfa")}
NAVY, NAVY_DARK, RED, TEXT, MUTED, LINE = "#000099", "#000066", "#fe0000", "#1c1c2b", "#5b6178", "#e4e6ef"
FONT = "'Segoe UI',Roboto,Helvetica,Arial,sans-serif"


def fmt_ist(iso: str) -> str:
    """dd-mm-yyyy hh:mm:ss IST, as everywhere in the app (times without an offset were made in India)."""
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return str(iso or "")
    if d.tzinfo is None:
        d = d.replace(tzinfo=IST)
    return d.astimezone(IST).strftime("%d-%m-%Y %H:%M:%S IST")


# ---------------------------------------------------------------- recipients
def _editors(pid: str) -> list[str]:
    """Everyone who created or edited this product since it was last approved (from the audit log)."""
    last = audit.query(limit=1, action="product.approve", entity_id=pid)["items"]
    since = last[0]["last_at"] if last else ""
    out = []
    for action in ("product.create", "product.edit"):
        for r in audit.query(limit=200, action=action, entity_id=pid, since=since)["items"]:
            e = (r.get("user_email") or "").lower()
            if "@" in e and e not in out:
                out.append(e)
    return out


def _without(addrs, *people) -> list[str]:
    drop = {(p or "").lower() for p in people if p}
    return [a for a in addrs if a.lower() not in drop]


# ---------------------------------------------------------------- layout
def _button(text: str, url: str, color: str = NAVY) -> str:
    """A 'bulletproof' button: VML for Outlook desktop (rounded, clickable), a styled link everywhere else."""
    u, t = escape(url, quote=True), escape(text)
    return f"""<!--[if mso]>
<v:roundrect xmlns:v="urn:schemas-microsoft-com:vml" xmlns:w="urn:schemas-microsoft-com:office:word" href="{u}" style="height:44px;v-text-anchor:middle;width:260px;" arcsize="18%" stroke="f" fillcolor="{color}">
<w:anchorlock/><center style="color:#ffffff;font-family:Segoe UI,Arial,sans-serif;font-size:15px;font-weight:bold;">{t}</center>
</v:roundrect>
<![endif]--><!--[if !mso]><!-- -->
<a href="{u}" style="display:inline-block;background:{color};color:#ffffff;text-decoration:none;font-family:{FONT};font-size:15px;font-weight:600;line-height:20px;padding:12px 26px;border-radius:8px;mso-hide:all">{t}&nbsp;&rarr;</a>
<!--<![endif]-->"""


def _page(*, tone: str, label: str, heading: str, intro: str, product: str, category: str = "", rows: list,
          button: str, url: str, note: str = "", note_by: str = "", extra_html: str = "", extra_text: str = "",
          preheader: str = "", why: str = ""):
    """(html, text) for one email."""
    accent, light = TONES[tone]
    rows = [(k, v) for k, v in rows if v]
    row_html = "".join(
        f'<tr><td width="34%" style="padding:9px 12px 9px 0;border-top:1px solid {LINE};color:{MUTED};font-size:13px;'
        f'vertical-align:top">{escape(k)}</td>'
        f'<td style="padding:9px 0;border-top:1px solid {LINE};color:{TEXT};font-size:14px;font-weight:600;'
        f'vertical-align:top">{escape(str(v))}</td></tr>' for k, v in rows)
    note_html = "" if not note else f"""
<tr><td style="padding:4px 32px 8px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f6f7fb;border-radius:8px">
<tr><td width="4" style="background:{NAVY};border-radius:8px 0 0 8px;font-size:0">&nbsp;</td>
<td style="padding:12px 16px">
<div style="font-family:{FONT};font-size:12px;font-weight:600;color:{MUTED};text-transform:uppercase;letter-spacing:.06em">Note from {escape(note_by)}</div>
<div style="font-family:{FONT};font-size:14px;line-height:1.55;color:{TEXT};margin-top:4px;white-space:pre-wrap">&ldquo;{escape(note)}&rdquo;</div>
</td></tr></table></td></tr>"""
    html = f"""<!doctype html>
<html lang="en" xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="x-apple-disable-message-reformatting"><title>{escape(heading)}</title>
<!--[if mso]><style>table,td,div,h1,p,a{{font-family:Segoe UI,Arial,sans-serif !important}}</style><![endif]-->
</head>
<body style="margin:0;padding:0;background:#eef0f6;-webkit-text-size-adjust:100%">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:#eef0f6">{escape(preheader or intro)}&#8203;&nbsp;&#8203;&nbsp;&#8203;&nbsp;</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#eef0f6">
<tr><td align="center" style="padding:28px 12px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="width:100%;max-width:600px;background:#ffffff;border-radius:12px;border:1px solid {LINE};font-family:{FONT}">

<tr><td style="background:{NAVY};height:6px;border-radius:12px 12px 0 0;font-size:0;line-height:0">&nbsp;</td></tr>
<tr><td style="padding:16px 32px 14px;border-bottom:1px solid {LINE}">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>
<td style="vertical-align:middle"><img src="cid:invendis-logo" width="114" height="40" alt="Invendis - Invent, Discover." style="display:block;border:0;outline:none;width:114px;height:40px;font-family:Georgia,'Times New Roman',serif;font-size:22px;font-weight:700;color:{NAVY}"></td>
<td align="right" style="vertical-align:middle;font-family:{FONT};font-size:11px;font-weight:700;color:{MUTED};letter-spacing:.12em;text-transform:uppercase">Catalogue&nbsp;Builder</td>
</tr></table></td></tr>

<tr><td style="padding:26px 32px 0">
<span style="display:inline-block;background:{light};color:{accent};font-family:{FONT};font-size:11px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;padding:5px 12px;border-radius:999px">{escape(label)}</span>
<h1 style="margin:14px 0 8px;font-family:{FONT};font-size:23px;line-height:1.3;color:{NAVY_DARK}">{escape(heading)}</h1>
<p style="margin:0;font-family:{FONT};font-size:15px;line-height:1.6;color:{TEXT}">{escape(intro)}</p>
</td></tr>

<tr><td style="padding:20px 32px 6px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border:1px solid {LINE};border-radius:10px">
<tr><td width="5" style="background:{accent};border-radius:10px 0 0 10px;font-size:0">&nbsp;</td>
<td style="padding:14px 18px">
<div style="font-family:{FONT};font-size:11px;font-weight:600;color:{MUTED};text-transform:uppercase;letter-spacing:.08em">Datasheet</div>
<div style="font-family:{FONT};font-size:20px;font-weight:700;color:{NAVY_DARK};margin-top:2px">{escape(product)}</div>
{f'<div style="font-family:{FONT};font-size:13px;color:{MUTED};margin-top:2px">{escape(category)}</div>' if category else ''}
</td></tr></table></td></tr>

<tr><td style="padding:6px 32px 10px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="font-family:{FONT}">{row_html}</table>
</td></tr>
{note_html}
{extra_html}
<tr><td style="padding:18px 32px 8px">{_button(button, url)}</td></tr>
<tr><td style="padding:4px 32px 28px;font-family:{FONT};font-size:12px;line-height:1.5;color:{MUTED}">
Button not working? Copy this address into your browser:<br><a href="{escape(url, quote=True)}" style="color:{NAVY};word-break:break-all">{escape(url)}</a>
</td></tr>

<tr><td style="background:#f6f7fb;border-top:1px solid {LINE};border-radius:0 0 12px 12px;padding:18px 32px;font-family:{FONT};font-size:12px;line-height:1.6;color:{MUTED}">
{escape(why) + '<br>' if why else ''}This email was sent automatically by Invendis Catalogue Builder. Please don't reply to it.<br>
<span style="color:#8a90a6">Invendis Technologies India Pvt. Ltd.</span>
</td></tr>
</table>
</td></tr></table>
</body></html>"""
    lines = [label.upper(), heading, "", intro, "", f"Datasheet: {product}" + (f" ({category})" if category else "")]
    lines += [f"{k}: {v}" for k, v in rows]
    if note:
        lines += ["", f'Note from {note_by}: "{note}"']
    if extra_text:
        lines += [extra_text]
    lines += ["", f"{button}: {url}", "", why, "Sent automatically by Invendis Catalogue Builder. Please don't reply."]
    return html, "\n".join(x for x in lines if x is not None)


def _comments_block(review: dict):
    """The approver's comments: general first, then one row per section."""
    general = (review.get("general") or "").strip()
    items = [(SECTION_LABELS.get(k, k), v) for k, v in (review.get("comments") or {}).items() if (v or "").strip()]
    accent, light = TONES["err"]
    rows = "".join(
        f'<tr><td width="32%" style="padding:10px 14px;border-top:1px solid #f3c7c3;font-family:{FONT};font-size:13px;'
        f'font-weight:700;color:{accent};vertical-align:top">{escape(k)}</td>'
        f'<td style="padding:10px 14px 10px 0;border-top:1px solid #f3c7c3;font-family:{FONT};font-size:14px;'
        f'line-height:1.5;color:{TEXT};white-space:pre-wrap;vertical-align:top">{escape(v)}</td></tr>' for k, v in items)
    general_html = (f'<tr><td colspan="2" style="padding:0 14px 12px;font-family:{FONT};font-size:14px;line-height:1.55;'
                    f'color:{TEXT};white-space:pre-wrap">{escape(general)}</td></tr>') if general else ""
    html = f"""<tr><td style="padding:8px 32px 6px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{light};border-radius:10px;border:1px solid #f3c7c3">
<tr><td colspan="2" style="padding:12px 14px 8px;font-family:{FONT};font-size:12px;font-weight:700;color:{accent};text-transform:uppercase;letter-spacing:.08em">What to change</td></tr>
{general_html}{rows}
</table></td></tr>"""
    text = "\nWHAT TO CHANGE\n" + (f"{general}\n" if general else "") + "".join(f"- {k}: {v}\n" for k, v in items)
    return html, text


# ---------------------------------------------------------------- the four emails
def submitted(pid: str, name: str, cat: str, rv: dict):
    by = rv["by"]
    to = rv.get("approvers") or roles.approvers_for(cat)
    cc = roles.management() + [by["email"]] + _editors(pid)
    html, text = _page(
        tone="action", label="Action needed", heading="A datasheet is waiting for your approval",
        intro=f"{by['name']} has sent {name} for approval. Open it to check the finished datasheet, then approve "
              "it or request changes.",
        product=name, category=cat,
        rows=[("Sent by", by["name"]), ("Sent on", fmt_ist(rv["at"]))],
        note=rv.get("note"), note_by=by["name"],
        button="Review the datasheet", url=mailer.link(f"/review/{pid}"),
        preheader=f"{by['name']} sent {name} for approval.",
        why=f"You're receiving this as an approver for {cat or 'this product'}, as management, or as its editor.")
    mailer.queue("submitted", to, cc, f"Approval needed: {name}" + (f" ({cat})" if cat else ""), html, text, pid, name)


def approved(pid: str, name: str, approval: dict, rv: dict):
    by, editor = approval["by"], rv["by"]
    cc = _without(roles.management() + _editors(pid), by["email"])
    html, text = _page(
        tone="ok", label="Approved", heading=f"{name} is approved",
        intro=f"{by['name']} approved the datasheet you sent. The PDF and Word files are ready to download.",
        product=name,
        rows=[("Approved by", by["name"]), ("Approved on", fmt_ist(approval["at"])), ("Sent by", editor["name"]),
              ("Sent on", fmt_ist(rv.get("at", "")))],
        button="Open and download", url=mailer.link(f"/p/{pid}"),
        preheader=f"{by['name']} approved {name}. PDF and Word are ready.",
        why="You're receiving this as the editor of this datasheet, or as management.")
    mailer.queue("approved", _without([editor["email"]], by["email"]), cc, f"Approved: {name}", html, text, pid, name)


def changes_requested(pid: str, name: str, rv: dict):
    review, editor = rv["review"], rv["by"]
    by = review["by"]
    cc = _without(roles.management() + _editors(pid), by["email"])
    block_html, block_text = _comments_block(review)
    n = len(review.get("comments") or {}) + (1 if review.get("general") else 0)
    html, text = _page(
        tone="err", label="Changes requested", heading=f"{name} needs a few changes",
        intro=f"{by['name']} reviewed the datasheet and asked for the changes below. Make them, then send it for "
              "approval again.",
        product=name,
        rows=[("Requested by", by["name"]), ("Requested on", fmt_ist(review["at"]))],
        extra_html=block_html, extra_text=block_text,
        button="Make the changes", url=mailer.link(f"/p/{pid}"),
        preheader=f"{by['name']} asked for {n} change{'s' if n != 1 else ''} to {name}.",
        why="You're receiving this as the editor of this datasheet, or as management.")
    mailer.queue("changes", _without([editor["email"]], by["email"]), cc, f"Changes requested: {name}", html, text,
                 pid, name)


def withdrawn(pid: str, name: str, cat: str, rv: dict, actor: dict):
    by = rv["by"]
    who = actor.get("name") or actor.get("email")
    to = _without(rv.get("approvers") or roles.approvers_for(cat), actor.get("email"))
    cc = _without(roles.management() + [by["email"]] + _editors(pid), actor.get("email"))
    html, text = _page(
        tone="muted", label="Withdrawn", heading=f"{name} no longer needs your approval",
        intro=f"{who} withdrew this datasheet from approval, so there's nothing for you to review. "
              "You'll get a new email if it's sent again.",
        product=name, category=cat,
        rows=[("Withdrawn by", who), ("Sent by", by["name"]), ("Sent on", fmt_ist(rv["at"]))],
        button="Open Awaiting approval", url=mailer.link("/approvals"),
        preheader=f"{who} withdrew {name} from approval.",
        why=f"You're receiving this as an approver for {cat or 'this product'}, as management, or as its editor.")
    mailer.queue("withdrawn", to, cc, f"No longer needs approval: {name}", html, text, pid, name)


def test_email(user: dict):
    """Settings > Email > Send a test email to me."""
    html, text = _page(
        tone="info", label="Test", heading="Email is working",
        intro="This is a test from Invendis Catalogue Builder. Approval emails will look like this one.",
        product="Test email",
        rows=[("Sent to", user.get("email")), ("Mode", mailer.MODE), ("From", mailer.SENDER or "(console mode)")],
        button="Open Catalogue Builder", url=mailer.link("/"),
        why="You asked for this test email in Settings > Email.")
    return mailer.queue("test", [user.get("email")], [], "Test email from Invendis Catalogue Builder", html, text)


def safely(fn, *args):
    """Never let an email problem break the action that triggered it."""
    try:
        fn(*args)
    except Exception as e:                      # noqa: BLE001
        print(f"MAIL not queued ({getattr(fn, '__name__', fn)}): {e}")
