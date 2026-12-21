"""Run the expense audit and write reports for the project inputs."""

from decimal import Decimal
from pathlib import Path

from audit.engine import evaluate_claims, load_claims, load_policy


CLAIM_DETAILS = ["employee_name", "department", "category", "amount_inr"]


def format_inr(amount):
    """Group the rupee digits in Indian notation and preserve fractional amounts."""
    whole, _, fraction = format(amount.copy_abs(), "f").partition(".")
    groups = [whole[-3:]]
    for end in range(len(whole) - 3, 0, -2):
        groups.append(whole[max(0, end - 2):end])
    grouped = ",".join(reversed(groups))
    sign = "-" if amount < 0 else ""
    fraction = fraction.rstrip("0")
    return f"{sign}{grouped}.{fraction.ljust(2, '0')}" if fraction else f"{sign}{grouped}"


def markdown_cell(value):
    """Keep policy text on one line and escape Markdown table separators."""
    return " ".join(value.splitlines()).replace("\\", "\\\\").replace("|", "\\|")


def render_summary(amounts, violations):
    """Render claim totals, flagged amounts, and violation counts as Markdown."""
    flagged_positions = violations.index.unique()
    total_amount = sum(amounts, Decimal(0))
    flagged_amount = sum(amounts.iloc[flagged_positions], Decimal(0))
    flagged_percent = flagged_amount / total_amount * 100 if total_amount else Decimal(0)
    lines = [
        "# Expense audit summary",
        "",
        f"- Total claims checked: {len(amounts)}",
        f"- Claims flagged: {len(flagged_positions)}",
        f"- Total violations: {len(violations)}",
        f"- Total amount claimed: INR {format_inr(total_amount)}",
        f"- Amount flagged: INR {format_inr(flagged_amount)} ({flagged_percent:.2f}%)",
        "",
        "## Violations by rule",
        "",
        "| Rule ID | Rule name | Violations |",
        "| --- | --- | ---: |",
    ]
    for (rule_id, name), count in violations.groupby(["rule_id", "rule_name"]).size().items():
        lines.append(f"| {markdown_cell(rule_id)} | {markdown_cell(name)} | {count} |")

    lines.extend(["", "## Violations by severity", "", "| Severity | Violations |", "| --- | ---: |"])
    for severity, count in violations.groupby("severity").size().items():
        lines.append(f"| {markdown_cell(severity)} | {count} |")
    return "\n".join(lines) + "\n"


def write_reports(reports, claims, violations):
    """Write violation details and the summary using the same evaluated claims."""
    amounts = claims["amount_inr"].map(Decimal)
    details = claims.reindex(columns=CLAIM_DETAILS, fill_value="").iloc[violations.index].reset_index(drop=True)
    details["amount_inr"] = amounts.iloc[violations.index].map(format_inr).to_numpy()
    exceptions = violations.reset_index(drop=True).join(details)
    columns = ["claim_id", *CLAIM_DETAILS, "rule_id", "rule_name", "severity", "reason"]
    reports.mkdir(exist_ok=True)
    exceptions.to_csv(reports / "exceptions.csv", columns=columns, index=False, encoding="utf-8")
    (reports / "summary.md").write_text(render_summary(amounts, violations), encoding="utf-8")


def main():
    """Write both audit reports and print the existing console results."""
    project = Path(__file__).resolve().parent
    rules = load_policy(project / "policy.yaml")
    claims = load_claims(project / "data" / "expenses.csv", rules)
    violations = evaluate_claims(claims, rules, include_claim_position=True)
    write_reports(project / "reports", claims, violations)
    print(violations.to_string(index=False))
    print(f"Flagged claims: {violations['claim_id'].nunique()}")


if __name__ == "__main__":
    main()
