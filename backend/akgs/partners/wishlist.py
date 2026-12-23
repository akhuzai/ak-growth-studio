"""The companies he listed himself on 23 Dec 2026, and the Arabic side of every category. A website here only says where to look: it is proven
first like every other (engine.examine). '-' means no website is known: then only an Instagram account found through Meta's official API counts,
and the page says that it was found by name."""
from __future__ import annotations

# name | website or - | category | country or - | brand it belongs to (agent and brand are never both written to)
TABLE = """
ZOOM Bahrain|zoom.bh|shop|Bahrain|
Curven Store|-|shop|Bahrain|
Ashrafs|ashrafs.com.bh|shop|Bahrain|
Intercol|intercol.com|shop|Bahrain|
Jaan Click Media|-|shop|Bahrain|
AlMidad|-|shop|Bahrain|
ADVANTI|-|shop|Bahrain|
Nexcel|-|shop|Bahrain|
Al Ershad Infotech|-|shop|Bahrain|
Sharaf DG Bahrain|bahrain.sharafdg.com|shop|Bahrain|
Chemical Guys Bahrain|-|care|Bahrain|Chemical Guys
Meguiar's Bahrain|-|care|Bahrain|Meguiar's
Mr. Shine|-|care|Bahrain|
Bin Hindi Car Care|-|care|Bahrain|
Ziebart Bahrain|- ziebartbahrain|care|Bahrain|
HD Automotive|-|care|Bahrain|
CAAGLO|-|care|Bahrain|
0-60 Motorsports|-|race|Bahrain|
Abu Sami Wheels|-|wheels|Bahrain|
Aljobani|-|wheels|Bahrain|
Garagy|-|care|Bahrain|
Alkuwaiti Group|-|wheels|Bahrain|Pirelli
TYREPLUS Bahrain|-|wheels|Bahrain|Michelin
AJM Kooheji Group|ajmkooheji.com|wheels|Bahrain|Bridgestone
Porsche Centre Bahrain|-|dealer|Bahrain|
Euro Motors|euromotors.com.bh|dealer|Bahrain|
Advanced Media|amt.tv|shop|UAE|
BHM Store|-|shop|UAE|
HotCold Photo|-|shop|UAE|
Cam4Sell|-|shop|UAE|
SONAX UAE|-|care|UAE|SONAX
Sony|sony.com|camera|Japan|
Canon|canon.com|camera|Japan|
Nikon|nikon.com|camera|Japan|
Fujifilm|fujifilm-x.com|camera|Japan|
Panasonic|panasonic.com|camera|Japan|
Blackmagic Design|blackmagicdesign.com|camera|Australia|
SIGMA|sigma-global.com|lens|Japan|
Tamron|tamron.com|lens|Japan|
Samyang|samyanglens.com|lens|South Korea|
Viltrox|viltrox.com|lens|China|
Laowa|venuslens.net|lens|China|
TTArtisan|ttartisan.com|lens|China|
Meike|meikeglobal.com|lens|China|
DZOFilm|dzofilm.com|lens|China|
Tokina|tokinalens.com|lens|Japan|
Kondor Blue|kondorblue.com|mount|USA|
Benro|benro.com|mount|China|
Leofoto|leofoto.com|mount|China|
Hohem|hohem.com|camera|China|
YC Onion|yconion.com|mount|China|
Edelkrone|edelkrone.com|mount|Turkey|
Accsoon|accsoon.com|power|China|
Portkeys|portkeys.com|computer|China|
Atomos|atomos.com|computer|Australia|
amaran|amarancreators.com|light|China|Aputure
Tiffen|tiffen.com|lens|USA|
H&Y Filters|hyfilters.com|lens|Hong Kong|
Kase|kasefilters.com|lens|China|
BOYA|boya-mic.com|audio|China|
Shure|shure.com|audio|USA|
Sennheiser|sennheiser.com|audio|Germany|
Jackery|jackery.com|power|USA|
Core SWX|coreswx.com|power|USA|
SWIT|swit.cc|power|China|
Tether Tools|tethertools.com|power|USA|
Kingston|kingston.com|storage|USA|
Crucial|crucial.com|storage|USA|
Seagate|seagate.com|storage|USA|
Western Digital|westerndigital.com|storage|USA|
Sabrent|sabrent.com|storage|USA|
Synology|synology.com|storage|Taiwan|
QNAP|qnap.com|storage|Taiwan|
ASUS|asus.com|computer|Taiwan|
LG|lg.com|computer|South Korea|
BenQ|benq.com|computer|Taiwan|
Dell|dell.com|computer|USA|
MSI|msi.com|computer|Taiwan|
Gigabyte|gigabyte.com|computer|Taiwan|
NVIDIA|nvidia.com|computer|USA|
Logitech|logitech.com|computer|Switzerland|
Elgato|elgato.com|computer|Germany|
TourBox|tourboxtech.com|computer|China|
Loupedeck|loupedeck.com|computer|Finland|
Wacom|wacom.com|computer|Japan|
CalDigit|caldigit.com|computer|USA|
Thinkware|thinkware.com|car|South Korea|
BlackVue|blackvue.com|car|South Korea|
OBDeleven|obdeleven.com|telemetry|Lithuania|
Carly|mycarly.com|telemetry|Germany|
SONAX|sonax.com|care|Germany|SONAX
Meguiar's|meguiars.com|care|USA|Meguiar's
Koch-Chemie|koch-chemie.com|care|Germany|
P&S Detail Products|psdetailproducts.com|care|USA|
Turtle Wax|turtlewax.com|care|USA|
Rupes|rupes.com|care|Italy|
Flex Tools|flex-tools.com|care|Germany|
XPEL|xpel.com|care|USA|
STEK|stek-usa.com|care|South Korea|
3M|3m.com|care|USA|
LLumar|llumar.com|care|USA|
BBS|bbs.com|wheels|Germany|
RAYS|rayswheels.co.jp|wheels|Japan|
Enkei|enkei.com|wheels|Japan|
HRE Wheels|hrewheels.com|wheels|USA|
AP Racing|apracing.com|race|UK|
Brembo|brembo.com|race|Italy|
Michelin|michelin.com|wheels|France|Michelin
Pirelli|pirelli.com|wheels|Italy|Pirelli
Bridgestone|bridgestone.com|wheels|Japan|Bridgestone
Yokohama|y-yokohama.com|wheels|Japan|
Toyo Tires|toyotires.com|wheels|Japan|
"""
GROUPS = {"Chemical Guys": "Chemical Guys", "Aputure": "Aputure"}          # brands that were in the list before
COUNTRY = {"RaceBox": "Bulgaria", "Garmin": "USA", "DJI": "China", "GoPro": "USA", "Neewer": "China", "Ulanzi": "China", "K&F Concept": "China", "PGYTECH": "China", "Falcam": "China", "Tilta": "China", "Manfrotto": "Italy", "Peak Design": "USA",
           "Rode": "Australia", "Hollyland": "China", "Saramonic": "China", "Zoom": "Japan", "Tentacle Sync": "Germany", "Anker": "China", "UGREEN": "China", "Baseus": "China", "EcoFlow": "China", "Bluetti": "China", "Aputure": "China", "Godox": "China",
           "Zhiyun": "China", "Nanlite": "China", "SIRUI": "China", "Lexar": "USA", "SanDisk": "USA", "Angelbird": "Austria", "ProGrade Digital": "USA", "PolarPro": "USA", "NiSi": "China", "Moment": "USA", "Chemical Guys": "USA", "Gtechniq": "UK",
           "CarPro": "South Korea", "Gyeon": "South Korea", "Adam's Polishes": "USA", "70mai": "China", "VIOFO": "China", "Allen": "USA", "WANDRD": "USA", "SPINN Design": "Germany", "Sparco": "Italy", "OMP Racing": "Italy", "Alpinestars": "Italy"}
GULF = ("Bahrain", "UAE", "Saudi Arabia", "Kuwait", "Qatar", "Oman")
COUNTRY_AR = {"Bahrain": "البحرين", "UAE": "الإمارات", "Japan": "اليابان", "China": "الصين", "USA": "أمريكا", "Germany": "ألمانيا", "UK": "بريطانيا", "Italy": "إيطاليا", "South Korea": "كوريا الجنوبية", "Taiwan": "تايوان", "France": "فرنسا", "Australia": "أستراليا",
              "Turkey": "تركيا", "Hong Kong": "هونغ كونغ", "Switzerland": "سويسرا", "Finland": "فنلندا", "Lithuania": "ليتوانيا", "Bulgaria": "بلغاريا", "Austria": "النمسا"}

# category: (how he would use it, two video ideas) in Arabic, same order as in catalog.CATEGORIES
ARABIC: dict[str, tuple[str, tuple[str, str]]] = {
    "mount": ("تثبيت كاميراتي على السيارات من برا وقت السرعة", ("سيارة وحدة وثلاث أماكن تثبيت، ونشوف شكل كل زاوية وقت السرعة", "تركيبه على السيارة قدام الكاميرا، وبعدها اللقطات اللي طلعت منه كاملة")),
    "camera": ("تصوير السيارات من برا وداخل، وأغلبها بالليل", ("نفس اللقطة مرتين بالليل، مرة بكاميرتي ومرة بكاميرتكم", "سحبة كاملة من الانطلاقة لين النهاية بدون قص، والناس تحكم على الصورة")),
    "telemetry": ("أبين السرعة والأرقام الحقيقية مع اللقطة", ("سحبة دراغ وأرقام جهازكم على الشاشة من البداية للنهاية", "سيارتين وجهاز واحد يحسم منو الأسرع")),
    "audio": ("تسجيل صوت المكاين والعوادم بدون صوت الهوا", ("نفس العادم مرة بمايك الكاميرا ومرة بمايككم", "كيف أثبت المايك قريب من العادم، والصوت اللي يطلع")),
    "power": ("تشغيل كم كاميرا طول ليلة سباق", ("ليلة سباق كاملة على بطارياتكم، والساعات مكتوبة على الشاشة", "شنو في شنطتي للحلبة، وشنو يخليها كلها مشحونة")),
    "light": ("إضاءة السيارات الواقفة والتفاصيل بالليل", ("سيارة غامجة، ضوء واحد، وخمس لقطات", "البادوك بالليل قبل الضوء وبعده")),
    "storage": ("تسجيل لقطات 360 طويلة وحفظها في الحلبة", ("ليلة سباق كاملة تنحفظ قبل ما أطلع من الحلبة", "هل الكرت يلحق؟ لقطات طويلة على سيارة تمشي")),
    "lens": ("التحكم بالانعكاسات على الصبغ والجام", ("نفس السيارة بالفلتر وبدونه", "كيف أتخلص من انعكاس الجام")),
    "drone": ("لقطات واسعة للسيارات في الأماكن المسموحة", ("لقطات من فوق في مكان مسموح فيه الطيران", "سيارة وحدة من الأرض ومن الجو")),
    "car": ("التصوير داخل السيارة وحولها", ("الكابينة وقت لفة سريعة", "كيف يتحمل الجهاز يوم كامل في الحلبة")),
    "care": ("تجهيز السيارات قبل التصوير", ("سيارة مغبرة من الحلبة تتنظف بمنتجاتكم وتتصور تحت الإضاءة", "قبل وبعد، من قريب عشان يبين الصبغ")),
    "race": ("تصوير السواق ومعداتهم في فعاليات حقيقية", ("السايق يتجهز، وبعدها السحبة", "منتجكم مستخدم في الحلبة، بدون تمثيل")),
    "software": ("مونتاج لقطات السباق أسرع", ("من لقطات خام إلى ريل جاهز على الشاشة", "نفس المقطع بأداتكم وبدونها")),
    "bag": ("نقل الكاميرات بين البتات والدراغ والبادوك", ("كل اللي آخذه لليلة سباق وكيف يدخل في الشنطة", "أسبوع حلبة في شنطة وحدة")),
    "shop": ("تجهيز عدة تصوير لليلة سباق", ("أدخل محلكم، أختار عدة ليلة سباق، ونشوف شنو صورت فيها", "قطعة وحدة من محلكم أجربها في الحلبة نفس اليوم")),
    "wheels": ("تصوير الفرق على سيارة حقيقية قبل وبعد التركيب", ("سيارة وحدة من التركيب لين أول انطلاقة", "التفاصيل من قريب، وبعدها كاميرا على مستوى التاير والسيارة تمشي")),
    "dealer": ("تصوير سياراتكم بنفس أسلوبي في الحلبة", ("يوم كامل مع سيارة وحدة: التفاصيل، الصوت، والكاميرا برا", "نفس السيارة بعيون مصور حلبة، بدون كلام إعلاني")),
    "computer": ("مونتاج لقطات السباقات في البيت", ("ليلة سباق كاملة من الكرت لين الريل على جهازكم", "قبل وبعد: كم وفرت من وقت المونتاج")),
    "other": ("شغلي في تصوير السيارات", ("تجربة حقيقية في الحلبة", "قبل وبعد")),
}


def rows() -> list[dict]:
    out = []
    for ln in TABLE.strip().splitlines():
        n, site, cat, country, brand = (x.strip() for x in ln.split("|"))
        site, _, handle = site.partition(" ")
        out.append({"name": n, "site": None if site == "-" else site, "handle": handle or None, "category": cat, "country": country if country != "-" else None, "brand": brand or None})
    return out
