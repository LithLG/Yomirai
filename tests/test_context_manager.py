from core.context_manager import DialogueContext


def test_context_keeps_only_recent_items() -> None:
    context = DialogueContext(max_items=2)
    context.add("こんにちは", "Olá")
    context.add("元気？", "Tudo bem?")
    context.add("はい", "Sim")
    rendered = context.render()
    assert "こんにちは" not in rendered
    assert "元気？" in rendered
    assert "はい" in rendered
