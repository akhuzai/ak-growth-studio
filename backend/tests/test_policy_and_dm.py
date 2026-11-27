"""Autonomy matrix + permanent DM exclusion (acceptance #14, #22)."""
import json

import pytest

from akgs import policy, settings
from akgs.ig.graph import GraphClient
from akgs.ig.oauth import FB_SCOPES, IG_SCOPES, authorize_url


def test_no_messaging_scopes_requested():
    for s in FB_SCOPES + IG_SCOPES:
        assert "messag" not in s and "mailbox" not in s
    url = authorize_url("facebook", "123", "https://x/cb", "st", "v26.0")
    assert "messag" not in url
    with pytest.raises(policy.ProhibitedAction):
        policy.assert_scopes_allowed(["instagram_basic", "instagram_manage_messages"])


@pytest.mark.parametrize("path", ["17841/conversations", "me/messages", "123/private_replies", "17841/conversations?platform=instagram",
                                  "me/messenger_profile", "17841/follows"])
def test_graph_client_blocks_dm_paths(path, meta):
    import httpx
    c = GraphClient("t", transport=httpx.MockTransport(meta.handler))
    with pytest.raises(policy.ProhibitedAction):
        c.get(path)
    assert meta.requests == []  # never reached the network


def test_graph_client_blocks_messaging_params_and_fields(meta):
    import httpx
    c = GraphClient("t", transport=httpx.MockTransport(meta.handler))
    with pytest.raises(policy.ProhibitedAction):
        c.post("123/comments_x", recipient=json.dumps({"comment_id": "1"}))
    with pytest.raises(policy.ProhibitedAction):
        c.get("17841", fields="id,conversations")
    with pytest.raises(policy.ProhibitedAction):
        c.post("me/subscribed_apps", subscribed_fields="messages,comments")


def test_public_reply_param_still_allowed(meta):
    policy.assert_graph_path_allowed("POST", "c1/replies", {"message": "Appreciate it bro"})


def test_prohibited_actions_never_allowed(db):
    enable = {"autopilot.enabled": True, "comments.autonomous": True}
    for k, v in enable.items():
        settings.set_(db, k, v)
    for a in ("read_dm", "send_dm", "private_reply", "buy_followers", "mass_follow", "artificial_engagement"):
        assert not policy.evaluate(db, a, owner_approved=True).allowed
    for a in ("delete_post", "block_user", "ad_spend", "purchase"):
        assert not policy.evaluate(db, a).allowed
        assert policy.evaluate(db, a, owner_approved=True).allowed


def test_dm_setting_cannot_be_created():
    for k in ("dm.enabled", "comments.dm_auto_reply", "messaging.enabled", "x.direct_message"):
        with pytest.raises(policy.ProhibitedAction):
            policy.validate_setting_write(k, True)


def test_autopilot_off_blocks_external_writes(db):
    settings.set_(db, "autopilot.enabled", False)
    settings.set_(db, "comments.autonomous", True)
    assert not policy.evaluate(db, "like_comment").allowed
    assert not policy.evaluate(db, "reply_comment").allowed
    assert policy.evaluate(db, "read_analytics").allowed  # read-only analysis continues
    settings.set_(db, "autopilot.enabled", True)
    assert policy.evaluate(db, "like_comment").allowed
    settings.set_(db, "comments.auto_like", False)
    assert not policy.evaluate(db, "like_comment").allowed


def test_publishing_defaults_to_prepare_only(db):
    settings.set_(db, "autopilot.enabled", True)
    assert settings.get(db, "publishing.mode") == "prepare_only"
    assert not policy.evaluate(db, "publish_approved").allowed
    settings.set_(db, "publishing.mode", "approved_queue")
    assert policy.evaluate(db, "publish_approved").allowed
    assert not policy.evaluate(db, "publish_autopilot").allowed


def test_agent_cannot_exceed_allowlist(db):
    from akgs.agents import AGENTS
    from akgs.jobs.core import JobContext
    settings.set_(db, "autopilot.enabled", True)
    settings.set_(db, "comments.autonomous", True)
    ctx = JobContext(1, "captions_generate", AGENTS["caption_specialist"], {}, db)
    with pytest.raises(policy.PolicyViolation):
        ctx.require("reply_comment")
    ctx2 = JobContext(1, "comment_action_execute", AGENTS["community_engagement"], {}, db)
    ctx2.require("reply_comment")  # allowed for the engagement agent


def test_no_agent_owns_messaging_or_settings_tools():
    from akgs.agents import AGENTS
    for spec in AGENTS.values():
        for k in spec.job_kinds | spec.actions:
            assert "dm" not in k.split("_") and "messag" not in k and "setting" not in k


def test_webhook_messaging_fields_rejected(db):
    from akgs.ig.webhooks import handle_payload
    payload = {"object": "instagram", "entry": [
        {"id": "1", "time": 1_900_000_000, "messaging": [{"sender": {"id": "2"}, "message": {"text": "hi"}}]},
        {"id": "1", "time": 1_900_000_000, "changes": [{"field": "messages", "value": {"id": "x"}}]}]}
    res = handle_payload(db, payload, via="webhook")
    assert res["rejected_messaging"] == 2 and res["accepted"] == 0
