"""A mail as text and as a harmless page; changes of the mailbox (docs/work/2027-01-01-mail-and-expenses)."""
from __future__ import annotations

import pytest

from hestia_common import mail_text
from providers import google
from providers.mail import MailGateway, MailNoModify

pytestmark = pytest.mark.unit

MAIL = """<html><head><style>.a{background:url(https://spy.example/x.png)} p{color:red}</style><script>alert(1)</script></head>
<body bgcolor="#eeeeee" onload="x()"><div style="display:none">hidden words</div><table><tr><td>Maglione</td><td></td><td>64,90 &euro;</td></tr></table>
<p onclick="x()">Ciao&nbsp;Anna</p><img src="https://shop.example/a.png" width="200"><img src="https://spy.example/open.gif" width="1" height="1">
<a href="javascript:alert(1)">bad</a><a href="https://shop.example/o">order</a><form action="https://bad.example"><input name="password"><b>inside</b></form>
<iframe src="https://bad.example"></iframe><svg><script>x</script></svg><img src="cid:logo"></body></html>"""


def test_the_text_is_what_a_person_reads():
    text = mail_text.to_text(MAIL)
    assert "Maglione | 64,90 €" in text and "Ciao Anna" in text
    assert not any(w in text for w in ("hidden", "alert", "color", "<"))


def test_the_page_runs_nothing_and_asks_nothing_outside():
    page, blocked = mail_text.to_page(MAIL, inline={"logo": "data:image/png;base64,AA=="})
    low = page.lower()
    assert blocked == 1 and "data:image/png;base64,AA==" in page and "inside" in page
    assert not any(w in low for w in ("<script", "onclick", "onload", "javascript:", "<form", "<input", "<iframe", "spy.example", "shop.example/a.png", "bad.example"))
    assert 'href="https://shop.example/o" target="_blank" rel="noopener noreferrer"' in page and "img-src data:;" not in low.split("https:")[0]
    with_pictures, blocked = mail_text.to_page(MAIL, pictures=True)
    assert blocked == 0 and "https://shop.example/a.png" in with_pictures and "open.gif" not in with_pictures    # the dot that spies: never


@pytest.mark.parametrize("code", ["<img src=x onerror=alert(1)>", "<style>@import 'https://a.example/x.css';</style>", "<p style=\"background:u\\72l(https://a.example)\">x</p>",
                                  "<base href=https://a.example>", "<meta http-equiv=refresh content='0;url=https://a.example'>", "<link rel=stylesheet href=https://a.example/x>",
                                  "<table background=https://a.example/x><tr><td>x</table>", "<svg onload=alert(1)>", "<math href=https://a.example>", "<video src=https://a.example>"])
def test_known_ways_out_are_closed(code):
    low = mail_text.to_page(code)[0].lower()
    assert "a.example" not in low and "alert" not in low and "onerror" not in low


def test_plain_mail_stays_and_code_sent_as_plain_is_read():
    assert mail_text.read("Ciao\n\n\n\nAnna", "") == "Ciao\n\nAnna"
    assert mail_text.read("<p>Buongiorno a tutti voi quanti</p>", "") == "Buongiorno a tutti voi quanti"


def test_a_link_that_hides_its_address_is_told():
    page = mail_text.to_page('<p><a href="https://login.bad.example/x">www.mybank.example</a> <a href="https://www.shop.example/o">shop.example</a></p>')[0]
    assert page.count("→") == 1 and "→ bad.example" in page


class _Call:
    def __init__(self, log, name): self.log, self.name = log, name
    def __call__(self, **kw): self.log.append((self.name, kw)); return self
    def execute(self): return {}


class _Service:
    def __init__(self): self.log = []
    def users(self): return self
    def messages(self): return self
    def __getattr__(self, name): return _Call(self.log, name)


@pytest.fixture()
def box(monkeypatch):
    gmail = google.GoogleMailProvider.__new__(google.GoogleMailProvider)
    gmail._service, gmail._init_error, gmail._scopes = _Service(), "", {google.GMAIL_READ_SCOPE, google.GMAIL_SEND_SCOPE}
    gateway = MailGateway()
    gateway._gmail = gmail
    return gateway, gmail


def test_without_the_permission_nothing_is_changed(box):
    gateway, gmail = box
    with pytest.raises(MailNoModify):
        gateway.change(["a"], "read")
    assert gmail._service.log == []


def test_read_archive_and_bin(box):
    gateway, gmail = box
    gmail._scopes.add(google.GMAIL_MODIFY_SCOPE)
    for what in ("read", "archive", "trash", "untrash"):
        gateway.change(["a", "b"], what)
    names = [n for n, _ in gmail._service.log]
    assert names == ["batchModify", "batchModify", "trash", "trash", "untrash", "untrash", "batchModify"] and "delete" not in names
    assert gmail._service.log[0][1]["body"] == {"ids": ["a", "b"], "addLabelIds": [], "removeLabelIds": ["UNREAD"]}
    assert gmail._service.log[-1][1]["body"]["addLabelIds"] == ["INBOX"]          # out of the bin it is seen again
