"""Tests for the rule scorer and the response parser.

No network calls, so this suite runs in CI without an API key.
"""

import pytest

from firstcall.scoring import (
    HOT_FLOOR,
    WARM_FLOOR,
    RuleScorer,
    ScoringError,
    _extract_json,
    band_for,
    build_user_prompt,
)


@pytest.fixture
def scorer():
    return RuleScorer()


def test_bands_map_to_thresholds():
    assert band_for(100) == "hot"
    assert band_for(HOT_FLOOR) == "hot"
    assert band_for(HOT_FLOOR - 1) == "warm"
    assert band_for(WARM_FLOOR) == "warm"
    assert band_for(WARM_FLOOR - 1) == "cold"
    assert band_for(0) == "cold"


def test_strong_lead_scores_hot(scorer):
    verdict = scorer.qualify(
        {
            "company_size": "201-500",
            "industry": "Logistics",
            "current_tool": "EnKash",
            "monthly_spend": 48000,
            "timeline": "This month",
            "source": "Referral",
            "notes": "Paying 3% FX markup and manually reconciling invoices every month.",
        }
    )
    assert verdict.band == "hot"
    assert verdict.score >= HOT_FLOOR
    assert verdict.signals


def test_browsing_lead_scores_cold(scorer):
    verdict = scorer.qualify(
        {
            "company_size": "1-10",
            "industry": "Consulting",
            "current_tool": "None",
            "monthly_spend": 1500,
            "timeline": "Just exploring",
            "source": "Cold outbound",
            "notes": "Just exploring what is out there.",
        }
    )
    assert verdict.band == "cold"


def test_no_stated_pain_caps_the_score(scorer):
    verdict = scorer.qualify(
        {
            "company_size": "500+",
            "industry": "Logistics",
            "current_tool": "Competitor tool",
            "monthly_spend": 90000,
            "timeline": "This month",
            "source": "Inbound demo request",
            "notes": "Nice call, seemed friendly.",
        }
    )
    assert verdict.score <= 55, "a lead with no stated pain must not read as hot"


def test_named_competitor_beats_no_tool(scorer):
    base = {
        "company_size": "51-200",
        "industry": "SaaS",
        "monthly_spend": 20000,
        "timeline": "This quarter",
        "source": "Webinar",
        "notes": "Manual reconciliation is eating the finance team's week.",
    }
    competitor = scorer.qualify({**base, "current_tool": "EnKash"})
    nothing = scorer.qualify({**base, "current_tool": "None"})
    assert competitor.score > nothing.score


def test_empty_lead_does_not_crash(scorer):
    verdict = scorer.qualify({})
    assert 0 <= verdict.score <= 100
    assert verdict.band in ("hot", "warm", "cold")


def test_extract_json_handles_fenced_output():
    payload = _extract_json('```json\n{"score": 81, "reasoning": "ok"}\n```')
    assert payload["score"] == 81


def test_extract_json_handles_preamble():
    payload = _extract_json('Here is the result:\n{"score": 42}\nHope that helps.')
    assert payload["score"] == 42


def test_extract_json_rejects_garbage():
    with pytest.raises(ScoringError):
        _extract_json("no json at all")


def test_prompt_includes_every_criterion():
    prompt = build_user_prompt(
        {
            "name": "Priya Nair",
            "company": "Corville",
            "industry": "Logistics",
            "company_size": "51-200",
            "current_tool": "Excel",
            "monthly_spend": 22000,
            "timeline": "This quarter",
            "source": "Inbound demo request",
            "notes": "FX markup pain",
        }
    )
    for fragment in ("Logistics", "51-200", "Excel", "$22,000", "This quarter", "FX markup"):
        assert fragment in prompt
