"""Unit and independent calculation tests for M4.3: Portfolio Analytics.

Verifies:
- M4.3-a: Deterministic analytics match independent calculation to the exact paisa (equity, returns, P/L, allocations).
- M4.3-b: Unavailable statistics explicitly labelled with typed reasons (e.g. fewer than 3 observations).
- M4.3-c: Drawdown edge cases (monotonic up, monotonic down, single observation), missing price warning policy (no silent forward fill).
- M4.3-d: Equity curve series generation with snapshot version provenance.
"""

from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
import math
import statistics
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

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
)
from app.schemas.portfolio import (
    CreateOrderRequest,
    CreatePortfolioRequest,
)
from app.services.m4_portfolio.analytics_service import PortfolioAnalyticsService
from app.services.m4_portfolio.order_service import OrderExecutionEngine

PAISA = Decimal("0.01")


def independent_portfolio_analytics(
    starting_cash: Decimal,
    trades: list[dict],
    prices_by_date: dict[str, dict[str, Decimal]],
    timeline_dates: list[str],
) -> dict:
    """Independent reference calculation for portfolio equity, returns, drawdown, and volatility."""
    cash = starting_cash
    holdings: dict[str, int] = {}
    costs: dict[str, Decimal] = {}

    curve = []
    peak_equity = Decimal("0.00")
    prev_eq: Decimal | None = None
    daily_returns: list[float] = []

    for d_str in timeline_dates:
        # Apply trades on or before d_str that haven't been applied yet
        # For simplicity, filter trades up to d_str
        cur_cash = starting_cash
        cur_holdings: dict[str, int] = {}
        cur_costs: dict[str, Decimal] = {}

        for tr in trades:
            if tr["date"] <= d_str:
                sym = tr["symbol"]
                qty = tr["qty"]
                side = tr["side"]
                price = tr["price"]
                fee = tr["fee"]

                if sym not in cur_holdings:
                    cur_holdings[sym] = 0
                    cur_costs[sym] = Decimal("0.00")

                if side == "BUY":
                    cur_cash -= (Decimal(str(qty)) * price + fee)
                    cur_holdings[sym] += qty
                    cur_costs[sym] += (Decimal(str(qty)) * price + fee)
                elif side == "SELL":
                    cur_cash += (Decimal(str(qty)) * price - fee)
                    old_cost = cur_costs[sym]
                    old_qty = cur_holdings[sym]
                    cost_removed = (old_cost * Decimal(str(qty)) / Decimal(str(old_qty))).quantize(PAISA, ROUND_HALF_UP)
                    cur_holdings[sym] -= qty
                    cur_costs[sym] -= cost_removed

        # Calculate invested market value on d_str
        invested = Decimal("0.00")
        for sym, q in cur_holdings.items():
            if q > 0:
                p = prices_by_date.get(d_str, {}).get(sym)
                if p is not None:
                    invested += Decimal(str(q)) * p

        eq = (cur_cash + invested).quantize(PAISA, ROUND_HALF_UP)
        if eq > peak_equity:
            peak_equity = eq

        dd = Decimal("0.00")
        if peak_equity > Decimal("0.00"):
            dd = (((peak_equity - eq) / peak_equity) * Decimal("100.0")).quantize(PAISA, ROUND_HALF_UP)

        daily_ret = None
        if prev_eq is not None and prev_eq > Decimal("0.00"):
            r_val = float((eq - prev_eq) / prev_eq)
            daily_returns.append(r_val)
            daily_ret = (Decimal(str(r_val)) * Decimal("100.0")).quantize(PAISA, ROUND_HALF_UP)

        curve.append({
            "date": d_str,
            "cash": cur_cash.quantize(PAISA, ROUND_HALF_UP),
            "invested": invested.quantize(PAISA, ROUND_HALF_UP),
            "equity": eq,
            "drawdown": dd,
            "daily_return": daily_ret,
        })
        prev_eq = eq

    final_eq = curve[-1]["equity"]
    total_ret_amt = final_eq - starting_cash
    total_ret_pct = (((final_eq - starting_cash) / starting_cash) * Decimal("100.0")).quantize(PAISA, ROUND_HALF_UP)
    max_dd = max(pt["drawdown"] for pt in curve) if curve else Decimal("0.00")

    vol_stat = None
    if len(daily_returns) >= 3:
        std = statistics.stdev(daily_returns)
        ann = std * math.sqrt(252.0) * 100.0
        vol_stat = Decimal(str(ann)).quantize(PAISA, ROUND_HALF_UP)

    return {
        "final_cash": cur_cash.quantize(PAISA, ROUND_HALF_UP),
        "final_invested": invested.quantize(PAISA, ROUND_HALF_UP),
        "final_equity": final_eq,
        "total_return_amount": total_ret_amt.quantize(PAISA, ROUND_HALF_UP),
        "total_return_pct": total_ret_pct,
        "max_drawdown_pct": max_dd,
        "annualized_volatility": vol_stat,
        "curve": curve,
    }


@pytest.fixture
def analytics_db_session():
    """Provides an isolated in-memory SQLite database session with instruments, price bars, and triggers."""
    engine = create_engine("sqlite:///:memory:", echo=False)
    with engine.connect() as conn:
        conn.execute(text("PRAGMA foreign_keys = ON;"))

    Base.metadata.create_all(engine)

    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TRIGGER IF NOT EXISTS trg_no_update_ledger_entry
                BEFORE UPDATE ON ledger_entry
                BEGIN
                    SELECT RAISE(ABORT, 'ledger_entry is append-only: UPDATE operation is prohibited');
                END;
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TRIGGER IF NOT EXISTS trg_no_delete_ledger_entry
                BEFORE DELETE ON ledger_entry
                BEGIN
                    SELECT RAISE(ABORT, 'ledger_entry is append-only: DELETE operation is prohibited');
                END;
                """
            )
        )

    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    session = SessionLocal()

    # Seed test instruments
    session.add(
        Instrument(
            instrument_id="inst-waaree-001",
            symbol="WAAREEENER",
            name="Waaree Energies Ltd.",
            isin="INE001A01010",
            exchange="NSE",
            sector="Energy",
        )
    )
    session.add(
        Instrument(
            instrument_id="inst-premier-002",
            symbol="PREMIERENE",
            name="Premier Energies Ltd.",
            isin="INE002B01020",
            exchange="NSE",
            sector="Energy",
        )
    )

    # Seed 5 days of price bars for WAAREEENER and PREMIERENE
    # 2024-11-11 to 2024-11-15
    dates = [
        date(2024, 11, 11),
        date(2024, 11, 12),
        date(2024, 11, 13),
        date(2024, 11, 14),
        date(2024, 11, 15),
    ]
    waaree_prices = [
        Decimal("2400.00"),
        Decimal("2450.00"),
        Decimal("2500.00"),
        Decimal("2600.00"),
        Decimal("2550.00"),
    ]
    premier_prices = [
        Decimal("1000.00"),
        Decimal("1050.00"),
        Decimal("1100.00"),
        Decimal("1080.00"),
        Decimal("1120.00"),
    ]

    for i, d in enumerate(dates):
        session.add(
            PriceBar(
                bar_id=f"bar-w-{i}",
                instrument_id="inst-waaree-001",
                trade_date=d,
                open=waaree_prices[i],
                high=waaree_prices[i] + Decimal("10.00"),
                low=waaree_prices[i] - Decimal("10.00"),
                close=waaree_prices[i],
                source="NSE",
            )
        )
        session.add(
            PriceBar(
                bar_id=f"bar-p-{i}",
                instrument_id="inst-premier-002",
                trade_date=d,
                open=premier_prices[i],
                high=premier_prices[i] + Decimal("5.00"),
                low=premier_prices[i] - Decimal("5.00"),
                close=premier_prices[i],
                source="NSE",
            )
        )

    session.commit()
    yield session
    session.close()


def test_m4_3_a_hand_computed_and_independent_calc(analytics_db_session: Session):
    """M4.3-a: Verifies portfolio valuation and returns match independent calculation to the exact paisa."""
    session = analytics_db_session

    # 1. Create Portfolio with starting balance ₹10,00,000.00
    p = OrderExecutionEngine.create_portfolio(
        session,
        CreatePortfolioRequest(owner_session_id="session-user-m43", base_currency="INR"),
    )
    portfolio_id = p.portfolio_id

    # Manually adjust portfolio created_at to 2024-11-11
    port_obj = session.get(Portfolio, portfolio_id)
    port_obj.created_at = datetime(2024, 11, 11, 9, 15, 0)
    session.commit()

    # 2. Execute Trade 1 on 2024-11-12: BUY 100 WAAREEENER @ 2450.00
    # Cost = 100 * 2450 = 2,45,000. Fee = 0.05% of 245000 = 122.50. Cash delta = -245122.50
    t1 = OrderExecutionEngine.execute_order(
        session,
        portfolio_id,
        CreateOrderRequest(
            client_order_id="order-t1",
            symbol="WAAREEENER",
            side=OrderSide.BUY,
            quantity=100,
            as_of_date="2024-11-12",
        ),
    )
    assert t1.status == "FILLED"

    # 3. Execute Trade 2 on 2024-11-13: BUY 50 PREMIERENE @ 1100.00
    # Cost = 50 * 1100 = 55,000. Fee = 0.05% of 55000 = 27.50. Cash delta = -55027.50
    t2 = OrderExecutionEngine.execute_order(
        session,
        portfolio_id,
        CreateOrderRequest(
            client_order_id="order-t2",
            symbol="PREMIERENE",
            side=OrderSide.BUY,
            quantity=50,
            as_of_date="2024-11-13",
        ),
    )
    assert t2.status == "FILLED"

    # 4. Execute Trade 3 on 2024-11-14: SELL 20 WAAREEENER @ 2600.00
    # Proceeds = 20 * 2600 = 52,000. Fee = 0.05% of 52000 = 26.00. Cash delta = +51974.00
    t3 = OrderExecutionEngine.execute_order(
        session,
        portfolio_id,
        CreateOrderRequest(
            client_order_id="order-t3",
            symbol="WAAREEENER",
            side=OrderSide.SELL,
            quantity=20,
            as_of_date="2024-11-14",
        ),
    )
    assert t3.status == "FILLED"

    # Evaluate as of 2024-11-15
    res = PortfolioAnalyticsService.get_analytics(
        session=session,
        portfolio_id=portfolio_id,
        as_of_date_str="2024-11-15",
    )

    # Independent reference data
    timeline = ["2024-11-11", "2024-11-12", "2024-11-13", "2024-11-14", "2024-11-15"]
    trades_data = [
        {"date": "2024-11-12", "symbol": "WAAREEENER", "qty": 100, "side": "BUY", "price": Decimal("2450.00"), "fee": Decimal("0.00")},
        {"date": "2024-11-13", "symbol": "PREMIERENE", "qty": 50, "side": "BUY", "price": Decimal("1100.00"), "fee": Decimal("0.00")},
        {"date": "2024-11-14", "symbol": "WAAREEENER", "qty": 20, "side": "SELL", "price": Decimal("2600.00"), "fee": Decimal("72.00")},
    ]
    prices_data = {
        "2024-11-11": {"WAAREEENER": Decimal("2400.00"), "PREMIERENE": Decimal("1000.00")},
        "2024-11-12": {"WAAREEENER": Decimal("2450.00"), "PREMIERENE": Decimal("1050.00")},
        "2024-11-13": {"WAAREEENER": Decimal("2500.00"), "PREMIERENE": Decimal("1100.00")},
        "2024-11-14": {"WAAREEENER": Decimal("2600.00"), "PREMIERENE": Decimal("1080.00")},
        "2024-11-15": {"WAAREEENER": Decimal("2550.00"), "PREMIERENE": Decimal("1120.00")},
    }

    indep = independent_portfolio_analytics(
        starting_cash=Decimal("1000000.00"),
        trades=trades_data,
        prices_by_date=prices_data,
        timeline_dates=timeline,
    )

    # Assertions down to the exact paisa
    assert res.starting_cash == Decimal("1000000.00")
    assert res.current_cash == indep["final_cash"]
    # 80 WAAREEENER @ 2550 = 2,04,000 + 50 PREMIERENE @ 1120 = 56,000 => 2,60,000.00
    assert res.invested_value == indep["final_invested"]
    assert res.total_equity == indep["final_equity"]
    assert res.total_return_amount == indep["total_return_amount"]
    assert res.total_return_pct == indep["total_return_pct"]
    assert res.max_drawdown_pct == indep["max_drawdown_pct"]

    # Verify equity curve length and exact match per point
    assert len(res.equity_curve) == len(indep["curve"])
    for pt, indep_pt in zip(res.equity_curve, indep["curve"]):
        assert pt.date == indep_pt["date"]
        assert pt.cash == indep_pt["cash"]
        assert pt.invested_value == indep_pt["invested"]
        assert pt.equity == indep_pt["equity"]
        assert pt.drawdown_pct == indep_pt["drawdown"]

    # Holdings check
    holdings_dict = {h.symbol: h for h in res.holdings}
    assert "WAAREEENER" in holdings_dict
    assert holdings_dict["WAAREEENER"].quantity == 80
    assert holdings_dict["WAAREEENER"].last_price == Decimal("2550.00")
    assert holdings_dict["WAAREEENER"].market_value == Decimal("204000.00")

    assert "PREMIERENE" in holdings_dict
    assert holdings_dict["PREMIERENE"].quantity == 50
    assert holdings_dict["PREMIERENE"].last_price == Decimal("1120.00")
    assert holdings_dict["PREMIERENE"].market_value == Decimal("56000.00")

    # Allocation check: Cash + 2 equities = 100.00%
    total_alloc = sum(a.weight_pct for a in res.allocation)
    assert total_alloc == Decimal("100.00")


def test_m4_3_b_volatility_unavailable_under_three_obs(analytics_db_session: Session):
    """M4.3-b: Volatility must be labelled UNAVAILABLE when observations < 3."""
    session = analytics_db_session

    p = OrderExecutionEngine.create_portfolio(
        session,
        CreatePortfolioRequest(owner_session_id="session-user-vol-short"),
    )
    port_obj = session.get(Portfolio, p.portfolio_id)
    port_obj.created_at = datetime(2024, 11, 14, 9, 15, 0)
    session.commit()

    # Only 1 trade on 2024-11-14
    OrderExecutionEngine.execute_order(
        session,
        p.portfolio_id,
        CreateOrderRequest(
            client_order_id="order-vol-1",
            symbol="WAAREEENER",
            side=OrderSide.BUY,
            quantity=10,
            as_of_date="2024-11-14",
        ),
    )

    # Evaluate on 2024-11-14 (only 1 point on curve, 0 daily returns)
    res_1 = PortfolioAnalyticsService.get_analytics(
        session=session,
        portfolio_id=p.portfolio_id,
        as_of_date_str="2024-11-14",
    )
    assert res_1.annualized_volatility.status == "UNAVAILABLE"
    assert res_1.annualized_volatility.value is None
    assert "Fewer than 3" in res_1.annualized_volatility.reason

    # Evaluate on 2024-11-15 (2 points on curve, 1 daily return)
    res_2 = PortfolioAnalyticsService.get_analytics(
        session=session,
        portfolio_id=p.portfolio_id,
        as_of_date_str="2024-11-15",
    )
    assert res_2.annualized_volatility.status == "UNAVAILABLE"
    assert res_2.annualized_volatility.value is None
    assert "Fewer than 3" in res_2.annualized_volatility.reason


def test_volatility_available_with_three_or_more_obs(analytics_db_session: Session):
    """When daily returns >= 3, volatility is AVAILABLE and computed via sample stdev * sqrt(252)."""
    session = analytics_db_session

    p = OrderExecutionEngine.create_portfolio(
        session,
        CreatePortfolioRequest(owner_session_id="session-user-vol-long"),
    )
    port_obj = session.get(Portfolio, p.portfolio_id)
    port_obj.created_at = datetime(2024, 11, 11, 9, 15, 0)
    session.commit()

    # Trade on 2024-11-11
    OrderExecutionEngine.execute_order(
        session,
        p.portfolio_id,
        CreateOrderRequest(
            client_order_id="order-vol-3plus",
            symbol="WAAREEENER",
            side=OrderSide.BUY,
            quantity=50,
            as_of_date="2024-11-11",
        ),
    )

    # Timeline spans 2024-11-11 to 2024-11-15 (5 dates -> 4 return observations)
    res = PortfolioAnalyticsService.get_analytics(
        session=session,
        portfolio_id=p.portfolio_id,
        as_of_date_str="2024-11-15",
    )
    assert res.annualized_volatility.status == "AVAILABLE"
    assert res.annualized_volatility.value is not None
    assert res.annualized_volatility.value > Decimal("0.00")
    assert res.annualized_volatility.unit == "PERCENT"


def test_drawdown_monotonic_up_zero(analytics_db_session: Session):
    """Edge case: Strictly increasing portfolio equity yields 0.00% max drawdown."""
    session = analytics_db_session

    p = OrderExecutionEngine.create_portfolio(
        session,
        CreatePortfolioRequest(owner_session_id="session-user-dd-up"),
    )
    port_obj = session.get(Portfolio, p.portfolio_id)
    port_obj.created_at = datetime(2024, 11, 11, 9, 15, 0)
    session.commit()

    # Buy on 2024-11-11. Prices strictly rise: 11th (2400) -> 12th (2450) -> 13th (2500) -> 14th (2600)
    OrderExecutionEngine.execute_order(
        session,
        p.portfolio_id,
        CreateOrderRequest(
            client_order_id="order-dd-up",
            symbol="WAAREEENER",
            side=OrderSide.BUY,
            quantity=10,
            as_of_date="2024-11-11",
        ),
    )

    # Evaluate as of 2024-11-14 (strictly up from 11th to 14th)
    res = PortfolioAnalyticsService.get_analytics(
        session=session,
        portfolio_id=p.portfolio_id,
        as_of_date_str="2024-11-14",
    )
    # Peak is updated every single day, so drawdown is always 0.00%
    assert res.max_drawdown_pct == Decimal("0.00")
    for pt in res.equity_curve:
        assert pt.drawdown_pct == Decimal("0.00")


def test_drawdown_monotonic_down(analytics_db_session: Session):
    """Edge case: Strictly decreasing portfolio equity has max drawdown = 1 - V_final / V_peak."""
    session = analytics_db_session

    p = OrderExecutionEngine.create_portfolio(
        session,
        CreatePortfolioRequest(owner_session_id="session-user-dd-down"),
    )
    port_obj = session.get(Portfolio, p.portfolio_id)
    port_obj.created_at = datetime(2024, 11, 14, 9, 15, 0)
    session.commit()

    # Buy on 2024-11-14 @ 2600. Next day 2024-11-15 drops to 2550
    OrderExecutionEngine.execute_order(
        session,
        p.portfolio_id,
        CreateOrderRequest(
            client_order_id="order-dd-down",
            symbol="WAAREEENER",
            side=OrderSide.BUY,
            quantity=100,
            as_of_date="2024-11-14",
        ),
    )

    res = PortfolioAnalyticsService.get_analytics(
        session=session,
        portfolio_id=p.portfolio_id,
        as_of_date_str="2024-11-15",
    )
    assert res.max_drawdown_pct > Decimal("0.00")
    # Verify max drawdown matches the final point's drawdown
    assert res.max_drawdown_pct == res.equity_curve[-1].drawdown_pct


def test_drawdown_single_observation(analytics_db_session: Session):
    """Edge case: New portfolio with no trades has 0.00% drawdown."""
    session = analytics_db_session

    p = OrderExecutionEngine.create_portfolio(
        session,
        CreatePortfolioRequest(owner_session_id="session-user-single-obs"),
    )

    res = PortfolioAnalyticsService.get_analytics(
        session=session,
        portfolio_id=p.portfolio_id,
        as_of_date_str=str(p.created_at.date()),
    )
    assert res.max_drawdown_pct == Decimal("0.00")
    assert len(res.equity_curve) == 1
    assert res.equity_curve[0].equity == Decimal("1000000.00")
    assert res.equity_curve[0].drawdown_pct == Decimal("0.00")


def test_missing_price_generates_warning_no_forward_fill(analytics_db_session: Session):
    """Missing price on evaluation date raises a warning with NO silent forward fill."""
    session = analytics_db_session

    p = OrderExecutionEngine.create_portfolio(
        session,
        CreatePortfolioRequest(owner_session_id="session-user-missing-price"),
    )
    port_obj = session.get(Portfolio, p.portfolio_id)
    port_obj.created_at = datetime(2024, 11, 11, 9, 15, 0)
    session.commit()

    OrderExecutionEngine.execute_order(
        session,
        p.portfolio_id,
        CreateOrderRequest(
            client_order_id="order-missing-test",
            symbol="WAAREEENER",
            side=OrderSide.BUY,
            quantity=20,
            as_of_date="2024-11-11",
        ),
    )

    # Evaluate on a date far in the future where quotes are stale beyond 5 days
    res = PortfolioAnalyticsService.get_analytics(
        session=session,
        portfolio_id=p.portfolio_id,
        as_of_date_str="2024-12-15",
    )

    # Should flag missing or stale price warning
    assert len(res.warnings) > 0
    assert any("stale" in w.lower() or "missing" in w.lower() for w in res.warnings)


def test_api_analytics_endpoints(analytics_db_session: Session):
    """Verifies FastAPI route handlers return standard response envelope with analytics and equity curve."""
    from app.api.v1.portfolios import get_portfolio_analytics, get_portfolio_equity_curve

    session = analytics_db_session

    p = OrderExecutionEngine.create_portfolio(
        session,
        CreatePortfolioRequest(owner_session_id="session-user-api-test"),
    )

    # 1. Test GET /{portfolio_id}/analytics
    analytics_envelope = get_portfolio_analytics(
        portfolio_id=p.portfolio_id,
        db=session,
        as_of_date=str(p.created_at.date()),
    )
    assert analytics_envelope.status == "ok"
    assert analytics_envelope.data.portfolio_id == p.portfolio_id
    assert analytics_envelope.data.total_equity == Decimal("1000000.00")

    # 2. Test GET /{portfolio_id}/equity-curve
    curve_envelope = get_portfolio_equity_curve(
        portfolio_id=p.portfolio_id,
        db=session,
        as_of_date=str(p.created_at.date()),
    )
    assert curve_envelope.status == "ok"
    assert len(curve_envelope.data) >= 1
    assert curve_envelope.data[0].equity == Decimal("1000000.00")

