"""Lead qualification engine.

Two scorers live here:

``ClaudeScorer``    calls the Anthropic API and asks Claude to weigh the seven
                    qualification criteria and return a structured verdict.
``RuleScorer``      a deterministic fallback so the app runs with no API key,
                    and so the test suite never needs the network.

Both return a :class:`Verdict`. The rest of the app does not care which one
produced it.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field, asdict
from typing import Protocol

# Score bands. Everything downstream (colour, sort order, copy) derives from
# these thresholds, so they are defined once here.
HOT_FLOOR = 75
WARM_FLOOR = 45

CRITERIA = (
    "company_size",
    "industry",
    "current_tool",
    "monthly_spend",
    "timeline",
    "source",
    "notes",
)


def band_for(score: int) -> str:
    """Map a 0-100 score onto its qualification band."""
    if score >= HOT_FLOOR:
        return "hot"
    if score >= WARM_FLOOR:
        return "warm"
    return "cold"


@dataclass
class Verdict:
    """The result of qualifying one lead."""

    score: int
    band: str
    reasoning: str
    signals: list[str] = field(default_factory=list)
    next_action: str = ""
    scored_by: str = "rules"

    def to_dict(self) -> dict:
        return asdict(self)


class Scorer(Protocol):
    def qualify(self, lead: dict) -> Verdict: ...


# --------------------------------------------------------------------------
# Prompt
# --------------------------------------------------------------------------

SYSTEM_PROMPT = """You qualify inbound B2B leads for a corporate spend-management \
platform that issues company cards, automates expense reconciliation, and handles \
cross-border payments at low FX markup.

Weigh exactly these seven criteria:

1. Company size - more employees means more cards issued and more transaction volume.
2. Industry - logistics, export, trading and agencies carry heavy cross-border spend,
   so the FX advantage matters more to them.
3. Current expense tool - a named competitor is a HOTTER signal than no tool at all,
   because they have already proven they will pay for this category. Spreadsheets or
   nothing means the pain exists but may not be urgent.
4. Estimated monthly card spend - maps directly to revenue. Weight it heavily.
5. Timeline to decide - near-term urgency changes who gets called first.
6. Lead source - inbound demo requests outrank cold outbound; someone who raised
   their hand is warmer.
7. Notes - the most important field. Read for concrete pain: FX markups, manual
   reconciliation, slow reimbursements, multiple subsidiaries, no spend visibility.
   Specific stated pain beats generic interest every time.

Return ONLY a JSON object, no prose and no markdown fences:

{"score": <integer 0-100>,
 "reasoning": "<one sentence, max 25 words, plain English, no hedging>",
 "signals": ["<short phrase>", "<short phrase>", "<short phrase>"],
 "next_action": "<the single concrete next step for the rep, max 12 words>"}

Scoring discipline: 75-100 means strong pain, real budget and near-term timing.
45-74 means genuine fit with one piece missing. 0-44 means poor fit, no budget
signal, or browsing. Do not inflate. A lead with no stated pain cannot exceed 55."""


def build_user_prompt(lead: dict) -> str:
    """Render one lead as the user turn of the qualification request."""
    return (
        "Qualify this lead.\n\n"
        f"Contact: {lead.get('name') or 'unknown'}\n"
        f"Company: {lead.get('company') or 'unknown'}\n"
        f"Industry: {lead.get('industry') or 'not given'}\n"
        f"Company size: {lead.get('company_size') or 'not given'}\n"
        f"Current expense tool: {lead.get('current_tool') or 'none stated'}\n"
        f"Est. monthly card spend: ${int(lead.get('monthly_spend') or 0):,}\n"
        f"Timeline to decide: {lead.get('timeline') or 'not given'}\n"
        f"Lead source: {lead.get('source') or 'not given'}\n"
        f"Notes from the rep:\n{lead.get('notes') or '(none)'}"
    )


# --------------------------------------------------------------------------
# Claude-backed scorer
# --------------------------------------------------------------------------


class ScoringError(RuntimeError):
    """Raised when the model call fails or returns something unusable."""


class ClaudeScorer:
    """Qualifies leads by calling the Anthropic Messages API."""

    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        self.model = model or os.environ.get("FIRSTCALL_MODEL", "claude-sonnet-4-5")
        if not self.api_key:
            raise ScoringError("ANTHROPIC_API_KEY is not set")
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover - import guard
            raise ScoringError("the anthropic package is not installed") from exc
        self._client = anthropic.Anthropic(api_key=self.api_key)

    def qualify(self, lead: dict) -> Verdict:
        try:
            response = self._client.messages.create(
                model=self.model,
                max_tokens=400,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": build_user_prompt(lead)}],
            )
        except Exception as exc:  # network, auth, rate limit
            raise ScoringError(f"Anthropic API call failed: {exc}") from exc

        text = "".join(
            block.text for block in response.content if getattr(block, "type", "") == "text"
        )
        payload = _extract_json(text)

        try:
            score = int(payload["score"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ScoringError(f"model returned no usable score: {text[:200]}") from exc

        score = max(0, min(100, score))
        return Verdict(
            score=score,
            band=band_for(score),
            reasoning=str(payload.get("reasoning", "")).strip(),
            signals=[str(s) for s in payload.get("signals", [])][:4],
            next_action=str(payload.get("next_action", "")).strip(),
            scored_by=f"claude:{self.model}",
        )


def _extract_json(text: str) -> dict:
    """Pull a JSON object out of a model response, fenced or not."""
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    else:
        braced = re.search(r"\{.*\}", text, re.DOTALL)
        if braced:
            text = braced.group(0)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ScoringError(f"model response was not JSON: {text[:200]}") from exc


# --------------------------------------------------------------------------
# Deterministic fallback scorer
# --------------------------------------------------------------------------

# Weights are tuned to sum to exactly 100 at maximum, so a perfect lead lands
# near 100 rather than overflowing and getting clipped there.
#   size 15 + industry 6 + tool 12 + spend 24 + timeline 18 + source 9 + notes 16
SIZE_POINTS = {
    "1-10": 2,
    "11-50": 7,
    "51-200": 11,
    "201-500": 13,
    "500+": 15,
}

TIMELINE_POINTS = {
    "this month": 18,
    "this quarter": 13,
    "next 6 months": 7,
    "just exploring": 1,
}

SOURCE_POINTS = {
    "inbound demo request": 9,
    "referral": 8,
    "webinar": 5,
    "event": 5,
    "cold outbound": 2,
}

HIGH_FX_INDUSTRIES = ("logistics", "export", "import", "trading", "agency", "saas", "ecommerce")

PAIN_PHRASES = {
    "fx": "FX markup pain",
    "forex": "FX markup pain",
    "markup": "FX markup pain",
    "reconcil": "manual reconciliation",
    "reimburse": "slow reimbursements",
    "subsidiar": "multi-entity structure",
    "visibility": "no spend visibility",
    "manual": "manual process load",
    "spreadsheet": "spreadsheet workarounds",
    "audit": "audit pressure",
    "burn": "burn control pressure",
}


class RuleScorer:
    """Transparent scoring used when no API key is configured.

    Same seven criteria, same 0-100 range and same bands as the Claude scorer,
    so the UI behaves identically. The weights are visible on purpose - this is
    the baseline the model is expected to beat on the notes field, where reading
    unstructured text is the part rules do badly.
    """

    def qualify(self, lead: dict) -> Verdict:
        score = 0
        signals: list[str] = []

        # 1. Company size - up to 15
        score += SIZE_POINTS.get((lead.get("company_size") or "").strip(), 4)

        # 2. Industry - up to 6
        industry = (lead.get("industry") or "").lower()
        if any(word in industry for word in HIGH_FX_INDUSTRIES):
            score += 6
            signals.append("cross-border-heavy industry")
        elif industry:
            score += 2

        # 3. Current tool - a named competitor beats nothing
        tool = (lead.get("current_tool") or "").strip().lower()
        if tool in ("", "none", "nothing", "n/a"):
            score += 3
        elif any(word in tool for word in ("excel", "spreadsheet", "sheets", "bank")):
            score += 7
            signals.append("spreadsheet workarounds")
        else:
            score += 12
            signals.append(f"already paying for {lead.get('current_tool')}")

        # 4. Monthly spend - up to 24, the heaviest single input
        spend = int(lead.get("monthly_spend") or 0)
        if spend >= 50_000:
            score += 24
            signals.append("large spend volume")
        elif spend >= 20_000:
            score += 18
            signals.append("healthy spend volume")
        elif spend >= 10_000:
            score += 12
        elif spend >= 3_000:
            score += 6
        else:
            score += 2

        # 5. Timeline - up to 18
        timeline = (lead.get("timeline") or "").strip().lower()
        score += TIMELINE_POINTS.get(timeline, 4)
        if timeline in ("this month", "this quarter"):
            signals.append("near-term decision")

        # 6. Source - up to 9
        score += SOURCE_POINTS.get((lead.get("source") or "").strip().lower(), 3)

        # 7. Notes - up to 16, scored on stated pain
        notes = (lead.get("notes") or "").lower()
        found: list[str] = []
        for phrase, label in PAIN_PHRASES.items():
            if phrase in notes and label not in found:
                found.append(label)
        score += min(len(found) * 6, 16)
        signals.extend(found[:2])

        if not found:
            score = min(score, 55)  # no stated pain caps the lead, as in the prompt

        score = max(0, min(100, score))
        return Verdict(
            score=score,
            band=band_for(score),
            reasoning=_rule_reasoning(score, found, spend, timeline),
            signals=signals[:4],
            next_action=_rule_action(score),
            scored_by="rules",
        )


def _rule_reasoning(score: int, pain: list[str], spend: int, timeline: str) -> str:
    if not pain:
        return "No stated pain in the notes, so the ceiling stays low regardless of fit."
    lead_in = ", ".join(pain[:2])
    lead_in = lead_in[0].upper() + lead_in[1:]  # keep acronyms like FX intact
    if score >= HOT_FLOOR:
        return f"{lead_in} plus ${spend:,}/mo spend and a {timeline or 'stated'} timeline."
    if score >= WARM_FLOOR:
        return f"{lead_in} is real, but spend or timing is not there yet."
    return f"Some signal around {lead_in}, but the budget and urgency are both thin."


def _rule_action(score: int) -> str:
    if score >= HOT_FLOOR:
        return "Call today, lead with the FX saving"
    if score >= WARM_FLOOR:
        return "Send the ROI one-pager, follow up in a week"
    return "Drop into the nurture sequence"


def get_scorer() -> Scorer:
    """Return the Claude scorer if a key is configured, else the rule scorer."""
    try:
        return ClaudeScorer()
    except ScoringError:
        return RuleScorer()
