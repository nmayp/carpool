"""The list price table (carpool/claude_prices.py) against platform.claude.com/docs/en/about-claude/pricing (read 2026-12-23)."""
import pytest

from carpool import claude_prices as P


@pytest.mark.parametrize("model,read,usd", [
    ("claude-fable-5-2", 0.025, 8), ("claude-mythos-5-2", 0.025, 8), ("claude-fable-5-1", 0.025, 10),
    ("claude-mythos-5-1", 0.025, 10), ("claude-fable-5", 0.1, 10), ("claude-mythos-5", 0.1, 10),
    ("claude-opus-5-6", 0.05, 4), ("claude-opus-5-5", 0.05, 4), ("claude-opus-5", 0.1, 5), ("claude-opus-4-8", 0.1, 5),
    ("claude-opus-4-7", 0.1, 5), ("claude-opus-4-6", 0.1, 5), ("claude-opus-4-5-20251101", 0.1, 5),
    ("claude-opus-4-1-20250805", 0.1, 15), ("claude-opus-4-20250514", 0.1, 15),
    ("claude-opus-4-0", 0.1, 15), ("claude-sonnet-4-0", 0.1, 3),
    ("claude-sonnet-5-6", 0.05, 2), ("claude-sonnet-5-5", 0.05, 2), ("claude-sonnet-5", 0.1, 2),
    ("claude-sonnet-4-6", 0.1, 3), ("claude-sonnet-4-5-20250929", 0.1, 3), ("claude-sonnet-4-20250514", 0.1, 3),
    ("claude-haiku-5-5", 0.1, 0.10), ("claude-haiku-4-5-20251001", 0.1, 1),
    # as Bedrock, Vertex and Claude Code's 1M-context setting name them
    ("us.anthropic.claude-opus-5-5", 0.05, 4), ("claude-opus-4-5@20251101", 0.1, 5), ("claude-sonnet-5-6[1m]", 0.05, 2),
])
def test_each_model_reads_the_cache_and_takes_input_at_its_list_price(model, read, usd):
    assert P.read_ratio(model) == read
    assert P.input_usd(model) == pytest.approx(usd / 1e6)


def test_haiku_5_5_pays_five_times_as_much_for_a_long_prompt_and_an_unknown_model_is_not_guessed():
    assert P.input_usd("claude-haiku-5-5", 100_000) == pytest.approx(0.10e-6)
    assert P.input_usd("claude-haiku-5-5", 100_001) == pytest.approx(0.50e-6)
    assert P.input_usd("claude-next-1") is None and P.read_ratio("claude-next-1") == P.STANDARD_READ == 0.1
    assert P.read_ratio(None) == 0.1 and (P.W5, P.W1, P.OUT) == (1.25, 2.0, 5.0)


def test_the_band_prices_a_read_from_the_same_table():
    import re
    from pathlib import Path
    tsx = (Path(__file__).parents[1] / "hooks" / "register.tsx").read_text()
    body = tsx[tsx.index("export function readRatio"):][:400]
    assert re.findall(r"return (0\.\d+)", body) == ["0.025", "0.05", "0.1"]
    assert "claude-(fable|mythos)-5-[12]" in body and "claude-(opus|sonnet)-5-[56]" in body
