"""Mock tool implementations for the PTC educational sample.

These tools simulate a company expense management system, returning
realistically large data to demonstrate context window impact.
"""

import json
import random
from typing import Any


def get_team_members(params: dict[str, Any]) -> str:
    """Return team members for a department."""
    department = params.get("department", "engineering")
    members = [
        {
            "id": "emp_001",
            "name": "Alice Chen",
            "role": "Senior Engineer",
            "level": "L5",
        },
        {
            "id": "emp_002",
            "name": "Bob Martinez",
            "role": "Staff Engineer",
            "level": "L6",
        },
        {
            "id": "emp_003",
            "name": "Carol Johnson",
            "role": "Engineering Manager",
            "level": "M1",
        },
        {
            "id": "emp_004",
            "name": "David Kim",
            "role": "Senior Engineer",
            "level": "L5",
        },
        {"id": "emp_005", "name": "Eva Patel", "role": "Engineer", "level": "L4"},
        {
            "id": "emp_006",
            "name": "Frank Wilson",
            "role": "Senior Engineer",
            "level": "L5",
        },
        {"id": "emp_007", "name": "Grace Liu", "role": "Engineer", "level": "L4"},
        {
            "id": "emp_008",
            "name": "Henry Brown",
            "role": "Principal Engineer",
            "level": "L7",
        },
    ]
    return json.dumps(
        {"department": department, "members": members, "count": len(members)}
    )


def get_expenses(params: dict[str, Any]) -> str:
    """Return expense line items for an employee — deliberately large to show context impact."""
    employee_id = params.get("employee_id", "emp_001")
    quarter = params.get("quarter", "Q3")

    # Seed random with employee_id for reproducible data
    random.seed(hash(employee_id + quarter))

    categories = ["Travel", "Meals", "Equipment", "Software", "Conference", "Training"]
    statuses = ["approved", "pending", "reimbursed"]
    stores = [
        "Delta Airlines",
        "United Airlines",
        "Hilton Hotels",
        "Marriott",
        "Best Buy",
        "Amazon Business",
        "WeWork",
        "Uber",
        "Lyft",
        "DoorDash",
        "GrubHub",
        "Office Depot",
        "Apple Store",
        "Southwest Airlines",
        "Airbnb",
        "Hertz Rental",
    ]

    num_items = random.randint(20, 50)
    expenses = []
    for i in range(num_items):
        month = random.choice([7, 8, 9]) if quarter == "Q3" else random.randint(1, 12)
        day = random.randint(1, 28)
        expenses.append(
            {
                "expense_id": f"exp_{employee_id}_{i:03d}",
                "date": f"2026-{month:02d}-{day:02d}",
                "category": random.choice(categories),
                "description": f"{'Business ' if random.random() > 0.3 else ''}expense for {random.choice(['client meeting', 'team offsite', 'conference attendance', 'equipment purchase', 'software renewal', 'training course', 'travel reimbursement'])}",
                "amount": round(random.uniform(15.00, 2500.00), 2),
                "status": random.choice(statuses),
                "receipt_url": f"https://receipts.internal/{employee_id}/{i:03d}.pdf",
                "approved_by": random.choice(["mgr_001", "mgr_002", "mgr_003", None]),
                "store_name": random.choice(stores),
                "notes": f"{'Priority: high. ' if random.random() > 0.7 else ''}Submitted via mobile app. Ref: {random.randint(10000, 99999)}",
            }
        )

    total = sum(e["amount"] for e in expenses)
    return json.dumps(
        {
            "employee_id": employee_id,
            "quarter": quarter,
            "expenses": expenses,
            "total_amount": round(total, 2),
            "item_count": num_items,
        }
    )


def get_custom_budget(params: dict[str, Any]) -> str:
    """Return custom quarterly travel budget for an employee."""
    user_id = params.get("user_id", "emp_001")
    custom_budgets = {
        "emp_003": {
            "has_custom_budget": True,
            "travel_budget": 8000.00,
            "reason": "Management travel allowance",
        },
        "emp_008": {
            "has_custom_budget": True,
            "travel_budget": 10000.00,
            "reason": "Principal engineer conference budget",
        },
    }
    default = {
        "has_custom_budget": False,
        "travel_budget": 5000.00,
        "reason": "Standard quarterly budget",
    }
    budget = custom_budgets.get(user_id, default)
    budget["user_id"] = user_id
    return json.dumps(budget)
