from desktopc import hypr


def test_dispatch_occupied_lua(monkeypatch):
    monkeypatch.setattr(hypr, "is_lua_config", lambda: True)
    captured = {}

    def fake_send(command, timeout=1.0):
        captured["command"] = command
        return "ok"

    monkeypatch.setattr(hypr, "_send", fake_send)
    ok, response = hypr.dispatch_workspace_number(3)
    assert ok is True
    assert 'workspace = "3"' in captured["command"]


def test_dispatch_numeric(monkeypatch):
    monkeypatch.setattr(hypr, "is_lua_config", lambda: False)
    captured = {}

    def fake_send(command, timeout=1.0):
        captured["command"] = command
        return "ok"

    monkeypatch.setattr(hypr, "_send", fake_send)
    ok, response = hypr.dispatch_workspace_number(3)
    assert ok is True
    assert captured["command"] == "dispatch workspace 3"
