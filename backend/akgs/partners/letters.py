"""The words. First letters follow his own two models and his real numbers of the day. His terms (23 Dec 2026), used in the answers: the product becomes
his, shipping, customs and taxes cost him nothing, nothing to buy first, no discount, loan or deposit, honest review, no promised views."""
from __future__ import annotations

import re

from .catalog import CATEGORIES
from .web import fresh
from .wishlist import GULF

HOLE = re.compile(r"\[[^\]\n]{2,60}\]")                       # [something he must fill in]: such a letter cannot leave
PROMISE = re.compile(r"أضمن|نضمن|مشاهدات مضمونة|ريفيو إيجابي|positive review|\bguarantee\w*|\bpromise you\b|will (?:get|reach|bring) (?:at least|over|more than)?\s*[\d,.]+[km]?\s*(?:views|sales|followers)|go viral|exclusive(?:ly)? for you", re.I)


# what he films with and how: cars from outside at speed, action and 360 cameras, night, engine sound. (points, words in a product's name)
SUITS = ((6, r"suction|car mount|vehicle|windshield|roof|hood|racing|track|lap timer|performance meter"), (5, r"action cam\w*|360|insta360|gopro|dual[- ]battery|fast charg\w*"), (4, r"magnetic mount|quick[- ]release|clamp|gimbal|wireless mic\w*|32-?bit|microsd|v90|v60|ssd|cpl|polari[sz]er|nd filter|drone|fpv|ceramic|detailing"),
         (3, r"mount|camera|microphone|light|battery|charger|power bank|backpack|filter|lens|gps"))
NOT_HIS = re.compile(r"\b(watch|earbuds|refrigerator|washing|television|perfume|phone|smartphone|iphone|selfie|magsafe|tablet|ipad|laptop|makeup|vlog(?:ging)? kit|webcam|desk|baby|bike|bicycle|t-?shirt|hoodie|cap|hat|mug|case for|screen protector|screws?|adapter|bracket|cable tie|replacement|spare|strap|sacoche|wallet|gift|mystery|sticker|molle)\b", re.I)


def suits(p: dict, category: str) -> int:
    """How well one product fits his work, from its name and type. Words of its own category count, phone and fashion things do not."""
    t = f"{p['title']} {p.get('type') or ''}"
    n = max([k for k, w in SUITS if re.search(rf"\b(?:{w})", t, re.I)] or [0]) + sum(1 for w in CATEGORIES.get(category, ("", ()))[1] if re.search(rf"\b{re.escape(w)}", t, re.I))
    return n - 8 * bool(NOT_HIS.search(p["title"])) + 2 * fresh(p)


def pick(data: dict, category: str) -> dict | None:
    """The product to ask for: the one that suits his work best, the newest of equals. None when nothing suits: then the letter names no product."""
    ps = [(suits(p, category), -n, p) for n, p in enumerate(data.get("products") or []) if not p.get("soon")]
    best = max(ps, key=lambda x: x[:2], default=None)
    return best[2] if best and best[0] >= 3 else None


def short_number(n: int, lang: str = "en") -> tuple[str, int]:
    """37,594 -> 37K / 37 ألف. Always rounded down, so "over" is true. Also the plain value, for the check."""
    for size, en, ar in ((1_000_000, " million", " مليون"), (1_000, "K", " ألف")):
        if n >= size:
            v = n // (size // 10) / 10 if n < 10 * size else n // size
            return f"{v:g}{en if lang == 'en' else ar}", int(v * size)
    return f"{n:,}", n


def facts_line(f: dict, lang: str = "en") -> str:
    a, b = f.get("followers"), f.get("views_90d")
    x, y = (short_number(v, lang)[0] if v else None for v in (a, b))
    if lang == "ar":
        return (f"حسابي على الإنستغرام فيه أكثر من {x} متابع" + (f"، وحقق أكثر من {y} مشاهدة خلال آخر 90 يوم." if y else ".")) if x else f"حسابي على الإنستغرام حقق أكثر من {y} مشاهدة خلال آخر 90 يوم." if y else ""
    return (f"My Instagram currently has over {x} followers" + (f" and has generated over {y} views in the past 90 days." if y else ".")) if x else f"My Instagram has generated over {y} views in the past 90 days." if y else ""


def sign(f: dict, lang: str) -> str:
    p = f.get("phone")
    return ((f"Contact: {p}\n" if lang == "en" else f"للتواصل: \u200e{p}\n") if p else "") + "Instagram: @akhuzai"


def language(c) -> str:
    """Which language goes out: Arabic for shops and agents in the Gulf, English for everybody else. He can switch it."""
    return "ar" if (c.data or {}).get("country") in GULF else "en"


# what he could use from a company of each kind, in his own wide field (never one product, never only the circuit): (Arabic, English)
NEED: dict[str, tuple[str, str]] = {
    "mount": ("تثبيت الكاميرات على السيارات وتصوير زوايا مختلفة", "mounting cameras on cars and getting different angles"), "camera": ("تصوير السيارات والفعاليات، ليل ونهار", "filming cars and events, day and night"),
    "telemetry": ("إظهار السرعة والأرقام الحقيقية في فيديواتي", "showing real speed and data in my videos"), "audio": ("تسجيل أصوات السيارات والكلام في الفيديوات", "recording car sound and voice for my videos"),
    "power": ("شحن وتشغيل معداتي وقت التصوير", "keeping my gear charged and running on shoots"), "light": ("إضاءة السيارات والتفاصيل وقت التصوير", "lighting cars and details on shoots"),
    "storage": ("حفظ ونقل لقطاتي وأرشيف شغلي", "storing and moving my footage and archive"), "lens": ("تصوير السيارات والتفاصيل والتحكم بالانعكاسات", "shooting cars and details and controlling reflections"),
    "drone": ("تصوير لقطات واسعة من الجو في الأماكن المسموحة", "wide aerial shots where flying is allowed"), "car": ("التصوير داخل السيارات وحولها وفي استخدامي اليومي", "filming in and around cars, and in my daily driving"),
    "care": ("العناية بالسيارات وتجهيزها للتصوير", "car care and getting cars ready for the camera"), "race": ("تغطية رياضة المحركات والسواق", "covering motorsport and its drivers"),
    "software": ("المونتاج وتجهيز المحتوى", "editing and preparing content"), "bag": ("حمل معدات التصوير وحمايتها", "carrying and protecting my camera gear"),
    "shop": ("التصوير وإنتاج الفيديو والمونتاج", "photography, video production and editing"), "wheels": ("محتوى السيارات وتجهيزها", "my content about cars and how they are set up"),
    "dealer": ("محتوى السيارات وإكسسواراتها", "my content about cars and their accessories"), "computer": ("المونتاج وتجهيز الصور والفيديوات", "editing photos and videos"), "other": ("شغلي في التصوير وصناعة المحتوى", "my filming and content work"),
}


ONLY_ONE = re.compile(r"\b(?:pass|drop|stop) by\b|\bvisit (?:you|your|the)\b|أمر (?:عليكم|المحل)|أزوركم", re.I)      # a promise to one company is not a way of writing


def _general(was: str, now: str) -> bool:
    """A change that fits every company: a name in the line stays a place for a name, and nothing was promised to one of them."""
    return ("{name}" not in was or "{name}" in now) and not ONLY_ONE.search(now)


def _words(body: list[str], c, words: dict | None) -> list[str]:
    """What he changed in an earlier letter is written his way in the next ones."""
    w = {k: v for k, v in (words or {}).items() if _general(k, v)}
    return [w.get(p.replace(c.name, "{name}"), p).replace("{name}", c.name) for p in body]


def first(c, f: dict, lang: str | None = None, words: dict | None = None) -> dict:
    """{'subject', 'body'}: his two model letters and rules of 23 Dec 2026, shaped by what the company does. It opens the door: no single product is asked for,
    no date, no number of videos and no idea tied to the circuit. The terms (his to keep, no costs) are settled in the answers."""
    lang = lang or language(c)
    k, need = c.id or 0, NEED.get(c.category) or NEED["other"]
    creators = ((c.data or {}).get("creators") or {}).get("kind") == "creators"
    if lang == "ar":
        body = [f"هلا فريق {c.name}، يعطيكم العافية 👋", "معاكم علي الرمضان (Akhuzai)، مصور وصانع محتوى متخصص في السيارات ورياضة المحركات، وأصور في حلبة البحرين الدولية من 2009.", facts_line(f, "ar"),
                (f"حبيت أشوف إذا في مجال للتعاون معاكم على بعض منتجاتكم اللي ممكن أستفيد منها في {need[0]}، بحيث توفرون لي المنتج مقابل إنتاج محتوى احترافي عنه وعرضه من خلال تجربتي واستخدامي الفعلي له.",
                 f"عندكم منتجات أقدر أستفيد منها في {need[0]}، وحبيت أشوف إذا في مجال نتعاون: توفرون لي المنتج، وأنا أنتج عنه محتوى احترافي من تجربتي واستخدامي الفعلي له.")[k % 2],
                ("إذا مهتمين بالفكرة، نقدر نتناقش ونشوف شنو المنتجات المناسبة للطرفين.", "إذا الفكرة تناسبكم، يسعدني أعرف شنو المنتجات اللي تشوفونها مناسبة، ونتناقش في التفاصيل.")[k // 2 % 2], sign(f, "ar")]
        subject = f"فكرة تعاون مع {c.name}"
    else:
        body = [f"Hey {c.name} team! 👋", "I'm Ali Al Ramadhan (Akhuzai), an automotive photographer and content creator based in Bahrain, covering motorsport at the Bahrain International Circuit since 2009.", facts_line(f),
                ("I saw that you work with creators. " if creators else "") + (f"I'd love to explore a potential collaboration with your brand, where you provide products that fit my work, especially {need[1]}, in exchange for professional content showcasing them through real-world use and my personal experience.",
                 f"Some of your products could really help me with {need[1]}. I'd love to explore a collaboration where you provide products that fit, and I create professional content showing them in real-world use and my personal experience.")[k % 2],
                ("If you're interested, I'd be happy to discuss which products would be a good fit for both of us.", "If that sounds interesting, let me know which products you think would fit, and we can discuss the details.")[k // 2 % 2], sign(f, "en")]
        subject = (f"Collaboration idea with {c.name}", f"{c.name} x Akhuzai: collaboration idea")[k % 2]
    return {"subject": subject[:120], "body": "\n\n".join(_words([p for p in body if p], c, words)), "product": None}


def both(c, f: dict, words: dict | None = None) -> dict:
    """The two versions; only the one he approves is ever sent."""
    en, ar = first(c, f, "en", words), first(c, f, "ar", words)
    return {"lang": language(c), "product": None, "en": {k: en[k] for k in ("subject", "body")}, "ar": {k: ar[k] for k in ("subject", "body")}}


def lessons(c, was: str, now: str) -> dict:
    """{our paragraph: his paragraph}, both without the company's name. Lines with numbers, links or holes are never kept: they belong to one letter."""
    a, b, out = was.strip().split("\n\n"), now.strip().split("\n\n"), {}
    if len(a) == len(b):
        for x, y in zip(a, b):
            y = y.strip()
            if x.strip() != y and 15 <= len(y) <= 900 and not re.search(r"\d|https?:|@|\[", re.sub(r"\b2009\b", "", y)):
                k, v = x.strip().replace(c.name, "{name}"), y.replace(c.name, "{name}")
                if _general(k, v):
                    out[k] = v
    return out


def followup(c, n: int, product: str | None, lang: str = "en", f: dict | None = None) -> str:
    s = sign(f or {}, lang)
    if lang == "ar":
        x = f"بخصوص {product}" if product else "بخصوص فكرة التعاون"
        return (f"هلا فريق {c.name}،\n\nأذكركم برسالتي {x}. الفكرة نفسها: توفرون المنتج اللي يناسب، وأنا أنتج عنه محتوى احترافي من تجربتي الفعلية.\n\nإذا في شخص ثاني مسؤول عن التعاونات، يسعدني أكلمه.\n\n{s}" if n == 1
                else f"هلا فريق {c.name}،\n\nهاي آخر رسالة مني {x} عشان ما أزعجكم. إذا ناسبكم الوقت بعدين، ردوا علي هني ونكمل.\n\n{s}")
    x = f"the {product}" if product else "the collaboration idea"
    return (f"Hey {c.name} team,\n\nA short follow-up on my note about {x}. The idea is the same: you provide a product that fits, and I create professional content from real use.\n\nIf someone else looks after this, I'd be glad to write to them instead.\n\n{s}" if n == 1
            else f"Hey {c.name} team,\n\nThis is my last note about {x}, so I don't fill your inbox. If the timing is better later, just reply here and I'll pick it up.\n\n{s}")


# --------------------------------------------------------------------------- their answer
# key: (pattern, Arabic for him, sentence for the reply)
RULES: tuple[tuple[str, str, str, str], ...] = (
    ("no", r"not (?:interested|able to|looking|taking|something we)|unfortunately|no longer|at capacity|we (?:have to )?(?:pass|decline)|don'?t (?:currently )?(?:offer|do|have) (?:any )?(?:sponsor|collab|partner|free)", "رفضوا أو ما عندهم مجال الحين", ""),
    ("discount", r"\d{1,2}\s*% (?:off|discount)|discount(?:ed)? (?:code|price|rate)|promo code|at cost|wholesale price", "يعرضون خصم، مو منتج مجاني", "Thank you for the discount offer. I only work with products that are sent free of charge, so a discount isn't something I can use."),
    ("refund", r"reimburse|refund(?:ed)? (?:you )?(?:after|once|when)|purchase (?:it|the product) (?:first|yourself)|buy (?:it|the product) (?:first|yourself)|money back after", "يبونك تشتري أول ويرجعون الفلوس", "I can't buy the product first and be refunded later. It would need to be sent to me directly."),
    ("loan", r"\bloan(?:er|ed)?\b|\blend\b|on loan|(?:return|send|ship) (?:it|them|the (?:product|unit|item|sample)s?) back|return (?:it|the (?:product|unit|item)) (?:after|once|when|within)", "يبون المنتج يرجع لهم بعد التصوير", "I only work with products that I keep after the collaboration, not loans or trial units that go back."),
    ("deposit", r"\bdeposit\b|security payment|hold on your card|credit card (?:on file|details)", "يطلبون تأمين أو بطاقة", "I can't pay a deposit or leave card details."),
    ("shipping", r"(?:you|creator|influencer)s? (?:would |will |must |need to |to )?(?:pay|cover|handle|be responsible for)[^.]{0,40}(?:shipping|postage|delivery|customs|dut(?:y|ies)|tax)|shipping (?:is |fee )?(?:not (?:included|covered)|at your (?:cost|expense))|(?:customs|duties|taxes)[^.]{0,30}(?:your|recipient'?s?) (?:responsibility|side|account)", "الشحن أو الجمارك عليك", "Shipping to Bahrain, customs and taxes would need to be on your side, for example by sending it duties paid (DDP)."),
    ("affiliate", r"affiliate|commission (?:on|per|for)|referral (?:link|code)", "برنامج عمولة على المبيعات", "An affiliate link can be a nice addition, but it doesn't replace sending the product."),
    ("rights", r"perpetual|in perpetuity|irrevocable|all rights|full (?:ownership|usage rights)|royalty[- ]free|unlimited (?:use|usage)|whitelist|paid ads|raw (?:files|footage)", "يبون حقوق واسعة على الفيديو", "About usage: I'm happy for you to share my posts with credit. Use in ads, raw files or longer rights would be a separate agreement."),
    ("exclusive", r"exclusiv(?:e|ity)|not (?:work|collaborate|post) with (?:any )?(?:competitor|other brand)", "يطلبون حصرية", "I can't agree to exclusivity for a product sample."),
    ("many", r"(?:[3-9]|\d{2}|three|four|five|six|ten) (?:reels|videos|posts|tiktoks|deliverables)", "يطلبون فيديوات وايد", "For one product I'd suggest one Reel with an honest review. More videos would be paid work."),
    ("deadline", r"within (?:\d+|two|three|seven|ten) (?:days|weeks)|deadline|no later than|post by", "حاطين موعد تسليم", "The date depends on when it arrives and on the track calendar. I can confirm a date once the product is here."),
    ("script", r"script|talking points|must (?:say|mention)|approval before posting|only positive|no negative", "يبون يتحكمون في الكلام", "The review has to stay my honest opinion, and I say that the product was sent to me. I'm happy to check the technical facts with you before posting."),
    ("address", r"(?:shipping|delivery|mailing|your) address|where (?:should|can|do) we (?:send|ship)|phone number", "يطلبون عنوانك أو رقمك", "My delivery details: [العنوان والرقم، تكتبهم إنت إذا وافقت]"),
    ("paid", r"your (?:rate|rates|fee|price|quote|budget)|how much (?:do|would) you charge|rate card|media kit|paid (?:collab|partnership|campaign)", "يسألون عن السعر أو الملف التعريفي", "For paid work my price for this would be [السعر، تكتبه إنت]."),
    ("numbers", r"insights|analytics|audience demographics|engagement rate|screenshot|statistics|your stats", "يطلبون إحصائياتك", ""),
    ("form", r"fill (?:in|out)|application form|apply (?:here|through|via)|sign up", "يبونك تعبّي نموذج", "I'll look at the form."),
    ("yes", r"\b(?:we'?d love to|happy to|sounds (?:great|good)|interested|we can send|we(?:'d| would) like to|let'?s (?:do|move)|great fit|approved|we will send)\b", "مهتمين", ""),
)
# the same points when they answer in Arabic: (pattern, sentence)
AR = {"no": (r"للأسف|نعتذر|ما نقدر|لا يمكننا|غير مهتمين|مو مهتمين", ""), "discount": (r"خصم|تخفيض|سعر خاص|كود", "شكراً على عرض الخصم، بس أشتغل فقط على منتجات توصلني مجاناً."),
      "refund": (r"(?:تشتري|اشتر\w*|شراء)[^.\n]{0,40}(?:نرجع|نعوض|استرجاع|تعويض)", "ما أقدر أشتري المنتج أول وأسترجع المبلغ بعدين. يكون منكم مباشرة."), "loan": (r"إعارة|استعارة|(?:ترجع|ترد|ترجعون|نسترجع|نسترد|يرجع)[^.\n]{0,12}(?:المنتج|القطعة|الجهاز|لنا)", "أشتغل على منتجات تكون لي بعد التعاون، مو إعارة أو تجربة وترجع."), "deposit": (r"تأمين|عربون|مبلغ مقدم", "ما أدفع تأمين ولا عربون."),
      "shipping": (r"(?:الشحن|التوصيل|الجمارك)[^.\n]{0,25}(?:عليك|على حسابك|من عندك)", "الشحن والجمارك والتوصيل يكونون عليكم."), "affiliate": (r"عمولة|نسبة من المبيعات", "العمولة إضافة طيبة، بس ما تغني عن توفير المنتج."),
      "rights": (r"حقوق|إعلان(?:ات)? ممول\w*|الملفات الأصلية|بدون حدود", "عادي تعيدون نشر البوست مع ذكر حسابي. الإعلانات المدفوعة والملفات الأصلية لها اتفاق ثاني."), "exclusive": (r"حصري\w*|ما تتعامل مع", "ما أقدر ألتزم بحصرية مقابل منتج."),
      "many": (r"(?:[3-9]|\d{2}|ثلاث\w*|أربع\w*|خمس\w*)\s*(?:فيديو|ريل|بوست|منشور)", "مقابل منتج واحد أقترح ريل واحد مع ريفيو صادق."), "script": (r"إيجابي|تقول إن|نص جاهز|سكربت", "الريفيو يكون رأيي الصادق. ويسعدني أراجع معاكم المعلومات التقنية قبل النشر."),
      "address": (r"عنوان\w*|رقم(?:ك|كم)|وين نوصل", "تفاصيل التوصيل: [العنوان والرقم، تكتبهم إنت إذا وافقت]"), "paid": (r"كم (?:سعرك|تاخذ|تطلب)|أسعارك|ميزانية", "سعري لهالشغل: [السعر، تكتبه إنت]."), "numbers": (r"إحصائيات|احصائيات|التفاعل", ""),
      "yes": (r"موافق\w*|مهتمين|يسعدنا|تمام|حياك|نرتب|أكيد", "")}


SHIPPED = re.compile(r"tracking (?:number|link|code)|has (?:been )?shipped|on its way|dispatched", re.I)


def own_words(text: str) -> str:
    """Their new words only, without the quoted letter below."""
    out = []
    for ln in (text or "").replace("\r", "").split("\n"):
        if re.match(r"\s*(>|-{2,}\s*(original|forwarded))", ln, re.I) or re.match(r"\s*On .{6,120}wrote:\s*$", ln) or re.match(r"\s*From: .+@", ln):
            break
        out.append(ln)
    return "\n".join(out).strip()


def is_arabic(t: str) -> bool:
    return len(re.findall(r"[\u0600-\u06ff]", t)) > len(re.findall(r"[A-Za-z]", t))


def analyse(text: str) -> dict:
    t = own_words(text)
    found = []
    for key, pat, ar, _en in RULES:
        m = re.search(pat, t, re.I) or (re.search(AR[key][0], t) if key in AR else None)
        if m and not any(f["key"] == key for f in found):
            s, e = max(0, t.rfind(".", 0, m.start()) + 1, t.rfind("\n", 0, m.start()) + 1), m.end()
            e = min([x for x in (t.find(".", e), t.find("\n", e)) if x >= 0] or [len(t)])
            found.append({"key": key, "ar": ar, "quote": t[s:e + 1].strip()[:240]})
    ks = {f["key"] for f in found}
    if "no" in ks:
        ks.discard("yes")
        found = [f for f in found if f["key"] != "yes"]
    bad = [f for f in found if f["key"] in ("discount", "refund", "loan", "deposit", "shipping", "rights", "exclusive", "many", "script")]
    return {"found": found, "against_his_terms": [f["key"] for f in bad], "mood": "no" if "no" in ks else "talk" if bad else "yes" if "yes" in ks or "address" in ks else "talk", "shipped": bool(SHIPPED.search(t))}


def answer(c, a: dict, f: dict, product: str | None, lang: str = "en") -> str:
    keys = [x["key"] for x in a["found"]]
    if lang == "ar":
        if a["mood"] == "no":
            return f"هلا فريق {c.name}،\n\nمشكورين على الرد. إذا تغير شي بعدين، يسعدني نتواصل.\n\nعلي الرمضان"
        L = [f"هلا فريق {c.name}،", "مشكورين على الرد."] + [AR[k][1] for k in keys if AR.get(k, ("", ""))[1]]
        if "numbers" in keys:
            L.append((facts_line(f, "ar") + " وأقدر أرسل لكم صور من إحصائيات إنستغرام.").strip())
        if a["against_his_terms"]:
            L.append("شرطي بسيط: المنتج يكون لي وكل التكاليف عليكم، وأنا أسوي ريفيو صادق وريل نتفق عليه قبل. يناسبكم؟")
        elif "address" in keys or "yes" in keys:
            L.append("للتأكيد: توفرون " + (product or "المنتج") + " ويكون لي بدون أي تكلفة علي، وأنا أسوي ريل واحد مع ريفيو صادق وأذكر إن المنتج وصلني منكم. صح؟")
        elif len(L) == 2:
            L.append("[جاوب على سؤالهم هني]")
        return "\n\n".join([*L, "علي الرمضان"])
    if a["mood"] == "no":
        return f"Hi {c.name} team,\n\nThank you for the honest answer. If that changes, I'd be glad to hear from you.\n\nAli Al-Ramadhan"
    L = [f"Hi {c.name} team,", "Thank you for getting back to me."]
    L += [en for k, _p, _ar, en in RULES if k in keys and en]
    if "numbers" in keys:
        L.append(facts_line(f) + " I can send screenshots from Instagram.")
    if a["against_his_terms"]:
        L.append("My terms are simple: the product is mine to keep, and shipping to Bahrain, customs and taxes are covered by you, and I make an honest review and a Reel that we agree on in writing first. Does that work for you?")
    elif "address" in keys or "yes" in keys:
        L.append("To keep it clear, this is what I understand: " + (f"you send the {product}" if product else "you send the product") + ", with shipping to Bahrain, customs and taxes covered by you, and it is mine to keep. I make one Reel with an honest review and say that the product was sent to me. Please confirm that this is right.")
    elif len(L) == 2:
        L.append("[جاوب على سؤالهم هني]")
    L.append("Ali Al-Ramadhan")
    return "\n\n".join(L)


def check(body: str, f: dict, kind: str) -> dict:
    """{'stop': [...], 'warn': [...]}: a stop cannot be sent; a warning is shown to him, he decides."""
    stop, warn = [], []
    if HOLE.search(body):
        stop.append("في مكان بين [ ] لازم تعبيه أو تمسحه")
    if len(body.strip()) < 40:
        stop.append("الرسالة فاضية أو قصيرة وايد")
    if PROMISE.search(body):
        warn.append("فيها وعد بنتيجة أو مشاهدات")
    known = {x for v in (f.get("followers"), f.get("views_90d")) if v for x in (v, short_number(v)[1])}
    for m in re.finditer(r"(\d[\d,.]*)\s*(k\b|m\b|million|thousand|ألف|الف|مليون)?\s*(followers|views|subscribers|متابع|مشاهدة)?", re.sub(r"https?://\S+|\S+\.com/\S+", "", body), re.I):
        if m[2] or m[3]:
            size = {"k": 1_000, "thousand": 1_000, "ألف": 1_000, "الف": 1_000, "m": 1_000_000, "million": 1_000_000, "مليون": 1_000_000}.get((m[2] or "").lower(), 1)
            if round(float(m[1].replace(",", "").rstrip(".") or 0) * size) not in known:
                warn.append(f"رقم مو من إحصائياتك الحالية: {m[0].strip()}")
    mine = re.sub(r"\D", "", str(f.get("phone") or ""))
    rest = re.sub(r"\+?[\d][\d \-]{6,}\d", lambda m: "" if mine and re.sub(r"\D", "", m[0]) in (mine, mine[-8:]) else m[0], body)
    if re.search(r"\b(?:block|road|building|flat|villa)\s*(?:no\.?\s*)?\d+|\+?973[\s\-]?\d{4}|\b\d{8}\b", rest, re.I):
        warn.append("فيها عنوان أو رقم تلفون")
    if len(body.split()) > 260:
        warn.append("طويلة، الشركات تقرا القصير")
    return {"stop": stop, "warn": warn}
