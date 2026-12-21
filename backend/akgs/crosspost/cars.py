"""Car names from the owner's own data only (his hashtags, his caption, verified facts) - never guessed.

#PorscheGT2rs -> "Porsche GT2 RS", #LamborghiniLife #RevueltoPower -> "Lamborghini Revuelto", #Corvette #C7 ->
"Corvette C7", #DragRacing -> nothing. Used by the long-video factory (compile.py) for labels and titles.
"""
from __future__ import annotations

import re
import unicodedata

from .core import _pretty_tag

_MAKERS = {  # folded hashtag/caption prefix -> how the brand is written
    "mercedesamg": "Mercedes-AMG", "mercedes": "Mercedes", "porsche": "Porsche", "ferrari": "Ferrari",
    "lamborghini": "Lamborghini", "nissan": "Nissan", "bmw": "BMW", "audi": "Audi", "toyota": "Toyota",
    "mclaren": "McLaren", "chevrolet": "Chevrolet", "ford": "Ford", "dodge": "Dodge", "lexus": "Lexus",
    "honda": "Honda", "mazda": "Mazda", "subaru": "Subaru", "mitsubishi": "Mitsubishi", "bentley": "Bentley",
    "rollsroyce": "Rolls-Royce", "astonmartin": "Aston Martin", "maserati": "Maserati", "bugatti": "Bugatti",
    "koenigsegg": "Koenigsegg", "pagani": "Pagani", "cadillac": "Cadillac", "lotus": "Lotus", "amg": "AMG",
}
_MAKER_KEYS = sorted(_MAKERS, key=len, reverse=True)
_PLAIN_WORD_MAKERS = {"lotus", "ford", "dodge"}       # ordinary words too: from a caption only with a model after them
# a model name that can stand alone (folded, lowercase)
_NAMED = re.compile(
    r"^(?:gt[234](?:rs)?|gtr(?:3[2-5])?|r3[2-5]|skyline|godzilla|revuelto|huracan|aventador|urus|svj|lp\d{3,4}(?:-?\d)?|"
    r"pista|f8|f\d{2,3}|sf90|laferrari|purosangue|r8|supra|corvette|camaro|mustang|c[678]|z06|zr1|[cegs]63s?|m[2-8]|"
    r"mk[45]|\d{3}s|\d{3}lt|senna|artura|s2000|nsx|emira|evora|exige|cayman|boxster|carrera|911|chiron|veyron|jesko|"
    r"huayra|zonda|countach|murcielago|gallardo|diablo|enzo|taycan)$")
# words that may follow a brand or a model name inside one name ("Porsche 911 Turbo S", "488 Challenge")
_SUFFIX = {"rs", "gt", "gts", "turbo", "s", "m", "challenge", "pista", "scuderia", "speciale", "competizione",
           "competition", "performante", "tecnica", "evo", "sto", "svj", "spyder", "spider", "track", "edition", "nismo",
           "cs", "csl", "clubsport", "weissach", "touring", "gtr", "r", "v8", "v10", "v12", "mk4", "mk5", "mkv", "mkiv",
           "lt", "sf"}
# which model names belong to which brand (so "#Lamborghini #GT3RS" never becomes "Lamborghini GT3 RS")
_MAKER_MODELS = {
    "Porsche": r"gt\d?|911|turbo|cayman|boxster|carrera|taycan|918|rs|s",
    "Ferrari": r"\d{3}\w*|f\d+\w*|sf90|pista|challenge|scuderia|laferrari|enzo|purosangue|speciale",
    "Lamborghini": r"revuelto|huracan|aventador|urus|lp\d+\S*|svj|sto|countach|murcielago|gallardo|diablo|performante|evo|tecnica",
    "Nissan": r"gtr\d*|r3\d\w*|skyline|godzilla|nismo|gt|r",
    "Audi": r"r8\w*|rs\d\w*|v10",
    "Toyota": r"supra\w*|mk\d|mkv|mkiv",
    "BMW": r"m\d?\w*|cs|csl",
    "Chevrolet": r"corvette|camaro|c\d|z06|zr1",
    "McLaren": r"\d{3}\w*|senna|artura",
    "Honda": r"s2000|nsx",
    "Lotus": r"emira|evora|exige",
}


def _fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", (s or "").lower()) if not unicodedata.combining(c))


def _chunks(s: str) -> set[str]:
    return set(re.findall(r"[a-z]+|\d+", _fold(s).replace(" ", "")))


def _same_or_part(a: str, b: str) -> bool:
    """'GTR35' ~ 'R35 GTR', 'GT3' part of 'GT3 RS': one name, never listed twice."""
    ca, cb = _chunks(a), _chunks(b)
    return bool(ca and cb) and (ca <= cb or cb <= ca)


def _upper_code(w: str) -> list[str]:
    """r8v10 -> R8 V10, 720s -> 720S (model codes with digits are written in capitals)."""
    if re.search(r"\d", w) and len(w) <= 7 and re.fullmatch(r"[A-Za-z0-9-]+", w):
        return [p.upper() for p in re.sub(r"(?<=\d)(?=[A-Za-z]+\d)", " ", w).split()]
    return [w]


def _tag_words(tag: str) -> tuple[str | None, list[str]]:
    """#McLaren720S -> ('McLaren', ['720S']); #RevueltoPower -> (None, ['Revuelto', 'Power'])."""
    low = _fold(tag)
    maker = next((k for k in _MAKER_KEYS if low.startswith(k)), None)
    rest = tag
    if maker:
        rest = tag[len(maker):] if _fold(tag[:len(maker)]) == maker else low[len(maker):]
    words: list[str] = []
    for w in (_pretty_tag(rest).split() if rest else []):
        words += _upper_code(w)
    return (_MAKERS[maker] if maker else None), words


def _is_model_word(lw: str) -> bool:
    return bool(_NAMED.match(lw)) or lw in _SUFFIX or bool(re.search(r"\d", lw) and len(lw) <= 7)


def _model_words(words: list[str], after_maker: bool) -> list[str]:
    out: list[str] = []
    for i, w in enumerate(words):
        lw = _fold(w)
        if not out and not after_maker and not _NAMED.match(lw):
            nxt = _fold(words[i + 1]) if i + 1 < len(words) else ""
            # a name without a brand starts with a known model, or a number before one ("488 Pista")
            if not (re.fullmatch(r"\d{2,4}[a-z]{0,2}", lw) and (_NAMED.match(nxt) or nxt in _SUFFIX)):
                return []
        if not _is_model_word(lw):
            break
        out.append(w)
    return out[:4]


def _fits_maker(maker: str, model: str) -> bool:
    pat = _MAKER_MODELS.get(maker)
    first = _fold(model.split()[0]) if model else ""
    return not pat or not first or bool(re.fullmatch(pat, first))


def car_from_tags(tags: list[str]) -> tuple[str | None, str] | None:
    """(brand, model) from his own hashtags, or None. Never adds a word his tags don't have."""
    phrases: list[tuple[str | None, str]] = []
    for t in tags:
        maker, words = _tag_words(t)
        model = " ".join(_model_words(words, after_maker=bool(maker)))
        if maker or model:
            phrases.append((maker, model))
    if not phrases:
        return None
    maker = next((mk for mk, _ in phrases if mk), None)
    models = [md for _, md in phrases if md]
    if maker:
        base = next((md for mk, md in phrases if mk == maker and md), "")
        others = [o for o in models if o != base and _fits_maker(maker, o)]
        if base:
            sup = next((o for o in others if _chunks(base) < _chunks(o)), None)
            if sup:
                base = sup
            elif re.fullmatch(r"\d+", base) and others and not re.fullmatch(r"\d+", others[0].split()[0]):
                base = f"{base} {others[0]}"                       # #porsche911 + #gt3rs -> Porsche 911 GT3 RS
        elif others:
            base = max(others, key=lambda s: (len(s.split()), len(s)))
        return maker, base
    first = models[0]
    sup = next((o for o in models[1:] if _chunks(first) < _chunks(o)), None)
    if sup:
        return None, sup
    if not re.search(r"\d", first):                                # #Corvette #C7 -> Corvette C7
        nxt = next((o for o in models[1:] if re.search(r"\d", o) and not (_chunks(o) & _chunks(first))), None)
        if nxt:
            return None, f"{first} {nxt}"
    return None, first


def car_from_caption(text: str) -> tuple[str | None, str] | None:
    """A car named in his caption ('A Ferrari 430 Scuderia, ...', '281 km/h... the GTR35'), else None."""
    toks = re.findall(r"[A-Za-z0-9\u00C0-\u024F]+(?:-\d+)?", text or "")
    for i, t in enumerate(toks):
        lw = _fold(t)
        if lw in _MAKERS:
            model = [w2 for w in _model_words(toks[i + 1:i + 5], after_maker=True) for w2 in _upper_code(w)]
            if model or lw not in _PLAIN_WORD_MAKERS:
                return _MAKERS[lw], " ".join(model)
            continue
        if _NAMED.match(lw) and not re.fullmatch(r"\d{3}s?|m[2-8]|c[678]|f\d{2,3}", lw):
            rest = _model_words(toks[i:i + 4], after_maker=False)
            if rest:
                return None, " ".join(w2 for w in rest for w2 in _upper_code(w))
    return None


def _label(maker: str | None, model: str) -> str:
    words = " ".join(x for x in (maker, model) if x).split()
    return " ".join(words[:5])[:32].strip()


def _split_label(label: str) -> tuple[str | None, str]:
    words = label.split()
    if words and _fold(words[0]).replace("-", "") in _MAKERS:
        return words[0], " ".join(words[1:])
    return None, label


def _is_car_word(w: str) -> bool:
    lw = _fold(w)
    return lw.replace("-", "") in _MAKERS or bool(_NAMED.match(lw))
