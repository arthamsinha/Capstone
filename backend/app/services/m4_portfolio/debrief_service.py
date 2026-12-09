"""AI Session Debrief Service (Module 4.4b).

Generates educational, fully verified session debriefs grounded in the
deterministic session fact pack. Adheres strictly to:
- Part A4: Grounded citations, exact numeric matching against fact pack.
- Banned-phrase scanning (anti-recommendation, zero advice words).
- Whitelisted glossary term IDs.
- Two tiers: Beginner and Expert summaries.
- Fallback chain: Groq -> Stricter Retry -> Gemini -> Template.
- Single-flight deduplication and SHA-256 caching.
- Zero PII in payloads or logs.
"""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import logging
import os
import re
import time
from typing import Any
import yaml

from sqlalchemy import delete, desc, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.portfolio import Portfolio, SessionDebrief
from app.schemas.portfolio_behaviour import SessionFactPack
from app.schemas.portfolio_debrief import (
    CreateDebriefRequest,
    DebriefBullet,
    DebriefContentJson,
    DebriefSection,
    LearningPoint,
    SessionDebriefResponse,
    SessionDebriefSummaryItem,
)
from app.services.llm.client_interface import LlmClient
from app.services.llm.gemini_client import GeminiClient
from app.services.llm.groq_client import GroqClient
from app.services.m4_portfolio.behaviour_service import PortfolioBehaviourService

logger = logging.getLogger(__name__)

PROMPT_FILE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))),
    "prompts",
    "session_debrief_v2.md",
)

CONFIG_BANNED_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))),
    "config",
    "banned_phrases.yaml",
)

CONFIG_GLOSSARY_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))),
    "config",
    "glossary_terms.yaml",
)

EDUCATIONAL_DISCLAIMER = (
    "Virtual trading for learning. Not investment advice. "
    "Past or simulated results do not indicate future results."
)
AI_NOTICE = "AI-generated from the data shown; may contain errors"

# Load banned phrases
BANNED_WORDS: list[str] = []
BANNED_PATTERNS: list[str] = []

if os.path.exists(CONFIG_BANNED_PATH):
    try:
        with open(CONFIG_BANNED_PATH, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
            BANNED_WORDS = [w.lower() for w in cfg.get("banned_words", [])]
            BANNED_PATTERNS = cfg.get("banned_patterns", [])
    except Exception as e:
        logger.warning("Could not read banned phrases: %s", e)

# Mandatory advice words and evaluative terms to ban for non-judgmental educational coaching
ADVICE_WORDS = [
    "you should",
    "you must",
    "you ought",
    "you need to",
    "you should have",
    "mistake",
    "error",
    "good",
    "bad",
    "right",
    "wrong",
    "should",
    "luck",
    "lucky",
    "skill",
    "skillful",
    "failed",
    "success",
    "smart",
    "foolish",
    "best",
    "worst",
    "bullish",
    "bearish",
    "target price",
    "price target",
    "recommend",
    "recommendation",
    "undervalued",
    "overvalued",
    "strong buy",
    "strong sell",
]
for aw in ADVICE_WORDS:
    if aw not in BANNED_WORDS:
        BANNED_WORDS.append(aw)

# Whitelist glossary terms
DEFAULT_ALLOWED_GLOSSARY = [
    "diversification",
    "concentration-risk",
    "volatility",
    "drawdown",
    "benchmark",
    "turnover",
    "transaction-costs",
    "holding-period",
    "realized-and-unrealized-profit",
    "position-sizing",
    "cash-allocation",
    "return",
    "risk",
    "rebalancing",
    "market-capitalization",
]


class DebriefValidationError(Exception):
    """Raised when generated debrief content violates deterministic post-checks."""
    def __init__(self, message: str, errors: list[str] | None = None):
        super().__init__(message)
        self.errors = errors or [message]

    def __str__(self) -> str:
        base_msg = super().__str__()
        if self.errors:
            return f"{base_msg}: {'; '.join(self.errors)}"
        return base_msg


def extract_numbers_from_text(text: str) -> list[Decimal]:
    """Extracts numeric financial values from text for comparison."""
    # Strip year mentions like 2024, 2025, 2026, FY24, FY2024
    cleaned = re.sub(r"\b202\d\b", "", text)
    cleaned = re.sub(r"\bFY\d+\b", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b\d+-(year|yr|month|mth|day)\b", "", cleaned, flags=re.IGNORECASE)
    # Strip numbered entity labels e.g. Corp 1, Peer 2
    cleaned = re.sub(r"\b(Corp|Peer|Company|Entity|Stock|Point|Step)\s+\d+\b", "", cleaned, flags=re.IGNORECASE)
    # Strip percentage signs and currency markers, commas
    cleaned = cleaned.replace(",", "").replace("₹", "").replace("%", "")

    matches = re.findall(r"(?<![A-Za-z0-9_])[-+]?\d+(?:\.\d+)?(?![A-Za-z0-9_])", cleaned)
    numbers: list[Decimal] = []
    for m in matches:
        try:
            val = Decimal(m)
            # Filter out small integers that often represent list ordinals or small count words (1 to 4)
            if val in (Decimal("1"), Decimal("2"), Decimal("3"), Decimal("4")) and "." not in m:
                continue
            numbers.append(val)
        except Exception:
            continue
    return numbers


class SessionDebriefValidator:
    """Deterministic post-check validator for AI debrief outputs."""

    @staticmethod
    def scan_banned_phrases(text: str) -> list[str]:
        found: list[str] = []
        lower_text = text.lower()
        for word in BANNED_WORDS:
            # Whole word / phrase boundary match
            pattern = r"(?<!\w)" + re.escape(word) + r"(?!\w)"
            if re.search(pattern, lower_text):
                found.append(word)

        for pat in BANNED_PATTERNS:
            if re.search(pat, text):
                found.append(f"pattern({pat})")
        return list(set(found))

    @classmethod
    def validate_content(
        cls,
        content: DebriefContentJson,
        fact_pack: SessionFactPack,
    ) -> None:
        """Runs all deterministic post-checks. Raises DebriefValidationError on failure."""
        errors: list[str] = []

        # 1. Check sections exist
        sec_keys = {s.key for s in content.sections}
        if "what_happened" not in sec_keys:
            errors.append("Missing required section key: 'what_happened'")

        # 2. Check length limits
        if not (2 <= len(content.beginner_summary) <= 4):
            errors.append(f"beginner_summary must contain 2 to 4 bullets, got {len(content.beginner_summary)}")
        if not (2 <= len(content.expert_summary) <= 4):
            errors.append(f"expert_summary must contain 2 to 4 bullets, got {len(content.expert_summary)}")
        if not (2 <= len(content.learning_points) <= 4):
            errors.append(f"learning_points must contain 2 to 4 items, got {len(content.learning_points)}")

        # Collect all bullets and texts
        all_bullets: list[DebriefBullet] = []
        for sec in content.sections:
            all_bullets.extend(sec.bullets)
        all_bullets.extend(content.beginner_summary)
        all_bullets.extend(content.expert_summary)

        # 3. Scan banned phrases across all texts
        for b in all_bullets:
            banned = cls.scan_banned_phrases(b.text)
            if banned:
                errors.append(f"Banned phrase detected in bullet: {banned} in '{b.text}'")
            if len(b.text) > 350:
                errors.append(f"Bullet length exceeds 350 chars ({len(b.text)}): '{b.text[:50]}...'")

        for lp in content.learning_points:
            banned = cls.scan_banned_phrases(lp.text)
            if banned:
                errors.append(f"Banned phrase detected in learning point: {banned} in '{lp.text}'")

        # 4. Check glossary term IDs against whitelist
        allowed_terms = set(fact_pack.allowed_glossary_terms) or set(DEFAULT_ALLOWED_GLOSSARY)
        for lp in content.learning_points:
            if lp.term_id not in allowed_terms:
                errors.append(f"Glossary term '{lp.term_id}' is not in allowed glossary terms list")

        # 5. Citation and numeric reconciliation
        known_citations = fact_pack.citations or {}
        known_val_ids = set(known_citations.keys())

        # Build map of numeric values associated with each value_id
        val_id_numeric_map: dict[str, set[Decimal]] = {}
        for vid, cinfo in known_citations.items():
            nums: set[Decimal] = set()
            raw_val = cinfo.get("value")
            if raw_val is not None and raw_val != "UNAVAILABLE":
                try:
                    d = Decimal(str(raw_val))
                    nums.add(d)
                    nums.add(abs(d))
                    nums.add(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                    nums.add(abs(d).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                    nums.add(d.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
                    nums.add(abs(d).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
                    nums.add(d.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
                    nums.add(abs(d).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
                except Exception:
                    pass
            val_id_numeric_map[vid] = nums

        # Settings & headline numbers allowed across all bullets
        base_allowed_nums: set[Decimal] = set()
        for k, v in fact_pack.settings.items():
            try:
                base_allowed_nums.add(Decimal(str(v)))
                base_allowed_nums.add(abs(Decimal(str(v))))
            except Exception:
                pass
        for k, v in fact_pack.headline_analytics.items():
            if v is not None:
                try:
                    d = Decimal(str(v))
                    base_allowed_nums.add(d)
                    base_allowed_nums.add(abs(d))
                    base_allowed_nums.add(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                    base_allowed_nums.add(abs(d).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                    base_allowed_nums.add(d.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
                    base_allowed_nums.add(abs(d).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
                    base_allowed_nums.add(d.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
                    base_allowed_nums.add(abs(d).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
                except Exception:
                    pass

        # Check citations in bullets
        for b in all_bullets:
            for vid in b.value_ids:
                if vid not in known_val_ids:
                    errors.append(f"Unknown citation '{vid}' in bullet '{b.text[:60]}...'")

            # Numeric check: if numbers are in the text, check that they match cited value_ids or base metrics
            text_nums = extract_numbers_from_text(b.text)
            if text_nums and not b.value_ids:
                unmatched = [
                    tn for tn in text_nums
                    if not any(abs(tn - bn) <= Decimal("0.05") for bn in base_allowed_nums)
                ]
                if unmatched:
                    errors.append(f"Bullet contains numeric values {unmatched} but cites no value_ids: '{b.text}'")
            elif text_nums and b.value_ids:
                # Pool all numbers from cited value_ids plus base settings/headline numbers
                allowed_nums: set[Decimal] = set(base_allowed_nums)
                for vid in b.value_ids:
                    allowed_nums.update(val_id_numeric_map.get(vid, set()))

                for tn in text_nums:
                    # Check if tn matches any allowed number within a small delta (0.05)
                    matched = any(abs(tn - an) <= Decimal("0.05") for an in allowed_nums)
                    if not matched:
                        # Allow if matches directly anywhere in fact pack values
                        any_pack_match = False
                        for c_vid, c_set in val_id_numeric_map.items():
                            if any(abs(tn - an) <= Decimal("0.05") for an in c_set):
                                any_pack_match = True
                                break
                        if not any_pack_match:
                            errors.append(
                                f"Number {tn} in bullet does not match any cited metric {b.value_ids}: '{b.text}'"
                            )

        # 6. Polarity of comparison words
        # e.g., if text claims "outperformed" or "higher", verify benchmark/equity comparison
        port_ret = fact_pack.headline_analytics.get("total_return_pct")
        bench_ret = None
        bm_excess = fact_pack.behaviour_metrics.get("benchmark_excess_return_pct")
        if bm_excess is not None and port_ret is not None:
            bench_ret = port_ret - bm_excess

        for b in all_bullets:
            lower_t = b.text.lower()
            if "outperformed" in lower_t or "higher return than benchmark" in lower_t:
                if bm_excess is not None and Decimal(str(bm_excess)) < Decimal("0.00"):
                    errors.append(
                        f"Comparison polarity error: text claims outperformance but excess return is negative ({bm_excess}%): '{b.text}'"
                    )
            elif "underperformed" in lower_t or "lower return than benchmark" in lower_t or "trailed" in lower_t:
                if bm_excess is not None and Decimal(str(bm_excess)) > Decimal("0.00"):
                    errors.append(
                        f"Comparison polarity error: text claims underperformance but excess return is positive ({bm_excess}%): '{b.text}'"
                    )

        if errors:
            raise DebriefValidationError(
                f"Debrief post-checks failed with {len(errors)} error(s)", errors=errors
            )


class TemplateDebriefSummarizer:
    """Deterministic, un-hallucinated template generator for session debriefs.

    Used when LLM APIs fail, exceed caps, or violate deterministic post-checks.
    Outputs 100% compliant, citation-grounded educational text.
    """

    @classmethod
    def generate_debrief(
        cls,
        fact_pack: SessionFactPack,
    ) -> DebriefContentJson:
        citations = fact_pack.citations or {}

        # Look up value_ids by label substring
        def find_vid(substring: str) -> tuple[str, str]:
            for tag, info in citations.items():
                label = info.get("label", "")
                if substring.lower() in label.lower():
                    val = str(info.get("value", ""))
                    return tag, val
            return "", ""

        # Find tags
        v_max_pos, max_pos_val = find_vid("Maximum Single Position")
        v_cash_drag, cash_drag_val = find_vid("Cash Drag")
        v_turnover, turnover_val = find_vid("Turnover")
        v_fees, fees_val = find_vid("Total Simulation Fees")
        v_fee_drag, fee_drag_val = find_vid("Fee Drag")
        v_trade_cnt, trade_cnt_val = find_vid("Total Traded Count")
        v_realized, realized_val = find_vid("Realized")
        v_unrealized, unrealized_val = find_vid("Unrealized")
        v_vol, vol_val = find_vid("Volatility")
        v_dd, dd_val = find_vid("Drawdown")
        v_ret, ret_val = find_vid("Window Return")
        if not v_ret:
            v_ret, ret_val = find_vid("Return")
        v_excess, excess_val = find_vid("Excess Alpha")
        if not v_excess:
            v_excess, excess_val = find_vid("Excess")

        start_c = fact_pack.settings.get("starting_cash", 1000000.0)
        tot_eq = fact_pack.headline_analytics.get("total_equity", start_c)
        tot_ret_pct = fact_pack.headline_analytics.get("total_return_pct", 0.0)
        tot_fees = fact_pack.behaviour_metrics.get("total_fees", 0.0)
        turnover_pct = fact_pack.behaviour_metrics.get("turnover", 0.0)

        # 1. What Happened Section
        what_bullets = [
            DebriefBullet(
                text=(
                    f"Portfolio equity moved from starting capital of {Decimal(str(start_c)):.2f} "
                    f"to {Decimal(str(tot_eq)):.2f}, recording a total return of {Decimal(str(tot_ret_pct)):.2f}%."
                ),
                value_ids=[v for v in [v_ret] if v],
            ),
            DebriefBullet(
                text=(
                    f"The ledger recorded {fact_pack.behaviour_metrics.get('trade_count', 0)} completed trade orders "
                    f"with total execution fees of {Decimal(str(tot_fees)):.2f}."
                ),
                value_ids=[v for v in [v_trade_cnt, v_fees] if v],
            ),
        ]

        # 2. What You Decided Section (M4.9)
        decided_bullets = []
        if fact_pack.decision_snapshots:
            for s in fact_pack.decision_snapshots[:3]:
                reasons_str = ", ".join(s.reasons) if s.reasons else "no reason tagged"
                horizon_str = s.planned_holding_period or "unspecified"
                b_text = (
                    f"For {s.side} order in {s.symbol}, recorded reasons included {reasons_str} "
                    f"with planned horizon '{horizon_str}'."
                )
                if s.private_note:
                    b_text += f" Learner reflection note: \"{s.private_note}\"."
                decided_bullets.append(DebriefBullet(text=b_text, value_ids=[]))
        else:
            decided_bullets.append(
                DebriefBullet(
                    text="No decision journal tags were captured for orders in this evaluation window.",
                    value_ids=[],
                )
            )

        # 3. Return Source Section (M4.9 / M4.8)
        return_source_bullets = [
            DebriefBullet(
                text="Return attribution was derived from active holding weights and daily market movements.",
                value_ids=[],
            )
        ]

        # 4. Portfolio Behaviour & Concentration Section
        vol_text = (
            f"Annualized volatility was recorded at {Decimal(str(fact_pack.headline_analytics.get('annualized_volatility', 0.0) or 0.0)):.2f}%."
            if fact_pack.headline_analytics.get("annualized_volatility") is not None
            else "Annualized volatility was unavailable due to insufficient price observations."
        )
        dd_text = (
            f"The maximum peak-to-trough equity decline reached {Decimal(str(fact_pack.headline_analytics.get('max_drawdown_pct', 0.0))):.2f}%."
        )
        behaviour_bullets = [
            DebriefBullet(text=vol_text, value_ids=[v for v in [v_vol] if v]),
            DebriefBullet(text=dd_text, value_ids=[v for v in [v_dd] if v]),
        ]

        max_pos_text = (
            f"Peak single position concentration was {Decimal(str(fact_pack.behaviour_metrics.get('max_single_position_weight', 0.0))):.2f}% of portfolio assets."
        )
        cash_text = (
            f"Average uninvested cash allocation was {Decimal(str(fact_pack.behaviour_metrics.get('cash_drag_pct', 0.0))):.2f}% across the simulation."
        )
        concentration_bullets = [
            DebriefBullet(text=max_pos_text, value_ids=[v for v in [v_max_pos] if v]),
            DebriefBullet(text=cash_text, value_ids=[v for v in [v_cash_drag] if v]),
        ]

        # 5. Trading Activity & Costs Section
        turnover_text = (
            f"Portfolio turnover stood at {Decimal(str(turnover_pct)):.4f}, generating a fee impact of "
            f"{Decimal(str(fact_pack.behaviour_metrics.get('fee_drag_pct', 0.0))):.2f}% on initial capital."
        )
        trading_bullets = [
            DebriefBullet(text=turnover_text, value_ids=[v for v in [v_turnover, v_fee_drag] if v])
        ]

        # 6. Benchmark Comparison Section
        bench_excess = fact_pack.behaviour_metrics.get("benchmark_excess_return_pct")
        if bench_excess is not None:
            if Decimal(str(bench_excess)) >= Decimal("0.00"):
                bench_text = f"Total portfolio return was {Decimal(str(bench_excess)):.2f}% above the benchmark index."
            else:
                bench_text = f"Total portfolio return was {abs(Decimal(str(bench_excess))):.2f}% below the benchmark index."
        else:
            bench_text = "Benchmark comparison was unavailable for this evaluation window."
        bench_bullets = [
            DebriefBullet(text=bench_text, value_ids=[v for v in [v_excess] if v])
        ]

        # 7. Ideas to Explore Section (M4.9)
        ideas_bullets = [
            DebriefBullet(
                text=(
                    "Comparing your planned holding period with actual holding duration can provide "
                    "insights into how time horizons affect realized portfolio volatility."
                ),
                value_ids=[],
            ),
            DebriefBullet(
                text=(
                    "Observing cash allocation changes during trending periods illustrates the tradeoff "
                    "between capital preservation and market participation."
                ),
                value_ids=[],
            ),
        ]

        # 8. What We Could Not See Section (M4.9)
        unmodelled_bullets = [
            DebriefBullet(
                text=(
                    "This virtual environment does not simulate market impact, bid-ask spreads, "
                    "brokerage taxes (STT/GST), or liquidity constraints under live trading volumes."
                ),
                value_ids=[],
            )
        ]

        # Learning points: choose the three concepts most relevant to THIS session's metrics.
        # (score, term_id, text, value_ids); every number quoted exists in the fact pack.
        bm = fact_pack.behaviour_metrics
        ha = fact_pack.headline_analytics

        def _num(x: Any) -> float:
            try:
                return float(x)
            except (TypeError, ValueError):
                return 0.0

        top_w = _num(bm.get("max_single_position_weight"))
        cash_w = _num(bm.get("cash_drag_pct"))
        fee_d = _num(bm.get("fee_drag_pct"))
        turn = _num(turnover_pct)
        dd = _num(ha.get("max_drawdown_pct"))
        vol = ha.get("annualized_volatility")
        excess = bm.get("benchmark_excess_return_pct")

        candidates: list[tuple[float, str, str, list[str]]] = [
            (top_w / 25.0, "concentration-risk",
             f"Concentration risk reflects exposure to single-stock volatility, observed here with "
             f"a top position weight of {Decimal(str(top_w)):.2f}%.",
             [v for v in [v_max_pos] if v]),
            (turn / 0.25, "turnover",
             f"Portfolio turnover measures trading intensity relative to equity, registering "
             f"{Decimal(str(turn)):.4f} in this practice session.",
             [v for v in [v_turnover] if v]),
            (dd / 5.0, "drawdown",
             f"Drawdown indicates the largest drop from an equity peak, measured here at "
             f"{Decimal(str(dd)):.2f}%.",
             [v for v in [v_dd] if v]),
            (cash_w / 50.0, "cash-allocation",
             f"Cash allocation is the share of the portfolio left uninvested, averaging "
             f"{Decimal(str(cash_w)):.2f}% in this practice session.",
             [v for v in [v_cash_drag] if v]),
            (fee_d / 0.5, "transaction-costs",
             f"Transaction costs reduce returns on every trade, here equal to "
             f"{Decimal(str(fee_d)):.2f}% of initial capital.",
             [v for v in [v_fee_drag] if v]),
        ]
        if vol is not None:
            candidates.append(
                (_num(vol) / 30.0, "volatility",
                 f"Volatility measures how widely daily returns swing, recorded here at "
                 f"{Decimal(str(_num(vol))):.2f}% annualized.",
                 [v for v in [v_vol] if v])
            )
        if excess is not None:
            candidates.append(
                (abs(_num(excess)) / 5.0, "benchmark",
                 f"A benchmark is a reference index for comparison; this session's return differed from it by "
                 f"{abs(Decimal(str(_num(excess)))):.2f}%.",
                 [v for v in [v_excess] if v])
            )
        allowed_now = set(fact_pack.allowed_glossary_terms) or set(DEFAULT_ALLOWED_GLOSSARY)
        eligible = [c for c in candidates if c[1] in allowed_now and c[3]]
        # Highest relevance first; ties keep the original concentration/turnover/drawdown order.
        eligible.sort(key=lambda c: -c[0])
        chosen = eligible[:3]
        if len(chosen) < 2:
            chosen = [c for c in candidates if c[1] in allowed_now][:3] or candidates[:3]
        learning_points = [
            LearningPoint(term_id=t, text=txt, value_ids=vids) for _, t, txt, vids in chosen
        ]

        # Dual summaries (Beginner vs Expert)
        beginner_summary = [
            DebriefBullet(
                text=(
                    f"Over this practice period, your virtual account recorded a return of {Decimal(str(tot_ret_pct)):.2f}%, "
                    f"ending at {Decimal(str(tot_eq)):.2f}."
                ),
                value_ids=[v for v in [v_ret] if v],
            ),
            DebriefBullet(
                text=(
                    f"Uninvested cash averaged {Decimal(str(fact_pack.behaviour_metrics.get('cash_drag_pct', 0.0))):.2f}%, "
                    f"providing liquidity throughout the simulation."
                ),
                value_ids=[v for v in [v_cash_drag] if v],
            ),
        ]

        expert_summary = [
            DebriefBullet(
                text=(
                    f"Final equity reached {Decimal(str(tot_eq)):.2f} with cumulative return of {Decimal(str(tot_ret_pct)):.2f}%."
                ),
                value_ids=[v for v in [v_ret] if v],
            ),
            DebriefBullet(
                text=(
                    f"Max peak-to-trough drawdown was constrained to {Decimal(str(fact_pack.headline_analytics.get('max_drawdown_pct', 0.0))):.2f}%."
                ),
                value_ids=[v for v in [v_dd] if v],
            ),
            DebriefBullet(
                text=(
                    f"Portfolio turnover factor registered at {Decimal(str(turnover_pct)):.4f} with fee impact of {Decimal(str(fact_pack.behaviour_metrics.get('fee_drag_pct', 0.0))):.2f}%."
                ),
                value_ids=[v for v in [v_turnover, v_fee_drag] if v],
            ),
        ]

        return DebriefContentJson(
            sections=[
                DebriefSection(key="what_happened", title="What Happened", bullets=what_bullets),
                DebriefSection(key="what_you_decided", title="What You Decided and What Was Visible Then", bullets=decided_bullets),
                DebriefSection(key="return_source", title="Where Your Return Came From", bullets=return_source_bullets),
                DebriefSection(key="portfolio_construction", title="Portfolio Construction & Allocation", bullets=concentration_bullets),
                DebriefSection(key="concentration", title="Concentration & Diversification", bullets=concentration_bullets),
                DebriefSection(key="trading_activity", title="Trading Activity & Costs", bullets=trading_bullets),
                DebriefSection(key="costs_and_activity", title="Trading Costs and Activity", bullets=trading_bullets),
                DebriefSection(key="portfolio_behaviour", title="Portfolio Behaviour", bullets=behaviour_bullets),
                DebriefSection(key="benchmark_comparison", title="Benchmark Comparison", bullets=bench_bullets),
                DebriefSection(key="ideas_to_explore", title="Ideas to Explore", bullets=ideas_bullets),
                DebriefSection(key="what_we_could_not_see", title="What We Could Not See", bullets=unmodelled_bullets),
            ],
            learning_points=learning_points,
            beginner_summary=beginner_summary,
            expert_summary=expert_summary,
            data_gaps=fact_pack.data_gaps,
        )


class SessionDebriefService:
    """Orchestrates debrief generation with validation, fallbacks, caching, and database persistence."""

    def __init__(
        self,
        primary_client: LlmClient | None = None,
        fallback_client: LlmClient | None = None,
    ):
        settings = get_settings()
        self.settings = settings
        self.groq_client = primary_client or GroqClient()
        self.gemini_client = fallback_client or GeminiClient()

        # In-memory single-flight deduplication
        self._in_flight: dict[str, asyncio.Future] = {}

        # Rate and token limits
        self._user_request_counts: dict[str, list[float]] = {}
        self._daily_requests = 0
        self._daily_tokens = 0
        self._last_day_reset = datetime.now(timezone.utc).date()

    def _load_prompt_template(self) -> str:
        if os.path.exists(PROMPT_FILE):
            try:
                with open(PROMPT_FILE, "r", encoding="utf-8") as f:
                    return f.read()
            except Exception as e:
                logger.warning("Could not read debrief prompt file: %s", e)
        return "You are an educational financial coach. Return valid JSON debrief citing value_ids."

    def _compute_pack_hash(self, pack: SessionFactPack) -> str:
        data = pack.model_dump()
        pack_json = json.dumps(data, sort_keys=True, default=str)
        return hashlib.sha256(pack_json.encode("utf-8")).hexdigest()

    def _compute_cache_key(self, pack_hash: str, tier: str, prompt_version: str) -> str:
        raw = f"{pack_hash}_{tier}_{prompt_version}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _check_user_rate_limit(self, user_id: str) -> bool:
        now = time.time()
        one_hour_ago = now - 3600
        history = self._user_request_counts.get(user_id, [])
        history = [t for t in history if t > one_hour_ago]
        limit = getattr(self.settings, "SUMMARY_PER_USER_PER_HOUR", 10)
        if len(history) >= limit:
            return False
        history.append(now)
        self._user_request_counts[user_id] = history
        return True

    def _check_and_update_global_caps(self, tokens_used: int = 0) -> bool:
        today = datetime.now(timezone.utc).date()
        if today != self._last_day_reset:
            self._daily_requests = 0
            self._daily_tokens = 0
            self._last_day_reset = today

        max_req = getattr(self.settings, "GROQ_DAILY_REQUEST_CAP", 500)
        max_tok = getattr(self.settings, "GROQ_DAILY_TOKEN_CAP", 500000)

        if self._daily_requests >= max_req or self._daily_tokens + tokens_used > max_tok:
            return False

        self._daily_requests += 1
        self._daily_tokens += tokens_used
        return True

    async def generate_debrief(
        self,
        session: Session,
        portfolio_id: str,
        user_id: str,
        request: CreateDebriefRequest,
    ) -> SessionDebriefResponse:
        """Generates or retrieves a cached AI session debrief for the given portfolio."""
        portfolio = session.scalar(
            select(Portfolio).where(Portfolio.portfolio_id == portfolio_id)
        )
        if not portfolio:
            raise ValueError(f"Portfolio '{portfolio_id}' not found")

        # 1. Build session fact pack (deterministic, zero PII)
        include_notes = getattr(request, "include_private_notes", False)
        fact_pack = PortfolioBehaviourService.build_session_pack(
            session=session,
            portfolio_id=portfolio_id,
            from_date_str=request.from_date,
            to_date_str=request.to_date,
            tier=request.tier,
            include_private_notes=include_notes,
        )

        pack_hash = self._compute_pack_hash(fact_pack)
        prompt_version = "session_debrief_v2"
        tier = request.tier.upper()
        cache_key = self._compute_cache_key(pack_hash, tier, prompt_version)

        # 2. Check Database Cache
        cached_record = session.scalar(
            select(SessionDebrief).where(
                SessionDebrief.portfolio_id == portfolio_id,
                SessionDebrief.pack_hash == pack_hash,
                SessionDebrief.tier == tier,
                SessionDebrief.prompt_version == prompt_version,
            ).order_by(desc(SessionDebrief.created_at)).limit(1)
        )
        if cached_record:
            logger.info("Serving debrief from DB cache (debrief_id=%s)", cached_record.debrief_id)
            content_dict = json.loads(cached_record.content_json)
            content = DebriefContentJson.model_validate(content_dict)
            return SessionDebriefResponse(
                debrief_id=cached_record.debrief_id,
                portfolio_id=portfolio_id,
                user_id=user_id,
                pack_hash=pack_hash,
                tier=tier,
                content=content,
                source_path=cached_record.source_path,
                model_id=cached_record.model_id,
                prompt_version=cached_record.prompt_version,
                created_at=cached_record.created_at,
                educational_disclaimer=EDUCATIONAL_DISCLAIMER,
                ai_notice=AI_NOTICE,
                as_of=datetime.now(timezone.utc),
                what_was_sent=fact_pack,
            )

        # 3. Single-Flight Deduplication for identical in-flight requests
        loop = asyncio.get_running_loop()
        if cache_key in self._in_flight:
            logger.info("Waiting for in-flight debrief generation for key=%s", cache_key)
            return await self._in_flight[cache_key]

        future = loop.create_future()
        self._in_flight[cache_key] = future

        try:
            res = await self._execute_generation_flow(
                session=session,
                portfolio_id=portfolio_id,
                user_id=user_id,
                fact_pack=fact_pack,
                pack_hash=pack_hash,
                tier=tier,
                prompt_version=prompt_version,
            )
            future.set_result(res)
            return res
        except Exception as e:
            future.set_exception(e)
            raise
        finally:
            self._in_flight.pop(cache_key, None)

    async def _execute_generation_flow(
        self,
        session: Session,
        portfolio_id: str,
        user_id: str,
        fact_pack: SessionFactPack,
        pack_hash: str,
        tier: str,
        prompt_version: str,
    ) -> SessionDebriefResponse:
        system_prompt = self._load_prompt_template()
        user_prompt = (
            f"Please generate the session debrief for the following session fact pack:\n\n"
            f"```json\n{fact_pack.model_dump_json(indent=2)}\n```\n"
        )

        content: DebriefContentJson | None = None
        source_path = "groq"
        model_id = getattr(self.groq_client, "model", "groq-default")

        # Check rate limit and global caps before LLM call
        can_call_llm = self._check_user_rate_limit(user_id) and self._check_and_update_global_caps(1000)

        if can_call_llm:
            # Step A: Primary LLM (Groq)
            try:
                logger.info("Calling primary LLM Groq for debrief...")
                llm_res = await self.groq_client.generate_json(
                    prompt=user_prompt,
                    system_prompt=system_prompt,
                    temperature=0.1,
                    max_tokens=2500,
                )
                model_id = llm_res.model_id or model_id
                parsed = llm_res.parsed_json or json.loads(llm_res.raw_text)
                cand_content = DebriefContentJson.model_validate(parsed)
                SessionDebriefValidator.validate_content(cand_content, fact_pack)
                content = cand_content
                source_path = "groq"
            except Exception as groq_err:
                logger.warning("Groq debrief failed or failed validation: %s. Attempting retry...", groq_err)

                # Step B: One Stricter Retry with Groq
                try:
                    stricter_prompt = (
                        f"{user_prompt}\n\n"
                        f"IMPORTANT CORRECTION: Your previous attempt failed validation with error:\n"
                        f"{groq_err}\n"
                        f"Ensure every cited number matches the fact pack exactly and citations exist."
                    )
                    retry_res = await self.groq_client.generate_json(
                        prompt=stricter_prompt,
                        system_prompt=system_prompt,
                        temperature=0.0,
                        max_tokens=2500,
                    )
                    parsed = retry_res.parsed_json or json.loads(retry_res.raw_text)
                    cand_content = DebriefContentJson.model_validate(parsed)
                    SessionDebriefValidator.validate_content(cand_content, fact_pack)
                    content = cand_content
                    source_path = "groq_retry"
                except Exception as retry_err:
                    logger.warning("Groq retry failed: %s. Falling back to Gemini...", retry_err)

                    # Step C: Fallback LLM (Gemini)
                    try:
                        gemini_res = await self.gemini_client.generate_json(
                            prompt=user_prompt,
                            system_prompt=system_prompt,
                            temperature=0.1,
                            max_tokens=2500,
                        )
                        model_id = gemini_res.model_id or getattr(self.gemini_client, "model", "gemini-default")
                        parsed = gemini_res.parsed_json or json.loads(gemini_res.raw_text)
                        cand_content = DebriefContentJson.model_validate(parsed)
                        SessionDebriefValidator.validate_content(cand_content, fact_pack)
                        content = cand_content
                        source_path = "gemini"
                    except Exception as gem_err:
                        logger.warning("Gemini debrief failed: %s. Falling back to template...", gem_err)
        else:
            logger.info("Rate limit or cap exceeded. Degrading directly to deterministic template.")

        # Step D: Deterministic Template Fallback (100% reliable last resort)
        if content is None:
            logger.info("Generating deterministic template debrief for portfolio %s", portfolio_id)
            content = TemplateDebriefSummarizer.generate_debrief(fact_pack)
            source_path = "template"
            model_id = "deterministic-template-v1"

        # 4. Persist to Database
        now_utc = datetime.now(timezone.utc)
        debrief_record = SessionDebrief(
            portfolio_id=portfolio_id,
            user_id=user_id,
            pack_hash=pack_hash,
            tier=tier,
            content_json=content.model_dump_json(),
            source_path=source_path,
            model_id=model_id,
            prompt_version=prompt_version,
            created_at=now_utc,
        )
        session.add(debrief_record)
        session.commit()
        session.refresh(debrief_record)

        return SessionDebriefResponse(
            debrief_id=debrief_record.debrief_id,
            portfolio_id=portfolio_id,
            user_id=user_id,
            pack_hash=pack_hash,
            tier=tier,
            content=content,
            source_path=source_path,
            model_id=model_id,
            prompt_version=prompt_version,
            created_at=debrief_record.created_at,
            educational_disclaimer=EDUCATIONAL_DISCLAIMER,
            ai_notice=AI_NOTICE,
            as_of=now_utc,
            what_was_sent=fact_pack,
        )

    @classmethod
    def get_debriefs_history(
        cls,
        session: Session,
        portfolio_id: str,
        user_id: str,
    ) -> list[SessionDebriefSummaryItem]:
        """Lists debrief history for a portfolio."""
        records = session.scalars(
            select(SessionDebrief)
            .where(
                SessionDebrief.portfolio_id == portfolio_id,
                SessionDebrief.owner_user_id == user_id,
            )
            .order_by(desc(SessionDebrief.created_at))
        ).all()

        return [
            SessionDebriefSummaryItem(
                debrief_id=r.debrief_id,
                portfolio_id=r.portfolio_id,
                tier=r.tier,
                source_path=r.source_path,
                model_id=r.model_id,
                created_at=r.created_at,
            )
            for r in records
        ]

    @classmethod
    def delete_debrief(
        cls,
        session: Session,
        portfolio_id: str,
        debrief_id: str,
        user_id: str,
    ) -> bool:
        """Deletes a single debrief record belonging to the authenticated user."""
        res = session.execute(
            delete(SessionDebrief).where(
                SessionDebrief.debrief_id == debrief_id,
                SessionDebrief.portfolio_id == portfolio_id,
                SessionDebrief.owner_user_id == user_id,
            )
        )
        session.commit()
        return (res.rowcount or 0) > 0
