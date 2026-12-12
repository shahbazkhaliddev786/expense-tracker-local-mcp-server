"""Phase 3 service-level tests (R10-R11): investments and net worth."""

from __future__ import annotations

import pytest


# --- R10: investments ------------------------------------------------------------------

def test_buy_debits_cash_and_builds_cost_basis(svc):
    cash = svc.create_account("Checking", "cash", starting_balance=2000)
    brokerage = svc.create_account("Brokerage", "investment")
    result = svc.add_investment_buy(1000, brokerage["id"], from_account=cash["id"])
    assert result["invested"] == "1000.00"
    assert result["from_account"]["balance"] == "1000.00"  # 2000 - 1000

    # before any revaluation, value falls back to cost basis -> no gain
    pf = svc.get_portfolio()
    assert pf["total_invested"] == "1000.00"
    assert pf["total_value"] == "1000.00"
    assert pf["total_gain"] == "0.00"
    assert pf["holdings"][0]["return_pct"] == 0.0


def test_update_value_shows_gain(svc):
    cash = svc.create_account("Checking", "cash", starting_balance=2000)
    brokerage = svc.create_account("Brokerage", "investment")
    svc.add_investment_buy(1000, brokerage["id"], from_account=cash["id"])
    svc.update_investment_value(brokerage["id"], 1200)
    h = svc.get_portfolio()["holdings"][0]
    assert h["current_value"] == "1200.00"
    assert h["gain"] == "200.00"
    assert h["return_pct"] == 20.0


def test_investment_account_rejects_starting_balance(svc):
    with pytest.raises(ValueError, match="cannot have a starting_balance"):
        svc.create_account("Brokerage", "investment", starting_balance=500)


def test_buy_into_non_investment_raises(svc):
    cash = svc.create_account("Checking", "cash", starting_balance=100)
    other = svc.create_account("Savings", "savings")
    with pytest.raises(ValueError, match="not an investment account"):
        svc.add_investment_buy(10, other["id"], from_account=cash["id"])


def test_update_value_on_non_investment_raises(svc):
    cash = svc.create_account("Checking", "cash")
    with pytest.raises(ValueError, match="not an investment account"):
        svc.update_investment_value(cash["id"], 100)


def test_buy_nonpositive_amount_raises(svc):
    cash = svc.create_account("Checking", "cash", starting_balance=100)
    inv = svc.create_account("Brokerage", "investment")
    with pytest.raises(ValueError, match="greater than 0"):
        svc.add_investment_buy(0, inv["id"], from_account=cash["id"])


# --- R11: net worth --------------------------------------------------------------------

def test_net_worth_sums_all_account_types(svc):
    cash = svc.create_account("Checking", "cash", starting_balance=5000)
    svc.create_account("Rainy Day", "savings", starting_balance=2000)
    brokerage = svc.create_account("Brokerage", "investment")
    svc.add_investment_buy(1000, brokerage["id"], from_account=cash["id"])  # cash -> 4000
    svc.update_investment_value(brokerage["id"], 1500)

    nw = svc.net_worth()
    assert nw["cash"] == "4000.00"
    assert nw["savings"] == "2000.00"
    assert nw["investments"] == "1500.00"
    assert nw["net_worth"] == "7500.00"


def test_empty_portfolio_returns_zeros(svc):
    pf = svc.get_portfolio()
    assert pf["holdings"] == []
    assert pf["total_invested"] == "0.00"
    assert pf["total_return_pct"] is None
