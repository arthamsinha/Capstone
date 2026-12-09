"""Virtual Portfolio Simulation - Order Execution Engine (Module 4.2).

Core execution engine fulfilling all deterministic ledger requirements:
- Executes orders inside ONE SQL transaction with row locking (SELECT ... FOR UPDATE).
- Enforces non-negative cash (BUY: cash' = cash - q*p - fee >= 0).
- Prohibits short selling (SELL: q <= held quantity).
- Weighted-average cost update:
  - BUY: new_total_cost = old_total_cost + q*p + fee; avg_cost = total_cost / shares.
  - SELL: removes proportional cost (total_cost * q / held_q).
- Appends immutable LedgerEntry records for every filled trade.
- Idempotent: client_order_id replay returns original outcome without double-filling.
- Concurrency-safe: serialized row locking protects against cash/share overdraw.
- Exact Decimal precision with paisa quantization (ROUND_HALF_UP).
"""

import math
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.instruments import Instrument
from app.models.market import PriceBar
from app.models.portfolio import (
    Holding,
    LedgerEntry,
    Order,
    OrderDecisionSnapshot,
    OrderSide,
    OrderStatus,
    Portfolio,
    PortfolioMode,
    SessionDebrief,
)
from app.schemas.portfolio import (
    CreateOrderRequest,
    CreatePortfolioRequest,
    DecisionSnapshotResponse,
    HoldingResponse,
    OrderFillResponse,
    OrderItemResponse,
    OrderPreviewRequest,
    OrderPreviewResponse,
    PortfolioResponse,
)
from app.services.m4_portfolio.quote_service import DatedQuoteService

# Strict 2-decimal paisa quantization constant
PAISA = Decimal("0.01")


class OrderExecutionEngine:
    """Deterministic, row-locked order execution engine for simulated portfolios."""

    @classmethod
    def create_portfolio(
        cls, session: Session, req: CreatePortfolioRequest, owner_user_id: str | None = None
    ) -> PortfolioResponse:
        """Initializes a new virtual portfolio with specified or default virtual balance."""
        # owner_session_id is a legacy column (browser sessions before accounts); ownership is
        # owner_user_id only. New rows get a fixed marker, never a client-supplied value.
        owner_id = "account" if owner_user_id else f"unowned-{uuid4().hex[:12]}"
        starting_cash = (
            req.starting_cash.quantize(PAISA, ROUND_HALF_UP)
            if req.starting_cash is not None
            else Decimal("1000000.00")
        )

        portfolio = Portfolio(
            owner_session_id=owner_id,
            owner_user_id=owner_user_id,
            base_currency=req.base_currency or "INR",
            starting_cash=starting_cash,
            cash=starting_cash,
            mode=req.mode or PortfolioMode.LIVE_PRACTICE,
            scenario_id=req.scenario_id,
        )
        session.add(portfolio)
        session.commit()
        session.refresh(portfolio)

        return PortfolioResponse(
            portfolio_id=portfolio.portfolio_id,
            base_currency=portfolio.base_currency,
            starting_cash=portfolio.starting_cash,
            cash=portfolio.cash,
            created_at=portfolio.created_at,
            version=portfolio.version,
            holdings=[],
        )

    @classmethod
    def get_portfolio(cls, session: Session, portfolio_id: str) -> PortfolioResponse | None:
        """Retrieves a portfolio along with its active holdings."""
        portfolio = session.scalar(
            select(Portfolio).where(Portfolio.portfolio_id == portfolio_id)
        )
        if not portfolio:
            return None

        holdings_rows = session.scalars(
            select(Holding)
            .where(Holding.portfolio_id == portfolio_id, Holding.quantity > 0)
            .order_by(Holding.symbol)
        ).all()

        holdings_resp = [
            HoldingResponse(
                symbol=h.symbol,
                quantity=h.quantity,
                total_cost=h.total_cost,
                avg_cost=h.avg_cost,
            )
            for h in holdings_rows
        ]

        return PortfolioResponse(
            portfolio_id=portfolio.portfolio_id,
            base_currency=portfolio.base_currency,
            starting_cash=portfolio.starting_cash,
            cash=portfolio.cash,
            created_at=portfolio.created_at,
            version=portfolio.version,
            holdings=holdings_resp,
        )

    @staticmethod
    def _build_preview_metrics(
        session: Session, symbol: str, as_of_date_str: str, is_replay: bool
    ) -> dict:
        """Collects point-in-time visible metrics without lookahead leakage."""
        clean_symbol = symbol.strip().upper()
        metrics: dict = {
            "as_of_date": as_of_date_str,
            "is_replay": is_replay,
        }

        inst = session.scalar(
            select(Instrument).where(func.upper(Instrument.symbol) == clean_symbol)
        )
        if not inst:
            return metrics

        try:
            target_date = datetime.strptime(as_of_date_str, "%Y-%m-%d").date()
        except ValueError:
            return metrics

        # Query price bars up to target_date (no future data)
        bars = session.scalars(
            select(PriceBar)
            .where(
                PriceBar.instrument_id == inst.instrument_id,
                PriceBar.trade_date <= target_date,
            )
            .order_by(PriceBar.trade_date.desc())
            .limit(260)
        ).all()

        if not bars:
            return metrics

        latest_close = float(bars[0].close)
        metrics["latest_close"] = latest_close

        closes = [float(b.close) for b in bars]
        metrics["high_52w"] = max(closes)
        metrics["low_52w"] = min(closes)

        if len(bars) >= 21:
            metrics["return_1m_pct"] = round(
                ((latest_close - float(bars[20].close)) / float(bars[20].close)) * 100, 2
            )
        if len(bars) >= 63:
            metrics["return_3m_pct"] = round(
                ((latest_close - float(bars[62].close)) / float(bars[62].close)) * 100, 2
            )
        if len(bars) >= 126:
            metrics["return_6m_pct"] = round(
                ((latest_close - float(bars[125].close)) / float(bars[125].close)) * 100, 2
            )
        if len(bars) >= 250:
            metrics["return_1y_pct"] = round(
                ((latest_close - float(bars[249].close)) / float(bars[249].close)) * 100, 2
            )

        if len(bars) >= 20:
            daily_rets = []
            for i in range(len(bars) - 1):
                c_curr = float(bars[i].close)
                c_prev = float(bars[i + 1].close)
                if c_prev > 0:
                    daily_rets.append((c_curr - c_prev) / c_prev)
            if daily_rets:
                mean_r = sum(daily_rets) / len(daily_rets)
                var_r = (
                    sum((r - mean_r) ** 2 for r in daily_rets) / (len(daily_rets) - 1)
                    if len(daily_rets) > 1
                    else 0
                )
                vol_ann = math.sqrt(var_r) * math.sqrt(252) * 100
                metrics["volatility_annualized_pct"] = round(vol_ann, 2)

        if is_replay:
            metrics["fundamentals_note"] = (
                "Company financials are not available in replay because free sources only provide today's figures."
            )
        else:
            metrics["fundamentals_available"] = True

        return metrics

    @classmethod
    def execute_order(
        cls, session: Session, portfolio_id: str, req: CreateOrderRequest
    ) -> OrderFillResponse:
        """Executes a virtual trade deterministically inside one row-locked SQL transaction."""
        clean_symbol = req.symbol.strip().upper()
        clean_client_id = req.client_order_id.strip()

        # 1. Acquire row lock on Portfolio to serialize concurrent mutations
        portfolio = session.scalar(
            select(Portfolio)
            .where(Portfolio.portfolio_id == portfolio_id)
            .with_for_update()
        )
        if not portfolio:
            raise ValueError(f"Portfolio '{portfolio_id}' not found")

        # 2. Idempotency Check: if client_order_id was already evaluated, return stored result
        existing_order = session.scalar(
            select(Order).where(
                Order.portfolio_id == portfolio_id,
                Order.client_order_id == clean_client_id,
            )
        )
        if existing_order:
            holding_record = session.scalar(
                select(Holding).where(
                    Holding.portfolio_id == portfolio_id,
                    Holding.symbol == existing_order.symbol,
                )
            )
            holding_resp = (
                HoldingResponse(
                    symbol=holding_record.symbol,
                    quantity=holding_record.quantity,
                    total_cost=holding_record.total_cost,
                    avg_cost=holding_record.avg_cost,
                )
                if holding_record
                else None
            )

            # Retrieve execution price from ledger_entry if filled
            exec_price = None
            if existing_order.status == OrderStatus.FILLED and existing_order.ledger_entry:
                exec_price = existing_order.ledger_entry.price

            # Retrieve decision snapshot if present
            snapshot_resp = None
            if existing_order.decision_snapshot:
                snap = existing_order.decision_snapshot
                snapshot_resp = DecisionSnapshotResponse(
                    snapshot_id=snap.snapshot_id,
                    order_id=snap.order_id,
                    portfolio_id=snap.portfolio_id,
                    symbol=existing_order.symbol,
                    side=existing_order.side,
                    quantity=existing_order.quantity,
                    reasons=snap.reasons or [],
                    planned_holding_period=snap.planned_holding_period,
                    private_note=snap.private_note,
                    price_at_order=snap.price_at_order,
                    as_of_date=snap.as_of_date,
                    preview_metrics=snap.preview_metrics or {},
                    weight_before_pct=snap.weight_before_pct,
                    weight_after_pct=snap.weight_after_pct,
                    cash_before=snap.cash_before,
                    cash_after=snap.cash_after,
                    created_at=snap.created_at,
                )

            return OrderFillResponse(
                order_id=existing_order.order_id,
                portfolio_id=existing_order.portfolio_id,
                client_order_id=existing_order.client_order_id,
                symbol=existing_order.symbol,
                side=existing_order.side,
                quantity=existing_order.quantity,
                execution_price=exec_price,
                fee=existing_order.fee,
                status=existing_order.status,
                reject_reason=existing_order.reject_reason,
                quote_id=existing_order.quote_id,
                quote_date=existing_order.quote_date,
                cash_after=portfolio.cash,
                holding=holding_resp,
                decision_snapshot=snapshot_resp,
                warnings=["IDEMPOTENT_REPLAY: Duplicate client_order_id detected; returned original result"],
            )

        # 3. Whole share validation
        if req.quantity <= 0:
            order = Order(
                portfolio_id=portfolio_id,
                client_order_id=clean_client_id,
                symbol=clean_symbol,
                side=req.side,
                quantity=max(1, req.quantity),  # DB check requires quantity > 0
                quote_date=req.as_of_date,
                status=OrderStatus.REJECTED,
                reject_reason=f"INVALID_QUANTITY: Share quantity must be a positive integer, received {req.quantity}",
                fee=Decimal("0.00"),
            )
            # Rejection with invalid quantity does not modify ledger
            return OrderFillResponse(
                order_id=str(uuid4()),
                portfolio_id=portfolio_id,
                client_order_id=clean_client_id,
                symbol=clean_symbol,
                side=req.side,
                quantity=req.quantity,
                execution_price=None,
                fee=Decimal("0.00"),
                status=OrderStatus.REJECTED,
                reject_reason=f"INVALID_QUANTITY: Share quantity must be a positive integer, received {req.quantity}",
                cash_after=portfolio.cash,
                holding=None,
                warnings=[],
            )

        # 4. Price Quote Lookup
        quote_result = DatedQuoteService.get_dated_quote(
            session=session,
            symbol=clean_symbol,
            as_of_date_str=req.as_of_date,
        )

        if not quote_result.is_valid:
            # Missing or unacceptably stale quote -> Record REJECTED order for audit trail
            order = Order(
                portfolio_id=portfolio_id,
                client_order_id=clean_client_id,
                symbol=clean_symbol,
                side=req.side,
                quantity=req.quantity,
                quote_id=quote_result.quote_id,
                quote_date=req.as_of_date,
                status=OrderStatus.REJECTED,
                reject_reason=quote_result.error_reason,
                fee=Decimal("0.00"),
            )
            session.add(order)
            session.commit()
            session.refresh(order)

            return OrderFillResponse(
                order_id=order.order_id,
                portfolio_id=portfolio_id,
                client_order_id=order.client_order_id,
                symbol=order.symbol,
                side=order.side,
                quantity=order.quantity,
                execution_price=None,
                fee=Decimal("0.00"),
                status=OrderStatus.REJECTED,
                reject_reason=order.reject_reason,
                quote_id=order.quote_id,
                quote_date=order.quote_date,
                cash_after=portfolio.cash,
                holding=None,
                warnings=quote_result.warnings,
            )

        # Execution parameters
        execution_price = quote_result.price
        notional = (Decimal(str(req.quantity)) * execution_price).quantize(PAISA, ROUND_HALF_UP)

        settings = get_settings()
        fee_pct = Decimal(str(settings.SIMULATION_FEE_PCT))
        fee_flat = Decimal(str(settings.SIMULATION_FEE_FLAT))
        # Fee model: charged on SELL only (buys are free, like zero-brokerage delivery trades).
        if req.side == OrderSide.SELL:
            fee = ((notional * fee_pct) + fee_flat).quantize(PAISA, ROUND_HALF_UP)
        else:
            fee = Decimal("0.00")

        # 5. Branch on Order Side: BUY
        if req.side == OrderSide.BUY:
            gross_cost = notional
            cash_deduction = gross_cost + fee
            cash_after = portfolio.cash - cash_deduction

            # Check cash constraint
            if cash_after < Decimal("0.00"):
                order = Order(
                    portfolio_id=portfolio_id,
                    client_order_id=clean_client_id,
                    symbol=clean_symbol,
                    side=OrderSide.BUY,
                    quantity=req.quantity,
                    quote_id=quote_result.quote_id,
                    quote_date=quote_result.quote_date or req.as_of_date,
                    status=OrderStatus.REJECTED,
                    reject_reason=(
                        f"INSUFFICIENT_CASH: Total required INR {cash_deduction} "
                        f"(notional: {gross_cost} + fee: {fee}) exceeds available cash INR {portfolio.cash}"
                    ),
                    fee=Decimal("0.00"),
                )
                session.add(order)
                session.commit()
                session.refresh(order)

                return OrderFillResponse(
                    order_id=order.order_id,
                    portfolio_id=portfolio_id,
                    client_order_id=order.client_order_id,
                    symbol=order.symbol,
                    side=OrderSide.BUY,
                    quantity=order.quantity,
                    execution_price=execution_price,
                    fee=Decimal("0.00"),
                    status=OrderStatus.REJECTED,
                    reject_reason=order.reject_reason,
                    quote_id=order.quote_id,
                    quote_date=order.quote_date,
                    cash_after=portfolio.cash,
                    holding=None,
                    warnings=quote_result.warnings,
                )

            # Decision Snapshot Weights Calculation (Before)
            cash_before = portfolio.cash
            holdings_all = session.scalars(
                select(Holding).where(Holding.portfolio_id == portfolio_id, Holding.quantity > 0)
            ).all()
            total_inv_before = Decimal("0.00")
            sym_qty_before = 0
            for h in holdings_all:
                if h.symbol == clean_symbol:
                    sym_qty_before = h.quantity
                total_inv_before += Decimal(str(h.quantity)) * execution_price
            total_eq_before = cash_before + total_inv_before
            weight_before_pct = (
                (
                    (Decimal(str(sym_qty_before)) * execution_price)
                    / total_eq_before
                    * Decimal("100")
                ).quantize(Decimal("0.01"), ROUND_HALF_UP)
                if total_eq_before > Decimal("0.00")
                else Decimal("0.00")
            )

            # Cash is sufficient: Apply state changes atomically
            portfolio.cash = cash_after
            portfolio.version += 1

            # Update or create holding
            holding = session.scalar(
                select(Holding)
                .where(Holding.portfolio_id == portfolio_id, Holding.symbol == clean_symbol)
                .with_for_update()
            )
            if not holding:
                holding = Holding(
                    portfolio_id=portfolio_id,
                    symbol=clean_symbol,
                    quantity=req.quantity,
                    total_cost=(gross_cost + fee),
                )
                session.add(holding)
            else:
                holding.quantity += req.quantity
                holding.total_cost = (holding.total_cost + gross_cost + fee).quantize(PAISA, ROUND_HALF_UP)

            # Record Order
            order = Order(
                portfolio_id=portfolio_id,
                client_order_id=clean_client_id,
                symbol=clean_symbol,
                side=OrderSide.BUY,
                quantity=req.quantity,
                quote_id=quote_result.quote_id,
                quote_date=quote_result.quote_date or req.as_of_date,
                status=OrderStatus.FILLED,
                reject_reason=None,
                fee=fee,
            )
            session.add(order)
            session.flush()

            # Record immutable LedgerEntry
            ledger_entry = LedgerEntry(
                portfolio_id=portfolio_id,
                order_id=order.order_id,
                cash_delta=-cash_deduction,
                qty_delta=req.quantity,
                price=execution_price,
                fee=fee,
            )
            session.add(ledger_entry)

            # Weight after trade
            sym_qty_after = sym_qty_before + req.quantity
            total_inv_after = total_inv_before + (Decimal(str(req.quantity)) * execution_price)
            total_eq_after = portfolio.cash + total_inv_after
            weight_after_pct = (
                (
                    (Decimal(str(sym_qty_after)) * execution_price)
                    / total_eq_after
                    * Decimal("100")
                ).quantize(Decimal("0.01"), ROUND_HALF_UP)
                if total_eq_after > Decimal("0.00")
                else Decimal("0.00")
            )

            # Record immutable OrderDecisionSnapshot
            is_replay = (
                portfolio.mode == "REPLAY"
                or (hasattr(portfolio.mode, "value") and portfolio.mode.value == "REPLAY")
                or portfolio.mode == PortfolioMode.REPLAY
            )
            preview_metrics = cls._build_preview_metrics(
                session, clean_symbol, quote_result.quote_date or req.as_of_date, is_replay
            )
            snapshot = OrderDecisionSnapshot(
                order_id=order.order_id,
                portfolio_id=portfolio_id,
                reasons=req.reasons or [],
                planned_holding_period=req.planned_holding_period,
                private_note=req.private_note,
                price_at_order=execution_price,
                as_of_date=quote_result.quote_date or req.as_of_date,
                preview_metrics=preview_metrics,
                weight_before_pct=weight_before_pct,
                weight_after_pct=weight_after_pct,
                cash_before=cash_before,
                cash_after=portfolio.cash,
            )
            session.add(snapshot)
            session.commit()
            session.refresh(order)
            session.refresh(holding)
            session.refresh(snapshot)

            return OrderFillResponse(
                order_id=order.order_id,
                portfolio_id=portfolio_id,
                client_order_id=order.client_order_id,
                symbol=order.symbol,
                side=OrderSide.BUY,
                quantity=order.quantity,
                execution_price=execution_price,
                fee=fee,
                status=OrderStatus.FILLED,
                reject_reason=None,
                quote_id=order.quote_id,
                quote_date=order.quote_date,
                cash_after=portfolio.cash,
                holding=HoldingResponse(
                    symbol=holding.symbol,
                    quantity=holding.quantity,
                    total_cost=holding.total_cost,
                    avg_cost=holding.avg_cost,
                ),
                decision_snapshot=DecisionSnapshotResponse(
                    snapshot_id=snapshot.snapshot_id,
                    order_id=snapshot.order_id,
                    portfolio_id=snapshot.portfolio_id,
                    symbol=order.symbol,
                    side=order.side,
                    quantity=order.quantity,
                    reasons=snapshot.reasons,
                    planned_holding_period=snapshot.planned_holding_period,
                    private_note=snapshot.private_note,
                    price_at_order=snapshot.price_at_order,
                    as_of_date=snapshot.as_of_date,
                    preview_metrics=snapshot.preview_metrics,
                    weight_before_pct=snapshot.weight_before_pct,
                    weight_after_pct=snapshot.weight_after_pct,
                    cash_before=snapshot.cash_before,
                    cash_after=snapshot.cash_after,
                    created_at=snapshot.created_at,
                ),
                warnings=quote_result.warnings,
            )

        # 6. Branch on Order Side: SELL
        elif req.side == OrderSide.SELL:
            holding = session.scalar(
                select(Holding)
                .where(Holding.portfolio_id == portfolio_id, Holding.symbol == clean_symbol)
                .with_for_update()
            )
            held_quantity = holding.quantity if holding else 0

            # Check short-selling constraint
            if held_quantity < req.quantity:
                order = Order(
                    portfolio_id=portfolio_id,
                    client_order_id=clean_client_id,
                    symbol=clean_symbol,
                    side=OrderSide.SELL,
                    quantity=req.quantity,
                    quote_id=quote_result.quote_id,
                    quote_date=quote_result.quote_date or req.as_of_date,
                    status=OrderStatus.REJECTED,
                    reject_reason=(
                        f"INSUFFICIENT_HOLDINGS: Attempted to sell {req.quantity} shares of {clean_symbol}, "
                        f"but currently held balance is {held_quantity}"
                    ),
                    fee=Decimal("0.00"),
                )
                session.add(order)
                session.commit()
                session.refresh(order)

                return OrderFillResponse(
                    order_id=order.order_id,
                    portfolio_id=portfolio_id,
                    client_order_id=order.client_order_id,
                    symbol=order.symbol,
                    side=OrderSide.SELL,
                    quantity=order.quantity,
                    execution_price=execution_price,
                    fee=Decimal("0.00"),
                    status=OrderStatus.REJECTED,
                    reject_reason=order.reject_reason,
                    quote_id=order.quote_id,
                    quote_date=order.quote_date,
                    cash_after=portfolio.cash,
                    holding=(
                        HoldingResponse(
                            symbol=holding.symbol,
                            quantity=holding.quantity,
                            total_cost=holding.total_cost,
                            avg_cost=holding.avg_cost,
                        )
                        if holding
                        else None
                    ),
                    warnings=quote_result.warnings,
                )

            # Decision Snapshot Weights Calculation (Before)
            cash_before = portfolio.cash
            holdings_all = session.scalars(
                select(Holding).where(Holding.portfolio_id == portfolio_id, Holding.quantity > 0)
            ).all()
            total_inv_before = Decimal("0.00")
            for h in holdings_all:
                total_inv_before += Decimal(str(h.quantity)) * execution_price
            total_eq_before = cash_before + total_inv_before
            sym_qty_before = held_quantity
            weight_before_pct = (
                (
                    (Decimal(str(sym_qty_before)) * execution_price)
                    / total_eq_before
                    * Decimal("100")
                ).quantize(Decimal("0.01"), ROUND_HALF_UP)
                if total_eq_before > Decimal("0.00")
                else Decimal("0.00")
            )

            # Holdings are sufficient: Apply state changes atomically
            gross_proceeds = notional
            net_proceeds = gross_proceeds - fee
            portfolio.cash = (portfolio.cash + net_proceeds).quantize(PAISA, ROUND_HALF_UP)
            portfolio.version += 1

            # Proportional cost removal: (total_cost * q / held_q)
            proportional_cost = (
                holding.total_cost * Decimal(str(req.quantity)) / Decimal(str(held_quantity))
            ).quantize(PAISA, ROUND_HALF_UP)

            holding.quantity -= req.quantity
            if holding.quantity == 0:
                holding.total_cost = Decimal("0.00")
            else:
                holding.total_cost = max(Decimal("0.00"), holding.total_cost - proportional_cost)

            # Record Order
            order = Order(
                portfolio_id=portfolio_id,
                client_order_id=clean_client_id,
                symbol=clean_symbol,
                side=OrderSide.SELL,
                quantity=req.quantity,
                quote_id=quote_result.quote_id,
                quote_date=quote_result.quote_date or req.as_of_date,
                status=OrderStatus.FILLED,
                reject_reason=None,
                fee=fee,
            )
            session.add(order)
            session.flush()

            # Record immutable LedgerEntry
            ledger_entry = LedgerEntry(
                portfolio_id=portfolio_id,
                order_id=order.order_id,
                cash_delta=net_proceeds,
                qty_delta=-req.quantity,
                price=execution_price,
                fee=fee,
            )
            session.add(ledger_entry)

            # Weight after trade
            sym_qty_after = max(0, sym_qty_before - req.quantity)
            total_inv_after = max(
                Decimal("0.00"),
                total_inv_before - (Decimal(str(req.quantity)) * execution_price),
            )
            total_eq_after = portfolio.cash + total_inv_after
            weight_after_pct = (
                (
                    (Decimal(str(sym_qty_after)) * execution_price)
                    / total_eq_after
                    * Decimal("100")
                ).quantize(Decimal("0.01"), ROUND_HALF_UP)
                if total_eq_after > Decimal("0.00")
                else Decimal("0.00")
            )

            # Record immutable OrderDecisionSnapshot
            is_replay = (
                portfolio.mode == "REPLAY"
                or (hasattr(portfolio.mode, "value") and portfolio.mode.value == "REPLAY")
                or portfolio.mode == PortfolioMode.REPLAY
            )
            preview_metrics = cls._build_preview_metrics(
                session, clean_symbol, quote_result.quote_date or req.as_of_date, is_replay
            )
            snapshot = OrderDecisionSnapshot(
                order_id=order.order_id,
                portfolio_id=portfolio_id,
                reasons=req.reasons or [],
                planned_holding_period=req.planned_holding_period,
                private_note=req.private_note,
                price_at_order=execution_price,
                as_of_date=quote_result.quote_date or req.as_of_date,
                preview_metrics=preview_metrics,
                weight_before_pct=weight_before_pct,
                weight_after_pct=weight_after_pct,
                cash_before=cash_before,
                cash_after=portfolio.cash,
            )
            session.add(snapshot)
            session.commit()
            session.refresh(order)
            session.refresh(holding)
            session.refresh(snapshot)

            return OrderFillResponse(
                order_id=order.order_id,
                portfolio_id=portfolio_id,
                client_order_id=order.client_order_id,
                symbol=order.symbol,
                side=OrderSide.SELL,
                quantity=order.quantity,
                execution_price=execution_price,
                fee=fee,
                status=OrderStatus.FILLED,
                reject_reason=None,
                quote_id=order.quote_id,
                quote_date=order.quote_date,
                cash_after=portfolio.cash,
                holding=HoldingResponse(
                    symbol=holding.symbol,
                    quantity=holding.quantity,
                    total_cost=holding.total_cost,
                    avg_cost=holding.avg_cost,
                ),
                decision_snapshot=DecisionSnapshotResponse(
                    snapshot_id=snapshot.snapshot_id,
                    order_id=snapshot.order_id,
                    portfolio_id=snapshot.portfolio_id,
                    symbol=order.symbol,
                    side=order.side,
                    quantity=order.quantity,
                    reasons=snapshot.reasons,
                    planned_holding_period=snapshot.planned_holding_period,
                    private_note=snapshot.private_note,
                    price_at_order=snapshot.price_at_order,
                    as_of_date=snapshot.as_of_date,
                    preview_metrics=snapshot.preview_metrics,
                    weight_before_pct=snapshot.weight_before_pct,
                    weight_after_pct=snapshot.weight_after_pct,
                    cash_before=snapshot.cash_before,
                    cash_after=snapshot.cash_after,
                    created_at=snapshot.created_at,
                ),
                warnings=quote_result.warnings,
            )

        raise ValueError(f"Unsupported order side: {req.side}")

    @classmethod
    def list_portfolios(
        cls, session: Session, owner_user_id: str
    ) -> list[PortfolioResponse]:
        """Lists the portfolios owned by one signed-in user."""
        stmt = (
            select(Portfolio)
            .where(Portfolio.owner_user_id == owner_user_id)
            .order_by(Portfolio.created_at.desc())
        )
        portfolios = session.scalars(stmt).all()
        result = []
        for p in portfolios:
            resp = cls.get_portfolio(session, p.portfolio_id)
            if resp:
                result.append(resp)
        return result

    @classmethod
    def delete_portfolio(cls, session: Session, portfolio_id: str) -> bool:
        """Deletes a portfolio and cascades deletion of orders, ledger, holdings, and debriefs."""
        port = session.scalar(select(Portfolio).where(Portfolio.portfolio_id == portfolio_id))
        if not port:
            return False

        session.info["allow_portfolio_deletion"] = True
        try:
            session.delete(port)
            session.commit()
            return True
        except Exception:
            session.rollback()
            raise
        finally:
            session.info.pop("allow_portfolio_deletion", None)

    @classmethod
    def list_orders(cls, session: Session, portfolio_id: str) -> list[OrderItemResponse]:
        """Retrieves chronological order audit history for a portfolio."""
        from sqlalchemy.orm import joinedload
        orders = session.scalars(
            select(Order)
            .options(joinedload(Order.ledger_entry))
            .where(Order.portfolio_id == portfolio_id)
            .order_by(Order.created_at.desc())
        ).all()
        return [
            OrderItemResponse(
                order_id=o.order_id,
                portfolio_id=o.portfolio_id,
                client_order_id=o.client_order_id,
                symbol=o.symbol,
                side=o.side,
                quantity=o.quantity,
                execution_price=(
                    o.ledger_entry.price
                    if o.ledger_entry and o.ledger_entry.price is not None
                    else None
                ),
                fee=o.fee,
                status=o.status,
                reject_reason=o.reject_reason,
                quote_id=o.quote_id,
                quote_date=o.quote_date,
                created_at=o.created_at,
            )
            for o in orders
        ]

    @classmethod
    def get_decision_snapshots(
        cls, session: Session, portfolio_id: str
    ) -> list[DecisionSnapshotResponse]:
        """Retrieves all decision snapshots for a portfolio ordered chronologically."""
        from sqlalchemy.orm import joinedload

        snapshots = session.scalars(
            select(OrderDecisionSnapshot)
            .join(Order, Order.order_id == OrderDecisionSnapshot.order_id)
            .options(joinedload(OrderDecisionSnapshot.order))
            .where(OrderDecisionSnapshot.portfolio_id == portfolio_id)
            .order_by(OrderDecisionSnapshot.created_at.desc())
        ).all()

        results = []
        for s in snapshots:
            results.append(
                DecisionSnapshotResponse(
                    snapshot_id=s.snapshot_id,
                    order_id=s.order_id,
                    portfolio_id=s.portfolio_id,
                    symbol=s.order.symbol,
                    side=s.order.side,
                    quantity=s.order.quantity,
                    reasons=s.reasons or [],
                    planned_holding_period=s.planned_holding_period,
                    private_note=s.private_note,
                    price_at_order=s.price_at_order,
                    as_of_date=s.as_of_date,
                    preview_metrics=s.preview_metrics or {},
                    weight_before_pct=s.weight_before_pct,
                    weight_after_pct=s.weight_after_pct,
                    cash_before=s.cash_before,
                    cash_after=s.cash_after,
                    created_at=s.created_at,
                )
            )
        return results

    @classmethod
    def preview_order(
        cls,
        session: Session,
        portfolio_id: str,
        req: OrderPreviewRequest,
    ) -> OrderPreviewResponse:
        """Pre-execution dry-run calculating projected cash, fees, and rejection checks."""
        portfolio = session.scalar(select(Portfolio).where(Portfolio.portfolio_id == portfolio_id))
        if not portfolio:
            raise ValueError(f"Portfolio '{portfolio_id}' not found")

        clean_symbol = req.symbol.strip().upper()
        settings = get_settings()
        fee_pct = Decimal(str(getattr(settings, "SIMULATION_FEE_PCT", 0.001)))
        fee_flat = Decimal(str(getattr(settings, "SIMULATION_FEE_FLAT", 20.0)))

        holding = session.scalar(
            select(Holding).where(Holding.portfolio_id == portfolio_id, Holding.symbol == clean_symbol)
        )
        held_qty = holding.quantity if holding else 0

        # Quote lookup
        quote_res = DatedQuoteService.get_dated_quote(session, clean_symbol, req.as_of_date)

        if not quote_res.is_valid or quote_res.price is None:
            return OrderPreviewResponse(
                symbol=clean_symbol,
                side=req.side,
                quantity=req.quantity,
                as_of_date=req.as_of_date,
                price=None,
                quote_id=None,
                quote_date=None,
                source="NSE closing price bars via DatedQuoteService",
                fee=Decimal("0.00"),
                gross_amount=Decimal("0.00"),
                net_amount=Decimal("0.00"),
                cash_before=portfolio.cash,
                cash_after=portfolio.cash,
                holding_qty_before=held_qty,
                holding_qty_after=held_qty,
                is_executable=False,
                reject_reason=quote_res.error_reason or "MISSING_QUOTE",
                is_stale=quote_res.is_stale,
                warnings=quote_res.warnings,
            )

        p = quote_res.price
        gross = (Decimal(str(req.quantity)) * p).quantize(PAISA, ROUND_HALF_UP)
        brokerage = (gross * fee_pct).quantize(PAISA, ROUND_HALF_UP)
        # Fee model: charged on SELL only.
        fee = (brokerage + fee_flat).quantize(PAISA, ROUND_HALF_UP) if req.side == OrderSide.SELL else Decimal("0.00")

        if req.side == OrderSide.BUY:
            net = gross + fee
            cash_after = portfolio.cash - net
            qty_after = held_qty + req.quantity
            if cash_after < Decimal("0.00"):
                return OrderPreviewResponse(
                    symbol=clean_symbol,
                    side=req.side,
                    quantity=req.quantity,
                    as_of_date=req.as_of_date,
                    price=p,
                    quote_id=quote_res.quote_id,
                    quote_date=quote_res.quote_date,
                    fee=fee,
                    gross_amount=gross,
                    net_amount=net,
                    cash_before=portfolio.cash,
                    cash_after=cash_after,
                    holding_qty_before=held_qty,
                    holding_qty_after=qty_after,
                    is_executable=False,
                    reject_reason=(
                        f"INSUFFICIENT_CASH: Order cost {net} (gross {gross} + fee {fee}) "
                        f"exceeds available cash {portfolio.cash}"
                    ),
                    is_stale=quote_res.is_stale,
                    warnings=quote_res.warnings,
                )
            return OrderPreviewResponse(
                symbol=clean_symbol,
                side=req.side,
                quantity=req.quantity,
                as_of_date=req.as_of_date,
                price=p,
                quote_id=quote_res.quote_id,
                quote_date=quote_res.quote_date,
                fee=fee,
                gross_amount=gross,
                net_amount=net,
                cash_before=portfolio.cash,
                cash_after=cash_after,
                holding_qty_before=held_qty,
                holding_qty_after=qty_after,
                is_executable=True,
                reject_reason=None,
                is_stale=quote_res.is_stale,
                warnings=quote_res.warnings,
            )
        else: # SELL
            net = gross - fee
            cash_after = portfolio.cash + net
            qty_after = held_qty - req.quantity
            if held_qty < req.quantity:
                return OrderPreviewResponse(
                    symbol=clean_symbol,
                    side=req.side,
                    quantity=req.quantity,
                    as_of_date=req.as_of_date,
                    price=p,
                    quote_id=quote_res.quote_id,
                    quote_date=quote_res.quote_date,
                    fee=fee,
                    gross_amount=gross,
                    net_amount=net,
                    cash_before=portfolio.cash,
                    cash_after=cash_after,
                    holding_qty_before=held_qty,
                    holding_qty_after=qty_after,
                    is_executable=False,
                    reject_reason=(
                        f"INSUFFICIENT_HOLDINGS: Attempted to sell {req.quantity} shares of {clean_symbol}, "
                        f"but currently held balance is {held_qty}"
                    ),
                    is_stale=quote_res.is_stale,
                    warnings=quote_res.warnings,
                )
            return OrderPreviewResponse(
                symbol=clean_symbol,
                side=req.side,
                quantity=req.quantity,
                as_of_date=req.as_of_date,
                price=p,
                quote_id=quote_res.quote_id,
                quote_date=quote_res.quote_date,
                fee=fee,
                gross_amount=gross,
                net_amount=net,
                cash_before=portfolio.cash,
                cash_after=cash_after,
                holding_qty_before=held_qty,
                holding_qty_after=qty_after,
                is_executable=True,
                reject_reason=None,
                is_stale=quote_res.is_stale,
                warnings=quote_res.warnings,
            )

