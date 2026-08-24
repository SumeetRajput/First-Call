"""FirstCall - AI lead qualification CRM.

Know which lead to call first.
"""

from __future__ import annotations

import os
from pathlib import Path

from flask import Flask

__version__ = "1.0.0"

BASE_DIR = Path(__file__).resolve().parent.parent


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=False)

    app.config.from_mapping(
        SECRET_KEY=os.environ.get("FIRSTCALL_SECRET_KEY", "dev-only-change-me"),
        DATABASE=os.environ.get("FIRSTCALL_DB", str(BASE_DIR / "instance" / "firstcall.db")),
    )
    if test_config:
        app.config.update(test_config)

    from . import db, routes

    db.init_app(app)
    app.register_blueprint(routes.bp)

    @app.template_filter("money")
    def money(value) -> str:
        try:
            return f"${int(value):,}"
        except (TypeError, ValueError):
            return "$0"

    @app.context_processor
    def inject_meta():
        return {
            "app_version": __version__,
            "ai_enabled": bool(os.environ.get("ANTHROPIC_API_KEY")),
        }

    register_cli(app)
    return app


def register_cli(app: Flask) -> None:
    import click

    @app.cli.command("seed")
    @click.option("--reset", is_flag=True, help="Delete existing leads first.")
    def seed_command(reset: bool) -> None:
        """Load the sample pipeline and qualify every lead."""
        from .seed import seed

        count = seed(reset=reset)
        click.echo(f"Seeded and qualified {count} leads.")

    @app.cli.command("requalify-all")
    def requalify_command() -> None:
        """Re-score every lead in the database."""
        from . import db as database
        from .scoring import get_scorer

        scorer = get_scorer()
        leads = database.list_leads()
        for lead in leads:
            database.save_verdict(lead["id"], scorer.qualify(lead))
        click.echo(f"Re-qualified {len(leads)} leads.")
