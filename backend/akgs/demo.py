"""Demo data - ONLY written to the separate demo database. Every record is labelled [DEMO].

Used to explore the interface before connecting Instagram. Never mixed with real data:
the real database is a different file and this function refuses to run outside Demo mode.
"""
from __future__ import annotations

import random
from datetime import timedelta

from sqlalchemy.orm import Session

from . import activity
from .config import get_config
from .models import Comment, IGAccount, Media, MetricSnapshot, utcnow

CARS = ["Nissan GT-R R35", "Toyota Supra MK4", "Porsche 911 GT3", "Lamborghini Huracan", "BMW M4", "Honda NSX"]
SCENES = ["drag_racing", "rolling_race", "night_cinematic", "track_day", "drifting"]
COMMENTS = ["[DEMO] Amazing shot bro", "[DEMO] ما شاء الله تصوير جميل", "[DEMO] شنو الكاميرا؟", "[DEMO] بكم تصوير السيارة؟",
            "[DEMO] more GT-R videos please", "[DEMO] 🔥🔥", "[DEMO] وين التصوير؟", "[DEMO] check my page for promo dm me",
            "[DEMO] نبي فيديوهات صوت عادم اكثر", "[DEMO] clean edit, what app?"]


def seed_demo(db: Session) -> dict:
    if get_config().boot.data_mode != "demo":
        raise RuntimeError("refusing to seed demo data outside Demo mode")
    if db.query(IGAccount).filter_by(ig_user_id="demo").first():
        return {"seeded": False, "note": "already seeded"}
    rnd = random.Random(42)
    acct = IGAccount(ig_user_id="demo", username="demo_account", login_type="facebook", token_secret_name="demo:none",
                     status="demo", granted_scopes=[], followers_count=12000, historical_done=True)
    db.add(acct)
    db.flush()
    now = utcnow()
    for i in range(24):
        ts = now - timedelta(days=i * 2 + 1, hours=rnd.randint(0, 6))
        car, scene = rnd.choice(CARS), rnd.choice(SCENES)
        m = Media(ig_media_id=f"demo_{i}", account_id=acct.id, media_type="VIDEO", media_product_type="REELS",
                  caption=f"[DEMO] {car} {scene.replace('_', ' ')}\nما شاء الله\n#risingtalents #Bahrain #carsofinstagram",
                  permalink=None, timestamp=ts, origin="historical", analysis_status="done", analysis_level="metadata",
                  tags={"vehicle": {"value": car, "source": "demo", "verified": False},
                        "scene": {"value": scene, "source": "demo", "verified": False},
                        "night": {"value": scene == "night_cinematic", "source": "demo"}})
        db.add(m)
        db.flush()
        base = rnd.lognormvariate(9, 0.7)
        for age in (1, 3, 6, 12, 24, 48, 72, 168):
            if ts + timedelta(hours=age) > now:
                break
            frac = min(1.0, (age / 72) ** 0.5)
            for metric, mult in (("views", 1), ("reach", 0.7), ("shares", 0.01), ("saved", 0.008), ("likes", 0.05)):
                db.add(MetricSnapshot(account_id=acct.id, media_id=m.id, metric=metric, value=round(base * frac * mult),
                                      age_hours=age, checkpoint=f"{age}h", source="DEMO synthetic",
                                      captured_at=ts + timedelta(hours=age)))
        for j in range(rnd.randint(1, 4)):
            db.add(Comment(ig_comment_id=f"demo_c_{i}_{j}", media_id=m.id, ig_media_id=m.ig_media_id,
                           text=rnd.choice(COMMENTS), username=f"demo_user_{rnd.randint(1, 30)}",
                           timestamp=ts + timedelta(hours=j), origin="live" if i < 2 else "historical",
                           process_state="new" if i < 2 else "learning_only"))
    for d in range(30):
        db.add(MetricSnapshot(account_id=acct.id, metric="followers_count", value=12000 - (30 - d) * rnd.randint(5, 20),
                              period="snapshot", source="DEMO synthetic", captured_at=now - timedelta(days=30 - d)))
    activity.log(db, "chief_of_staff", "Demo data created (synthetic, demo database only)", "info", source="demo")
    return {"seeded": True, "media": 24}
