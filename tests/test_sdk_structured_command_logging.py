import logging

from nui.sdk.client import NautilusUIClient


def test_poll_and_dispatch_logs_structured_command_success(monkeypatch, caplog):
    client = NautilusUIClient(strategy_id="S11", display_name="S11")
    audits = []
    completions = []

    monkeypatch.setattr(
        client,
        "check_commands",
        lambda: [
            {
                "id": 7,
                "command": "pause",
                "payload": {"reason": "operator"},
                "lease_id": "lease-7",
            }
        ],
    )
    monkeypatch.setattr(client, "write_audit", lambda **kwargs: audits.append(kwargs))
    monkeypatch.setattr(
        client,
        "complete_command",
        lambda *args, **kwargs: completions.append((args, kwargs)),
    )
    monkeypatch.setattr(client, "_dispatch_command", lambda command, payload: (True, "paused"))

    with caplog.at_level(logging.INFO, logger="nautilus_ui.sdk"):
        client._poll_and_dispatch()

    assert [record.getMessage() for record in caplog.records] == [
        (
            "event=command_received "
            "command=pause "
            "command_id=7 "
            "component=CommandProcessor "
            "payload={\"reason\":\"operator\"} "
            "strategy_id=S11"
        ),
        (
            "event=command_completed "
            "command=pause "
            "command_id=7 "
            "component=CommandProcessor "
            "detail=paused "
            "strategy_id=S11 "
            "success=true"
        ),
    ]
    assert completions == [((7,), {"success": True, "error": "", "lease_id": "lease-7"})]
    assert [audit["action"] for audit in audits] == ["cmd_received:pause", "cmd_executed:pause"]


def test_poll_and_dispatch_logs_structured_command_exception(monkeypatch, caplog):
    client = NautilusUIClient(strategy_id="S11", display_name="S11")
    audits = []
    completions = []

    monkeypatch.setattr(
        client,
        "check_commands",
        lambda: [
            {
                "id": 8,
                "command": "force_exit",
                "payload": {"tradeid": "all"},
                "lease_id": "lease-8",
            }
        ],
    )
    monkeypatch.setattr(client, "write_audit", lambda **kwargs: audits.append(kwargs))
    monkeypatch.setattr(
        client,
        "complete_command",
        lambda *args, **kwargs: completions.append((args, kwargs)),
    )

    def fail_dispatch(command, payload):
        raise RuntimeError("boom")

    monkeypatch.setattr(client, "_dispatch_command", fail_dispatch)

    with caplog.at_level(logging.INFO, logger="nautilus_ui.sdk"):
        client._poll_and_dispatch()

    assert [record.getMessage() for record in caplog.records] == [
        (
            "event=command_received "
            "command=force_exit "
            "command_id=8 "
            "component=CommandProcessor "
            "payload={\"tradeid\":\"all\"} "
            "strategy_id=S11"
        ),
        (
            "event=command_exception "
            "command=force_exit "
            "command_id=8 "
            "component=CommandProcessor "
            "error_code=CMD_EXCEPTION "
            "error_description=boom "
            "severity=ERROR "
            "strategy_id=S11"
        ),
    ]
    assert completions == [((8,), {"success": False, "error": "boom", "lease_id": "lease-8"})]
    assert [audit["action"] for audit in audits] == ["cmd_received:force_exit", "cmd_failed:force_exit"]
