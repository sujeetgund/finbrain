from enum import StrEnum


class TransactionCategory(StrEnum):
    rent = "rent"
    groceries = "groceries"
    entertainment = "entertainment"
    utilities = "utilities"
    transportation = "transportation"
    food = "food"
    shopping = "shopping"
    healthcare = "healthcare"
    education = "education"
    travel = "travel"
    salary = "salary"
    transfer = "transfer"
    investment = "investment"
    subscription = "subscription"
    bills = "bills"
    top_up = "top_up"
    cash_withdrawal = "cash_withdrawal"
    recharge = "recharge"
    insurance = "insurance"
    taxes = "taxes"
    other = "other"


CANONICAL_CATEGORIES: tuple[str, ...] = tuple(
    category.value for category in TransactionCategory
)
