"""Phase 2 service-level tests (R6-R9): accounts, income, transfers, savings, runway."""

from __future__ import annotations

import pytest

from local_mcp_server_basic import repo, util


# --- R6: accounts ----------------------------------------------------------------------

def test_create_cash_account_balance_equals_starting(svc):
    acct = svc.create_account("Checking", "cash", starting_balance=150)
    assert acct["type"] == "cash"
    assert acct["balance"] == "150.00"
    assert acct["subtype"] is None


def test_create_account_rejects_subtype_on_cash(svc):
    with pytest.raises(ValueError, match="subtype is only valid"):
        svc.create_account("Checking", "cash", subtype="emergency")


def test_create_account_invalid_type(svc):
    with pytest.raises(ValueError, match="type must be one of"):
        svc.create_account("Weird", "crypto")


def test_savings_defaults_subtype_general(svc):
    acct = svc.create_account("Rainy Day", "savings")
    assert acct["subtype"] == "general"


# --- R7: income ------------------------------------------------------------------------

def test_add_income_raises_balance(svc):
    acct = svc.create_account("Checking", "cash", starting_balance=100)
    result = svc.add_income(2000, acct["id"], description="salary")
    assert result["balance"] == "2100.00"


def test_add_income_unknown_account(svc):
    with pytest.raises(ValueError, match="No account"):
        svc.add_income(100, 999)


# --- R8: transfers ---------------------------------------------------------------------

def test_transfer_moves_money(svc):
    checking = svc.create_account("Checking", "cash", starting_balance=1000)
    fund = svc.create_account("Emergency", "savings", subtype="emergency")
    result = svc.transfer(300, checking["id"], fund["id"])
    assert result["from_account"]["balance"] == "700.00"
    assert result["to_account"]["balance"] == "300.00"
    # balances are derived, so a fresh listing agrees
    by_id = {a["id"]: a for a in svc.list_accounts()}
    assert by_id[checking["id"]]["balance"] == "700.00"
    assert by_id[fund["id"]]["balance"] == "300.00"


def test_transfer_validations(svc):
    a = svc.create_account("A", "cash", starting_balance=100)
    b = svc.create_account("B", "cash")
    with pytest.raises(ValueError, match="same account"):
        svc.transfer(10, a["id"], a["id"])
    with pytest.raises(ValueError, match="No account"):
        svc.transfer(10, a["id"], 999)
    with pytest.raises(ValueError, match="greater than 0"):
        svc.transfer(0, a["id"], b["id"])


# --- R8: savings goals -----------------------------------------------------------------

def test_savings_goal_past_deadline_behind(svc):
    fund = svc.create_account("Emergency", "savings", subtype="emergency",
                              starting_balance=500)
    # target not yet met, deadline already passed => expected == full target => behind
    svc.set_savings_goal(fund["id"], 1000, deadline="2000-01-01")
    status = svc.get_savings_status(fund["id"])[0]
    assert status["goal_target"] == "1000.00"
    assert status["pct_to_goal"] == 50.0
    assert status["on_track"] is False


def test_savings_status_no_goal(svc):
    fund = svc.create_account("Rainy Day", "savings", starting_balance=200)
    status = svc.get_savings_status(fund["id"])[0]
    assert status["pct_to_goal"] is None
    assert status["on_track"] is None


def test_set_goal_rejected_on_non_savings(svc):
    checking = svc.create_account("Checking", "cash")
    with pytest.raises(ValueError, match="savings accounts"):
        svc.set_savings_goal(checking["id"], 1000)


# --- R9: emergency fund health ---------------------------------------------------------

def test_emergency_fund_health_runway(svc):
    # Emergency balance 3000; expenses 900 across the trailing window => avg 300 => 10 months.
    svc.create_account("Emergency", "savings", subtype="emergency", starting_balance=3000)
    month = util.today_iso()[:7]
    svc.add_expense(500, "Groceries", date=f"{month}-05")
    svc.add_expense(400, "Dining", date=f"{month}-06")
    health = svc.emergency_fund_health()
    assert health["emergency_balance"] == "3000.00"
    assert health["avg_monthly_expenses"] == "300.00"
    assert health["months_runway"] == 10.0


def test_emergency_fund_health_no_account(svc):
    with pytest.raises(ValueError, match="no emergency fund"):
        svc.emergency_fund_health()
