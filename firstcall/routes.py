"""HTTP layer: the call queue UI plus a small JSON API."""

from __future__ import annotations

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from . import db
from .scoring import ScoringError, get_scorer

bp = Blueprint("leads", __name__)

COMPANY_SIZES = ["1-10", "11-50", "51-200", "201-500", "500+"]
TIMELINES = ["This month", "This quarter", "Next 6 months", "Just exploring"]
SOURCES = ["Inbound demo request", "Referral", "Webinar", "Event", "Cold outbound"]


def _form_data() -> dict:
    spend = request.form.get("monthly_spend", "0").replace(",", "").strip()
    try:
        spend_value = int(float(spend or 0))
    except ValueError:
        spend_value = 0
    data = {field: request.form.get(field, "") for field in db.LEAD_FIELDS}
    data["monthly_spend"] = max(0, spend_value)
    return data


def _qualify(lead_id: int) -> str | None:
    """Score a lead and persist the verdict. Returns an error message or None."""
    lead = db.get_lead(lead_id)
    if lead is None:
        return "That lead no longer exists."
    try:
        verdict = get_scorer().qualify(lead)
    except ScoringError as exc:
        current_app.logger.warning("qualification failed: %s", exc)
        return f"Scoring failed: {exc}"
    db.save_verdict(lead_id, verdict)
    return None


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------


@bp.route("/")
def dashboard():
    band = request.args.get("band") or None
    query = (request.args.get("q") or "").strip() or None
    leads = db.list_leads(band=band, query=query)
    return render_template(
        "dashboard.html",
        leads=leads,
        stats=db.pipeline_stats(),
        active_band=band,
        query=query or "",
    )


@bp.route("/leads/new", methods=["GET", "POST"])
def new_lead():
    if request.method == "POST":
        data = _form_data()
        if not data["name"].strip() or not data["company"].strip():
            flash("A lead needs both a contact name and a company.", "error")
            return render_template(
                "lead_form.html",
                lead=data,
                sizes=COMPANY_SIZES,
                timelines=TIMELINES,
                sources=SOURCES,
                mode="new",
            )
        lead_id = db.create_lead(data)
        error = _qualify(lead_id)
        flash(error or "Lead added and qualified.", "error" if error else "ok")
        return redirect(url_for("leads.lead_detail", lead_id=lead_id))

    return render_template(
        "lead_form.html",
        lead={},
        sizes=COMPANY_SIZES,
        timelines=TIMELINES,
        sources=SOURCES,
        mode="new",
    )


@bp.route("/leads/<int:lead_id>")
def lead_detail(lead_id: int):
    lead = db.get_lead(lead_id) or abort(404)
    queue = db.list_leads()
    rank = next((i + 1 for i, item in enumerate(queue) if item["id"] == lead_id), None)
    return render_template("lead_detail.html", lead=lead, rank=rank, queue_size=len(queue))


@bp.route("/leads/<int:lead_id>/edit", methods=["GET", "POST"])
def edit_lead(lead_id: int):
    lead = db.get_lead(lead_id) or abort(404)
    if request.method == "POST":
        db.update_lead(lead_id, _form_data())
        error = _qualify(lead_id)
        flash(error or "Lead updated and re-qualified.", "error" if error else "ok")
        return redirect(url_for("leads.lead_detail", lead_id=lead_id))
    return render_template(
        "lead_form.html",
        lead=lead,
        sizes=COMPANY_SIZES,
        timelines=TIMELINES,
        sources=SOURCES,
        mode="edit",
    )


@bp.route("/leads/<int:lead_id>/requalify", methods=["POST"])
def requalify(lead_id: int):
    error = _qualify(lead_id)
    flash(error or "Re-qualified.", "error" if error else "ok")
    return redirect(url_for("leads.lead_detail", lead_id=lead_id))


@bp.route("/leads/<int:lead_id>/delete", methods=["POST"])
def remove_lead(lead_id: int):
    db.delete_lead(lead_id)
    flash("Lead removed.", "ok")
    return redirect(url_for("leads.dashboard"))


# --------------------------------------------------------------------------
# JSON API
# --------------------------------------------------------------------------


@bp.get("/api/leads")
def api_list():
    return jsonify(db.list_leads(band=request.args.get("band")))


@bp.get("/api/leads/<int:lead_id>")
def api_get(lead_id: int):
    lead = db.get_lead(lead_id)
    return jsonify(lead) if lead else (jsonify({"error": "not found"}), 404)


@bp.post("/api/leads")
def api_create():
    payload = request.get_json(silent=True) or {}
    if not payload.get("name") or not payload.get("company"):
        return jsonify({"error": "name and company are required"}), 400
    lead_id = db.create_lead(payload)
    error = _qualify(lead_id)
    body = db.get_lead(lead_id)
    if error:
        body["scoring_error"] = error
    return jsonify(body), 201


@bp.get("/api/stats")
def api_stats():
    return jsonify(db.pipeline_stats())
