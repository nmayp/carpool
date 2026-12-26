"""junyir install: what it tells about Claude Code chats already open."""


def test_install_says_how_open_chats_get_junyir_without_model_tokens():
    from junyir.setup import open_chats_note

    on = open_chats_note({"enabledPlugins": {"junyir@junyir": True}}, environ={})
    assert "/reload-plugins" in on and "no model tokens" in on and "updates itself" in on
    off = open_chats_note({}, environ={})
    assert "claude plugin install junyir@junyir" in off and "/reload-plugins" in off
    cloud = open_chats_note({"enabledPlugins": {"junyir@junyir": True}}, environ={"CLAUDE_CODE_REMOTE": "true"})
    assert "no /reload-plugins over a remote connection" in cloud and "new cloud chats" in cloud
    assert "session-band.sh" in cloud and "plugin-authoring" in cloud
