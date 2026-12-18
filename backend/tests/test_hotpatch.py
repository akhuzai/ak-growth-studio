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
