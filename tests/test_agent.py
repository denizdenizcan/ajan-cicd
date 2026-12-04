"""Ajan testleri. Gerçek model yerine sahte (fake) bir LLM kullanılır,
böylece testler GitHub Actions'ta modelsiz ve hızlı çalışır."""
from app.agent import answer, build_user_message, find_order_id, lookup_order
from app.registry import active_release, load_registry


def fake_llm(model, system_prompt, user_message, temperature):
    return f"[{model}] " + user_message.splitlines()[0]


def test_registry_active_release_exists():
    reg = load_registry()
    assert reg["active"] in reg["releases"]


def test_every_release_has_required_fields_and_prompt():
    reg = load_registry()
    for name in reg["releases"]:
        reg_copy = dict(reg, active=name)
        rel = active_release(reg_copy)
        for field in ("agent_version", "model", "prompt_file", "temperature"):
            assert field in rel
        assert rel["system_prompt"].strip()


def test_find_order_id():
    assert find_order_id("1001 numaralı siparişim nerede?") == "1001"
    assert find_order_id("Siparişim nerede?") is None


def test_lookup_order():
    assert lookup_order("1001")["durum"] == "Kargoya verildi"
    assert lookup_order("9999") is None


def test_context_for_unknown_order():
    assert "bulunamadı" in build_user_message("9999 nerede", "9999", None)


def test_answer_uses_active_release():
    result = answer("1002 siparişim ne durumda?", llm=fake_llm)
    assert result["order_found"] is True
    assert result["model"] in result["reply"]
    assert result["release"] == load_registry()["active"]
