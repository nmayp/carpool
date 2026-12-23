"""carpool install: what it tells about Claude Code chats already open."""


def test_install_says_how_open_chats_get_carpool_without_model_tokens():
    from carpool.setup import open_chats_note

    on = open_chats_note({"enabledPlugins": {"carpool@carpool": True}}, environ={})
    assert "/reload-plugins" in on and "no model tokens" in on and "updates itself" in on
    off = open_chats_note({}, environ={})
    assert "claude plugin install carpool@carpool" in off and "/reload-plugins" in off
    cloud = open_chats_note({"enabledPlugins": {"carpool@carpool": True}}, environ={"CLAUDE_CODE_REMOTE": "true"})
    assert "no /reload-plugins over a remote connection" in cloud and "new cloud chats" in cloud
    assert "session-band.sh" in cloud and "plugin-authoring" in cloud
