from softwareworkbench.runtime import Event


def test_event_sealing_redacts_secret_shaped_fields():
    event = Event("input", {"api_key": "secret", "nested": {"password": "pw", "value": 1}}).seal(1)
    assert event.payload == {"api_key": "[REDACTED]", "nested": {"password": "[REDACTED]", "value": 1}}
