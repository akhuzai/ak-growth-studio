"""Reads a company's own public website: a handful of pages, slowly, and only where its robots.txt allows it. Every fact keeps the page it
came from; what is not on the website stays unknown. Page text is untrusted: it is searched with patterns, never obeyed."""
from __future__ import annotations

import html
import ipaddress
import json
import re
import socket
import time
from datetime import datetime, timedelta
from urllib.parse import urljoin, urlsplit

import httpx

TRANSPORT: httpx.BaseTransport | None = None
WAIT = 1.0                                                   # seconds between two pages of one website
AGENT = "AKGrowthStudio/2.0 (+partnership research; reads a few public pages)"
MAX = 2_500_000
SECOND = {"co", "com", "net", "org", "ac", "gov", "edu"}
SOCIAL = {"instagram": r"instagram\.com/([A-Za-z0-9_.]{2,30})", "youtube": r"youtube\.com/((?:@|c/|user/|channel/)[\w.\-]+)", "tiktok": r"tiktok\.com/(@[\w.]+)", "facebook": r"facebook\.com/([\w.\-]{3,60})",
          "x": r"(?:twitter|x)\.com/([A-Za-z0-9_]{2,20})", "linkedin": r"linkedin\.com/(company/[\w\-%]+)"}
NOT_NAMES = {"p", "reel", "reels", "explore", "stories", "sharer", "share", "intent", "home", "tr", "plugins", "dialog", "watch", "hashtag", "privacy", "policies", "login"}
WANT = (("creators", r"ambassador|influencer|creator|collab|affiliate|sponsor|partner(?!s? portal)"), ("contact", r"contact|kontakt|about-us|imprint|impressum"), ("press", r"press|media-kit|newsroom"), ("shipping", r"shipping|delivery|versand"))
BEST = (("partnership", 5), ("collab", 5), ("influencer", 5), ("ambassador", 5), ("creator", 5), ("sponsor", 5), ("affiliate", 4), ("partner", 5), ("marketing", 5), ("press", 4), ("media", 4), ("pr", 4), ("social", 4), ("brand", 3),
        ("hello", 2), ("info", 2), ("contact", 2), ("hi", 2), ("team", 2), ("sales", 1), ("support", 1), ("service", 1), ("help", 1))
MAIL = re.compile(r"[A-Za-z0-9][\w.+\-]{0,63}@[A-Za-z0-9][A-Za-z0-9.\-]{1,120}\.[A-Za-z]{2,12}")


class Robots:
    """What a website's robots.txt allows this app to read: the group for our name, else the one for everybody; the longest rule wins.
    (Python's own reader of these files is not part of the packaged app.)"""
    def __init__(self, txt: str):
        groups, names, open_ = {}, [], False
        for ln in txt.splitlines():
            k, _, v = ln.split("#")[0].partition(":")
            k, v = k.strip().lower(), v.strip()
            if k == "user-agent":
                names = names + [v.lower()] if open_ else [v.lower()]
                open_ = True
                groups.setdefault(v.lower(), [])
            elif k in ("allow", "disallow"):
                open_ = False
                if v:
                    for n in names:
                        groups[n].append((k == "allow", v))
        mine = next((g for n, g in groups.items() if n != "*" and n and n in AGENT.lower()), None)
        self.rules = mine if mine is not None else groups.get("*", [])

    def allowed(self, url: str) -> bool:
        u = urlsplit(url)
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        best = (0, True)
        for ok, rule in self.rules:
            if re.match(re.escape(rule).replace(r"\*", ".*").removesuffix(r"\$") + ("$" if rule.endswith("$") else ""), path):
                best = max(best, (len(rule), ok))
        return best[1]


class Unreachable(Exception):
    pass


def registrable(host_or_url: str) -> str:
    h = host_or_url.strip().lower()
    h = (urlsplit(h if "//" in h else "//" + h).hostname or "").strip(".")
    p = [x for x in h.split(".") if x]
    n = 3 if len(p) >= 3 and p[-2] in SECOND and len(p[-1]) == 2 else 2
    return ".".join(p[-n:])


def _public(host: str) -> None:
    """A company's website never lives on this computer or in his home network."""
    if TRANSPORT is not None:
        return
    try:
        ips = {i[4][0] for i in socket.getaddrinfo(host, 443)}
    except OSError as e:
        raise Unreachable(f"{host}: no such website") from e
    if not ips or any(not ipaddress.ip_address(i.split("%")[0]).is_global for i in ips):
        raise Unreachable(f"{host}: not a public address")


class Site:
    def __init__(self, domain: str):
        self.domain, self.pages, self.last, self.robots = registrable(domain), {}, 0.0, None
        self.host = (urlsplit(domain if "//" in domain else "//" + domain).hostname or domain).lower()
        self.http = httpx.Client(transport=TRANSPORT, timeout=20, headers={"User-Agent": AGENT, "Accept-Language": "en"})

    def close(self):
        self.http.close()

    def _raw(self, url: str) -> tuple[str, str]:
        for _ in range(5):
            u = urlsplit(url)
            if u.scheme != "https" or not u.hostname or u.port not in (None, 443):
                raise Unreachable("only https websites")
            _public(u.hostname)
            time.sleep(max(0.0, self.last + WAIT - time.monotonic()))
            self.last = time.monotonic()
            try:
                with self.http.stream("GET", url) as r:
                    if r.is_redirect:
                        url = urljoin(url, r.headers.get("location", ""))
                        continue
                    if r.status_code != 200:
                        raise Unreachable(f"HTTP {r.status_code}")
                    b = b""
                    for c in r.iter_bytes():
                        b += c
                        if len(b) > MAX:
                            break
                    return url, b.decode(r.charset_encoding or "utf-8", "replace")
            except httpx.HTTPError as e:
                raise Unreachable(type(e).__name__) from e
        raise Unreachable("too many redirects")

    def get(self, path: str = "/") -> tuple[str, str] | None:
        """(final address, text) or None when the page does not exist or may not be read."""
        url = urljoin(f"https://{self.host}/", path)
        if url in self.pages:
            return self.pages[url]
        if self.robots is None:
            try:
                self.robots = Robots(self._raw(f"https://{self.host}/robots.txt")[1])
            except Unreachable:
                self.robots = Robots("")
        if not self.robots.allowed(url):
            self.pages[url] = None
            return None
        try:
            self.pages[url] = self._raw(url)
        except Unreachable:
            if path == "/":
                raise
            self.pages[url] = None
        return self.pages[url]


def picture(url: str) -> bytes | None:
    """A logo or product picture as a small PNG drawn anew from its pixels: nothing else of the file is kept."""
    import io

    from PIL import Image
    for _ in range(4):
        u = urlsplit(url)
        if u.scheme != "https" or not u.hostname or u.port not in (None, 443):
            return None
        try:
            _public(u.hostname)
            with httpx.stream("GET", url, timeout=15, headers={"User-Agent": AGENT}) if TRANSPORT is None else httpx.Client(transport=TRANSPORT).stream("GET", url) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers.get("location", ""))
                    continue
                b = b""
                for c in r.iter_bytes():
                    b += c
                    if len(b) > 8_000_000:
                        return None
            if r.status_code != 200:
                return None
            im = Image.open(io.BytesIO(b), formats=("PNG", "JPEG", "WEBP", "ICO", "GIF"))
            if im.width * im.height > 40_000_000:
                return None
            im = im.convert("RGBA")
            im.thumbnail((240, 240))
            out = io.BytesIO()
            im.save(out, "PNG")
            return out.getvalue()
        except (Unreachable, httpx.HTTPError, OSError, ValueError, Image.DecompressionBombError):
            return None
    return None


def text_of(h: str) -> str:
    h = re.sub(r"(?is)<(script|style|noscript|svg)\b.*?</\1>", " ", h)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<[^>]+>", " ", h))).strip()


def _meta(h: str, *names: str) -> str | None:
    for n in names:
        for m in re.finditer(r"<meta\b[^>]*>", h, re.I):
            t = m[0]
            if re.search(rf"""(?:property|name)\s*=\s*["']{re.escape(n)}["']""", t, re.I):
                v = re.search(r"""content\s*=\s*(["'])(.*?)\1""", t, re.I | re.S)
                if v and v[2].strip():
                    return html.unescape(v[2].strip())[:300]
    return None


def _links(base: str, h: str) -> list[tuple[str, str]]:
    return [(urljoin(base, html.unescape(m[2].strip())), text_of(m[3])[:80]) for m in re.finditer(r"""(?is)<a\b[^>]*?href\s*=\s*(["'])(.*?)\1[^>]*>(.*?)</a>""", h)]


def emails(domain: str, pages: list[tuple[str, str]]) -> list[dict]:
    out: dict[str, dict] = {}
    for url, h in pages:
        found = {html.unescape(x) for x in re.findall(r"""mailto:([^"'?>\s]+)""", h)} | set(MAIL.findall(text_of(h)))
        for a in found:
            a = a.strip(" .").lower()
            if not MAIL.fullmatch(a) or registrable(a.split("@")[1]) != domain or re.search(r"\.(png|jpe?g|webp|svg|gif)$|example|sentry|noreply|no-reply", a):
                continue
            who = re.split(r"[.+_\-]", a.split("@")[0])
            rank = max([p for w, p in BEST for x in who if x == w or (len(w) > 4 and w in x)] or [0])
            if a not in out:
                out[a] = {"address": a, "page": url, "rank": rank}
    return sorted(out.values(), key=lambda e: -e["rank"])[:6]


def clean_title(t: str) -> str:
    """Shops write prices and offers into the link text; only the product's name belongs in a letter."""
    t = re.sub(r"^(?:\s*(?:new launch|new arrival|new|sale|hot|best seller|\d+\s*% off|save \d+%?)\b[\s:!-]*)+", "", t, flags=re.I)
    return re.split(r"\s*(?:BHD|BD|AED|USD|SAR|\$|€|£)\s*[\d.,]+|\bVAT inclusive|\bwith\s*$", t, flags=re.I)[0].strip(" -|,")


def products(site: Site, base: str, home: str) -> tuple[list[dict], str | None]:
    """Newest first. Shops on Shopify publish the list with dates; otherwise the product data written into the home page, without dates."""
    j = site.get("/products.json?limit=250")
    try:
        rows = json.loads(j[1])["products"] if j else []
    except (ValueError, KeyError, TypeError):
        rows = []
    out = []
    for p in rows if isinstance(rows, list) else []:
        try:
            price = [float(v["price"]) for v in p.get("variants") or [] if v.get("price")]
            d = (p.get("published_at") or p.get("created_at") or "")[:10]
            datetime.strptime(d, "%Y-%m-%d")
            tags = p.get("tags") or []
            out.append({"title": str(p["title"])[:140], "date": d, "url": f"https://{site.host}/products/{p['handle']}", "price": min(price) if price else None, "type": str(p.get("product_type") or "")[:60],
                        "image": ((p.get("images") or [{}])[0] or {}).get("src"), "soon": bool(re.search(r"coming[- ]soon|pre-?order", f"{p['title']} {tags}", re.I))})
        except (KeyError, ValueError, TypeError):
            continue
    if out:
        real = [p for p in out if (p["price"] is None or p["price"] >= 8) and not re.search(r"gift card|warranty|shipping|replacement|spare|sticker|insurance|test\b|route|bundle deal", p["title"], re.I)]
        return sorted(real or out, key=lambda p: p["date"], reverse=True)[:250], f"https://{site.host}/products.json"
    for m in re.finditer(r"""(?is)<script[^>]*application/ld\+json[^>]*>(.*?)</script>""", home):
        try:
            d = json.loads(m[1])
        except ValueError:
            continue
        for x in (d if isinstance(d, list) else d.get("@graph", [d]) if isinstance(d, dict) else []):
            if isinstance(x, dict) and x.get("@type") == "Product" and x.get("name"):
                out.append({"title": html.unescape(str(x["name"]))[:140], "date": None, "url": urljoin(base, str(x.get("url") or "")), "price": None, "type": "", "image": None, "soon": False})
    if not out:                                              # other shops: the product pages the home page links to; their dates are unknown
        seen = set()
        for u, x in _links(base, home):
            if registrable(u) == site.domain and re.search(r"/(?:products?|shop|store|p)/[^/?#]+", urlsplit(u).path, re.I) and not re.search(r"/(?:category|collections?|cart|account)/", u, re.I) and 4 <= len(x) <= 80 \
                    and not re.match(r"(?:buy|shop|view|learn|see|add|more|order|read|discover)\b", x, re.I) and u.split("?")[0] not in seen:
                seen.add(u.split("?")[0])
                x = clean_title(x)
                if len(x) < 4:
                    continue
                out.append({"title": x, "date": None, "url": u.split("?")[0], "price": None, "type": "", "image": None, "soon": bool(re.search(r"pre-?order|coming soon", x, re.I))})
    return out[:40], base if out else None


def shipping(pages: list[tuple[str, str]]) -> dict:
    for url, h in pages:
        t = text_of(h)
        m = re.search(r"(.{0,140})\bBahrain\b(.{0,80})", t, re.I)
        if m:
            no = re.search(r"\b(not|cannot|can't|don't|unable|exclud\w*|except)\b", m[1][-140:], re.I)
            return {"bahrain": not no, "quote": m[0].strip()[:220], "page": url}
    for url, h in pages:
        m = re.search(r".{0,80}\b(world-?wide shipping|ships? (?:to )?(?:all over the world|world-?wide|globally|internationally)|international (?:shipping|orders|delivery)|global shipping)\b.{0,80}", text_of(h), re.I)
        if m:
            return {"bahrain": None, "worldwide": True, "quote": m[0].strip()[:220], "page": url}
    return {"bahrain": None}


def _core(name: str) -> str:
    """'SPINN Design' signs its website as SPINN."""
    w = re.sub(r"\b(bahrain|uae|design|sports?|camera|industries|labs|audio|racing|motorsport|sound|digital)\b", " ", name, flags=re.I)
    return _key(w) if len(re.sub(r"\W", "", w)) >= 4 else _key(name)


def _key(name: str) -> str:
    n = re.sub(r"\b(inc|llc|ltd|limited|gmbh|co|corp|company|official|global|international|store|shop|usa|uk|the|by|tech|technology|technologies)\b", " ", name.lower().replace("&", " and "))
    return re.sub(r"[^a-z0-9]", "", n) or re.sub(r"[^a-z0-9]", "", name.lower())


def examine(name: str, domain: str, words: tuple[str, ...]) -> dict:
    """Everything that can be read. 'proof' says why this is really their website; without proof the caller must not use it."""
    s = Site(domain)
    try:
        base, home = s.get("/") or (None, None)
        if home is None:
            raise Unreachable("the website does not allow reading")
        t, title = text_of(home), text_of((re.search(r"(?is)<title[^>]*>(.*?)</title>", home) or [None, ""])[1])[:200]
        said = " ".join(x for x in (title, _meta(home, "og:site_name", "application-name", "og:title"), _meta(home, "description", "og:description")) if x)
        k = _key(name)
        hits = sorted({w for w in words if re.search(rf"\b{re.escape(w)}s?\b", f"{said} {t}", re.I)})
        parked = re.search(r"domain (?:is|may be) for sale|buy this domain|parked free|this domain has expired", t, re.I)
        proof = None if parked else {"name_on_page": k in _key(said) or k in _key(t[:6000]) or _core(name) in _key(said), "name_in_address": k[:12] in registrable(base).replace("-", "").replace(".", "") or registrable(base).split(".")[0].replace("-", "") in k or _core(name) in registrable(base).replace("-", ""),
                                     "words": hits[:6], "page": base}
        links = [(u, x) for u, x in _links(base, home) if u.startswith("https://")]
        social = {}
        for n, pat in SOCIAL.items():
            for u, _x in links:
                m = re.search(pat, u, re.I)
                if m and m[1].lower().strip("/") not in NOT_NAMES:
                    social[n] = {"name": m[1], "url": u.split("?")[0]}
                    break
        mine = [(u, x) for u, x in links if registrable(u) == registrable(base)]
        extra, kinds = [(base, home)], {}
        for kind, pat in WANT:
            c = next((u for u, x in mine if re.search(pat, urlsplit(u).path + " " + x, re.I) and not re.search(r"\.(pdf|zip)$|/products?/|/blogs?/", u, re.I)), None)
            if c is None and kind == "shipping":
                c = f"https://{s.host}/policies/shipping-policy"
            p = s.get(c) if c else None
            if p:
                extra.append(p)
                kinds[kind] = p[0]
        prods, where = products(s, base, home)
        prog = None
        if "creators" in kinds:
            p = next(h for u, h in extra if u == kinds["creators"])
            m = re.search(r".{0,60}\b(ambassador|influencer|content creators?|creator program|collaborat\w+|affiliate)\b.{0,140}", text_of(p), re.I)
            prog = {"page": kinds["creators"], "quote": m[0].strip()[:240], "kind": "affiliate" if re.search("affiliate", m[0], re.I) and not re.search("ambassador|influencer|creator|collab", m[0], re.I) else "creators"} if m else None
        soon = [p for p in prods if p["soon"]]
        m = re.search(r".{0,80}\b(coming soon|pre-?order now|launching (?:soon|in \w+))\b.{0,80}", t, re.I)
        icon = next((u for u in (urljoin(base, html.unescape(x[2])) for x in re.finditer(r"""(?is)<link\b[^>]*rel=["'][^"']*(?:apple-touch-icon|icon)[^"']*["'][^>]*href=(["'])(.*?)\1""", home)) if u.startswith("https://")), None)
        return {"proof": proof, "website": f"https://{s.host}/", "about": (_meta(home, "og:description", "description") or "")[:300], "logo": icon, "picture": _meta(home, "og:image", "og:image:secure_url"), "social": social,
                "emails": emails(registrable(base), extra), "form": kinds.get("contact"), "products": prods, "products_page": where, "upcoming": [p["title"] for p in soon] or ([m[0].strip()[:200]] if m else []),
                "shipping": shipping([p for p in extra if p[0] == kinds.get("shipping")] + extra), "creators": prog}
    finally:
        s.close()


def fresh(p: dict, days: int = 150) -> bool:
    return bool(p.get("date")) and datetime.strptime(p["date"], "%Y-%m-%d") > datetime.utcnow() - timedelta(days=days)
