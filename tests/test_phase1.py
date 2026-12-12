"""Phase 1 service-level tests (R1-R5), run against an isolated temp DB via the `svc` fixture."""

from __future__ import annotations

import pytest

from local_mcp_server_basic import repo, util


# --- R1: add_expense -------------------------------------------------------------------

def test_add_expense_happy_path(svc):
    exp = svc.add_expense(45.50, "Groceries", description="weekly shop", tags=["food"])
    assert exp["amount"] == "45.50"
    assert exp["category"] == "Groceries"
    assert exp["tags"] == ["food"]
    assert exp["id"] > 0


def test_add_expense_unknown_category_raises(svc):
    with pytest.raises(ValueError, match="Unknown category"):
        svc.add_expense(10, "NotACategory")


def test_add_expense_nonpositive_amount_raises(svc):
    with pytest.raises(ValueError, match="greater than 0"):
        svc.add_expense(0, "Groceries")


# --- R2: list / update / delete --------------------------------------------------------

def test_list_filters_pagination_and_order(svc):
    svc.add_expense(10, "Groceries", date="2026-01-01")
    svc.add_expense(20, "Dining", date="2026-02-01")
    svc.add_expense(30, "Groceries", date="2026-03-01")

    # newest first
    all_rows = svc.list_expenses()
    assert [r["date"] for r in all_rows] == ["2026-03-01", "2026-02-01", "2026-01-01"]
    # category filter
    assert len(svc.list_expenses(category="Groceries")) == 2
    # date range
    assert len(svc.list_expenses(start_date="2026-02-01", end_date="2026-02-28")) == 1
    # pagination
    assert len(svc.list_expenses(limit=1)) == 1
    assert svc.list_expenses(limit=1, offset=1)[0]["date"] == "2026-02-01"


def test_update_expense_changes_fields(svc):
    exp = svc.add_expense(10, "Groceries")
    updated = svc.update_expense(exp["id"], amount=12.75, category="Dining")
    assert updated["amount"] == "12.75"
    assert updated["category"] == "Dining"


def test_update_expense_missing_raises(svc):
    with pytest.raises(ValueError, match="No active expense"):
        svc.update_expense(999, amount=5)


def test_delete_expense_soft_deletes(svc):
    exp = svc.add_expense(10, "Groceries")
    assert svc.delete_expense(exp["id"]) == {"id": exp["id"], "deleted": True}
    # excluded from listings
    assert svc.list_expenses() == []
    # but the row is still present with deleted=1
    row = repo.get_transaction(repo.get_connection(), exp["id"])
    assert row["deleted"] == 1
    # second delete fails (already gone)
    with pytest.raises(ValueError):
        svc.delete_expense(exp["id"])


# --- R3: summarize ---------------------------------------------------------------------

def test_summarize_by_category_excludes_income_and_transfers(svc):
    svc.add_expense(10, "Groceries")
    svc.add_expense(30, "Groceries")
    svc.add_expense(20, "Dining")
    # insert a non-expense income + transfer directly; they must NOT appear in summaries
    conn = repo.get_connection()
    with repo.transaction(conn):
        repo.insert_transaction(conn, type="income", amount_cents=99999,
                                date=util.today_iso(), created_at=util.now_iso())
        repo.insert_transaction(conn, type="transfer", amount_cents=88888,
                                date=util.today_iso(), created_at=util.now_iso())

    summary = {r["group"]: r for r in svc.summarize_expenses(group_by="category")}
    assert summary["Groceries"]["total"] == "40.00"
    assert summary["Groceries"]["count"] == 2
    assert summary["Dining"]["total"] == "20.00"
    assert set(summary) == {"Groceries", "Dining"}  # no income/transfer groups


def test_summarize_by_month(svc):
    svc.add_expense(10, "Groceries", date="2026-01-15")
    svc.add_expense(5, "Dining", date="2026-01-20")
    svc.add_expense(30, "Groceries", date="2026-02-10")
    by_month = {r["group"]: r["total"] for r in svc.summarize_expenses(group_by="month")}
    assert by_month == {"2026-01": "15.00", "2026-02": "30.00"}


def test_summarize_invalid_group_by_raises(svc):
    with pytest.raises(ValueError, match="group_by"):
        svc.summarize_expenses(group_by="weekday")


# --- R4: categories --------------------------------------------------------------------

def test_add_and_duplicate_category(svc):
    svc.add_category("Pets", parent="Lifestyle")
    assert any(c["name"] == "Pets" for c in svc.list_categories())
    with pytest.raises(ValueError, match="already exists"):
        svc.add_category("Pets")


def test_rename_category_repoints_expenses(svc):
    exp = svc.add_expense(10, "Groceries")
    svc.rename_category("Groceries", "Food & Groceries")
    # the expense now reports the new category, and the old name is gone
    assert svc.list_expenses()[0]["category"] == "Food & Groceries"
    assert not any(c["name"] == "Groceries" for c in svc.list_categories())


def test_delete_category_blocked_when_in_use(svc):
    svc.add_expense(10, "Groceries")
    with pytest.raises(ValueError, match="in use by"):
        svc.delete_category("Groceries")
    # an unused category can be deleted
    assert svc.delete_category("Travel") == {"deleted": "Travel"}


# --- R5: budgets -----------------------------------------------------------------------

def test_set_budget_upserts(svc):
    svc.set_budget("Groceries", 500)
    again = svc.set_budget("Groceries", 650)  # replaces, not duplicates
    assert again["amount"] == "650.00"
    monthly = repo.list_budgets(repo.get_connection(), "monthly")
    assert len([b for b in monthly if b["category"] == "Groceries"]) == 1


def test_get_budget_status_math(svc):
    svc.set_budget("Groceries", 100)
    month = util.today_iso()[:7]
    svc.add_expense(30, "Groceries", date=f"{month}-05")
    svc.add_expense(90, "Groceries", date=f"{month}-06")
    status = {s["category"]: s for s in svc.get_budget_status()}
    g = status["Groceries"]
    assert g["budget"] == "100.00"
    assert g["spent"] == "120.00"
    assert g["remaining"] == "-20.00"
    assert g["over"] is True
    assert g["pct_used"] == 120.0
