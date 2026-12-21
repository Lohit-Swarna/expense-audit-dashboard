"""Review expense policy violations for an uploaded CSV in Streamlit."""

import sys
from decimal import Decimal
from pathlib import Path

import streamlit as st


PROJECT_ROOT = Path(__file__).resolve().parents[1]
# Streamlit starts the script from its own directory on the import path.
sys.path.insert(0, str(PROJECT_ROOT))

from audit.engine import evaluate_claims, load_claims, load_policy
from run_audit import CLAIM_DETAILS, format_inr


def show_results(claims, violations, amount_field):
    """Show audit totals and one table row per flagged claim."""
    flagged = claims.iloc[violations.index.unique()]
    amounts = flagged[amount_field]
    metrics = st.columns(4)
    metrics[0].metric("Claims checked", f"{len(claims):,}")
    metrics[1].metric("Claims flagged", f"{len(flagged):,}")
    metrics[2].metric("Violations", f"{len(violations):,}")
    metrics[3].metric("Amount flagged", f"INR {format_inr(sum(amounts, Decimal(0)))}")

    st.subheader("Flagged claims")
    if flagged.empty:
        st.info("No claims were flagged.")
        return

    table = flagged.reindex(columns=["claim_id", *CLAIM_DETAILS], fill_value="")
    table["amount_inr"] = amounts.map(format_inr)
    table["rule_name"] = violations.groupby(level=0)["rule_name"].agg(", ".join)
    st.dataframe(
        table,
        hide_index=True,
        column_config={
            "claim_id": "Claim ID",
            "employee_name": "Employee",
            "department": "Department",
            "category": "Category",
            "amount_inr": "Amount (INR)",
            "rule_name": "Rules triggered",
        },
    )


def main():
    """Audit an uploaded expense CSV against the project policy."""
    st.set_page_config(page_title="Expense Audit", layout="wide")
    st.title("Expense Audit")
    upload = st.file_uploader("Upload an expense CSV", type="csv")
    if upload is None:
        return

    try:
        rules = load_policy(PROJECT_ROOT / "policy.yaml")
        claims = load_claims(upload, rules)
        violations = evaluate_claims(claims, rules, include_claim_position=True)
    except (OSError, ValueError) as error:
        st.error(f"Unable to audit the uploaded CSV. {error}")
        return

    amount_field = next(rule["amount_field"] for rule in rules if rule["id"] == "R2")
    show_results(claims, violations, amount_field)


if __name__ == "__main__":
    main()
