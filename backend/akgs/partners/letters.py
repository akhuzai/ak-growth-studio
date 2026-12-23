"""The words. First letters are built from proven facts only: the product and its page, his real numbers, one video idea and the terms he set
(23 Dec 2026): product, shipping, customs and taxes cost him nothing, nothing to buy first, no deposit, honest review, no promised views."""
from __future__ import annotations

import re

from .catalog import CATEGORIES
from .web import fresh
from .wishlist import ARABIC, GULF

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


def _short(title: str) -> str:
    return re.split(r"\s+[|–—]\s+|\s+-\s+|,|\(", title)[0].strip()[:70]


def facts_line(f: dict, lang: str = "en") -> str:
    n = []
    if f.get("followers"):
        n.append(f"{f['followers']:,} followers" if lang == "en" else f"{f['followers']:,} متابع")
    if f.get("views_90d"):
        n.append(f"{f['views_90d']:,} views in the last 90 days" if lang == "en" else f"{f['views_90d']:,} مشاهدة في آخر 90 يوم")
    if not n:
        return ""
    return f"My Instagram has {' and '.join(n)}." if lang == "en" else f"حسابي في إنستغرام فيه {' و'.join(n)}."


def sign(f: dict, lang: str) -> str:
    p = f.get("phone")
    return ((f"Contact: {p}\n" if lang == "en" else f"رقمي: \u200e{p}\n") if p else "") + "Instagram: @akhuzai"


def language(c) -> str:
    """Which language goes out: Arabic for shops and agents in the Gulf, English for everybody else. He can switch it."""
    return "ar" if (c.data or {}).get("country") in GULF else "en"


def first(c, f: dict, lang: str | None = None) -> dict:
    """{'subject', 'body', 'product', 'idea'} in his own tone (his two model letters of 23 Dec 2026), different for every company, product and category."""
    lang = lang or language(c)
    d, k = c.data or {}, c.id
    p = pick(d, c.category)
    thing = _short(p["title"]) if p else None
    near = d.get("country") == "Bahrain"
    if lang == "ar":
        use, ideas = ARABIC.get(c.category) or ARABIC["other"]
        idea = ideas[k % 2]
        hook = ((f"لفت انتباهي {thing} في موقعكم، وأشوفه يناسبني في {use}.", f"كنت أدور شي يساعدني في {use}، ولقيت عندكم {thing}.", f"شفت {thing} عندكم، وعلى طول فكرت فيه حق {use}.")[k % 3] if thing
                else (f"أتابع شغلكم، وحاب أستخدم شي من عندكم في {use}.", f"أدور شي يساعدني في {use}، وشغلكم قريب من اللي أحتاجه.")[k % 2])
        cost = "بدون أي تكلفة علي" if near else "بدون أي تكلفة علي، بما فيها الشحن والجمارك"
        body = [f"هلا فريق {c.name} 👋", " ".join(x for x in ("أنا علي الرمضان (Akhuzai) من البحرين، مصور وصانع محتوى سيارات ورياضة محركات، وأصور في حلبة البحرين الدولية من 2009.", facts_line(f, "ar")) if x), f"{hook} وعندي فكرة فيديو: {idea}.",
                f"إذا توفرون لي المنتج {cost}، أجربه في تصويري وأسوي لكم محتوى احترافي وريفيو بتجربتي الفعلية. ونتفق على التفاصيل قبل ما نبدأ.", ("إذا الفكرة تناسبكم، يسعدني نتواصل ونرتب التفاصيل.", "شنو رايكم؟ إذا مهتمين نرتب التفاصيل.", "إذا في شخص مسؤول عن التعاونات، ياليت توصلون له الرسالة.")[k % 3], sign(f, "ar")]
        subject = f"فكرة تعاون: {thing} في حلبة البحرين" if thing else f"فكرة تعاون مع {c.name}"
    else:
        _ar, _w, _u, use, ideas = CATEGORIES.get(c.category) or CATEGORIES["mount"]
        idea = ideas[k % 2]
        a = f"your {thing}" if thing else "your products"
        hook = ((f"Your {thing} caught my attention. I think it would work well for {use}.", f"I came across the {thing} on your website while looking for something for {use}.", f"I've been looking for help with {use}, and your {thing} looks right for it.")[k % 3] if thing
                else (f"I found you while looking for something for {use}, and your work looks close to what I need.", f"I'd like to use one of your products for {use}.")[k % 2])
        pr = d.get("creators")
        body = [f"Hey {c.name} team! 👋", " ".join(x for x in ("I'm Ali, better known as Akhuzai, an automotive videographer and content creator based in Bahrain. I've been filming at Bahrain International Circuit since 2009, and my work includes the Rising Talents content.", facts_line(f)) if x), f"{hook} The video I have in mind: {idea}.",
                ("I saw that you work with creators. " if pr and pr.get("kind") == "creators" else "") + f"If you're open to providing {a if thing else 'the product'} with all costs covered on your end, including shipping to Bahrain, customs and taxes, I'd be happy to create professional content and share an honest review based on using it. We'd agree on the details before anything ships.",
                ("Let me know if you're interested, and we can discuss the details!", "Would you be up for it?", "If someone else handles collaborations, could you pass this on to them?")[k % 3], sign(f, "en")]
        subject = (f"Collab idea: {thing} at Bahrain International Circuit", f"{thing} on a race night in Bahrain", f"A track video with your {thing}")[k % 3] if thing else (f"Collab idea with {c.name}", f"{c.name} at Bahrain International Circuit")[k % 2]
    return {"subject": subject[:120], "body": "\n\n".join(body), "product": thing, "idea": idea}


def both(c, f: dict) -> dict:
    """The two versions; only the one he approves is ever sent."""
    en, ar = first(c, f, "en"), first(c, f, "ar")
    return {"lang": language(c), "product": en["product"], "en": {k: en[k] for k in ("subject", "body")}, "ar": {k: ar[k] for k in ("subject", "body")}}


def followup(c, n: int, product: str | None, lang: str = "en", f: dict | None = None) -> str:
    s = sign(f or {}, lang)
    if lang == "ar":
        x = f"بخصوص {product}" if product else "بخصوص فكرة التعاون"
        return (f"هلا فريق {c.name}،\n\nأذكركم برسالتي {x}. الفكرة نفسها: أصور تجربتي الفعلية، والمنتج يكون بدون أي تكلفة علي.\n\nإذا في شخص ثاني مسؤول عن التعاونات، يسعدني أكلمه.\n\n{s}" if n == 1
                else f"هلا فريق {c.name}،\n\nهاي آخر رسالة مني {x} عشان ما أزعجكم. إذا ناسبكم الوقت بعدين، ردوا علي هني ونكمل.\n\n{s}")
    x = f"the {product}" if product else "the collaboration idea"
    return (f"Hey {c.name} team,\n\nA short follow-up on my note about {x}. The idea is the same: real use at the track and an honest review, with the product and its delivery covered on your end.\n\nIf someone else looks after this, I'd be glad to write to them instead.\n\n{s}" if n == 1
            else f"Hey {c.name} team,\n\nThis is my last note about {x}, so I don't fill your inbox. If the timing is better later, just reply here and I'll pick it up.\n\n{s}")


# --------------------------------------------------------------------------- their answer
# key: (pattern, Arabic for him, sentence for the reply)
RULES: tuple[tuple[str, str, str, str], ...] = (
    ("no", r"not (?:interested|able to|looking|taking|something we)|unfortunately|no longer|at capacity|we (?:have to )?(?:pass|decline)|don'?t (?:currently )?(?:offer|do|have) (?:any )?(?:sponsor|collab|partner|free)", "رفضوا أو ما عندهم مجال الحين", ""),
    ("discount", r"\d{1,2}\s*% (?:off|discount)|discount(?:ed)? (?:code|price|rate)|promo code|at cost|wholesale price", "يعرضون خصم، مو منتج مجاني", "Thank you for the discount offer. I only work with products that are sent free of charge, so a discount isn't something I can use."),
    ("refund", r"reimburse|refund(?:ed)? (?:you )?(?:after|once|when)|purchase (?:it|the product) (?:first|yourself)|buy (?:it|the product) (?:first|yourself)|money back after", "يبونك تشتري أول ويرجعون الفلوس", "I can't buy the product first and be refunded later. It would need to be sent to me directly."),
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
      "refund": (r"(?:تشتري|اشتر\w*|شراء)[^.\n]{0,40}(?:نرجع|نعوض|استرجاع|تعويض)", "ما أقدر أشتري المنتج أول وأسترجع المبلغ بعدين. يكون منكم مباشرة."), "deposit": (r"تأمين|عربون|مبلغ مقدم", "ما أدفع تأمين ولا عربون."),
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
    bad = [f for f in found if f["key"] in ("discount", "refund", "deposit", "shipping", "rights", "exclusive", "many", "script")]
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
            L.append("شرطي بسيط: المنتج وكل التكاليف عليكم، وأنا أسوي ريفيو صادق وريل نتفق عليه قبل. يناسبكم؟")
        elif "address" in keys or "yes" in keys:
            L.append("للتأكيد: توفرون " + (product or "المنتج") + " بدون أي تكلفة علي، وأنا أسوي ريل واحد مع ريفيو صادق وأذكر إن المنتج وصلني منكم. صح؟")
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
        L.append("My terms are simple: the product, shipping to Bahrain, customs and taxes are covered by you, and I make an honest review and a Reel that we agree on in writing first. Does that work for you?")
    elif "address" in keys or "yes" in keys:
        L.append("To keep it clear, this is what I understand: " + (f"you send the {product}" if product else "you send the product") + ", with shipping to Bahrain, customs and taxes covered by you. I make one Reel with an honest review and say that the product was sent to me. Please confirm that this is right.")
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
    known = {re.sub(r"\D", "", str(v)) for v in (f.get("followers"), f.get("views_90d")) if v}
    for n in re.findall(r"\d[\d,.]*\s*(?:followers|views|subscribers|متابع|مشاهدة)|\d[\d.]*\s*[kKmM]\b", re.sub(r"https?://\S+|\S+\.com/\S+", "", body)):
        if re.sub(r"\D", "", n) not in known:
            warn.append(f"رقم مو من إحصائياتك الحالية: {n.strip()}")
    if kind == "first" and not re.search(r"customs|جمارك|بدون أي تكلفة", body, re.I):
        warn.append("ما فيها شرط إن كل التكاليف عليهم")
    mine = re.sub(r"\D", "", str(f.get("phone") or ""))
    rest = re.sub(r"\+?[\d][\d \-]{6,}\d", lambda m: "" if mine and re.sub(r"\D", "", m[0]) in (mine, mine[-8:]) else m[0], body)
    if re.search(r"\b(?:block|road|building|flat|villa)\s*(?:no\.?\s*)?\d+|\+?973[\s\-]?\d{4}|\b\d{8}\b", rest, re.I):
        warn.append("فيها عنوان أو رقم تلفون")
    if len(body.split()) > 260:
        warn.append("طويلة، الشركات تقرا القصير")
    return {"stop": stop, "warn": warn}
