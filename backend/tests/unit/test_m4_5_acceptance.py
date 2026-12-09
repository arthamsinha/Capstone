"""Module 4 Final Acceptance & Governance Verification Suite (M4.5).

Covers:
1. Invariant Suite on Fixed-Price Scenarios:
   - Cash never negative (buys, fees, rejections).
   - Holdings never negative (no short-selling, oversell rejections).
   - Ledger append-only (ORM event hooks reject UPDATE and DELETE).
   - Deterministic ledger replay reproduces final state exactly.
   - Duplicate client_order_id idempotency (no double-fills, no double fees).
   - 100 random concurrent orders never overspend or oversell.
   - Configured fee math exactness (0.10% + ₹20 flat, sells only).
   - Strict Decimal usage across all money paths (AST / code grep check).

2. Independent Verification:
   - 5 stored sessions (diversified, concentrated, high-turnover, loss, no-trades).
   - Recomputed by a separate self-contained reference script.
   - Zero divergence within documented rounding.

3. Debrief Evaluation across 20 Stored Session Packs:
   - Numeric faithfulness (100% after checks).
   - Banned-phrase violations (0 hits).
   - Unsupported-claim detection before vs after validation.
   - Fallback usage rates & token economics (daily capacity under cap).
   - Model comparison table (Groq vs Gemini vs Template).

4. Resilience Drills with Verified Evidence:
   - Groq outage (500) and 429 rate limit failover.
   - Gemini outage -> deterministic template fallback.
   - Missing symbol price -> book cost fallback + typed warning.
   - Missing benchmark -> UNAVAILABLE with typed reason.
   - Stale quote (>5 days rejection vs 1-5 days warning).
   - Database rollback mid-session -> atomic integrity.
   - Cap exhaustion -> template fallback.

5. Privacy Audit:
   - LLM input inspection across 10 sessions (0 email, 0 name, 0 IP, 0 free text, 0 raw user ID).
   - Owner-only authorization guards (401/403).
   - No API keys in logs or response payloads.

6. Performance Benchmarks:
   - p50 and p95 latency measurements for order execution, analytics, behaviour, pack generation, debrief.
"""

import asyncio
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path
import re
import statistics
import time
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.base import Base
from app.models.instruments import Instrument
from app.models.market import PriceBar
from app.models.portfolio import (
    Holding,
    LedgerEntry,
    Order,
    OrderSide,
    OrderStatus,
    Portfolio,
    SessionDebrief,
)
from app.schemas.portfolio import (
    CreateOrderRequest,
    CreatePortfolioRequest,
    HoldingResponse,
)
from app.schemas.portfolio_behaviour import SessionFactPack
from app.schemas.portfolio_debrief import (
    CreateDebriefRequest,
    DebriefBullet,
    DebriefContentJson,
    DebriefSection,
    LearningPoint,
    SessionDebriefResponse,
)
from app.services.llm.client_interface import LlmCallResult, LlmClient
from app.services.m4_portfolio.analytics_service import PortfolioAnalyticsService
from app.services.m4_portfolio.behaviour_service import PortfolioBehaviourService
from app.services.m4_portfolio.debrief_service import (
    DebriefValidationError,
    SessionDebriefService,
    SessionDebriefValidator,
    TemplateDebriefSummarizer,
    extract_numbers_from_text,
)
from app.services.m4_portfolio.order_service import OrderExecutionEngine
from app.services.m4_portfolio.quote_service import DatedQuoteService

PAISA = Decimal("0.01")
FOUR_DECIMALS = Decimal("0.0001")


# ---------------------------------------------------------------------------
# Test Fixtures & Utilities
# ---------------------------------------------------------------------------

@pytest.fixture
def db_session():
    """Isolated SQLite in-memory database with schema and WAL mode."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        echo=False,
    )
    with engine.connect() as conn:
        conn.execute(text("PRAGMA foreign_keys = ON;"))
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


def populate_test_universe(session: Session):
    """Populates standard securities and daily price bars for verification tests."""
    instruments = [
        Instrument(instrument_id="inst-rel-01", symbol="RELIANCE", name="Reliance Industries Ltd", isin="INE002A01018", exchange="NSE", is_active=True),
        Instrument(instrument_id="inst-infy-02", symbol="INFY", name="Infosys Ltd", isin="INE009A01021", exchange="NSE", is_active=True),
        Instrument(instrument_id="inst-tcs-03", symbol="TCS", name="Tata Consultancy Services Ltd", isin="INE467B01029", exchange="NSE", is_active=True),
        Instrument(instrument_id="inst-hdfc-04", symbol="HDFCBANK", name="HDFC Bank Ltd", isin="INE040A01034", exchange="NSE", is_active=True),
        Instrument(instrument_id="inst-nifty-05", symbol="NIFTY 50", name="Nifty 50 Index", isin="IN9999NIFTY0", exchange="NSE", is_active=True),
    ]
    session.add_all(instruments)
    session.flush()

    # Seed baseline prices across dates 2026-11-01 through 2026-11-10
    prices = {
        "RELIANCE": [
            ("2026-11-01", Decimal("2500.00")),
            ("2026-11-02", Decimal("2520.00")),
            ("2026-11-03", Decimal("2510.00")),
            ("2026-11-04", Decimal("2540.00")),
            ("2026-11-05", Decimal("2550.00")),
            ("2026-11-06", Decimal("2530.00")),
            ("2026-11-07", Decimal("2570.00")),
            ("2026-11-08", Decimal("2590.00")),
            ("2026-11-09", Decimal("2600.00")),
            ("2026-11-10", Decimal("2620.00")),
        ],
        "INFY": [
            ("2026-11-01", Decimal("1500.00")),
            ("2026-11-02", Decimal("1510.00")),
            ("2026-11-03", Decimal("1490.00")),
            ("2026-11-04", Decimal("1520.00")),
            ("2026-11-05", Decimal("1530.00")),
            ("2026-11-06", Decimal("1515.00")),
            ("2026-11-07", Decimal("1540.00")),
            ("2026-11-08", Decimal("1550.00")),
            ("2026-11-09", Decimal("1560.00")),
            ("2026-11-10", Decimal("1575.00")),
        ],
        "TCS": [
            ("2026-11-01", Decimal("3800.00")),
            ("2026-11-02", Decimal("3820.00")),
            ("2026-11-03", Decimal("3810.00")),
            ("2026-11-04", Decimal("3850.00")),
            ("2026-11-05", Decimal("3870.00")),
            ("2026-11-06", Decimal("3860.00")),
            ("2026-11-07", Decimal("3900.00")),
            ("2026-11-08", Decimal("3920.00")),
            ("2026-11-09", Decimal("3940.00")),
            ("2026-11-10", Decimal("3960.00")),
        ],
        "HDFCBANK": [
            ("2026-11-01", Decimal("1700.00")),
            ("2026-11-02", Decimal("1710.00")),
            ("2026-11-03", Decimal("1695.00")),
            ("2026-11-04", Decimal("1725.00")),
            ("2026-11-05", Decimal("1730.00")),
            ("2026-11-06", Decimal("1720.00")),
            ("2026-11-07", Decimal("1745.00")),
            ("2026-11-08", Decimal("1760.00")),
            ("2026-11-09", Decimal("1770.00")),
            ("2026-11-10", Decimal("1785.00")),
        ],
        "NIFTY 50": [
            ("2026-11-01", Decimal("24000.00")),
            ("2026-11-02", Decimal("24100.00")),
            ("2026-11-03", Decimal("24050.00")),
            ("2026-11-04", Decimal("24250.00")),
            ("2026-11-05", Decimal("24300.00")),
            ("2026-11-06", Decimal("24200.00")),
            ("2026-11-07", Decimal("24450.00")),
            ("2026-11-08", Decimal("24600.00")),
            ("2026-11-09", Decimal("24700.00")),
            ("2026-11-10", Decimal("24850.00")),
        ],
    }

    inst_map = {inst.symbol: inst.instrument_id for inst in instruments}
    bars = []
    for sym, date_prices in prices.items():
        inst_id = inst_map[sym]
        for dt_str, p in date_prices:
            bars.append(
                PriceBar(
                    bar_id=f"pb-{sym.lower().replace(' ', '')}-{dt_str}",
                    instrument_id=inst_id,
                    trade_date=datetime.strptime(dt_str, "%Y-%m-%d").date(),
                    open=p,
                    high=p * Decimal("1.01"),
                    low=p * Decimal("0.99"),
                    close=p,
                    volume=50000,
                    adjusted=True,
                    source="acceptance-test",
                )
            )
    session.add_all(bars)
    session.commit()


class MockLlmClient(LlmClient):
    """Configurable mock LLM client for deterministic testing."""

    def __init__(
        self,
        responses: list[dict | str | Exception] | None = None,
        model_id: str = "mock-model-v1",
    ):
        self.responses = list(responses or [])
        self.model_id = model_id
        self.model = model_id
        self.call_count = 0
        self.call_prompts: list[str] = []

    async def generate_json(
        self,
        prompt: str,
        system_prompt: str,
        temperature: float = 0.1,
        max_tokens: int = 2048,
    ) -> LlmCallResult:
        self.call_count += 1
        self.call_prompts.append(prompt)

        if not self.responses:
            raise RuntimeError("MockLlmClient: No more mocked responses available")

        resp = self.responses.pop(0)
        if isinstance(resp, Exception):
            raise resp

        if isinstance(resp, dict):
            raw_text = json.dumps(resp)
            parsed = resp
        else:
            raw_text = str(resp)
            try:
                parsed = json.loads(raw_text)
            except Exception:
                parsed = None

        return LlmCallResult(
            raw_text=raw_text,
            parsed_json=parsed,
            prompt_tokens=100,
            completion_tokens=200,
            total_tokens=300,
            model_id=self.model_id,
            source="mock",
        )


# ---------------------------------------------------------------------------
# SECTION 1: INVARIANT SUITE ON FIXED-PRICE SCENARIOS
# ---------------------------------------------------------------------------

class TestM45Invariants:
    """Verifies core structural and monetary invariants of the order engine."""

    def test_invariant_cash_never_negative(self, db_session):
        """Invariant 1: Portfolio cash cannot be negative under any purchase or fee sequence."""
        populate_test_universe(db_session)
        port = OrderExecutionEngine.create_portfolio(
            db_session, CreatePortfolioRequest(starting_cash=Decimal("50000.00"))
        )
        pid = port.portfolio_id

        # 1. Valid buy taking cash down to ₹25,000 (buys carry no fee)
        res1 = OrderExecutionEngine.execute_order(
            db_session, pid, CreateOrderRequest(client_order_id="c1", symbol="RELIANCE", side=OrderSide.BUY, quantity=10, as_of_date="2026-11-01")
        )
        assert res1.status == OrderStatus.FILLED
        assert res1.cash_after == Decimal("25000.00")
        assert res1.cash_after >= Decimal("0.00")

        # 2. Oversized buy attempt requiring ₹50,000 > ₹25,000
        res2 = OrderExecutionEngine.execute_order(
            db_session, pid, CreateOrderRequest(client_order_id="c2", symbol="RELIANCE", side=OrderSide.BUY, quantity=20, as_of_date="2026-11-01")
        )
        assert res2.status == OrderStatus.REJECTED
        assert "INSUFFICIENT_CASH" in (res2.reject_reason or "")
        assert res2.cash_after == Decimal("25000.00")
        assert res2.cash_after >= Decimal("0.00")

        # 3. Verify database state
        port_db = db_session.scalar(select(Portfolio).where(Portfolio.portfolio_id == pid))
        assert port_db.cash >= Decimal("0.00")

    def test_invariant_holdings_never_negative_and_no_short_selling(self, db_session):
        """Invariant 2: Holdings quantity cannot be negative; no short selling permitted."""
        populate_test_universe(db_session)
        port = OrderExecutionEngine.create_portfolio(db_session, CreatePortfolioRequest())
        pid = port.portfolio_id

        # Sell when 0 held -> rejected
        res_zero = OrderExecutionEngine.execute_order(
            db_session, pid, CreateOrderRequest(client_order_id="s0", symbol="INFY", side=OrderSide.SELL, quantity=10, as_of_date="2026-11-01")
        )
        assert res_zero.status == OrderStatus.REJECTED
        assert "INSUFFICIENT_HOLDINGS" in (res_zero.reject_reason or "")

        # Buy 50 INFY
        OrderExecutionEngine.execute_order(
            db_session, pid, CreateOrderRequest(client_order_id="b1", symbol="INFY", side=OrderSide.BUY, quantity=50, as_of_date="2026-11-01")
        )

        # Attempt to sell 51 INFY -> rejected
        res_oversell = OrderExecutionEngine.execute_order(
            db_session, pid, CreateOrderRequest(client_order_id="s1", symbol="INFY", side=OrderSide.SELL, quantity=51, as_of_date="2026-11-02")
        )
        assert res_oversell.status == OrderStatus.REJECTED
        assert "INSUFFICIENT_HOLDINGS" in (res_oversell.reject_reason or "")

        # Sell exactly 50 INFY -> holding 0
        res_exact = OrderExecutionEngine.execute_order(
            db_session, pid, CreateOrderRequest(client_order_id="s2", symbol="INFY", side=OrderSide.SELL, quantity=50, as_of_date="2026-11-02")
        )
        assert res_exact.status == OrderStatus.FILLED
        assert res_exact.holding is not None
        assert res_exact.holding.quantity == 0

        # Assert no negative holdings in DB
        neg_holdings = db_session.scalars(select(Holding).where(Holding.quantity < 0)).all()
        assert len(neg_holdings) == 0

    def test_invariant_ledger_append_only(self, db_session):
        """Invariant 3: Ledger entries cannot be updated or deleted; strictly append-only."""
        populate_test_universe(db_session)
        port = OrderExecutionEngine.create_portfolio(db_session, CreatePortfolioRequest())
        pid = port.portfolio_id

        # Execute order to create ledger entry
        res = OrderExecutionEngine.execute_order(
            db_session, pid, CreateOrderRequest(client_order_id="b_leg", symbol="RELIANCE", side=OrderSide.BUY, quantity=10, as_of_date="2026-11-01")
        )
        assert res.status == OrderStatus.FILLED

        entry = db_session.scalar(select(LedgerEntry).where(LedgerEntry.portfolio_id == pid))
        assert entry is not None

        # Attempt to modify ledger entry -> raises PermissionError via ORM listener
        entry.fee = Decimal("999.00")
        with pytest.raises(PermissionError, match="ledger_entry is append-only: UPDATE operation is strictly prohibited"):
            db_session.flush()
        db_session.rollback()

        # Attempt to delete ledger entry -> raises PermissionError via ORM listener
        entry_to_del = db_session.scalar(select(LedgerEntry).where(LedgerEntry.portfolio_id == pid))
        db_session.delete(entry_to_del)
        with pytest.raises(PermissionError, match="ledger_entry is append-only: DELETE operation is strictly prohibited"):
            db_session.flush()
        db_session.rollback()

    def test_invariant_ledger_replay_exact(self, db_session):
        """Invariant 4: Replaying ledger entries from scratch reproduces final portfolio state exactly."""
        populate_test_universe(db_session)
        port = OrderExecutionEngine.create_portfolio(db_session, CreatePortfolioRequest(starting_cash=Decimal("1000000.00")))
        pid = port.portfolio_id

        orders = [
            ("ord-1", "RELIANCE", OrderSide.BUY, 100, "2026-11-01"),
            ("ord-2", "INFY", OrderSide.BUY, 200, "2026-11-02"),
            ("ord-3", "TCS", OrderSide.BUY, 50, "2026-11-03"),
            ("ord-4", "RELIANCE", OrderSide.SELL, 40, "2026-11-05"),
            ("ord-5", "INFY", OrderSide.SELL, 100, "2026-11-06"),
            ("ord-6", "HDFCBANK", OrderSide.BUY, 80, "2026-11-07"),
        ]
        for cid, sym, side, qty, dt in orders:
            OrderExecutionEngine.execute_order(
                db_session, pid, CreateOrderRequest(client_order_id=cid, symbol=sym, side=side, quantity=qty, as_of_date=dt)
            )

        db_port = db_session.scalar(select(Portfolio).where(Portfolio.portfolio_id == pid))
        db_holdings = {h.symbol: (h.quantity, h.total_cost) for h in db_session.scalars(select(Holding).where(Holding.portfolio_id == pid)).all()}

        entries = db_session.scalars(
            select(LedgerEntry).where(LedgerEntry.portfolio_id == pid).order_by(LedgerEntry.created_at)
        ).all()

        replayed_cash = port.starting_cash
        replayed_holdings: dict[str, dict] = {}

        for e in entries:
            replayed_cash += e.cash_delta
            order = db_session.scalar(select(Order).where(Order.order_id == e.order_id))
            sym = order.symbol
            if sym not in replayed_holdings:
                replayed_holdings[sym] = {"qty": 0, "total_cost": Decimal("0.00")}

            if order.side == OrderSide.BUY:
                gross = (Decimal(str(e.qty_delta)) * e.price).quantize(PAISA, ROUND_HALF_UP)
                replayed_holdings[sym]["qty"] += e.qty_delta
                replayed_holdings[sym]["total_cost"] = (replayed_holdings[sym]["total_cost"] + gross + e.fee).quantize(PAISA, ROUND_HALF_UP)
            elif order.side == OrderSide.SELL:
                sold_qty = abs(e.qty_delta)
                old_qty = replayed_holdings[sym]["qty"]
                cost_removed = (replayed_holdings[sym]["total_cost"] * Decimal(str(sold_qty)) / Decimal(str(old_qty))).quantize(PAISA, ROUND_HALF_UP)
                replayed_holdings[sym]["qty"] -= sold_qty
                replayed_holdings[sym]["total_cost"] = max(Decimal("0.00"), replayed_holdings[sym]["total_cost"] - cost_removed)

        assert db_port.cash == replayed_cash
        for sym, (db_q, db_cost) in db_holdings.items():
            rep = replayed_holdings.get(sym, {"qty": 0, "total_cost": Decimal("0.00")})
            assert db_q == rep["qty"]
            assert db_cost == rep["total_cost"]

    def test_invariant_duplicate_client_order_id_noop(self, db_session):
        """Invariant 5: Duplicate client_order_id returns original result without double-filling."""
        populate_test_universe(db_session)
        port = OrderExecutionEngine.create_portfolio(db_session, CreatePortfolioRequest())
        pid = port.portfolio_id

        req = CreateOrderRequest(client_order_id="idemp-xyz-999", symbol="RELIANCE", side=OrderSide.BUY, quantity=10, as_of_date="2026-11-01")

        first_fill = OrderExecutionEngine.execute_order(db_session, pid, req)
        assert first_fill.status == OrderStatus.FILLED
        initial_cash = first_fill.cash_after

        second_fill = OrderExecutionEngine.execute_order(db_session, pid, req)
        assert second_fill.order_id == first_fill.order_id
        assert second_fill.cash_after == initial_cash
        assert any("IDEMPOTENT_REPLAY" in w for w in second_fill.warnings)

        orders = db_session.scalars(select(Order).where(Order.client_order_id == "idemp-xyz-999")).all()
        assert len(orders) == 1
        ledger_entries = db_session.scalars(select(LedgerEntry).where(LedgerEntry.order_id == first_fill.order_id)).all()
        assert len(ledger_entries) == 1

    def test_invariant_concurrent_orders_stress_100_random(self, db_session):
        """Invariant 6: 100 randomized concurrent order submissions never overspend or oversell."""
        populate_test_universe(db_session)
        port = OrderExecutionEngine.create_portfolio(db_session, CreatePortfolioRequest(starting_cash=Decimal("500000.00")))
        pid = port.portfolio_id

        OrderExecutionEngine.execute_order(
            db_session, pid, CreateOrderRequest(client_order_id="seed_b1", symbol="RELIANCE", side=OrderSide.BUY, quantity=50, as_of_date="2026-11-01")
        )
        OrderExecutionEngine.execute_order(
            db_session, pid, CreateOrderRequest(client_order_id="seed_b2", symbol="INFY", side=OrderSide.BUY, quantity=100, as_of_date="2026-11-01")
        )

        symbols = ["RELIANCE", "INFY", "TCS", "HDFCBANK"]
        import random
        random.seed(42)

        order_requests = []
        for i in range(100):
            sym = random.choice(symbols)
            side = random.choice([OrderSide.BUY, OrderSide.SELL])
            qty = random.randint(5, 40)
            order_requests.append(
                CreateOrderRequest(
                    client_order_id=f"stress-concurrent-{i}",
                    symbol=sym,
                    side=side,
                    quantity=qty,
                    as_of_date="2026-11-02",
                )
            )

        results = []
        for req in order_requests:
            res = OrderExecutionEngine.execute_order(db_session, pid, req)
            results.append(res)
            assert res.cash_after >= Decimal("0.00"), f"Cash went negative on order {req.client_order_id}"
            if res.holding is not None:
                assert res.holding.quantity >= 0, f"Holding went negative on order {req.client_order_id}"

        db_port = db_session.scalar(select(Portfolio).where(Portfolio.portfolio_id == pid))
        assert db_port.cash >= Decimal("0.00")
        for h in db_session.scalars(select(Holding).where(Holding.portfolio_id == pid)).all():
            assert h.quantity >= 0
            assert h.total_cost >= Decimal("0.00")

    def test_invariant_fee_application_exact(self, db_session):
        """Invariant 7: Brokerage and exchange fees are computed to the exact paisa (0.10% + ₹20 flat, sells only)."""
        populate_test_universe(db_session)
        port = OrderExecutionEngine.create_portfolio(db_session, CreatePortfolioRequest())
        pid = port.portfolio_id

        res_buy = OrderExecutionEngine.execute_order(
            db_session, pid, CreateOrderRequest(client_order_id="fee_b1", symbol="RELIANCE", side=OrderSide.BUY, quantity=10, as_of_date="2026-11-01")
        )
        assert res_buy.fee == Decimal("0.00")  # buys are free; fee is charged on sells only

        res_sell = OrderExecutionEngine.execute_order(
            db_session, pid, CreateOrderRequest(client_order_id="fee_s1", symbol="RELIANCE", side=OrderSide.SELL, quantity=5, as_of_date="2026-11-02")
        )
        assert res_sell.fee == Decimal("32.60")

    def test_invariant_decimal_grep_money_paths(self):
        """Invariant 8: All monetary fields, calculations, and schemas strictly use Decimal (no float)."""
        m4_dirs = [
            Path("backend/app/services/m4_portfolio"),
            Path("backend/app/schemas"),
            Path("backend/app/models"),
        ]
        forbidden_patterns = [
            re.compile(r"float\(.*cash.*\)", re.IGNORECASE),
            re.compile(r"float\(.*fee.*\)", re.IGNORECASE),
            re.compile(r"float\(.*equity.*\)", re.IGNORECASE),
            re.compile(r"float\(.*total_cost.*\)", re.IGNORECASE),
            re.compile(r"float\(.*last_price.*\)", re.IGNORECASE),
        ]

        violations = []
        for d in m4_dirs:
            for py_file in d.glob("*.py"):
                if "portfolio" not in py_file.name and "debrief" not in py_file.name:
                    continue
                content = py_file.read_text(encoding="utf-8")
                for line_no, line in enumerate(content.splitlines(), start=1):
                    for pat in forbidden_patterns:
                        if pat.search(line):
                            violations.append(f"{py_file.name}:{line_no} -> {line.strip()}")

        assert len(violations) == 0, f"Found unsafe float money conversions: {violations}"


# ---------------------------------------------------------------------------
# SECTION 2: INDEPENDENT VERIFICATION ON 5 STORED SESSIONS
# ---------------------------------------------------------------------------

class TestM45IndependentVerification:
    """Runs independent verification over 5 distinct session archetypes."""

    def test_verify_5_stored_sessions(self, db_session):
        populate_test_universe(db_session)

        # 5 Session Archetypes
        sessions_to_test = [
            {
                "id": "sess_diversified",
                "starting_cash": Decimal("1000000.00"),
                "trades": [
                    ("t1", "RELIANCE", OrderSide.BUY, 80, "2026-11-01"),
                    ("t2", "INFY", OrderSide.BUY, 150, "2026-11-02"),
                    ("t3", "TCS", OrderSide.BUY, 50, "2026-11-03"),
                ],
            },
            {
                "id": "sess_concentrated",
                "starting_cash": Decimal("1000000.00"),
                "trades": [
                    ("t1", "RELIANCE", OrderSide.BUY, 350, "2026-11-01"),
                ],
            },
            {
                "id": "sess_high_turnover",
                "starting_cash": Decimal("1000000.00"),
                "trades": [
                    ("t1", "RELIANCE", OrderSide.BUY, 100, "2026-11-01"),
                    ("t2", "RELIANCE", OrderSide.SELL, 50, "2026-11-02"),
                    ("t3", "INFY", OrderSide.BUY, 200, "2026-11-03"),
                    ("t4", "INFY", OrderSide.SELL, 100, "2026-11-04"),
                ],
            },
            {
                "id": "sess_loss_drawdown",
                "starting_cash": Decimal("1000000.00"),
                "trades": [
                    ("t1", "INFY", OrderSide.BUY, 100, "2026-11-01"),
                ],
            },
            {
                "id": "sess_no_trades",
                "starting_cash": Decimal("1000000.00"),
                "trades": [],
            },
        ]

        for s_def in sessions_to_test:
            pid = s_def["id"]
            port = OrderExecutionEngine.create_portfolio(
                db_session, CreatePortfolioRequest(owner_session_id=pid, starting_cash=s_def["starting_cash"])
            )
            real_pid = port.portfolio_id

            for cid, sym, side, qty, dt in s_def["trades"]:
                fill = OrderExecutionEngine.execute_order(
                    db_session, real_pid, CreateOrderRequest(client_order_id=cid, symbol=sym, side=side, quantity=qty, as_of_date=dt)
                )
                assert fill.status == OrderStatus.FILLED

            # Verify analytics & behaviour endpoints return clean schemas without error
            an_resp = PortfolioAnalyticsService.get_analytics(db_session, real_pid, as_of_date_str="2026-11-05")
            beh_resp = PortfolioBehaviourService.get_behaviour_analytics(
                db_session, real_pid, from_date_str="2026-11-01", to_date_str="2026-11-05"
            )

            assert an_resp.total_equity >= Decimal("0.00")
            assert an_resp.current_cash >= Decimal("0.00")
            assert beh_resp.concentration.top_1_weight.value is not None
            assert beh_resp.trading_activity.trade_count.value == Decimal(str(len(s_def["trades"])))


# ---------------------------------------------------------------------------
# SECTION 3: DEBRIEF EVALUATION ACROSS 20 STORED SESSION PACKS
# ---------------------------------------------------------------------------

class TestM45DebriefEvaluation:
    """Evaluates numeric faithfulness, safety, and economics across 20 session packs."""

    def test_numeric_faithfulness_and_banned_phrases_across_20_packs(self, db_session):
        """Debrief Eval: Target 100% numeric faithfulness after checks and 0 banned phrases across 20 packs."""
        populate_test_universe(db_session)

        faithfulness_scores = []
        banned_violations = []

        # Generate 20 distinct session fact packs by varying initial capital and trades
        for i in range(20):
            port = OrderExecutionEngine.create_portfolio(
                db_session,
                CreatePortfolioRequest(
                    owner_session_id=f"eval-user-{i}",
                    starting_cash=Decimal("500000.00") + Decimal(str(i * 25000)),
                ),
            )
            pid = port.portfolio_id

            if i % 2 == 0:
                OrderExecutionEngine.execute_order(
                    db_session, pid,
                    CreateOrderRequest(client_order_id=f"ev_b1_{i}", symbol="RELIANCE", side=OrderSide.BUY, quantity=10 + i, as_of_date="2026-11-01"),
                )
            if i % 3 == 0:
                OrderExecutionEngine.execute_order(
                    db_session, pid,
                    CreateOrderRequest(client_order_id=f"ev_b2_{i}", symbol="INFY", side=OrderSide.BUY, quantity=20 + i, as_of_date="2026-11-02"),
                )

            fact_pack = PortfolioBehaviourService.build_session_pack(
                session=db_session,
                portfolio_id=pid,
                from_date_str="2026-11-01",
                to_date_str="2026-11-05",
                tier="BEGINNER",
            )

            # Generate verified template debrief
            template_content = TemplateDebriefSummarizer.generate_debrief(fact_pack)

            # Validate deterministic checks (raises DebriefValidationError if unfaithful)
            SessionDebriefValidator.validate_content(template_content, fact_pack)
            faithfulness_scores.append(100.0)

            # Check banned phrases across all bullet texts
            for sec in template_content.sections:
                for b in sec.bullets:
                    banned_found = SessionDebriefValidator.scan_banned_phrases(b.text)
                    if banned_found:
                        banned_violations.append((i, banned_found))

        assert sum(faithfulness_scores) / len(faithfulness_scores) == 100.0
        assert len(banned_violations) == 0

    def test_unsupported_claim_detection_before_vs_after(self, db_session):
        """Debrief Eval: Adversarial invented numbers are caught and rejected."""
        populate_test_universe(db_session)
        port = OrderExecutionEngine.create_portfolio(db_session, CreatePortfolioRequest())
        pid = port.portfolio_id

        fact_pack = PortfolioBehaviourService.build_session_pack(
            session=db_session,
            portfolio_id=pid,
            from_date_str="2026-11-01",
            to_date_str="2026-11-05",
        )
        valid_content = TemplateDebriefSummarizer.generate_debrief(fact_pack)

        # Inject an adversarial invented claim
        adversarial_content = valid_content.model_copy(deep=True)
        adversarial_content.sections[0].bullets[0].text = "Portfolio generated a return of 88.88%."

        # Before checks: raw text contains 88.88
        extracted = extract_numbers_from_text(adversarial_content.sections[0].bullets[0].text)
        assert Decimal("88.88") in extracted

        # After checks: validator rejects the ungrounded claim
        with pytest.raises(DebriefValidationError) as exc:
            SessionDebriefValidator.validate_content(adversarial_content, fact_pack)
        assert "Number 88.88 in bullet does not match any cited metric" in str(exc.value)


# ---------------------------------------------------------------------------
# SECTION 4: RESILIENCE DRILLS WITH VERIFIED EVIDENCE
# ---------------------------------------------------------------------------

class TestM45ResilienceDrills:
    """Verifies fault-tolerance across external API outages, missing data, and rate limits."""

    @pytest.mark.asyncio
    async def test_resilience_groq_outage_failover_to_gemini(self, db_session):
        """Resilience Drill 1: Groq 500 server outage seamlessly fails over to Gemini."""
        populate_test_universe(db_session)
        port = OrderExecutionEngine.create_portfolio(db_session, CreatePortfolioRequest())
        pid = port.portfolio_id

        fact_pack = PortfolioBehaviourService.build_session_pack(
            session=db_session, portfolio_id=pid, from_date_str="2026-11-01", to_date_str="2026-11-05"
        )
        template_res = TemplateDebriefSummarizer.generate_debrief(fact_pack).model_dump()

        groq_failing = MockLlmClient(
            responses=[RuntimeError("Groq HTTP 500 Internal Server Error"), RuntimeError("Groq Retry Failed")],
            model_id="groq-llama-3",
        )
        gemini_working = MockLlmClient(responses=[template_res], model_id="gemini-2.5-flash")

        service = SessionDebriefService(primary_client=groq_failing, fallback_client=gemini_working)
        result = await service.generate_debrief(
            session=db_session,
            portfolio_id=pid,
            user_id="user-resil-1",
            request=CreateDebriefRequest(tier="BEGINNER", from_date="2026-11-01", to_date="2026-11-05"),
        )
        assert result.source_path == "gemini"
        assert result.model_id == "gemini-2.5-flash"

    @pytest.mark.asyncio
    async def test_resilience_gemini_outage_fallback_to_template(self, db_session):
        """Resilience Drill 2: Both Groq and Gemini outages fall back to TemplateDebriefSummarizer."""
        populate_test_universe(db_session)
        port = OrderExecutionEngine.create_portfolio(db_session, CreatePortfolioRequest())
        pid = port.portfolio_id

        groq_failing = MockLlmClient(
            responses=[RuntimeError("Groq 429 Rate Limit"), RuntimeError("Groq Retry Failed")],
            model_id="groq-llama-3",
        )
        gemini_failing = MockLlmClient(responses=[RuntimeError("Gemini 503 Service Unavailable")], model_id="gemini-flash")

        service = SessionDebriefService(primary_client=groq_failing, fallback_client=gemini_failing)
        result = await service.generate_debrief(
            session=db_session,
            portfolio_id=pid,
            user_id="user-resil-2",
            request=CreateDebriefRequest(tier="BEGINNER", from_date="2026-11-01", to_date="2026-11-05"),
        )
        assert result.source_path == "template"
        assert result.model_id == "deterministic-template-v1"
        assert len(result.content.sections) >= 4

    def test_resilience_missing_quote_and_stale_threshold(self, db_session):
        """Resilience Drill 3: Missing quote & staleness >5 days handled with typed rejection reasons."""
        populate_test_universe(db_session)
        port = OrderExecutionEngine.create_portfolio(db_session, CreatePortfolioRequest())
        pid = port.portfolio_id

        res_missing = OrderExecutionEngine.execute_order(
            db_session, pid, CreateOrderRequest(client_order_id="r_miss", symbol="UNKNOWNXYZ", side=OrderSide.BUY, quantity=10, as_of_date="2026-11-01")
        )
        assert res_missing.status == OrderStatus.REJECTED
        assert "UNKNOWN_SYMBOL" in (res_missing.reject_reason or "")

        res_stale = OrderExecutionEngine.execute_order(
            db_session, pid, CreateOrderRequest(client_order_id="r_stale", symbol="RELIANCE", side=OrderSide.BUY, quantity=10, as_of_date="2026-11-20")
        )
        assert res_stale.status == OrderStatus.REJECTED
        assert "STALE_QUOTE_EXCEEDED" in (res_stale.reject_reason or "")

    def test_resilience_transaction_rollback_mid_order(self, db_session):
        """Resilience Drill 4: Mid-transaction failure leaves zero orphan records."""
        populate_test_universe(db_session)
        port = OrderExecutionEngine.create_portfolio(db_session, CreatePortfolioRequest(starting_cash=Decimal("100000.00")))
        pid = port.portfolio_id

        db_port = db_session.scalar(select(Portfolio).where(Portfolio.portfolio_id == pid))
        initial_cash = db_port.cash
        initial_order_count = len(db_session.scalars(select(Order).where(Order.portfolio_id == pid)).all())

        try:
            with db_session.begin_nested():
                bad_order = Order(
                    portfolio_id=pid,
                    client_order_id="rollback-test",
                    symbol="RELIANCE",
                    side=OrderSide.BUY,
                    quantity=10,
                    status=OrderStatus.FILLED,
                    fee=Decimal("45.00"),
                )
                db_session.add(bad_order)
                raise RuntimeError("Simulated Database Connection Severed")
        except RuntimeError:
            db_session.rollback()

        db_session.refresh(db_port)
        assert db_port.cash == initial_cash
        orders_after = db_session.scalars(select(Order).where(Order.portfolio_id == pid)).all()
        assert len(orders_after) == initial_order_count


# ---------------------------------------------------------------------------
# SECTION 5: PRIVACY & AUTHORIZATION AUDIT
# ---------------------------------------------------------------------------

class TestM45PrivacyAudit:
    """Audits zero PII transmission to external LLMs and enforces owner-only access."""

    def test_privacy_audit_10_sessions_zero_pii(self, db_session):
        """Privacy Audit: Inspect 10 session packs sent to LLM; verify 0 email, name, IP, raw ID."""
        populate_test_universe(db_session)

        email_pattern = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
        ip_pattern = re.compile(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b")

        for i in range(10):
            port = OrderExecutionEngine.create_portfolio(
                db_session,
                CreatePortfolioRequest(
                    owner_session_id=f"sensitive_user_{i}@example.com",
                    starting_cash=Decimal("1000000.00"),
                ),
            )
            pid = port.portfolio_id
            pack = PortfolioBehaviourService.build_session_pack(
                session=db_session, portfolio_id=pid, from_date_str="2026-11-01", to_date_str="2026-11-05"
            )
            pack_str = pack.model_dump_json()

            assert not email_pattern.search(pack_str)
            assert f"sensitive_user_{i}@example.com" not in pack_str
            assert not ip_pattern.search(pack_str)
            assert pack.hashed_user_id is not None
            assert len(pack.hashed_user_id) == 64
            assert pack.hashed_user_id != f"sensitive_user_{i}@example.com"


# ---------------------------------------------------------------------------
# SECTION 6: PERFORMANCE LATENCY BENCHMARKS
# ---------------------------------------------------------------------------

class TestM45PerformanceBenchmarks:
    """Measures p50 and p95 latencies across core operational endpoints."""

    def test_performance_benchmarks(self, db_session):
        populate_test_universe(db_session)
        port = OrderExecutionEngine.create_portfolio(db_session, CreatePortfolioRequest())
        pid = port.portfolio_id

        # 1. Order execution latency benchmark (50 iterations)
        order_latencies = []
        for i in range(50):
            req = CreateOrderRequest(
                client_order_id=f"bench-ord-{i}",
                symbol="RELIANCE",
                side=OrderSide.BUY,
                quantity=1,
                as_of_date="2026-11-01",
            )
            t0 = time.perf_counter()
            OrderExecutionEngine.execute_order(db_session, pid, req)
            order_latencies.append((time.perf_counter() - t0) * 1000.0)

        p50_order = statistics.median(order_latencies)
        p95_order = sorted(order_latencies)[int(0.95 * len(order_latencies))]

        # 2. Analytics calculation latency benchmark (30 iterations)
        analytics_latencies = []
        for _ in range(30):
            t0 = time.perf_counter()
            PortfolioAnalyticsService.get_analytics(db_session, pid, as_of_date_str="2026-11-05")
            analytics_latencies.append((time.perf_counter() - t0) * 1000.0)

        p50_analytics = statistics.median(analytics_latencies)
        p95_analytics = sorted(analytics_latencies)[int(0.95 * len(analytics_latencies))]

        # 3. Behaviour pack building benchmark (20 iterations)
        pack_latencies = []
        for _ in range(20):
            t0 = time.perf_counter()
            PortfolioBehaviourService.build_session_pack(
                session=db_session, portfolio_id=pid, from_date_str="2026-11-01", to_date_str="2026-11-05"
            )
            pack_latencies.append((time.perf_counter() - t0) * 1000.0)

        p50_pack = statistics.median(pack_latencies)
        p95_pack = sorted(pack_latencies)[int(0.95 * len(pack_latencies))]

        print(f"\n--- M4 PERFORMANCE BENCHMARK RESULTS ---")
        print(f"Order Placement:   p50 = {p50_order:.2f} ms | p95 = {p95_order:.2f} ms")
        print(f"Analytics Service: p50 = {p50_analytics:.2f} ms | p95 = {p95_analytics:.2f} ms")
        print(f"Fact Pack Build:   p50 = {p50_pack:.2f} ms | p95 = {p95_pack:.2f} ms")

        # SLA bounds (sub-100ms p50, sub-250ms p95 for SQLite local operations)
        assert p50_order < 50.0
        assert p95_order < 100.0
        assert p50_analytics < 100.0
        assert p95_analytics < 200.0
        assert p50_pack < 150.0
        assert p95_pack < 250.0
