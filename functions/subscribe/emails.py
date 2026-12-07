"""The confirmation email. Colours match the blog theme (warm paper + amber)."""
from html import escape

PAPER = "#fffdfa"
SURFACE = "#f6f5f1"
BORDER = "#e7e4dd"
INK = "#1a1a18"
MUTED = "#76726a"
ACCENT = "#b4530a"


def confirm_email(confirm_url, site_url):
    subject = "Confirm your subscription to Lalit's blog"
    text = (
        "Hi,\n\n"
        "Someone (hopefully you) asked to get new posts from %(site)s by email.\n"
        "Confirm with this link and you're in:\n\n%(url)s\n\n"
        "The link works for 48 hours. If this wasn't you, ignore this email "
        "and nothing happens.\n\n- Lalit\n"
    ) % {"site": site_url, "url": confirm_url}

    url = escape(confirm_url, quote=True)
    html = """<!doctype html>
<html><body style="margin:0;padding:0;background:%(paper)s;">
<table role="presentation" width="100%%" cellpadding="0" cellspacing="0" style="background:%(paper)s;">
<tr><td align="center" style="padding:40px 16px;">
<table role="presentation" width="480" cellpadding="0" cellspacing="0" style="max-width:480px;width:100%%;background:%(paper)s;border:1px solid %(border)s;border-radius:16px;">
<tr><td style="padding:36px 36px 8px 36px;font-family:Georgia,'Times New Roman',serif;">
<div style="font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:%(accent)s;font-weight:600;">Lalit Bagga</div>
<h1 style="margin:14px 0 0 0;font-size:26px;line-height:1.25;color:%(ink)s;font-weight:700;">One click and you're in</h1>
</td></tr>
<tr><td style="padding:8px 36px 0 36px;font-family:Georgia,'Times New Roman',serif;font-size:17px;line-height:1.65;color:%(ink)s;">
<p style="margin:12px 0 0 0;">Thanks for wanting new posts by email. Confirm your address and I'll send you a note when something new goes live. Nothing else, no spam.</p>
</td></tr>
<tr><td style="padding:26px 36px 8px 36px;">
<a href="%(url)s" style="display:inline-block;background:%(accent)s;color:#ffffff;text-decoration:none;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;font-size:15px;font-weight:600;padding:13px 26px;border-radius:999px;">Confirm subscription</a>
</td></tr>
<tr><td style="padding:18px 36px 34px 36px;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;font-size:13px;line-height:1.6;color:%(muted)s;">
The link works for 48 hours. If this wasn't you, just ignore this email and nothing happens.
<div style="margin-top:14px;padding-top:14px;border-top:1px solid %(border)s;">Button not working? Paste this into your browser:<br><span style="word-break:break-all;color:%(ink)s;">%(url)s</span></div>
</td></tr>
</table>
</td></tr></table>
</body></html>""" % {
        "paper": PAPER,
        "border": BORDER,
        "ink": INK,
        "muted": MUTED,
        "accent": ACCENT,
        "url": url,
    }
    return subject, text, html
