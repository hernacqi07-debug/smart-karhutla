"""Tes fitur cakupan nasional: koordinat pin laporan, provinsi otomatis, migrasi data."""
import os
import sqlite3
import tempfile

import pytest

from app import create_app
from database.db import init_db
from database.geo import PROVINCES, in_indonesia, nearest_province


@pytest.fixture()
def client():
    path = os.path.join(tempfile.mkdtemp(), "t.db")
    app = create_app(path)
    app.config["TESTING"] = True
    c = app.test_client()
    c.post("/login", data={"username": "warga", "password": "warga123"})
    return c


def test_ada_38_provinsi():
    assert len(PROVINCES) == 38


def test_provinsi_terdekat():
    assert nearest_province(-2.33, 113.85) == "Kalimantan Tengah"
    assert nearest_province(0.50, 101.45) == "Riau"
    assert nearest_province(-8.49, 140.40) == "Papua Selatan"


def test_batas_indonesia():
    assert in_indonesia(-2.3, 113.8)
    assert not in_indonesia(-33.8, 151.2)


def test_laporan_dengan_pin_menyimpan_koordinat_dan_provinsi(client):
    res = client.post("/api/reports", json={"location_name": "", "severity": "Kritis", "description": "asap tebal", "lat": 0.51, "lng": 101.44})
    assert res.status_code == 201
    rep = res.get_json()["report"]
    assert rep["province"] == "Riau"
    assert rep["lat"] == pytest.approx(0.51)
    assert rep["location_name"].startswith("Titik ")
    assert res.get_json()["queue_position"] >= 1


def test_pin_di_luar_indonesia_ditolak(client):
    res = client.post("/api/reports", json={"location_name": "x", "description": "y", "lat": -33.8, "lng": 151.2})
    assert res.status_code == 400


def test_meta_berisi_provinsi(client):
    data = client.get("/api/meta").get_json()
    assert len(data["provinces"]) == 38 and data["bounds"]["south"] < 0


def test_migrasi_idempoten_dan_akar_indonesia():
    path = os.path.join(tempfile.mkdtemp(), "m.db")
    init_db(path)
    init_db(path)
    conn = sqlite3.connect(path)
    root = conn.execute("SELECT name FROM regions WHERE parent_id IS NULL").fetchall()
    assert root == [("Indonesia",)]
    assert conn.execute("SELECT COUNT(*) FROM graph_nodes WHERE id = 'POSKO_PKU'").fetchone()[0] == 1


def test_rute_nasional_terhubung(client):
    d = client.get("/api/graph/route?waypoints=POSKO_PKU,AIR_SIAK,API_RHL,EVAK_PKU").get_json()["dijkstra"]
    assert d["found"]
