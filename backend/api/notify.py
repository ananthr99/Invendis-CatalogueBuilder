"""Approval emails: who gets which email, and what it says. Delivery is api/mailer.py (outbox + background sender).

  Sent for approval     To: the category's approvers (management if none)   Cc: management + the editor(s)
  Approved              To: the editor who sent it                           Cc: management + other editor(s)
  Changes requested     To: the editor who sent it                           Cc: management + other editor(s)
  Withdrawn             To: the category's approvers                         Cc: management + the editor(s)
"The editor(s)": whoever sent it, plus anyone else who edited this version since it was last approved (audit log).
The person doing the action is never emailed about it, except the editor's own copy of "Sent for approval".
Settings > Approval workflow > "Copy the admin on all workflow emails" on: the admins (ADMIN_EMAILS) are in Cc of
every one of these emails.
Settings > Approval workflow > "Copy management on review emails" off: management is left off the review emails
(sent for review, check again, reviewer added, changes requested, withdrawn) unless it is waiting for their final
approval; they always get the approval emails (final approval needed, approved, group result).
No email when an approver or management approves their own edits (nobody is waiting; the audit log has it).
Approvers' links open that product's review screen; the editor's links open the product.

The layout is tables with inline styles (what Outlook desktop, Outlook on the web and phone mail apps all render),
no images (often blocked), and a VML button so Outlook desktop shows it with rounded corners too."""
from datetime import datetime, timedelta, timezone
from html import escape

from core import variants

from . import audit, mailer, roles

IST = timezone(timedelta(hours=5, minutes=30))
SECTION_LABELS = {"header": "Header", "tiles": "Tiles & highlights", "hardware": "Hardware", "software": "Software", "management": "Management Function",
                  "ordering": "Ordering", "physical": "Physical & use cases", "compliance": "Compliance",
                  "footer": "Footer", "layout": "Page layout", "pages": "Additional pages"}

# colour of each kind of email: (text / accent, light background)
TONES = {"action": ("#b93d0b", "#ffe9dc"), "ok": ("#1b7a3d", "#e5f5eb"), "err": ("#b42318", "#fde8e7"),
         "muted": ("#4a5165", "#eceff5"), "info": ("#000099", "#ebebfa")}
NAVY, NAVY_DARK, RED, TEXT, MUTED, LINE = "#000099", "#000066", "#fe0000", "#1c1c2b", "#5b6178", "#e4e6ef"
FONT = "'Segoe UI',Roboto,Helvetica,Arial,sans-serif"


from core.timeutil import fmt_ist  # noqa: E402  dd-mm-yyyy hh:mm:ss, India time (also the audit log export)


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


def _variant_of(pid: str) -> list:
    """[("Variant of", "RTSXX")] for a variant datasheet, else [] (a row for the email's details)."""
    if not variants.is_variant(pid):
        return []
    from .state import products
    parent = products().get(variants.parent_of(pid)) or {}
    return [("Variant of", parent.get("name", variants.parent_of(pid)))]


def _mgmt_review(rv: dict | None = None) -> list[str]:
    """Management on a review email: only when Settings says so, or when the datasheet is already waiting for their
    final approval (they were told it is; they need to know it was sent back or withdrawn)."""
    from . import workflow
    if workflow.management_on_reviews() or (rv or {}).get("stage") == "management":
        return roles.management()
    return []


def _queue(kind, to, cc, *args, **kw):
    """Queue a workflow email; Settings > "Copy the admin on all workflow emails" on: the admins in Cc too."""
    from . import workflow
    if workflow.admin_on_emails():
        cc = list(cc or []) + roles.admins()
    return mailer.queue(kind, to, cc, *args, **kw)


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
<td style="vertical-align:middle"><img src="cid:invendis-logo" width="152" height="54" alt="Invendis - Invent, Discover." style="display:block;border:0;outline:none;width:152px;height:54px;font-family:Georgia,'Times New Roman',serif;font-size:22px;font-weight:700;color:{NAVY}"></td>
<td align="right" style="vertical-align:middle;font-family:{FONT};font-size:11px;font-weight:700;color:{MUTED};letter-spacing:.12em;text-transform:uppercase">Datasheet&nbsp;Builder</td>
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
{escape(why) + '<br>' if why else ''}This email was sent automatically by Invendis Datasheet Builder. Please don't reply to it.<br>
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
    lines += ["", f"{button}: {url}", "", why, "Sent automatically by Invendis Datasheet Builder. Please don't reply."]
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
def _asked(rv: dict) -> list:
    """Who must review now: everyone picked, minus those whose approval was kept from last time."""
    if rv.get("flow") != 2:
        return rv.get("approvers") or []
    return [e for e, r in (rv.get("reviewers") or {}).items() if r.get("state") == "pending"]


def _kept_rows(rv: dict) -> list:
    kept = [r.get("name") or e for e, r in (rv.get("reviewers") or {}).items() if r.get("kept")]
    again = [(r.get("name") or e.split("@")[0]) + ": " + ", ".join(SECTION_LABELS.get(s, s) for s in r["recheck"])
             for e, r in (rv.get("reviewers") or {}).items() if r.get("recheck")]
    return ([("Approval kept", ", ".join(kept) + " (nothing they checked changed)")] if kept else []) + \
        ([("Changed since you checked", "; ".join(again))] if again else [])


def _changed_block(rv: dict):
    """Sent again after "changes": each section that changed (or was asked about), with what was asked."""
    prev = rv.get("previous") or {}
    changed = prev.get("changed_sections")
    if changed is None:
        return "", ""
    asked = (prev.get("review") or {}).get("comments") or {}
    detail = prev.get("changes") or {}           # {section: ["Product image replaced: a.png -> b.png", …]}
    lines = []
    for s in list(SECTION_LABELS):
        if s in changed or s in asked:
            what = "Changed" if s in changed else "Asked, but nothing changed here"
            text = what + (f". You asked: {asked[s]}" if s in asked else " (not asked for)")
            if detail.get(s):
                text += "\n" + "\n".join(f"• {x}" for x in detail[s])
            lines.append((SECTION_LABELS[s], text))
    if not lines:
        lines = [("Nothing", "No section changed since it was sent back")]
    return _list_block("What changed since it was sent back", lines)


def submitted(pid: str, name: str, cat: str, rv: dict):
    by = rv["by"]
    to = _asked(rv) or roles.approvers_for(cat)
    changed_html, changed_text = _changed_block(rv)
    cc = _mgmt_review() + [by["email"]] + _editors(pid)
    html, text = _page(
        tone="action", label="Action needed", heading="A datasheet is waiting for your review",
        intro=f"{by['name']} has sent {name} for review. Open it to check the finished datasheet, then approve "
              "it (ticking the sections you checked) or request changes. Once every reviewer has approved it, "
              "management gives the final approval.",
        product=name, category=cat,
        rows=_variant_of(pid) + [("Sent by", by["name"]), ("Sent on", fmt_ist(rv["at"]))] + _kept_rows(rv),
        note=rv.get("note"), note_by=by["name"], extra_html=changed_html, extra_text=changed_text,
        button="Review the datasheet", url=mailer.link(f"/review/{pid}"),
        preheader=f"{by['name']} sent {name} for review.",
        why="You're receiving this as a reviewer it was sent to, as management, or as its editor.")
    _queue("submitted", to, cc, f"Review needed: {name}" + (f" ({cat})" if cat else ""), html, text, pid, name)


def _reviewed_block(rv: dict):
    """Who reviewed what: one line per reviewer with the sections they checked and their comment."""
    lines = [(r.get("name") or e, "Checked: " + ", ".join(SECTION_LABELS.get(s, s) for s in r.get("sections") or [])
              + (f"\n{r['comment']}" if r.get("comment") else ""))
             for e, r in (rv.get("reviewers") or {}).items() if r.get("state") == "approved"]
    return _list_block("Reviewed by", lines) if lines else ("", "")


def final_needed(pid: str, name: str, cat: str, rv: dict):
    """Every reviewer approved: management gives the final approval."""
    by = rv["by"]
    block_html, block_text = _reviewed_block(rv)
    n = len(rv.get("reviewers") or {})
    html, text = _page(
        tone="action", label="Final approval needed", heading=f"{name} is ready for your final approval",
        intro=f"All {n} reviewer{'s' if n != 1 else ''} approved the datasheet {by['name']} sent. Any one member of "
              "management can now approve it (this builds the PDF and Word files) or request changes.",
        product=name, category=cat,
        rows=_variant_of(pid) + [("Sent by", by["name"]), ("Sent on", fmt_ist(rv["at"]))],
        note=rv.get("note"), note_by=by["name"], extra_html=block_html, extra_text=block_text,
        button="Give the final approval", url=mailer.link(f"/review/{pid}"),
        preheader=f"All reviewers approved {name}: it needs the final approval.",
        why="You're receiving this as management, as a reviewer of this datasheet, or as its editor.")
    _queue("final", roles.management(), list(rv.get("reviewers") or {}) + [by["email"]] + _editors(pid),
                 f"Final approval needed: {name}" + (f" ({cat})" if cat else ""), html, text, pid, name)


def final_needed_group(gid: str, g: dict):
    """Every datasheet of a group request has been approved by all its reviewers (or decided): one email."""
    from core import reviews
    from .state import S
    reg = reviews.load(S.work)
    ready = [it for it in g["items"] if (reg.get(it["id"]) or {}).get("group") == gid
             and (reg.get(it["id"]) or {}).get("stage") == "management"
             and (reg.get(it["id"]) or {}).get("state", "pending") == "pending"]
    if not ready:
        return
    by, cat, n = g["by"], g.get("category", ""), len(ready)
    block_html, block_text = _list_block(f"{n} datasheet{'s' if n != 1 else ''} ready", [(i["name"], "") for i in ready])
    html, text = _page(
        tone="action", label="Final approval needed",
        heading=f"{g['family_name']}: {n} datasheet{'s' if n != 1 else ''} ready for your final approval",
        intro=f"The reviewers approved the {g['family_name']} datasheets {by['name']} sent together. Any one member "
              "of management can now approve them (this builds the PDF and Word files) or request changes.",
        product=f"{g['family_name']} family", category=cat,
        rows=[("Sent by", by["name"]), ("Sent on", fmt_ist(g["at"]))], note=g.get("note"), note_by=by["name"],
        extra_html=block_html, extra_text=block_text,
        button="Give the final approval", url=mailer.link(f"/review-group/{gid}"),
        preheader=f"The reviewers approved {n} {g['family_name']} datasheets: they need the final approval.",
        why="You're receiving this as management, as a reviewer of these datasheets, or as an editor.")
    _queue("final", roles.management(), list(g.get("approvers") or []) + [by["email"]] + _group_editors(g),
                 f"Final approval needed: {n} datasheets ({g['family_name']})", html, text, g["family"],
                 g["family_name"])


def recheck(pid: str, name: str, rv: dict, reset: list, actor: dict):
    """Someone edited sections a reviewer had already approved: that reviewer checks again."""
    who = actor.get("name") or actor.get("email")
    lines = [((rv["reviewers"][e].get("name") or e), "Changed: " + ", ".join(SECTION_LABELS.get(s, s)
              for s in rv["reviewers"][e].get("recheck") or [])) for e in reset]
    block_html, block_text = _list_block("Please check again", lines)
    html, text = _page(
        tone="action", label="Check again", heading=f"{name} changed after you approved it",
        intro=f"{who} edited {name} while it was being reviewed, in a section you had checked. Your approval was "
              "put back to \"not answered\": please look at those sections again, then approve or request changes.",
        product=name, category=rv.get("category", ""),
        rows=_variant_of(pid) + [("Changed by", who), ("Sent by", rv["by"]["name"])],
        extra_html=block_html, extra_text=block_text,
        button="Review the datasheet", url=mailer.link(f"/review/{pid}"),
        preheader=f"{who} changed {name} after you approved it: please check again.",
        why="You're receiving this as a reviewer of this datasheet, as management, or as its editor.")
    _queue("submitted", reset, _without(_mgmt_review() + [rv["by"]["email"]], actor.get("email")),
                 f"Check again: {name} changed after you approved it", html, text, pid, name)


def _override_rows(rv: dict) -> list:
    o = rv.get("override")
    if not o:
        return []
    names = [(rv.get("reviewers") or {}).get(e, {}).get("name") or e for e in o.get("waiting_for") or []]
    return [("Approved without waiting for", ", ".join(names) or "nobody"), ("Reason", o.get("reason", ""))]


def reviewers_added(pid: str, name: str, cat: str, rv: dict, added: list, actor: dict):
    """Reviewers added while it waits: the same "please review" email, to them only."""
    by, who = rv["by"], actor.get("name") or actor.get("email")
    html, text = _page(
        tone="action", label="Action needed", heading="A datasheet is waiting for your review",
        intro=f"{who} added you as a reviewer of {name}, which {by['name']} sent for review. Open it to check the "
              "finished datasheet, then approve it (ticking the sections you checked) or request changes.",
        product=name, category=cat,
        rows=_variant_of(pid) + [("Added by", who), ("Sent by", by["name"]), ("Sent on", fmt_ist(rv["at"]))],
        note=rv.get("note"), note_by=by["name"],
        button="Review the datasheet", url=mailer.link(f"/review/{pid}"),
        preheader=f"{who} added you as a reviewer of {name}.",
        why="You're receiving this as a reviewer it was sent to, as management, or as its editor.")
    _queue("submitted", added, _without(_mgmt_review() + [by["email"]], actor.get("email")),
                 f"Review needed: {name}" + (f" ({cat})" if cat else ""), html, text, pid, name)


def reviewers_removed(pid: str, name: str, rv: dict, removed: list, actor: dict):
    """Taken off as a reviewer: nothing for them to do any more."""
    who = actor.get("name") or actor.get("email")
    html, text = _page(
        tone="muted", label="No longer needed", heading=f"You no longer need to review {name}",
        intro=f"{who} took you off the reviewers of {name}, so there's nothing for you to do. Thank you.",
        product=name, category=rv.get("category", ""),
        rows=_variant_of(pid) + [("Changed by", who), ("Sent by", rv["by"]["name"])],
        button="Open Awaiting approval", url=mailer.link("/approvals"),
        preheader=f"{who} took you off the reviewers of {name}.",
        why="You're receiving this because you were a reviewer of this datasheet.")
    _queue("withdrawn", removed, [], f"No longer needs your review: {name}", html, text, pid, name)


def approved(pid: str, name: str, approval: dict, rv: dict):
    by, editor = approval["by"], rv["by"]
    cc = _without(roles.management() + list(rv.get("reviewers") or {}) + _editors(pid), by["email"])
    html, text = _page(
        tone="ok", label="Approved", heading=f"{name} is approved",
        intro=f"{by['name']} approved the datasheet you sent. The PDF and Word files are ready to download.",
        product=name,
        rows=_variant_of(pid) + [("Approved by", by["name"]), ("Approved on", fmt_ist(approval["at"])), ("Sent by", editor["name"]),
              ("Sent on", fmt_ist(rv.get("at", "")))] + _override_rows(rv),
        button="Open and download", url=mailer.link(f"/p/{pid}"),
        preheader=f"{by['name']} approved {name}. PDF and Word are ready.",
        why="You're receiving this as the editor of this datasheet, or as management.")
    _queue("approved", _without([editor["email"]], by["email"]), cc, f"Approved: {name}", html, text, pid, name)


def changes_requested(pid: str, name: str, rv: dict):
    review, editor = rv["review"], rv["by"]
    by = review["by"]
    cc = _without(_mgmt_review(rv) + list(rv.get("reviewers") or {}) + _editors(pid), by["email"],
                  editor["email"])
    block_html, block_text = _comments_block(review)
    n = len(review.get("comments") or {}) + (1 if review.get("general") else 0)
    html, text = _page(
        tone="err", label="Changes requested", heading=f"{name} needs a few changes",
        intro=f"{by['name']} reviewed the datasheet and asked for the changes below. Make them, then send it for "
              "review again.",
        product=name,
        rows=_variant_of(pid) + [("Requested by", by["name"]), ("Requested on", fmt_ist(review["at"]))],
        extra_html=block_html, extra_text=block_text,
        button="Make the changes", url=mailer.link(f"/p/{pid}"),
        preheader=f"{by['name']} asked for {n} change{'s' if n != 1 else ''} to {name}.",
        why="You're receiving this as the editor of this datasheet, as one of its reviewers, or as management.")
    _queue("changes", _without([editor["email"]], by["email"]), cc, f"Changes requested: {name}", html, text,
                 pid, name)


def withdrawn(pid: str, name: str, cat: str, rv: dict, actor: dict):
    by = rv["by"]
    who = actor.get("name") or actor.get("email")
    to = _without(rv.get("approvers") or roles.approvers_for(cat), actor.get("email"))
    cc = _without(_mgmt_review(rv) + [by["email"]] + _editors(pid), actor.get("email"))
    html, text = _page(
        tone="muted", label="Withdrawn", heading=f"{name} no longer needs your approval",
        intro=f"{who} withdrew this datasheet from approval, so there's nothing for you to review. "
              "You'll get a new email if it's sent again.",
        product=name, category=cat,
        rows=_variant_of(pid) + [("Withdrawn by", who), ("Sent by", by["name"]), ("Sent on", fmt_ist(rv["at"]))],
        button="Open Awaiting approval", url=mailer.link("/approvals"),
        preheader=f"{who} withdrew {name} from approval.",
        why="You're receiving this as a reviewer it was sent to, as management, or as its editor.")
    _queue("withdrawn", to, cc, f"No longer needs approval: {name}", html, text, pid, name)


# ---------------------------------------------------------------- group requests (several datasheets at once)
def _list_block(title: str, lines: list):
    """A simple panel listing items: [(name, note)]."""
    rows = "".join(
        f'<tr><td style="padding:7px 12px;border-top:1px solid {LINE};font-family:{FONT};font-size:14px;font-weight:600;'
        f'color:{NAVY_DARK};white-space:nowrap;vertical-align:top">{escape(n)}</td>'
        f'<td style="padding:7px 12px;border-top:1px solid {LINE};font-family:{FONT};font-size:13px;color:{TEXT};'
        f'vertical-align:top;white-space:pre-wrap">{escape(t or "")}</td></tr>' for n, t in lines)
    html = (f'<tr><td style="padding:8px 32px 6px"><table role="presentation" width="100%" cellpadding="0" '
            f'cellspacing="0" style="border:1px solid {LINE};border-radius:10px">'
            f'<tr><td colspan="2" style="padding:10px 12px 8px;font-family:{FONT};font-size:12px;font-weight:700;'
            f'color:{MUTED};text-transform:uppercase;letter-spacing:.08em">{escape(title)}</td></tr>{rows}</table></td></tr>')
    text = f"\n{title.upper()}\n" + "".join(f"- {n}" + (f": {t}" if t else "") + "\n" for n, t in lines)
    return html, text


def _group_editors(g: dict) -> list:
    out = []
    for it in g["items"]:
        out += [e for e in _editors(it["id"]) if e not in out]
    return out


def submitted_group(gid: str, g: dict):
    by, cat, n = g["by"], g.get("category", ""), len(g["items"])
    from core import reviews
    from .state import S
    reg = reviews.load(S.work)
    asked = []
    for it in g["items"]:
        asked += [e for e in _asked(reg.get(it["id"]) or {}) if e not in asked]
    to = asked or g.get("approvers") or roles.approvers_for(cat)
    cc = _mgmt_review() + [by["email"]] + _group_editors(g)
    block_html, block_text = _list_block(f"{n} datasheets to review", [(i["name"], "") for i in g["items"]])
    html, text = _page(
        tone="action", label="Action needed", heading=f"{n} datasheets are waiting for your approval",
        intro=f"{by['name']} has sent {n} datasheets of the {g['family_name']} family together. Review them on one "
              "screen: approve all, or approve some and request changes on others.",
        product=f"{g['family_name']} family", category=cat,
        rows=[("Sent by", by["name"]), ("Sent on", fmt_ist(g["at"]))], note=g.get("note"), note_by=by["name"],
        extra_html=block_html, extra_text=block_text,
        button="Review the datasheets", url=mailer.link(f"/review-group/{gid}"),
        preheader=f"{by['name']} sent {n} {g['family_name']} datasheets for approval.",
        why="You're receiving this as a reviewer they were sent to, as management, or as an editor.")
    _queue("submitted", to, cc, f"Approval needed: {n} datasheets ({g['family_name']})", html, text,
                 g["family"], g["family_name"])


def group_decided(gid: str, g: dict):
    """Every datasheet of a group request is decided: one summary to the editor who sent it."""
    by = g["by"]
    label = {"approved": "Approved", "changes": "Changes requested", "withdrawn": "Withdrawn"}
    lines = []
    for it in g["items"]:
        d = g["decisions"].get(it["id"], {})
        note = f"{label.get(d.get('state'), '?')} by {(d.get('by') or {}).get('name', '')}"
        if d.get("state") == "changes":
            rv = reviews_get(it["id"])
            r = (rv or {}).get("review") or {}
            bits = ([r["general"]] if r.get("general") else []) + \
                [f"{SECTION_LABELS.get(k, k)}: {v}" for k, v in (r.get("comments") or {}).items()]
            if bits:
                note += "\n" + "\n".join(bits)
        lines.append((it["name"], note))
    n_ok = sum(1 for d in g["decisions"].values() if d.get("state") == "approved")
    n_ch = sum(1 for d in g["decisions"].values() if d.get("state") == "changes")
    tone = "ok" if n_ch == 0 else "err"
    block_html, block_text = _list_block("Outcome", lines)
    deciders = sorted({(d.get("by") or {}).get("email", "") for d in g["decisions"].values()} - {""})
    cc = [e for e in roles.management() + _group_editors(g) if e not in deciders]
    html, text = _page(
        tone=tone, label="Approved" if n_ch == 0 else "Changes requested",
        heading=f"{g['family_name']}: {n_ok} approved" + (f", {n_ch} need changes" if n_ch else ""),
        intro="All the datasheets you sent together have been reviewed."
              + (" Approved ones can be downloaded now." if n_ok else "")
              + (" Make the requested changes, then send those again." if n_ch else ""),
        product=f"{g['family_name']} family", category=g.get("category", ""),
        rows=[("Sent on", fmt_ist(g["at"]))], extra_html=block_html, extra_text=block_text,
        button="Open Awaiting approval", url=mailer.link("/approvals"),
        why="You're receiving this as the editor who sent these datasheets, or as management.")
    _queue("approved" if n_ch == 0 else "changes", [by["email"]], cc,
                 f"Approval result: {g['family_name']} ({n_ok} approved" + (f", {n_ch} need changes)" if n_ch else ")"),
                 html, text, g["family"], g["family_name"])


def withdrawn_group(gid: str, g: dict, taken: list, actor: dict):
    who = actor.get("name") or actor.get("email")
    to = _without(g.get("approvers") or roles.approvers_for(g.get("category", "")), actor.get("email"))
    cc = _without(_mgmt_review() + [g["by"]["email"]] + _group_editors(g), actor.get("email"))
    block_html, block_text = _list_block("Withdrawn", [(i["name"], "") for i in taken])
    html, text = _page(
        tone="muted", label="Withdrawn", heading=f"{g['family_name']} datasheets no longer need your approval",
        intro=f"{who} withdrew the datasheets below from approval, so there's nothing for you to review. "
              "You'll get a new email if they're sent again.",
        product=f"{g['family_name']} family", category=g.get("category", ""),
        rows=[("Withdrawn by", who), ("Sent by", g["by"]["name"]), ("Sent on", fmt_ist(g["at"]))],
        extra_html=block_html, extra_text=block_text,
        button="Open Awaiting approval", url=mailer.link("/approvals"),
        why="You're receiving this as a reviewer they were sent to, as management, or as an editor.")
    _queue("withdrawn", to, cc, f"No longer needs approval: {len(taken)} {g['family_name']} datasheets",
                 html, text, g["family"], g["family_name"])


def reviews_get(pid: str):
    from core import reviews
    from .state import S
    return reviews.get(S.work, pid)


def test_email(user: dict):
    """Settings > Email > Send a test email to me."""
    html, text = _page(
        tone="info", label="Test", heading="Email is working",
        intro="This is a test from Invendis Datasheet Builder. Approval emails will look like this one.",
        product="Test email",
        rows=[("Sent to", user.get("email")), ("Mode", mailer.MODE), ("From", mailer.SENDER or "(console mode)")],
        button="Open Datasheet Builder", url=mailer.link("/"),
        why="You asked for this test email in Settings > Email.")
    return mailer.queue("test", [user.get("email")], [], "Test email from Invendis Datasheet Builder", html, text)


def safely(fn, *args):
    """Never let an email problem break the action that triggered it."""
    try:
        fn(*args)
    except Exception as e:                      # noqa: BLE001
        print(f"MAIL not queued ({getattr(fn, '__name__', fn)}): {e}")
