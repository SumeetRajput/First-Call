"""Sample pipeline.

Six leads chosen to span the full score range, so the queue ordering is
visible the moment the app boots.
"""

from __future__ import annotations

from . import db
from .scoring import get_scorer

SAMPLE_LEADS = [
    {
        "name": "Priya Nair",
        "company": "Corville Logistics",
        "email": "priya.nair@corville.in",
        "industry": "Logistics",
        "company_size": "51-200",
        "current_tool": "Excel + bank cards",
        "monthly_spend": 22000,
        "timeline": "This quarter",
        "source": "Inbound demo request",
        "notes": (
            "Paying roughly 3% FX markup on supplier payments to Vietnam and China. "
            "Finance team manually reconciles 60+ vendor invoices a month and the "
            "month-end close slips by about a week every time. Asked directly about "
            "multi-currency wallets on the call."
        ),
    },
    {
        "name": "Chloe Fernandes",
        "company": "Brightlane Studios",
        "email": "chloe@brightlane.co",
        "industry": "Agency",
        "company_size": "201-500",
        "current_tool": "EnKash",
        "monthly_spend": 48000,
        "timeline": "This month",
        "source": "Referral",
        "notes": (
            "Already paying for a competitor and unhappy with it - approvals take "
            "days and there is no visibility into per-project spend across three "
            "subsidiaries. Contract renews next month, so the window is now."
        ),
    },
    {
        "name": "Rohit Desai",
        "company": "Vector Freight",
        "email": "rohit.desai@vectorfreight.com",
        "industry": "Export trading",
        "company_size": "51-200",
        "current_tool": "None",
        "monthly_spend": 31000,
        "timeline": "Next 6 months",
        "source": "Webinar",
        "notes": (
            "No expense tool at all. Reimbursements to field staff take three to "
            "four weeks and people are complaining. Interested but the CFO is mid "
            "audit and will not look at new vendors until it closes."
        ),
    },
    {
        "name": "Anita Ramesh",
        "company": "Northwell SaaS",
        "email": "anita@northwell.io",
        "industry": "SaaS",
        "company_size": "11-50",
        "current_tool": "Google Sheets",
        "monthly_spend": 9500,
        "timeline": "This quarter",
        "source": "Inbound demo request",
        "notes": (
            "Growing fast and losing track of SaaS subscriptions on personal cards. "
            "Wants spend visibility before the next board meeting. Budget is modest "
            "but the pain is specific."
        ),
    },
    {
        "name": "Daniel Kohli",
        "company": "Ferrow Interiors",
        "email": "d.kohli@ferrow.design",
        "industry": "Interior design",
        "company_size": "11-50",
        "current_tool": "None",
        "monthly_spend": 4200,
        "timeline": "Next 6 months",
        "source": "Cold outbound",
        "notes": "Replied to the outbound sequence. Curious, no specific problem named yet.",
    },
    {
        "name": "Arjun Mehta",
        "company": "Mehta Consulting",
        "email": "arjun@mehtaconsult.in",
        "industry": "Consulting",
        "company_size": "1-10",
        "current_tool": "None",
        "monthly_spend": 1500,
        "timeline": "Just exploring",
        "source": "Cold outbound",
        "notes": "Just exploring what is out there. No budget approved.",
    },
]


def seed(reset: bool = False) -> int:
    """Insert the sample leads and qualify each one. Returns the count."""
    if reset:
        db.get_db().execute("DELETE FROM leads")
        db.get_db().commit()

    scorer = get_scorer()
    for lead_data in SAMPLE_LEADS:
        lead_id = db.create_lead(lead_data)
        db.save_verdict(lead_id, scorer.qualify(db.get_lead(lead_id)))
    return len(SAMPLE_LEADS)
