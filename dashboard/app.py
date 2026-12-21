"""Review expense policy violations for an uploaded CSV in Streamlit."""

import sys
from decimal import Decimal
from pathlib import Path

import pandas as pd
import streamlit as st


PROJECT_ROOT = Path(__file__).resolve().parents[1]
# Streamlit starts the script from its own directory on the import path.
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from audit.engine import evaluate_claims, load_claims, load_policy
from run_audit import CLAIM_DETAILS, format_inr


TITLE = "NorthStar Expense Audit"
SEVERITY_STYLES = {
    "High": "background-color: #fee2e2; color: #7f1d1d",
    "Medium": "background-color: #fef3c7; color: #78350f",
    "Low": "background-color: #f3f4f6; color: #374151",
}
SEVERITY_PRIORITY = {severity: rank for rank, severity in enumerate(SEVERITY_STYLES)}
CLAIM_COLUMNS = ["claim_id", *CLAIM_DETAILS]
REPORT_COLUMNS = [*CLAIM_COLUMNS, "rule_id", "rule_name", "severity", "reason"]
MISSING_COLUMNS_PREFIX = "Expense CSV is missing required columns: "


def exception_report(claims, violations, amount_field):
    """Attach claim details to each violation in the audit report format."""
    details = claims.reindex(columns=CLAIM_DETAILS, fill_value="").iloc[violations.index]
    details["amount_inr"] = claims[amount_field].iloc[violations.index].map(format_inr).to_numpy()
    report = violations.copy()
    report[CLAIM_DETAILS] = details.to_numpy()
    return report[REPORT_COLUMNS]


def filter_exceptions(report):
    """Show sidebar filters and keep violations that match all selected fields."""
    st.sidebar.header("Filters")
    departments = report["department"].replace("", "(Unspecified)")
    selected_departments = st.sidebar.multiselect("Department", sorted(departments.unique()))
    selected_rules = st.sidebar.multiselect("Rule", sorted(report["rule_name"].unique()))
    selected_severities = st.sidebar.multiselect(
        "Severity", sorted(report["severity"].unique(), key=severity_rank)
    )

    keep = pd.Series(True, index=report.index)
    for values, selected in (
        (departments, selected_departments),
        (report["rule_name"], selected_rules),
        (report["severity"], selected_severities),
    ):
        if selected:
            keep &= values.isin(selected)
    return report.loc[keep]


def severity_rank(severity):
    """Sort known severity levels from highest to lowest."""
    return SEVERITY_PRIORITY.get(severity, len(SEVERITY_PRIORITY))


def show_metrics(claims, report, amount_field):
    """Count each matching claim and its amount once."""
    amounts = claims[amount_field].iloc[report.index.unique()]
    metrics = st.columns(4)
    metrics[0].metric("Claims checked", f"{len(claims):,}", border=True)
    metrics[1].metric("Claims flagged", f"{len(amounts):,}", border=True)
    metrics[2].metric("Violations", f"{len(report):,}", border=True)
    metrics[3].metric("Amount flagged", f"INR {format_inr(sum(amounts, Decimal(0)))}", border=True)


def style_claim(row):
    """Apply the displayed severity color to the entire claim row."""
    return [SEVERITY_STYLES.get(row["severity"], "")] * len(row)


def show_claim_table(report):
    """Show one claim per row with its matching rules and highest severity."""
    per_claim = report.groupby(level=0, sort=False)
    table = report.loc[~report.index.duplicated(), CLAIM_COLUMNS].copy()
    table["rule_name"] = per_claim["rule_name"].agg(", ".join)
    table["severity"] = per_claim["severity"].agg(lambda levels: min(levels, key=severity_rank))

    st.caption("Each row uses the highest severity among its matching violations.")
    page_size = pd.get_option("styler.render.max_elements") // len(table.columns)
    if len(table) > page_size:
        pages = (len(table) + page_size - 1) // page_size
        page = st.number_input("Flagged claims page", min_value=1, max_value=pages, step=1)
        start = (page - 1) * page_size
        table = table.iloc[start:start + page_size]

    st.dataframe(
        table.style.apply(style_claim, axis=1),
        hide_index=True,
        column_config={
            "claim_id": "Claim ID",
            "employee_name": "Employee",
            "department": "Department",
            "category": "Category",
            "amount_inr": "Amount (INR)",
            "rule_name": "Rules triggered",
            "severity": "Severity",
        },
    )


def show_results(claims, report, amount_field):
    """Render totals, the rule chart, and the filtered exception report."""
    matching = filter_exceptions(report)
    show_metrics(claims, matching, amount_field)
    if len(matching) != len(report):
        st.caption("Claims checked covers the entire upload. The other totals reflect your filters.")

    if not matching.empty:
        st.subheader("Violations by rule")
        counts = matching["rule_name"].value_counts().rename_axis("rule_name").reset_index(name="violations")
        st.bar_chart(
            counts, x="rule_name", y="violations", x_label="Rule", y_label="Violations", horizontal=True,
        )

    st.subheader("Flagged claims")
    if matching.empty:
        message = "No claims were flagged." if report.empty else "No flagged claims match these filters."
        st.info(message)
    else:
        show_claim_table(matching)

    st.download_button(
        "Download exception report (CSV)",
        matching.to_csv(index=False),
        file_name="exceptions.csv",
        mime="text/csv",
        on_click="ignore",
    )


def main():
    """Audit an uploaded expense CSV against the project policy."""
    st.set_page_config(page_title=TITLE, layout="wide")
    st.title(TITLE)
    st.write("Review policy violations and export exceptions from an expense CSV.")
    upload = st.file_uploader("Upload an expense CSV", type="csv")
    if upload is None:
        return

    try:
        rules = load_policy(PROJECT_ROOT / "policy.yaml")
        claims = load_claims(upload, rules)
        violations = evaluate_claims(claims, rules, include_claim_position=True)
    except (OSError, ValueError) as error:
        message = str(error)
        if message.startswith(MISSING_COLUMNS_PREFIX):
            st.error(f"{message}. Add the missing headers to the CSV and upload it again.")
        else:
            st.error(f"Unable to audit the uploaded CSV. {message}")
        return

    amount_field = next(rule["amount_field"] for rule in rules if rule["id"] == "R2")
    show_results(claims, exception_report(claims, violations, amount_field), amount_field)


if __name__ == "__main__":
    main()
