"""End-to-end route tests against a temporary database."""

import tempfile
from pathlib import Path

import pytest

from firstcall import create_app


@pytest.fixture
def client():
    with tempfile.TemporaryDirectory() as tmp:
        app = create_app({"TESTING": True, "DATABASE": str(Path(tmp) / "test.db")})
        with app.test_client() as client:
            yield client


def test_dashboard_starts_empty(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"The queue is empty" in response.data


def test_create_lead_and_see_it_scored(client):
    response = client.post(
        "/leads/new",
        data={
            "name": "Priya Nair",
            "company": "Corville Logistics",
            "industry": "Logistics",
            "company_size": "51-200",
            "current_tool": "Excel",
            "monthly_spend": "22000",
            "timeline": "This quarter",
            "source": "Inbound demo request",
            "notes": "Paying 3% FX markup and reconciling invoices by hand.",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Priya Nair" in response.data
    assert b"HOT" in response.data or b"WARM" in response.data


def test_lead_requires_name_and_company(client):
    response = client.post("/leads/new", data={"name": "", "company": ""}, follow_redirects=True)
    assert b"needs both a contact name and a company" in response.data


def test_api_create_and_list(client):
    created = client.post(
        "/api/leads",
        json={"name": "Chloe F", "company": "Brightlane", "monthly_spend": 48000,
              "notes": "FX markup pain and manual reconciliation across subsidiaries."},
    )
    assert created.status_code == 201
    assert created.get_json()["score"] is not None

    listed = client.get("/api/leads").get_json()
    assert len(listed) == 1
    assert listed[0]["company"] == "Brightlane"


def test_api_rejects_incomplete_lead(client):
    assert client.post("/api/leads", json={"name": "No company"}).status_code == 400


def test_queue_is_ordered_by_score(client):
    client.post("/api/leads", json={
        "name": "Cold Lead", "company": "Tiny Co", "company_size": "1-10",
        "monthly_spend": 800, "timeline": "Just exploring", "notes": "browsing"})
    client.post("/api/leads", json={
        "name": "Hot Lead", "company": "Big Co", "company_size": "500+",
        "current_tool": "EnKash", "monthly_spend": 60000, "timeline": "This month",
        "source": "Referral", "notes": "3% FX markup, manual reconciliation, three subsidiaries."})

    queue = client.get("/api/leads").get_json()
    assert queue[0]["name"] == "Hot Lead"
    assert queue[0]["score"] > queue[1]["score"]
