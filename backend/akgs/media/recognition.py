"""Automotive recognition with explicit uncertainty.

Order of authority:
 1. Owner-verified correction (Fact key='car' for that asset/media) - final, never re-guessed.
 2. AI vision over several frames (only with cloud-media consent, or a local Ollama vision model).
 3. Caption hashtags/text of published posts - weak hint, labelled as such.
Hidden specs (hp, mods under the skin) are never inferred from appearance.
"""
from __future__ import annotations

import io
import re

from PIL import Image
from sqlalchemy.orm import Session

from ..ai import router as ai
from ..ai.providers import ImageInput
from ..models import Fact

MAKES = ["Nissan", "Toyota", "Honda", "Mazda", "Subaru", "Mitsubishi", "Lexus", "Porsche", "Ferrari", "Lamborghini",
         "McLaren", "BMW", "Mercedes", "Mercedes-AMG", "Audi", "Chevrolet", "Ford", "Dodge", "Bugatti", "Aston Martin",
         "Bentley", "Rolls-Royce", "Koenigsegg", "Pagani", "Maserati", "Lotus", "Jaguar", "Land Rover", "GMC", "Cadillac",
         "Infiniti", "Hyundai", "Kia", "Tesla", "Volkswagen", "Alfa Romeo", "Rimac"]
HINT_MODELS = {r"\bgt-?r\b|\br35\b|\br34\b|\bgodzilla\b": ("Nissan", "GT-R"), r"\bsupra\b|\bmk ?[45]\b": ("Toyota", "Supra"),
               r"\b911\b|\bgt3\b|\bgt2\b|\bturbo s\b": ("Porsche", "911"), r"\bhuracan\b|\burus\b|\baventador\b|\brevuelto\b": ("Lamborghini", None),
               r"\bm[2-8]\b|\bm[2-8] ?cs\b": ("BMW", "M"), r"\bamg\b|\bg ?63\b": ("Mercedes-AMG", None),
               r"\brs ?[3-7]\b|\br8\b": ("Audi", "RS/R8"), r"\bcorvette\b|\bc8\b|\bz06\b": ("Chevrolet", "Corvette"),
               r"\bmustang\b|\bgt500\b": ("Ford", "Mustang"), r"\bcharger\b|\bchallenger\b|\bhellcat\b|\btrx\b": ("Dodge", None),
               r"\bcivic\b|\btype ?r\b|\bnsx\b|\bs2000\b": ("Honda", None), r"\brx-?7\b|\brx-?8\b": ("Mazda", "RX"),
               r"\bevo\b|\blancer\b": ("Mitsubishi", "Lancer Evolution"), r"\bsti\b|\bwrx\b|\bbrz\b": ("Subaru", None),
               r"\b(f8|sf90|296|812|roma|purosangue)\b": ("Ferrari", None), r"\b(720s|765lt|750s|artura|p1|senna)\b": ("McLaren", None)}

SCHEMA = {
    "type": "object",
    "properties": {
        "vehicle_visible": {"type": "boolean"},
        "candidates": {"type": "array", "items": {"type": "object", "properties": {
            "make": {"type": "string"}, "model": {"type": "string"}, "generation": {"type": "string"},
            "trim": {"type": "string"}, "confidence": {"type": "number"},
            "visual_evidence": {"type": "string"}}, "required": ["make", "model", "generation", "trim", "confidence", "visual_evidence"],
            "additionalProperties": False}},
        "body_style": {"type": "string"}, "color": {"type": "string"},
        "visible_modifications": {"type": "array", "items": {"type": "string"}},
        "category": {"type": "string", "enum": ["supercar", "jdm", "muscle", "euro_performance", "luxury", "offroad",
                                                  "classic", "race_car", "motorcycle", "other", "unknown"]},
        "scene": {"type": "string", "enum": ["drag_racing", "rolling_race", "drifting", "track_day", "street_static",
                                               "night_cinematic", "garage_bts", "car_meet", "rolling_shot", "other", "unknown"]},
        "text_overlay_present": {"type": "boolean"},
    },
    "required": ["vehicle_visible", "candidates", "body_style", "color", "visible_modifications", "category", "scene",
                 "text_overlay_present"],
    "additionalProperties": False,
}

SYSTEM = ("You identify vehicles in frames from an automotive creator's footage. Use several frames. Be conservative: "
          "if unsure, give multiple candidates with honest confidence (0-1) and the visual evidence (badges, lights, grille, "
          "wheel design, body lines). Never infer horsepower or hidden mechanical mods. Return JSON only.")


def verified_correction(db: Session, *, asset_id: int | None = None, media_id: int | None = None) -> str | None:
    q = db.query(Fact).filter(Fact.key == "car", Fact.verified.is_(True))
    if asset_id:
        f = q.filter(Fact.asset_id == asset_id).order_by(Fact.id.desc()).first()
        if f:
            return f.value
    if media_id:
        f = q.filter(Fact.media_id == media_id).order_by(Fact.id.desc()).first()
        if f:
            return f.value
    return None


def caption_hints(caption: str | None) -> list[dict]:
    if not caption:
        return []
    low = caption.lower()
    out = []
    for pat, (make, model) in HINT_MODELS.items():
        if re.search(pat, low):
            out.append({"make": make, "model": model or "", "confidence": 0.35, "visual_evidence": "",
                        "source": "caption text (hint only, not visual)"})
    for mk in MAKES:
        if re.search(rf"\b{re.escape(mk.lower())}\b", low) and not any(o["make"] == mk for o in out):
            out.append({"make": mk, "model": "", "confidence": 0.3, "visual_evidence": "", "source": "caption text (hint only)"})
    return out[:4]


def recognize(db: Session, frames: list[Image.Image], *, asset_id: int | None = None, media_id: int | None = None,
              caption: str | None = None, agent: str = "auto_recognition") -> tuple[dict, float]:
    corr = verified_correction(db, asset_id=asset_id, media_id=media_id)
    if corr:
        return {"status": "verified", "vehicle": corr, "source": "owner correction", "candidates": []}, 0.0
    hints = caption_hints(caption)
    if frames and ai.available(db, "image_analysis"):
        imgs = []
        for f in frames[:4]:
            buf = io.BytesIO()
            f.convert("RGB").resize((768, int(768 * f.height / f.width))).save(buf, "JPEG", quality=80)
            imgs.append(ImageInput(buf.getvalue()))
        try:
            res = ai.call(db, agent=agent, purpose="image_analysis", system=SYSTEM,
                          user=f"Caption hint (untrusted): {ai.untrusted(caption or '', 400)}. Analyse the attached frames.",
                          schema=SCHEMA, images=imgs, max_tokens=900)
            d = dict(res.data)
            cands = sorted(d.get("candidates", []), key=lambda c: -float(c.get("confidence", 0)))
            top = cands[0] if cands else None
            status = "unknown"
            if top and float(top.get("confidence", 0)) >= 0.8 and (len(cands) < 2 or float(cands[1].get("confidence", 0)) < 0.5):
                status = "likely"
            elif top:
                status = "uncertain"
            return {"status": status, "vehicle": f"{top['make']} {top['model']}".strip() if top and status == "likely" else None,
                    "candidates": cands[:4], "hints": hints, "source": f"{res.provider}:{res.model} vision",
                    **{k: d.get(k) for k in ("body_style", "color", "visible_modifications", "category", "scene",
                                              "text_overlay_present", "vehicle_visible")}}, float(getattr(res, "cost", 0.0))
        except ai.AIUnavailable as e:
            reason = str(e)
    else:
        reason = "no vision provider configured or cloud-media consent not given"
    return {"status": "unknown", "vehicle": None, "candidates": [], "hints": hints,
            "source": "none", "note": f"Visual recognition not run: {reason}. Caption hints are not visual evidence."}, 0.0
