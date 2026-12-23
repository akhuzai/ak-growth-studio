"""Owner-approved hot patches: nothing runs before approval, protected files and DMs are refused, revert works."""
import importlib
import sys

import pytest

from akgs import hotpatch


def _mod(name="akgs.tmp_hp_mod"):
    sys.modules.pop(name, None)
    return importlib.import_module(name)


@pytest.fixture()
def hp(cfg, monkeypatch):
    monkeypatch.setattr(hotpatch, "restart_soon", lambda *a, **k: None)
    yield hotpatch
    sys.meta_path[:] = [f for f in sys.meta_path if not isinstance(f, hotpatch._Finder)]
    sys.modules.pop("akgs.tmp_hp_mod", None)


def test_protected_and_dm_and_bad_syntax_are_refused(hp):
    for p in ("akgs/policy.py", "akgs/security/core.py", "akgs/hotpatch.py", "akgs/api/routes_dev.py", "akgs/__init__.py"):
        with pytest.raises(ValueError, match="protected"):
            hp.propose(p, "x = 1\n")
    with pytest.raises(ValueError, match="Only backend"):
        hp.propose("../etc/passwd.py", "x=1")
    with pytest.raises(ValueError, match="Only backend"):
        hp.propose("akgs/../x.py", "x=1")
    with pytest.raises(ValueError, match="Direct Messages"):
        hp.propose("akgs/comments/reply.py", "SCOPE = 'instagram_manage_messages'\n")
    with pytest.raises(ValueError, match="syntax"):
        hp.propose("akgs/comments/reply.py", "def (:\n")


def test_nothing_runs_until_approved_then_overlay_wins_and_revert_restores(hp):
    hp.propose  # noqa: B018
    r = hp.propose("akgs/tmp_hp_mod.py", "VALUE = 2\n", "test")
    assert hp.pending() and hp.effective_version() == hp.__version__
    assert not hp.active_files()
    out = hp.approve(r["id"])
    assert out["version"] == f"{hp.__version__}.1" and hp.active_files() == ["akgs/tmp_hp_mod.py"]
    hp.install()  # what happens at the next start
    assert _mod().VALUE == 2
    assert hp.effective_version() == f"{hp.__version__}.1"
    hp.revert("akgs/tmp_hp_mod.py")
    assert not hp.active_files() and hp.effective_version() == hp.__version__


def test_new_app_version_retires_old_patches(hp, monkeypatch):
    r = hp.propose("akgs/tmp_hp_mod.py", "VALUE = 3\n")
    hp.approve(r["id"])
    s = hp.load_state()
    s["base_version"] = "0.0.1"
    hp.save_state(s)
    hp.install()
    assert not hp.active_files() and hp.load_state()["level"] == 0


def test_safe_mode_quarantines_after_failed_starts(hp):
    r = hp.propose("akgs/tmp_hp_mod.py", "VALUE = 4\n")
    hp.approve(r["id"])  # unconfirmed = True
    hp.install()
    hp.install()
    assert hp.active_files()
    hp.install()  # third start that never proved itself
    assert not hp.active_files()
    assert any(p.name.startswith("quarantine-") for p in hp.patches_dir().iterdir())


def test_api_is_local_only_off_by_default_and_flow_works(cfg, client, monkeypatch):
    from fastapi.testclient import TestClient

    from akgs.api.app import create_app
    from tests.conftest import login
    monkeypatch.setattr(hotpatch, "restart_soon", lambda *a, **k: None)
    login(client)  # the phone / LAN (192.168.x.x) is refused
    assert client.get("/api/dev/status").status_code == 403
    assert client.post("/api/dev/enable", json={"enabled": True}).status_code == 403
    with TestClient(create_app(start_background=False), client=("127.0.0.1", 50000)) as me:
        login(me)
        assert me.get("/api/dev/status").json()["enabled"] is False
        assert me.get("/api/dev/files").status_code == 403          # off by default
        assert me.post("/api/dev/propose", json={"path": "akgs/x.py", "content": "a=1"}).status_code == 403
        assert me.post("/api/dev/enable", json={"enabled": True}).status_code == 200
        assert any(f["path"] == "akgs/policy.py" and f["protected"] for f in me.get("/api/dev/files").json())
        assert me.post("/api/dev/propose", json={"path": "akgs/policy.py", "content": "a=1"}).status_code == 400
        r = me.post("/api/dev/propose", json={"path": "akgs/tmp_hp_mod.py", "content": "VALUE = 9\n", "note": "t"})
        assert r.status_code == 200 and "VALUE = 9" in r.json()["diff"]
        a = me.post(f"/api/dev/approve/{r.json()['id']}")
        assert a.status_code == 200 and a.json()["restarting"] and a.json()["version"].endswith(".1")
        assert me.get("/api/dev/status").json()["version"].endswith(".1")
        assert me.post("/api/dev/revert", json={}).status_code == 200
        assert not me.get("/api/dev/status").json()["active"]
        # one approval for everything that is waiting, one restart
        assert me.post("/api/dev/approve-all").status_code == 400      # nothing waiting
        for name in ("tmp_hp_a", "tmp_hp_b"):
            assert me.post("/api/dev/propose", json={"path": f"akgs/{name}.py", "content": "V = 1\n"}).status_code == 200
        r = me.post("/api/dev/approve-all")
        assert r.status_code == 200 and sorted(r.json()["approved"]) == ["akgs/tmp_hp_a.py", "akgs/tmp_hp_b.py"]
        assert not me.get("/api/dev/status").json()["pending"]
        me.post("/api/dev/revert", json={})


def _zip(files):
    import io
    import zipfile
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, c in files.items():
            z.writestr(n, c)
    return b.getvalue()


GOOD_UI = {"index.html": "<html>new ui</html>", "assets/app-1.js": "console.log(1)", "assets/app-1.css": "a{}"}


def test_ui_bundle_is_checked_listed_activated_served_and_reverted(hp):
    from akgs.api.app import static_dir
    for bad, why in (({"index.html": "x", "assets/a.js": "1", "evil.exe": "x"}, "not allowed"),
                     ({"index.html": "x", "assets/a.js": "1", "../x.js": "x"}, "unsafe"),
                     ({"index.html": "x", "assets/a.js": "fetch('me/messages')"}, "Direct Messages"),
                     ({"assets/a.js": "1"}, "needs index.html")):
        with pytest.raises(ValueError, match=why):
            hp.propose_ui(_zip(bad), "t")
    with pytest.raises(ValueError, match="not a zip"):
        hp.propose_ui(b"nope", "t")
    r = hp.propose_ui(_zip(GOOD_UI), "ui-test", "note")
    assert "assets/app-1.js" in r["diff"] and hp.pending() and not hp.ui_active()  # listed, nothing active yet
    out = hp.approve(r["id"])
    assert out["path"] == "ui/bundle" and hp.ui_active() and "ui/bundle" in hp.all_active()
    assert static_dir() == hp.ui_root() and (hp.ui_root() / "assets" / "app-1.js").is_file()
    assert hp.effective_version() == f"{hp.__version__}.1"
    hp.revert("ui/bundle")
    assert not hp.ui_active() and static_dir() != hp.ui_root() and hp.effective_version() == hp.__version__


def test_ui_bundle_is_retired_by_a_new_app_version_and_fetch_only_allows_the_project_repo(hp, monkeypatch):
    r = hp.propose_ui(_zip(GOOD_UI), "ui-test")
    hp.approve(r["id"])
    s = hp.load_state()
    s["base_version"] = "0.0.1"
    hp.save_state(s)
    hp.install()
    assert not hp.ui_active()
    for name in ("../x", "a b", "x/y", ""):
        with pytest.raises(ValueError, match="bad bundle name"):
            hp.fetch_ui(name)
    assert hp.UI_REPO_PREFIX.startswith("https://raw.githubusercontent.com/akhuzai/ak-growth-studio/")


def test_ui_bundle_api_flow_with_recovery_page(cfg, monkeypatch):
    import hashlib

    from fastapi.testclient import TestClient

    from akgs.api.app import create_app
    from tests.conftest import login
    monkeypatch.setattr(hotpatch, "restart_soon", lambda *a, **k: None)
    data = _zip(GOOD_UI)
    monkeypatch.setattr(hotpatch, "fetch_ui", lambda name: data)
    with TestClient(create_app(start_background=False), client=("127.0.0.1", 50000)) as me:
        login(me)
        assert me.post("/api/dev/propose-ui", json={"name": "ui-test"}).status_code == 403  # developer mode off
        me.post("/api/dev/enable", json={"enabled": True})
        assert me.post("/api/dev/propose-ui", json={"name": "ui-test", "sha256": "0" * 64}).status_code == 400  # checksum
        r = me.post("/api/dev/propose-ui", json={"name": "ui-test", "sha256": hashlib.sha256(data).hexdigest(), "note": "t"})
        assert r.status_code == 200 and "assets/app-1.js" in r.json()["diff"]
        assert "Remove the UI change" in me.get("/api/dev/recovery").text
        assert me.post(f"/api/dev/approve/{r.json()['id']}").json()["path"] == "ui/bundle"
        assert "ui/bundle" in me.get("/api/dev/status").json()["active"]
        assert me.post("/api/dev/revert", json={"path": "ui/bundle"}).status_code == 200
        assert "ui/bundle" not in me.get("/api/dev/status").json()["active"]


def test_a_phone_approves_only_after_the_computer_allowed_it(cfg, client, monkeypatch):
    from fastapi.testclient import TestClient
    from akgs.api.app import create_app
    from .conftest import login
    monkeypatch.setattr(hotpatch, "restart_soon", lambda *_a: None)
    login(client)                                                                        # 192.168.1.20 = the phone
    assert client.get("/api/dev/status").status_code == 403
    with TestClient(create_app(start_background=False), client=("127.0.0.1", 50000)) as mac:
        login(mac)
        mac.post("/api/dev/enable", json={"enabled": True})
        text = mac.get("/api/dev/file?path=akgs/activity.py").json()["content"]
        mac.post("/api/dev/propose", json={"path": "akgs/activity.py", "content": text + "\n# x\n"})
        phone = mac.get("/api/dev/status").json()["phones"][0]
        assert client.post("/api/dev/approve-all").status_code == 403
        assert client.post("/api/dev/phones", json={"device_id": phone["id"], "allowed": True}).status_code == 403          # it cannot allow itself
        assert mac.post("/api/dev/phones", json={"device_id": phone["id"], "allowed": True}).status_code == 200
        assert len(client.get("/api/dev/status").json()["pending"]) == 1
        for u, b in (("propose", {"path": "akgs/activity.py", "content": "x = 1"}), ("propose-ui", {"name": "abc"}), ("enable", {"enabled": False})):
            assert client.post(f"/api/dev/{u}", json=b).status_code == 403                                                # new code only on the computer
        assert client.patch("/api/settings", json={"dev.phones": [1]}).status_code in (400, 403)
        assert client.post("/api/dev/approve-all").json()["approved"] == ["akgs/activity.py"]
        mac.post("/api/dev/phones", json={"device_id": phone["id"], "allowed": False})
        assert client.get("/api/dev/status").status_code == 403


def test_a_broken_update_is_not_confirmed_before_the_app_was_built(cfg, monkeypatch):
    from akgs import hotpatch as hp
    monkeypatch.delenv("AKGS_NO_PATCHES", raising=False)
    monkeypatch.setattr(hp.time, "sleep", lambda s: None)
    monkeypatch.setattr(hp.sys, "meta_path", list(hp.sys.meta_path))
    f = hp.active_root() / "akgs/x_broken.py"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("import nothing_like_this")
    hp.save_state({**hp.load_state(), "unconfirmed": True, "boot_tries": 0})
    hp.install()
    hp.install()
    assert hp.load_state()["boot_tries"] == 2 and hp.active_files()
    hp.install()
    assert not hp.active_files(), "safe mode at the third start"
    hp.save_state({**hp.load_state(), "unconfirmed": True})
    hp.started()
    for _ in range(200):
        if not hp.load_state()["unconfirmed"]:
            break
        __import__("threading").Event().wait(0.01)
    assert not hp.load_state()["unconfirmed"]
