from tomato.config import Settings


def test_evaluation_default_is_closed(monkeypatch):
    monkeypatch.delenv("EVAL_ENABLED", raising=False)
    assert not Settings(_env_file=None).eval_enabled
