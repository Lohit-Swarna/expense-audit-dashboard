"""Load expense claims and evaluate them against the configured policy."""

from datetime import date
from decimal import Decimal, InvalidOperation

import pandas as pd
import yaml


VIOLATION_COLUMNS = ["claim_id", "rule_id", "rule_name", "severity", "reason"]
WEEKDAYS = (
    "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
)
RULE_FIELDS = {
    "R1": (),
    "R2": ("amount_field", "category_field"),
    "R3": ("date_field",),
    "R4": ("receipt_field", "amount_field"),
    "R5": ("start_date_field", "end_date_field"),
}


def audit_expenses(expenses_path, policy_path):
    """Return one row per violation found in the input files."""
    rules = load_policy(policy_path)
    return evaluate_claims(load_claims(expenses_path, rules), rules)


def load_policy(policy_path):
    """Load and validate R1 through R5 in their YAML order."""
    try:
        with open(policy_path, encoding="utf-8-sig") as source:
            policy = yaml.safe_load(source)
    except yaml.YAMLError as error:
        raise ValueError(f"Invalid policy YAML in {policy_path}") from error

    rules = policy.get("rules") if isinstance(policy, dict) else None
    if not isinstance(rules, list) or any(not isinstance(rule, dict) for rule in rules):
        raise ValueError("Policy must contain a top-level rules list of mappings")

    rule_ids = [rule.get("id") for rule in rules]
    if len(rule_ids) != len(RULE_FIELDS) or any(rule_ids.count(key) != 1 for key in RULE_FIELDS):
        raise ValueError("Policy must define R1 through R5 exactly once each")

    for rule in rules:
        _validate_rule(rule)
    return rules


def _validate_rule(rule):
    """Validate the fields and parameters used by one configured rule."""
    rule_id = rule["id"]
    for field in ("name", "severity", "reason", *RULE_FIELDS[rule_id]):
        if not isinstance(rule.get(field), str) or not rule[field].strip():
            raise ValueError(f"Policy {rule_id} requires nonempty text for {field}")

    if rule_id in ("R2", "R4", "R5") and rule.get("operator") != "greater_than":
        raise ValueError(f"Policy {rule_id} requires the greater_than operator")

    if rule_id == "R1":
        fields = rule.get("match_fields")
        if not isinstance(fields, list) or not fields or any(
            not isinstance(field, str) or not field.strip() for field in fields
        ):
            raise ValueError("Policy R1 requires a nonempty list of match_fields")
        if rule.get("flag_first") is not False:
            raise ValueError("Policy R1 requires flag_first to be false")
    elif rule_id == "R2":
        limits = rule.get("limits_inr")
        if not isinstance(limits, dict) or not limits:
            raise ValueError("Policy R2 requires a nonempty limits_inr mapping")
        for category, limit in limits.items():
            if not isinstance(category, str) or not category.strip():
                raise ValueError("Policy R2 requires nonempty category names")
            _parse_amount(limit, f"policy R2 limit for {category}")
    elif rule_id == "R3":
        days = rule.get("weekdays")
        if not isinstance(days, list) or not days or any(day not in WEEKDAYS for day in days):
            raise ValueError("Policy R3 requires a nonempty list of valid weekdays")
    elif rule_id == "R4":
        marker = rule.get("missing_receipt_value")
        if not isinstance(marker, str) or not marker:
            raise ValueError("Policy R4 requires a missing_receipt_value string")
        _parse_amount(rule.get("threshold_inr"), "policy R4 threshold_inr")
    elif type(rule.get("threshold_days")) is not int:
        raise ValueError("Policy R5 requires an integer threshold_days")


def load_claims(expenses_path, rules):
    """Load claims in CSV order and parse their configured dates and amounts."""
    claims = pd.read_csv(expenses_path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    rule_by_id = {rule["id"]: rule for rule in rules}
    required_fields = {"claim_id", *rule_by_id["R1"]["match_fields"]}
    for rule_id, fields in RULE_FIELDS.items():
        required_fields.update(rule_by_id[rule_id][field] for field in fields)

    missing = required_fields.difference(claims.columns)
    if missing:
        raise ValueError(f"Expense CSV is missing required columns: {', '.join(sorted(missing))}")

    amount_fields = dict.fromkeys(rule_by_id[key]["amount_field"] for key in ("R2", "R4"))
    late_rule = rule_by_id["R5"]
    date_fields = dict.fromkeys(
        (rule_by_id["R3"]["date_field"], late_rule["start_date_field"], late_rule["end_date_field"])
    )
    for field in amount_fields:
        claims[field] = [
            _parse_amount(value, f"claim {claim_id} {field}")
            for claim_id, value in zip(claims["claim_id"], claims[field])
        ]
    for field in date_fields:
        claims[field] = [
            _parse_date(value, f"claim {claim_id} {field}")
            for claim_id, value in zip(claims["claim_id"], claims[field])
        ]
    return claims


def _parse_amount(value, location):
    """Parse a finite decimal INR amount or identify its source in the error."""
    try:
        amount = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError(f"Invalid INR amount for {location}: {value!r}") from error
    if not amount.is_finite():
        raise ValueError(f"Invalid INR amount for {location}: {value!r}")
    return amount


def _parse_date(value, location):
    """Parse a calendar date written as YYYY-MM-DD."""
    if isinstance(value, str):
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            pass
        else:
            if parsed.isoformat() == value:
                return parsed
    raise ValueError(f"Invalid YYYY-MM-DD date for {location}: {value!r}")


def check_duplicate_claims(claims, rule):
    """Flag each matching row after the first in CSV order."""
    return claims.duplicated(subset=rule["match_fields"], keep="first")


def check_category_limits(claims, rule):
    """Flag claims strictly over a configured category limit."""
    limits = {
        category: _parse_amount(value, f"policy R2 limit for {category}")
        for category, value in rule["limits_inr"].items()
    }
    categories_and_amounts = zip(claims[rule["category_field"]], claims[rule["amount_field"]])
    return pd.Series(
        (category in limits and amount > limits[category] for category, amount in categories_and_amounts),
        index=claims.index,
        dtype=bool,
    )


def check_weekend_expenses(claims, rule):
    """Flag expense dates on the configured weekend days."""
    days = set(rule["weekdays"])
    return claims[rule["date_field"]].map(lambda value: WEEKDAYS[value.weekday()] in days)


def check_missing_receipts(claims, rule):
    """Flag claims with the missing-receipt marker strictly over the threshold."""
    threshold = _parse_amount(rule["threshold_inr"], "policy R4 threshold_inr")
    missing = claims[rule["receipt_field"]].eq(rule["missing_receipt_value"])
    return missing & claims[rule["amount_field"]].gt(threshold)


def check_late_submissions(claims, rule):
    """Flag claims submitted more than the configured number of calendar days later."""
    dates = zip(claims[rule["start_date_field"]], claims[rule["end_date_field"]])
    return pd.Series(
        ((end - start).days > rule["threshold_days"] for start, end in dates),
        index=claims.index,
        dtype=bool,
    )


RULE_CHECKS = {
    "R1": check_duplicate_claims,
    "R2": check_category_limits,
    "R3": check_weekend_expenses,
    "R4": check_missing_receipts,
    "R5": check_late_submissions,
}


def evaluate_claims(claims, rules, *, include_claim_position=False):
    """Collect violations in claim and rule order, optionally indexed by claim position."""
    flags = [RULE_CHECKS[rule["id"]](claims, rule) for rule in rules]
    columns = ["claim_position", *VIOLATION_COLUMNS]
    violations = []
    for position, (claim_id, *claim_flags) in enumerate(zip(claims["claim_id"], *flags)):
        for rule, flagged in zip(rules, claim_flags):
            if flagged:
                violations.append((position, claim_id, rule["id"], rule["name"], rule["severity"], rule["reason"]))
    result = pd.DataFrame(violations, columns=columns)
    if include_claim_position:
        return result.set_index("claim_position")
    return result[VIOLATION_COLUMNS]
