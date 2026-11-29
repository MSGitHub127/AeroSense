"""Integration tests validating the end-to-end REST API request-response lifecycles."""
from __future__ import annotations

import io

from fastapi.testclient import TestClient


def test_health_check(client: TestClient):
    """Verify application liveness probe."""
    res = client.get("/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "healthy"
    assert data["service"] == "AeroSense"


def test_session_creation(client: TestClient):
    """Verify anonymous session token issuance."""
    res = client.post("/api/session")
    assert res.status_code == 200
    data = res.json()
    assert "session_token" in data
    assert data["token_type"] == "Bearer"


def test_create_and_fetch_advisory_flow(client: TestClient):
    """Verify full profile intake, calculation, storage, and retrieval."""
    payload = {
        "household_name": "Mukherjee Family",
        "location_city": "Kolkata",
        "home_type": "apartment",
        "cooking_fuel": "natural_gas",
        "commute_mode": "car_solo",
        "has_hepa_purifier": False,
        "vulnerable_members": ["asthmatic_grandparent", "toddler"],
        "baseline_aqi": 260,
    }

    # 1. Create advisory
    create_res = client.post("/api/advisory", json=payload)
    assert create_res.status_code == 200, create_res.text
    data = create_res.json()
    profile_id = data["profile_id"]

    assert data["household_name"] == "Mukherjee Family"
    assert data["current_estimated_aqi"] == 260
    assert data["vulnerability_tier"] in ("high", "critical")
    assert len(data["routines"]["diurnal_windows"]) == 5
    assert len(data["iaq_hacks"]["hacks"]) >= 5
    assert len(data["alternatives"]["alternatives"]) >= 3
    assert data["impact"]["daily_pm25_lung_dose_avoided_ug"] > 0
    assert "# AeroSense: Winter Smog" in data["action_plan_markdown"]

    # 2. Retrieve advisory by ID
    get_res = client.get(f"/api/advisory/{profile_id}")
    assert get_res.status_code == 200
    fetched = get_res.json()
    assert fetched["profile_id"] == profile_id
    assert fetched["location_city"] == "Kolkata"

    # 2b. List typed session profiles
    list_res = client.get("/api/advisory")
    assert list_res.status_code == 200
    summaries = list_res.json()
    assert any(item["id"] == profile_id for item in summaries)

    # 3. Export Markdown dossier
    dossier_res = client.get(f"/api/advisory/{profile_id}/dossier")
    assert dossier_res.status_code == 200
    assert "text/markdown" in dossier_res.headers["content-type"]
    assert len(dossier_res.text) > 500

    # 4. Ask conversational assistant
    ask_res = client.post(
        f"/api/advisory/{profile_id}/ask",
        json={"question": "What type of mask should my toddler wear?"},
    )
    assert ask_res.status_code == 200
    answer_data = ask_res.json()
    assert "mask" in answer_data["answer"].lower() or "child" in answer_data["answer"].lower()


def test_routines_calculate_endpoint(client: TestClient):
    """Verify standalone routine calculation endpoint."""
    res = client.post(
        "/api/routines/calculate",
        json={"baseline_aqi": 220, "city": "Beijing", "commute_mode": "cycling"},
    )
    assert res.status_code == 200
    data = res.json()
    assert len(data["diurnal_windows"]) == 5
    assert data["commute_routine"]["pm25_exposure_saved_pct"] > 30.0


def test_iaq_hacks_endpoint(client: TestClient):
    """Verify curated IAQ hacks endpoint."""
    res = client.get("/api/iaq/hacks?cooking_fuel=biomass_wood&has_hepa=true")
    assert res.status_code == 200
    data = res.json()
    assert len(data["hacks"]) >= 5


def test_alternatives_calculate_endpoint(client: TestClient):
    """Verify sustainable alternatives standalone endpoint."""
    res = client.post(
        "/api/alternatives/calculate",
        json={
            "commute_mode": "car_solo",
            "cooking_fuel": "natural_gas",
            "home_type": "detached_house",
            "city": "Salt Lake City",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["total_annual_co2_saved_kg"] > 0
    assert data["total_local_pm25_averted_grams"] > 0


def test_impact_calculate_endpoint(client: TestClient):
    """Verify impact dosimetry calculation endpoint."""
    res = client.post(
        "/api/impact/calculate",
        json={
            "baseline_aqi": 310,
            "exposure_reduction_pct": 60.0,
            "annual_co2_kg_saved": 1800.0,
            "num_household_members": 4,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["daily_pm25_lung_dose_avoided_ug"] > 1000.0
    assert data["equivalent_cigarettes_avoided"] > 1000.0


def test_vision_inspection_endpoint(client: TestClient):
    """Verify multimodal visual smog image assessment."""
    fake_image_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4"
    files = {"file": ("skyline.png", io.BytesIO(fake_image_bytes), "image/png")}
    data = {"prompt": "Analyze visual smog level"}

    res = client.post("/api/vision/inspect", files=files, data=data)
    assert res.status_code == 200
    body = res.json()
    assert "AeroSense Vision" in body["analysis"]


def test_web_index_and_static_assets_served(client: TestClient) -> None:
    """Verify canonical web UI and static CSS/JS assets are served directly."""
    index_res = client.get("/")
    assert index_res.status_code == 200
    assert "AeroSense" in index_res.text

    css_res = client.get("/static/styles.css")
    assert css_res.status_code == 200
    assert "--bg-primary" in css_res.text

    js_res = client.get("/static/app.js")
    assert js_res.status_code == 200
    assert "renderAdvisoryResults" in js_res.text


def test_alembic_schema_upgrade_matches_orm_tables(tmp_path) -> None:
    """Verify Alembic initial migration cleanly provisions family_profiles and averted_actions."""
    import sqlite3
    from pathlib import Path

    from alembic.config import Config

    from alembic import command

    db_file = tmp_path / "alembic_verify.db"
    cfg = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_file}")
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parent.parent / "alembic"))

    import os

    prev_url = os.environ.get("AEROSENSE_DATABASE_URL")
    os.environ["AEROSENSE_DATABASE_URL"] = f"sqlite:///{db_file}"
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        command.upgrade(cfg, "head")
    finally:
        if prev_url is not None:
            os.environ["AEROSENSE_DATABASE_URL"] = prev_url
        else:
            os.environ.pop("AEROSENSE_DATABASE_URL", None)
        get_settings.cache_clear()

    conn = sqlite3.connect(db_file)
    try:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert {"family_profiles", "averted_actions", "alembic_version"}.issubset(tables)
    finally:
        conn.close()


def test_bare_testclient_without_lifespan_initializes_db(tmp_path) -> None:
    """Verify bare TestClient(app) works cleanly even when FastAPI lifespan context is omitted."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app import db as db_module
    from app.main import app

    fresh_db_path = tmp_path / "bare_client.db"
    fresh_engine = create_engine(
        f"sqlite:///{fresh_db_path}",
        connect_args={"check_same_thread": False},
    )
    fresh_session_local = sessionmaker(bind=fresh_engine, autoflush=False, autocommit=False)

    orig_engine = db_module.engine
    orig_session_local = db_module.SessionLocal
    orig_url = db_module.DATABASE_URL
    db_module.engine = fresh_engine
    db_module.SessionLocal = fresh_session_local
    db_module.DATABASE_URL = f"sqlite:///{fresh_db_path}"

    try:
        bare_client = TestClient(app)
        res = bare_client.post(
            "/api/advisory",
            json={"household_name": "Bare Client Household", "location_city": "Delhi"},
        )
        assert res.status_code == 200, res.text
        profile_id = res.json()["profile_id"]
        assert bare_client.get(f"/api/advisory/{profile_id}").status_code == 200
    finally:
        fresh_engine.dispose()
        db_module.engine = orig_engine
        db_module.SessionLocal = orig_session_local
        db_module.DATABASE_URL = orig_url
