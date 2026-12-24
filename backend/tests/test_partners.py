"""Brand partnerships: websites, mail servers and AI are MOCKED. No letter may leave without his press on that exact text."""
import json
import smtplib
from datetime import timedelta

import httpx
import pytest

from akgs import settings
from akgs.jobs import core, handlers  # noqa: F401
from akgs.models import IGAccount, Job, utcnow
from akgs.office import inbox, tools
from akgs.partners import engine, letters, mailbox, web
from akgs.partners.models import Company, Event, Letter, ensure
from akgs.policy import PolicyViolation

from .conftest import login

NEW = (utcnow() - timedelta(days=20)).strftime("%Y-%m-%d")
HOME = """<html><head><title>Grippo | Camera mounts for cars</title><meta property="og:site_name" content="Grippo"><meta name="description" content="Suction and magnetic camera mounts">
<link rel="apple-touch-icon" href="/icon.png"></head><body>Grippo makes a suction mount and a magnet clamp for your car.
<a href="https://www.instagram.com/grippo.mounts/">ig</a><a href="https://youtube.com/@grippo">yt</a>
<a href="/pages/ambassador">Become an ambassador</a><a href="/pages/contact">Contact</a><a href="/policies/shipping-policy">Shipping</a></body></html>"""
PAGES = {"/": HOME, "/pages/ambassador": "<p>Our ambassador program is open. We work with content creators. Write to partnerships@grippo.com</p>",
         "/pages/contact": "<p>support@grippo.com or other@gmail.com</p>", "/policies/shipping-policy": "<p>We ship to Kuwait, Bahrain and Oman.</p>",
         "/products.json": json.dumps({"products": [{"title": "Gift card", "handle": "g", "published_at": f"{NEW}T00:00:00Z", "variants": [{"price": "50"}]},
                                                    {"title": "Grippo Z1 Suction Mount", "handle": "z1", "published_at": f"{NEW}T00:00:00Z", "variants": [{"price": "99.00"}], "images": [{"src": "https://cdn.x/z1.jpg"}]}]})}


@pytest.fixture
def sites(db, monkeypatch):
    ensure(db)
    monkeypatch.setattr(web, "WAIT", 0)
    s = {"grippo.com": dict(PAGES)}
    hits = []

    def handle(r: httpx.Request):
        hits.append(str(r.url))
        p = s.get(r.url.host, {}).get(r.url.path)
        return httpx.Response(200, text=p) if p is not None else httpx.Response(404)
    monkeypatch.setattr(web, "TRANSPORT", httpx.MockTransport(handle))
    s["hits"] = hits
    settings.set_(db, "partners.ready", True)
    settings.set_(db, "partners.round", 2)
    db.add(IGAccount(ig_user_id="u", username="akhuzai", login_type="facebook", token_secret_name="t", followers_count=17000, is_active=True)) if hasattr(IGAccount, "is_active") else db.add(IGAccount(ig_user_id="u", username="akhuzai", login_type="facebook", token_secret_name="t", followers_count=17000))
    db.commit()
    return s


@pytest.fixture
def company(db, sites):
    c = engine.add(db, "Grippo", "grippo.com", "mount", "Startup: test")
    assert engine.examine(db, c), c.note
    db.commit()
    return c


class Post:
    def __init__(self):
        self.sent, self.fail = [], None

    def __call__(self, host):
        return self

    def login(self, a, p):
        if p != "app-pass":
            raise smtplib.SMTPAuthenticationError(535, b"no")

    def send_message(self, m):
        if self.fail:
            raise self.fail
        self.sent.append(m)

    def quit(self):
        pass


class Imap:
    def __init__(self):
        self.mails, self.selected = [], []

    def __call__(self, host):
        return self

    def login(self, a, p):
        pass

    def logout(self):
        pass

    def folders(self):
        return [b'(\\HasNoChildren \\Sent) "/" "Sent Mail"']

    def examine(self, f):
        self.selected.append(f)
        return True

    def search(self, *crit):
        q = crit[-1].strip('"').lstrip("@")
        return [i for i, m in enumerate(self.mails, 1) if q in m.split("\n")[0]] if "Sent" not in self.selected[-1] else []

    def fetch(self, n):
        return self.mails[n - 1].encode()


@pytest.fixture
def mail(db, monkeypatch):
    p, i = Post(), Imap()
    monkeypatch.setattr(mailbox, "SMTP", p)
    monkeypatch.setattr(mailbox, "IMAP", i)
    mailbox.connect(db, "ali@gmail.com", "app-pass")
    db.commit()
    p.imap = i
    return p


def ok(db, lt, how="mail", **kw):
    r = engine.approve(db, lt.id, subject=kw.get("subject", lt.subject), body=kw.get("body", lt.body), address=kw.get("address", lt.address), how=how)
    db.commit()
    return r


# --- websites
def test_facts_come_from_their_own_pages(company):
    d = company.data
    assert company.stage == "found" and company.handles == ["grippo.mounts"]
    assert d["emails"][0]["address"] == "partnerships@grippo.com" and d["emails"][0]["page"].endswith("/pages/ambassador")
    assert all("gmail" not in e["address"] for e in d["emails"])
    assert d["shipping"]["bahrain"] is True and d["creators"]["kind"] == "creators"
    assert [p["title"] for p in d["products"]] == ["Grippo Z1 Suction Mount"]
    assert company.score >= 90 and company.score == max(0, min(100, sum(r["points"] for r in company.reasons)))


def test_unproven_or_missing_website_is_never_an_opportunity(db, sites):
    sites["zeta.com"] = {"/": "<title>Zeta law office</title><p>Lawyers since 1950</p>"}
    a, b = engine.add(db, "Zeta", "zeta.com", "mount", "x"), engine.add(db, "Nowhere", "nowhere.com", "mount", "x")
    assert not engine.examine(db, a) and not engine.examine(db, b)
    assert a.stage == b.stage == "unverified" and engine.write_first(db, a) is None


def test_robots_and_unsafe_addresses(sites, monkeypatch):
    sites["grippo.com"]["/robots.txt"] = "User-agent: *\nDisallow: /pages/"
    d = web.examine("Grippo", "grippo.com", ("mount", "magnet"))
    assert not any("/pages/" in h for h in sites["hits"]) and d["emails"] == []
    monkeypatch.setattr(web, "TRANSPORT", None)
    for h in ("localhost", "127.0.0.1", "192.168.100.1"):
        with pytest.raises(web.Unreachable):
            web.Site(h)._raw(f"https://{h}/")
    with pytest.raises(web.Unreachable):
        web.Site("grippo.com")._raw("http://grippo.com/")


def test_shipping_refusal_and_unknown():
    assert web.shipping([("u", "<p>We currently do not ship to Bahrain.</p>")])["bahrain"] is False
    assert web.shipping([("u", "<p>Free worldwide shipping</p>")])["worldwide"] is True
    assert web.shipping([("u", "<p>Fast delivery</p>")]) == {"bahrain": None}


# --- no company twice
def test_duplicates_and_current_partners(db, sites):
    settings.set_(db, "partners.ready", None)
    settings.set_(db, "partners.round", None)
    engine.prepare(db)
    n = db.query(Company).count()
    engine.prepare(db)
    assert db.query(Company).count() == n > 70
    assert engine.find(db, "Insta360").stage == "partner" and engine.find(db, None, None, "@theghostmount").stage == "partner"
    for name, dom, h in (("Insta 360 Official", None, ()), ("Other name", "https://www.insta360.com/ae", ()), ("Third", None, ("theghostmount",)), ("RaceBox Ltd", None, ())):
        assert engine.add(db, name, dom, "camera", "x", handles=h) is None, name
    assert engine.write_first(db, engine.find(db, "Insta360")) is None


def test_same_instagram_under_another_name(db, company, sites):
    sites["grippostore.com"] = dict(PAGES)
    c = engine.add(db, "Zygote", "grippostore.com", "mount", "x")
    sites["grippostore.com"]["/"] = HOME.replace("Grippo ", "Zygote ").replace('content="Grippo"', 'content="Zygote"')
    assert not engine.examine(db, c) and c.stage == "unverified"


def test_blacklist_stays(db, company):
    lt = engine.write_first(db, company)
    engine.move(db, company, "blacklisted")
    assert lt.status == "dropped" and engine.write_first(db, company) is None
    assert engine.add(db, "Grippo Official", None, "mount", "x") is None
    assert engine.add(db, "New name", "shop.grippo.com", "mount", "x") is None


# --- letters
def test_first_letter_follows_his_model_and_opens_the_door(db, company):
    f = {"followers": 17594, "views_90d": 11264592, "best": "https://www.instagram.com/reel/x/"}
    x = letters.first(company, f)
    for w in ("Hey Grippo team! 👋", "since 2009", "over 17K followers", "over 11 million views in the past 90 days", "real-world use", "Akhuzai"):
        assert w in x["body"], w
    a = letters.first(company, f, "ar")["body"]
    for w in ("هلا فريق Grippo، يعطيكم العافية", "معاكم علي الرمضان (Akhuzai)", "أكثر من 17 ألف متابع", "أكثر من 11 مليون مشاهدة", "واستخدامي الفعلي له"):
        assert w in a, w
    for body in (a, x["body"]):                                   # no single product, date, number of videos or begging
        assert "Z1" not in body and not letters.re.search(r"free|مجان|same day|نفس اليوم|\b\d+ (?:reels|videos)", body, letters.re.I)
        assert letters.check(body, f, "first") == {"stop": [], "warn": []}
    assert letters.check(x["body"].replace("17K", "37K"), f, "first")["warn"] and letters.check(a.replace("11 مليون", "20 مليون"), f, "first")["warn"]
    assert letters.short_number(1_250_000)[0] == "1.2 million" and letters.short_number(940)[0] == "940"
    assert letters.check(x["body"], f, "first") == {"stop": [], "warn": []}
    assert "views in" not in letters.first(company, {"followers": None, "views_90d": None})["body"]


def test_check_finds_holes_promises_and_invented_numbers():
    c = letters.check("Hello, customs are yours. I guarantee 500K views. My price is [PRICE] and I live in block 804.", {"followers": 17000}, "first")
    assert c["stop"] and len(c["warn"]) >= 3


def test_nothing_leaves_without_his_press(db, company, mail):
    lt = engine.write_first(db, company)
    db.commit()
    engine.send_due(db)
    assert mail.sent == [] and lt.status == "draft"
    lt.status = "approved"                                       # approved without a recorded press
    db.commit()
    with pytest.raises(PolicyViolation):
        engine.send_due(db)
    assert mail.sent == []


def test_sends_exactly_what_he_approved_once(db, company, mail):
    lt = engine.write_first(db, company)
    ok(db, lt, body=lt.body + "\n\nPS: see you at the track")
    assert engine.send_due(db) == {"sent": 1, "failed": 0}
    engine.send_due(db)
    assert len(mail.sent) == 1 and mail.sent[0]["To"] == "partnerships@grippo.com" and "PS: see you" in mail.sent[0].get_content()
    assert company.stage == "contacted" and engine.write_first(db, company) is None
    with pytest.raises(ValueError):
        ok(db, lt)


def test_hole_missing_mail_and_daily_limit(db, company, mail):
    lt = engine.write_first(db, company)
    with pytest.raises(ValueError):
        ok(db, lt, body=lt.body + " [PRICE]")
    for i in range(engine.DAY_MAX):
        db.add(Letter(company_id=999, kind="first", status="sent", how="mail", approved_at=utcnow()))
    db.commit()
    with pytest.raises(ValueError):
        ok(db, lt)
    mailbox.disconnect(db)
    with pytest.raises(ValueError):
        ok(db, lt)
    ok(db, lt, how="hand")
    assert lt.status == "sent" and company.stage == "contacted" and mail.sent == []


def test_interrupted_letter_is_never_sent_again(db, company, mail):
    lt = engine.write_first(db, company)
    ok(db, lt)
    mail.fail = smtplib.SMTPServerDisconnected("gone")
    assert engine.send_due(db)["failed"] == 1 and lt.status == "unsure"
    mail.fail = None
    assert engine.send_due(db)["sent"] == 0 and mail.sent == []
    lt.status = "sending"
    db.commit()
    engine.send_due(db)
    assert lt.status == "unsure" and mail.sent == []


def test_refused_letter_comes_back_to_him(db, company, mail):
    lt = engine.write_first(db, company)
    ok(db, lt)
    mail.fail = smtplib.SMTPRecipientsRefused({"x": (550, b"no such user")})
    engine.send_due(db)
    assert lt.status == "draft" and lt.approved_at is None and lt.info["error"]


def test_password_is_not_in_settings(db, mail):
    assert "app-pass" not in json.dumps(settings.get(db, mailbox.K)) and mailbox.state(db)["connected"]
    with pytest.raises(ValueError):
        mailbox.connect(db, "ali@gmail.com", "wrong")


# --- follow-up
def test_two_followups_then_quiet(db, company, mail):
    lt = engine.write_first(db, company)
    ok(db, lt)
    engine.send_due(db)
    assert engine.followups(db) == 0
    for n in (1, 2):
        for x in db.query(Letter).filter(Letter.status == "sent"):
            x.sent_at = utcnow() - timedelta(days=30)
        assert engine.followups(db) == 1 and engine.followups(db) == 0
        f = engine.drafts(db, company).one()
        assert f.kind == "followup" and f.reply_to
        ok(db, f)
        engine.send_due(db)
    for x in db.query(Letter).filter(Letter.status == "sent"):
        x.sent_at = utcnow() - timedelta(days=30)
    assert engine.followups(db) == 0 and company.stage == "later"


# --- answers
@pytest.mark.parametrize("text,key,bad", [
    ("We can offer you 40% off your order.", "discount", True), ("Please buy the product first and we will reimburse you after the video.", "refund", True), ("You would pay for shipping and customs.", "shipping", True),
    ("Import duties are the recipient's responsibility.", "shipping", True), ("We need full usage rights in perpetuity.", "rights", True), ("Can you share your shipping address?", "address", False),
    ("What is your rate card?", "paid", False), ("Unfortunately we are at capacity.", "no", False), ("We require 5 reels.", "many", True)])
def test_answers_are_understood(text, key, bad):
    a = letters.analyse(text + "\n\nOn Mon, Dec 1, 2026 Ali wrote:\n> customs or taxes would be on your side, no deposit")
    assert key in [f["key"] for f in a["found"]] and bool(a["against_his_terms"]) is bad
    assert "deposit" not in [f["key"] for f in a["found"]]


def test_reads_only_that_company_and_prepares_a_reply(db, company, mail):
    lt = engine.write_first(db, company)
    ok(db, lt)
    engine.send_due(db)
    now = utcnow().strftime("%a, %d %b %Y %H:%M:%S +0000")
    mail.imap.mails = [f"From: Bank <a@bank.com>\nSubject: private\nMessage-ID: <1>\nDate: {now}\n\nsecret",
                       f"From: Sam <sam@grippo.com>\nSubject: Re: hello\nMessage-ID: <2>\nDate: {now}\n\nWe'd love to! Please send your shipping address. Customs are your responsibility.",
                       f"From: Fake <x@grippo.com.evil.io>\nSubject: hi\nMessage-ID: <3>\nDate: {now}\n\nhello"]
    assert engine.check_mail(db)["new"] == 1 and engine.check_mail(db)["new"] == 0
    assert company.stage == "talking" and db.query(Letter).filter(Letter.kind == "in").count() == 1
    r = engine.drafts(db, company).one()
    assert r.kind == "answer" and r.address == "sam@grippo.com" and r.reply_to == "<2>" and "duties paid" in r.body
    assert r.info["stop"], "his address is a hole that only he can fill"
    with pytest.raises(ValueError):
        ok(db, r)
    assert len(mail.sent) == 1


# --- the round by itself, and the rest of the app
def test_round_prepares_but_sends_nothing(db, sites, mail):
    engine.add(db, "Grippo", "grippo.com", "mount", "Startup")
    db.commit()
    core.enqueue(db, "partners_scan", {})
    db.commit()
    j = db.query(Job).filter(Job.kind == "partners_scan").one()
    r = engine.scan(db)
    assert j and r["proven"] == 1 and r["letters"] == 1 and mail.sent == []
    assert any(i["id"] == "partners" for i in inbox.view(db)["items"])
    assert engine.overview(db)["waiting_for_him"][0]["company"] == "Grippo"
    assert "partnerships" in tools.READING


def test_old_mails_with_them_stop_the_first_letter(db, sites, mail):
    engine.add(db, "Grippo", "grippo.com", "mount", "Startup")
    mail.imap.mails = ["From: Sam <sam@grippo.com>\n\nold"]
    r = engine.scan(db)
    assert r["letters"] == 0 and db.query(Company).one().data["mails_before"] == 1


def test_new_names_from_news_need_the_headline_and_a_website(db, sites, monkeypatch):
    from akgs.ai import router
    from akgs.intel import external
    monkeypatch.setattr(external, "_fetch", lambda u: b"x")
    monkeypatch.setattr(external, "parse_feed", lambda b: [{"title": "Grippo launches a magnetic mount on Kickstarter"}])
    monkeypatch.setattr(router, "available", lambda *a: True)

    class R:
        data = {"companies": [{"name": "Grippo", "category": "mount", "line": 1}, {"name": "Invented Co", "category": "mount", "line": 1}, {"name": "Grippo", "category": "mount", "line": 99}]}
    monkeypatch.setattr(router, "call", lambda *a, **k: R)
    assert engine.discover(db)["added"] == 1
    c = db.query(Company).one()
    assert c.name == "Grippo" and "Kickstarter" in c.source and c.stage == "queued"


def test_page(client, sites, db, mail):
    login(client)
    r = client.post("/api/partners", json={"name": "Grippo", "website": "grippo.com", "category": "mount"})
    assert r.status_code == 200 and r.json()["stage"] == "found"
    i = r.json()["id"]
    assert client.post("/api/partners", json={"name": "Grippo Inc", "website": "x.com", "category": "mount"}).status_code == 400
    lt = client.post(f"/api/partners/{i}/write").json()
    b = {"subject": lt["subject"], "body": lt["body"], "address": lt["address"], "how": "mail"}
    assert client.post(f"/api/partners/letters/{lt['id']}/approve", json=b).json()["status"] == "approved"
    db.expire_all()
    assert db.query(Job).filter(Job.kind == "partners_send").count() == 1
    d = client.get(f"/api/partners/{i}").json()
    assert d["events"] and d["reasons"] and d["letters"]
    assert client.post(f"/api/partners/{i}/stage", json={"stage": "nonsense"}).status_code == 400
    assert client.post(f"/api/partners/{i}/stage", json={"stage": "shipping", "note": "DHL"}).json()["stage"] == "shipping"
    assert "password" not in client.get("/api/partners").text


def test_pictures_are_redrawn_and_only_from_their_site(client, sites, db, company, monkeypatch):
    import io

    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (900, 600), "red").save(b, "JPEG")
    monkeypatch.setattr(web, "TRANSPORT", httpx.MockTransport(lambda r: httpx.Response(200, content=b.getvalue() if r.url.host == "cdn.x" else b"<svg/>")))
    login(client)
    r = client.get(f"/api/partners/{company.id}/picture/0")
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG" and Image.open(io.BytesIO(r.content)).size == (240, 160)
    assert client.get(f"/api/partners/{company.id}/picture/logo").status_code == 404 and client.get(f"/api/partners/{company.id}/picture/9").status_code == 404


def test_tables_come_back_after_a_restore_and_during_a_write(db):
    from sqlalchemy import text
    ensure(db)
    db.commit()
    for t in ("partner_companies", "partner_letters", "partner_events"):
        db.execute(text(f"DROP TABLE {t}"))
    settings.set_(db, "ui.x", 1)                                 # a write is open
    assert engine.overview(db)["stages"] == {}
    db.commit()


def test_robots_rules():
    r = web.Robots("User-agent: a\nUser-agent: *\nDisallow: /admin\nDisallow: /*?q=\nAllow: /admin/open\nDisallow: /x$\n\nUser-agent: Bad\nDisallow: /")
    u = "https://s.com"
    assert r.allowed(u) and r.allowed(u + "/admin/open") and r.allowed(u + "/xy") and not r.allowed(u + "/admin") and not r.allowed(u + "/s?q=1") and not r.allowed(u + "/x")
    assert not web.Robots("User-agent: AKGrowthStudio\nDisallow: /").allowed(u + "/a") and web.Robots("").allowed(u)


def test_imap_client_speaks_the_protocol_and_never_opens_for_writing():
    import socket
    import threading

    from akgs.partners import imap
    a, b = socket.socketpair()
    seen = []

    def server():
        f = b.makefile("rb")
        b.sendall(b"* OK ready\r\n")
        for ln in f:
            tag, cmd = ln.decode().strip().split(" ", 1)
            seen.append(cmd)
            if "wrong" in cmd or '"Nope"' in cmd:
                b.sendall(f"{tag} NO refused\r\n".encode())
                continue
            if cmd.startswith("LIST"):
                b.sendall(b'* LIST (\\HasNoChildren \\Sent) "/" "[Gmail]/Sent Mail"\r\n')
            if cmd.startswith("SEARCH"):
                b.sendall(b"* SEARCH 3 7\r\n")
            if cmd.startswith("FETCH"):
                b.sendall(b"* 3 FETCH (BODY[] {11}\r\nFrom: x\r\n\r\n)\r\n")
            b.sendall(f"{tag} OK done\r\n".encode())

    class Ctx:
        def wrap_socket(self, s, server_hostname):
            return a
    threading.Thread(target=server, daemon=True).start()
    old, imap.socket = imap.socket, type("S", (), {"create_connection": staticmethod(lambda *x: None)})
    try:
        c = imap.Client("h", context=Ctx())
    finally:
        imap.socket = old
    c.login("me", 'p"w')
    assert b"Sent Mail" in c.folders()[0] and c.examine("INBOX") and not c.examine("Nope")
    assert c.search("FROM", imap.quote("a.com")) == [3, 7] and c.fetch(3) == b"From: x\r\n\r\n"
    with pytest.raises(imap.ImapError):
        c.login("me", "wrong")
    with pytest.raises(imap.ImapError):
        imap.quote("a\r\nA9 DELETE x")
    c.logout()
    assert 'LOGIN "me" "p\\"w"' in seen and not any(s.startswith(("SELECT", "STORE", "DELETE")) for s in seen)


def test_chooses_what_suits_him_not_the_newest():
    ps = [{"title": t, "date": d, "type": ""} for t, d in (("Ulanzi U-Rig Pro Smartphone Video Rig", NEW), ("Mirror Bracket #289", NEW), ("SC-02 Triple Suction Car Mount for Action Camera", "2025-01-01"), ("Memory Card Case", NEW), ("Desk Light", NEW))]
    assert "Suction Car Mount" in letters.pick({"products": ps}, "mount")["title"]
    assert letters.pick({"products": ps[:2]}, "mount") is None


def test_product_links_and_short_brand_names(db, sites):
    sites["spinn.design"] = {"/": '<title>SPINN - camera carrying</title><p>magnet mount clamp</p><a href="/product/swift-lock">Swift-Lock Magnetic Mount</a><a href="/product/swift-lock">Buy now</a><a href="/product/category/x/">All mounts</a>'}
    c = engine.add(db, "SPINN Design", "spinn.design", "mount", "x")
    assert engine.examine(db, c), c.note
    assert [p["title"] for p in c.data["products"]] == ["Swift-Lock Magnetic Mount"] and c.data["products"][0]["date"] is None


def test_he_corrects_a_wrong_website(client, sites, db):
    login(client)
    r = client.post("/api/partners", json={"name": "Grippo", "website": "wrong.com", "category": "mount"}).json()
    assert r["stage"] == "unverified"
    r2 = client.post("/api/partners", json={"name": "Grippo", "website": "https://grippo.com/", "category": "mount"}).json()
    assert r2["id"] == r["id"] and r2["stage"] == "found"
    d = client.get(f"/api/partners/{r2['id']}").json()
    assert d["data"]["products"][0]["n"] == 0


# --- his list, two languages, agents, accounts (23 Dec 2026)
NUMBER = "+973 30000001"


def test_his_list_is_in_once_and_agents_wait_for_the_brand(db, sites):
    settings.set_(db, "partners.ready", None)
    settings.set_(db, "partners.round", None)
    engine.prepare(db)
    from akgs.partners.wishlist import rows
    assert len(rows()) > 110 and all(engine.find(db, w["name"]) for w in rows())
    assert len({c.key for c in db.query(Company)}) == db.query(Company).count()
    a, b = engine.find(db, "Meguiar's"), engine.find(db, "Meguiar's Bahrain")
    assert a.id != b.id and a.data["country"] == "USA" and b.data["country"] == "Bahrain"
    a.stage = b.stage = "found"
    assert engine.write_first(db, b) is not None and engine.write_first(db, a) is None and engine.relative(db, a).id == b.id


def test_two_languages_and_only_the_shown_one_leaves(db, company, mail):
    settings.set_(db, engine.K_PHONE, NUMBER)
    lt = engine.write_first(db, company)
    ar, en = lt.info["ar"]["body"], lt.info["en"]["body"]
    assert lt.info["lang"] == "en" and lt.body == en and NUMBER in en and NUMBER in ar
    assert "هلا فريق Grippo" in ar
    assert not lt.info["warn"], "his own number is no warning"
    assert letters.check(ar + " 39999999", {"phone": NUMBER}, "first")["warn"] and not letters.check(ar, {"phone": NUMBER, **engine.facts(db)}, "first")["warn"]
    engine.approve(db, lt.id, subject=lt.info["ar"]["subject"], body=ar, address=lt.address, how="mail", lang="ar")
    db.commit()
    engine.send_due(db)
    assert len(mail.sent) == 1 and "هلا فريق" in mail.sent[0].get_content() and "Hey Grippo" not in mail.sent[0].get_content()
    for x in db.query(Letter).filter(Letter.status == "sent"):
        x.sent_at = utcnow() - timedelta(days=30)
    engine.followups(db)
    assert "أذكركم" in engine.drafts(db, company).one().body


def test_shops_in_bahrain_get_arabic_without_customs(db, company):
    company.data = {**company.data, "country": "Bahrain"}
    b = letters.both(company, {})
    assert b["lang"] == "ar" and "الجمارك" not in b["ar"]["body"]


def test_every_kind_has_words_in_both_languages(db, company):
    from akgs.partners.catalog import CATEGORIES
    from akgs.partners.wishlist import ARABIC
    assert set(CATEGORIES) <= set(ARABIC)
    seen = set()
    for k in CATEGORIES:
        for n in range(4):
            c = Company(id=n, name="X", category=k, data={"country": "Bahrain"} if n % 2 else {})
            for lang in ("ar", "en"):
                x = letters.first(c, {}, lang)
                assert letters.check(x["body"], {}, "first") == {"stop": [], "warn": []}, (k, x["body"])
                seen.add(x["body"])
    assert len(seen) == len(CATEGORIES) * 8 and set(CATEGORIES) <= set(letters.NEED)


@pytest.mark.parametrize("text,key,bad", [("نقدر نعطيك خصم 30%", "discount", True), ("نعطيك الجهاز وترجع لنا المنتج بعد أسبوع", "loan", True), ("We can send a loaner unit for two weeks", "loan", True), ("الشحن عليك والباقي علينا", "shipping", True), ("تشتري المنتج ونرجع لك المبلغ", "refund", True), ("نعتذر، ما عندنا مجال الحين", "no", False), ("موافقين، شنو عنوانك؟", "address", False), ("نبي حقوق الاستخدام كاملة", "rights", True)])
def test_arabic_answers(db, company, mail, text, key, bad):
    a = letters.analyse(text)
    assert key in [f["key"] for f in a["found"]] and bool(a["against_his_terms"]) is bad
    engine.take_in(db, company, sender="", subject="رد", text=text, message_id=None, at=utcnow())
    assert ("هلا فريق" in engine.drafts(db, company).one().body) == letters.is_arabic(text)


class Meta:
    def __init__(self, accounts):
        self.accounts, self.asked = accounts, []

    def business_discovery(self, uid, u):
        self.asked.append(u)
        if u not in self.accounts:
            raise RuntimeError("Invalid user id")
        return {"business_discovery": {"username": u, "followers_count": 900, **self.accounts[u]}}


def test_shop_without_website_is_found_by_its_account_and_says_so(db, sites):
    c = engine.add(db, "Curven Store", None, "shop", "من قائمتك")
    c.data = {"country": "Bahrain"}
    m = Meta({"curvenbh": {"name": "Curven", "biography": "Cameras in Manama, Bahrain. sales@curven.example"}})
    assert engine.examine(db, c, m, "1") and c.stage == "found" and c.data["account"] == "by name" and c.handles == ["curvenbh"]
    assert c.data["emails"][0]["address"] == "sales@curven.example" and c.data["products"] == [] and c.data["country"] == "Bahrain"
    assert any(r["points"] < 0 for r in c.reasons)
    d = engine.add(db, "Nexcel", None, "shop", "من قائمتك")
    d.data = {"country": "Bahrain"}
    m2 = Meta({"nexcel": {"name": "Nexcel Paris", "biography": "Fashion, Paris"}})
    assert not engine.examine(db, d, m2, "1") and d.stage == "unverified" and len(m2.asked) <= 5


def test_account_with_a_proven_website_counts_as_confirmed(db, sites):
    c = engine.add(db, "Grippo", None, "mount", "من قائمتك", handles=["grippo.mounts"])
    assert engine.examine(db, c, Meta({"grippo.mounts": {"name": "Grippo", "biography": "mounts", "website": "https://grippo.com/"}}), "1")
    assert c.domain == "grippo.com" and c.data["account"] == "website" and c.data["products"]


def test_first_round_letters_are_written_again(db, company):
    lt = engine.write_first(db, company)
    settings.set_(db, "partners.round", None)
    engine.prepare(db)
    assert lt.status == "dropped" and lt.info["replaced"] and company.stage == "queued"
    assert engine.examine(db, company) and engine.write_first(db, company) is not None


def test_page_buttons_phone_and_account(client, sites, db, company):
    login(client)
    assert client.post("/api/partners/phone", json={"phone": NUMBER}).json()["phone"] == NUMBER
    r = client.get("/api/partners").json()
    row = next(c for c in r["companies"] if c["id"] == company.id)
    assert {"country", "instagram", "latest", "idea", "price", "asks", "last_contact", "answers"} <= set(row) and row["idea"]
    assert client.post(f"/api/partners/{company.id}/stage", json={"stage": "contacted", "note": "2025"}).json()["stage"] == "contacted"
    db.expire_all()
    assert engine.followups(db) == 0 and engine.write_first(db, company) is None
    assert client.post(f"/api/partners/{company.id}/stage", json={"stage": "partner"}).json()["stage"] == "partner"
    x = client.post("/api/partners", json={"name": "Mr. Shine", "instagram": "@mrshine.bh", "category": "care"}).json()
    assert x["stage"] == "queued" and db.query(Job).filter(Job.kind == "partners_scan").count() == 1
    assert client.post("/api/partners", json={"name": "Nobody", "category": "care"}).status_code == 400


def test_shop_titles_are_cleaned():
    assert web.clean_title("New BIWIN M100 SSD 512GB BHD 29.000 VAT inclusive") == "BIWIN M100 SSD 512GB"
    assert web.clean_title("New Launch 32% OFF Apple Watch Series 11 with ") == "Apple Watch Series 11" and web.clean_title("Magnetic Mount") == "Magnetic Mount"


def test_companies_he_named_get_a_letter_without_a_high_score(db, sites):
    c = engine.add(db, "Curven Store", None, "shop", "من قائمتك", handles=["curvenbh"])
    c.data = {"country": "Bahrain", "his": True}
    db.commit()
    r = engine.scan(db, Meta({"curvenbh": {"name": "Curven", "biography": "Cameras, Bahrain"}}), "1")
    assert r["letters"] == 1 and c.score < engine.HIGH - 10
    lt = engine.drafts(db, c).one()
    assert lt.address is None and "هلا فريق Curven" in lt.body


def test_marked_as_sent_by_mistake_comes_back(client, sites, db, company):
    login(client)
    lt = engine.write_first(db, company)
    db.commit()
    b = {"subject": lt.subject, "body": lt.body, "address": None, "how": "hand"}
    assert client.post(f"/api/partners/letters/{lt.id}/approve", json=b).json()["status"] == "sent"
    db.expire_all()
    assert not any("انرسلت:" in e.text for e in db.query(Event).filter(Event.company_id == company.id)), "the app did not send it and must not say so"
    assert client.post(f"/api/partners/letters/{lt.id}/settle", json={"sent": False}).json()["status"] == "draft"
    db.expire_all()
    assert company.stage == "found" and lt.sent_at is None


def test_sharaf_letter_returns_in_the_new_words_and_rules_reach_the_memory(db, sites, monkeypatch):
    from akgs.office import memory
    c = engine.find(db, "Sharaf DG Bahrain") or engine.add(db, "Sharaf DG Bahrain", "bahrain.sharafdg.com", "shop", "من قائمتك")
    c.stage, c.data = "contacted", {"country": "Bahrain", "his": True}
    lt = Letter(company_id=c.id, kind="first", status="sent", how="hand", sent_at=utcnow(), subject="New Launch 32% OFF", body="old", info={"lang": "en", "en": {"subject": "New Launch 32% OFF", "body": "old"}})
    db.add(lt)
    settings.set_(db, "partners.round", 2)
    db.commit()
    engine.prepare(db)
    assert c.stage == "found" and lt.status == "draft" and "هلا فريق Sharaf DG Bahrain" in lt.body and "32%" not in lt.subject
    assert sum(m.key.startswith("rule:partners-") for m in memory.recall(db)) == 4
    settings.set_(db, "partners.ready", True)
    n = db.query(Letter).count()
    engine.prepare(db)
    assert db.query(Letter).count() == n


def test_his_correction_is_used_in_the_next_letters(client, sites, db, company):
    login(client)
    lt = engine.write_first(db, company)
    other = engine.add(db, "Clampix", None, "mount", "x")
    other.data, other.stage = {}, "found"
    kept = engine.add(db, "Holdon", None, "mount", "x")
    kept.data, kept.stage = {}, "found"
    o, h = engine.write_first(db, other), engine.write_first(db, kept)
    db.commit()
    mine = h.body + "\n\nmy own line"
    client.post(f"/api/partners/letters/{h.id}/save", json={"subject": h.subject, "body": mine, "lang": "en"})
    body = lt.body.replace("Hey Grippo team! 👋", "Hello Grippo team, hope you are well!")
    client.post(f"/api/partners/letters/{lt.id}/save", json={"subject": lt.subject, "body": body, "lang": "en"})
    client.post(f"/api/partners/letters/{lt.id}/approve", json={"subject": lt.subject, "body": body, "how": "hand", "lang": "en"})
    db.expire_all()
    assert o.body.startswith("Hello Clampix team, hope you are well!") and h.body == mine
    assert not letters.lessons(company, "Hey there my friends", "Call me on 39999999 my friends")


def test_a_name_or_a_promise_to_one_company_never_reaches_the_next(db, company):
    was = letters.first(company, {}, "en")["body"].split("\n\n")
    now = [was[0].replace("Grippo", "GRIPPO"), *was[1:-2], "If you like the idea, I can pass by the store to talk about it.", was[-1]]
    assert letters.lessons(company, "\n\n".join(was), "\n\n".join(now)) == {}
    old = {"Hey {name} team! 👋": "Hey CHARGERY team! 👋", was[-2]: now[-2]}                 # what was already kept before this rule
    assert letters.first(company, {}, "en", old)["body"].split("\n\n") == was


def test_one_press_copies_opens_and_records(client, sites, db, company, monkeypatch):
    from akgs.api import routes_partners as rp
    login(client)
    lt = engine.write_first(db, company)
    db.commit()
    ran = []
    monkeypatch.setattr(rp.sys, "platform", "darwin")
    monkeypatch.setattr(rp, "client_ip", lambda r: "127.0.0.1")
    monkeypatch.setattr(rp, "_mac", lambda cmd, text=None: ran.append((cmd, text)) or True)
    b = {"subject": lt.subject, "body": lt.body, "address": None}
    r = client.post(f"/api/partners/letters/{lt.id}/chat", json=b).json()
    assert r["copied"] and r["opened"] and r["status"] == "sent" and r["how"] == "hand" and r["info"]["opened"]
    assert ran == [(["/usr/bin/pbcopy"], lt.body), (["/usr/bin/open", "https://ig.me/m/grippo.mounts"], None)]
    assert client.post(f"/api/partners/letters/{lt.id}/chat", json=b).status_code == 400 and len(ran) == 2, "never twice"
    r = client.post(f"/api/partners/letters/{lt.id}/settle", json={"sent": False}).json()
    assert r["status"] == "draft" and "opened" not in r["info"]
    ran.clear()                                                   # through the public address nothing happens on his computer
    r = client.post(f"/api/partners/letters/{lt.id}/chat", json=b, headers={"x-forwarded-for": "1.2.3.4"}).json()
    assert not r["copied"] and not r["opened"] and not ran


def test_company_without_instagram_gets_no_letter_until_it_is_found(client, sites, db, company):
    company.data = {**company.data, "his": True, "social": {}}
    company.handles = []
    lt = engine.write_first(db, company)
    lt.info = {**lt.info, "replaced": True}
    lt.status = "dropped"
    db.commit()
    assert engine.scan(db)["letters"] == 0
    login(client)
    assert engine.find_accounts(db, Meta({"grippo": {"name": "Grippo", "website": "https://other.example"}}), "1") == 0 and engine.account(company) is None
    company.data = {k: v for k, v in company.data.items() if k != "ig_tried"}
    db.commit()
    r = engine.scan(db, Meta({"grippo": {"name": "Grippo", "website": f"https://{company.domain}/"}}), "1")
    assert r["accounts"] == 1 and r["letters"] == 1 and engine.account(company)["name"] == "grippo"
