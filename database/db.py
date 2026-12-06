"""SQLite database initialization, multi-user auth helpers, and Kalimantan KARHUTLA seed data."""

from __future__ import annotations
import json
import os
import sqlite3
from typing import Any, Optional
from werkzeug.security import generate_password_hash, check_password_hash

DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "karhutla.db")


def get_connection(db_path: str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open a SQLite connection with row_factory enabled."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: str = DEFAULT_DB_PATH) -> None:
    """Create tables if they do not exist and populate initial simulation data."""
    conn = get_connection(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                full_name TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('admin', 'relawan', 'warga')),
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS regions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                level TEXT NOT NULL,
                burned_area_ha REAL NOT NULL DEFAULT 0.0,
                hotspot_count INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'Aman',
                parent_id INTEGER REFERENCES regions(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reporter_name TEXT NOT NULL,
                reporter_role TEXT NOT NULL,
                location_name TEXT NOT NULL,
                province TEXT NOT NULL,
                severity TEXT NOT NULL CHECK(severity IN ('Rendah', 'Sedang', 'Tinggi', 'Kritis')),
                description TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued', 'verified', 'resolved')),
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS patrols (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                unit_name TEXT NOT NULL,
                area_target TEXT NOT NULL,
                schedule_time TEXT NOT NULL,
                personnel_count INTEGER NOT NULL DEFAULT 4,
                equipment TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Siaga'
            );

            CREATE TABLE IF NOT EXISTS graph_nodes (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                node_type TEXT NOT NULL,
                lat REAL NOT NULL,
                lng REAL NOT NULL,
                svg_x INTEGER NOT NULL,
                svg_y INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS graph_edges (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                src TEXT NOT NULL REFERENCES graph_nodes(id) ON DELETE CASCADE,
                dst TEXT NOT NULL REFERENCES graph_nodes(id) ON DELETE CASCADE,
                distance_km REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open', 'blocked'))
            );

            CREATE TABLE IF NOT EXISTS activity_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor TEXT NOT NULL,
                action_type TEXT NOT NULL,
                summary TEXT NOT NULL,
                undo_payload TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        conn.commit()
        seed_initial_data(conn)
    finally:
        conn.close()


def seed_initial_data(conn: sqlite3.Connection) -> None:
    """Insert realistic simulation seed data only when tables are empty."""
    user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if user_count == 0:
        demo_users = [
            ("admin", generate_password_hash("admin123"), "Petugas BPBD Kalimantan", "admin"),
            ("relawan", generate_password_hash("relawan123"), "Tim Manggala Agni 01", "relawan"),
            ("warga", generate_password_hash("warga123"), "Siti Rahma (Warga Palangka)", "warga"),
        ]
        conn.executemany(
            "INSERT INTO users (username, password_hash, full_name, role) VALUES (?, ?, ?, ?)",
            demo_users,
        )

    region_count = conn.execute("SELECT COUNT(*) FROM regions").fetchone()[0]
    if region_count == 0:
        # Root -> Provinsi -> Kab/Kota -> Kecamatan/Titik (for Tree + Recursive aggregation)
        regions = [
            (1, "Pulau Kalimantan", "Pulau", 0.0, 0, "Siaga Darurat", None),
            (2, "Kalimantan Tengah", "Provinsi", 0.0, 0, "Siaga Darurat", 1),
            (3, "Kalimantan Barat", "Provinsi", 0.0, 0, "Waspada", 1),
            (4, "Kalimantan Selatan", "Provinsi", 0.0, 0, "Waspada", 1),
            (5, "Kalimantan Timur", "Provinsi", 0.0, 0, "Normal", 1),
            (6, "Kota Palangka Raya", "Kab/Kota", 12.5, 2, "Siaga Darurat", 2),
            (7, "Kab. Pulang Pisau", "Kab/Kota", 28.0, 4, "Kritis", 2),
            (8, "Kab. Kapuas", "Kab/Kota", 18.4, 3, "Tinggi", 2),
            (9, "Kab. Kubu Raya", "Kab/Kota", 15.2, 2, "Tinggi", 3),
            (10, "Kab. Ketapang", "Kab/Kota", 9.8, 1, "Sedang", 3),
            (11, "Kota Banjarbaru", "Kab/Kota", 7.5, 2, "Sedang", 4),
            (12, "Kab. Kutai Kartanegara", "Kab/Kota", 4.2, 1, "Rendah", 5),
            (13, "Kec. Sebangau (Gambut)", "Kecamatan", 34.5, 5, "Kritis", 6),
            (14, "Kec. Jabiren Raya", "Kecamatan", 42.0, 6, "Kritis", 7),
            (15, "Kec. Rasau Jaya", "Kecamatan", 19.0, 3, "Tinggi", 9),
        ]
        conn.executemany(
            "INSERT INTO regions (id, name, level, burned_area_ha, hotspot_count, status, parent_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            regions,
        )

    report_count = conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0]
    if report_count == 0:
        demo_reports = [
            ("Siti Rahma (Warga)", "warga", "Hutan Gambut Sebangau", "Kalimantan Tengah", "Kritis",
             "Asap pekat terlihat dari Jl. Mahir Mahar km 14, angin mengarah ke pemukiman.", "queued"),
            ("Budi Santoso (Warga)", "warga", "Lahan Rasau Jaya", "Kalimantan Barat", "Tinggi",
             "Titik api muncul di dekat kanal kering, jarak sekitar 800m dari jalan desa.", "queued"),
            ("Tim Manggala Agni 01", "relawan", "Kec. Jabiren Raya", "Kalimantan Tengah", "Sedang",
             "Api permukaan terdeteksi di semak belukar, butuh suplai pompa portabel.", "queued"),
        ]
        conn.executemany(
            "INSERT INTO reports (reporter_name, reporter_role, location_name, province, severity, description, status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            demo_reports,
        )

    patrol_count = conn.execute("SELECT COUNT(*) FROM patrols").fetchone()[0]
    if patrol_count == 0:
        demo_patrols = [
            ("Unit Alpha - Manggala Agni", "Sebangau & Tumbang Nusa", "06:00 - 12:00 WIB", 8, "2 Pompa Apung, 400m Selang", "Patroli Aktif"),
            ("Unit Bravo - BPBD Kalteng", "Jabiren Raya (Gambut)", "12:00 - 18:00 WIB", 6, "1 Mobil Tangki 5000L, Drone Termal", "Siaga"),
            ("Unit Charlie - Relawan Kalbar", "Rasau Jaya & Kubu Raya", "18:00 - 00:00 WIB", 5, "3 Jet Shooter, Alat Ukur ISPU", "Siaga"),
            ("Unit Delta - Kalsel", "Ring 1 Bandara Syamsudin Noor", "00:00 - 06:00 WIB", 6, "2 Pompa Tekanan Tinggi", "Siaga"),
        ]
        conn.executemany(
            "INSERT INTO patrols (unit_name, area_target, schedule_time, personnel_count, equipment, status) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            demo_patrols,
        )

    node_count = conn.execute("SELECT COUNT(*) FROM graph_nodes").fetchone()[0]
    if node_count == 0:
        nodes = [
            ("POSKO_PLK", "Posko BPBD Palangka Raya", "posko", -2.2096, 113.9137, 360, 230),
            ("API_SEB", "Titik Api Sebangau", "hotspot", -2.3500, 113.9500, 390, 275),
            ("AIR_KAH", "Embung Sungai Kahayan", "water", -2.1800, 113.9400, 385, 200),
            ("API_JAB", "Titik Api Jabiren Raya", "hotspot", -2.5200, 114.1800, 440, 290),
            ("EVAK_PLK", "Posko Pengungsian GOR Palangka", "evacuation", -2.2150, 113.8800, 320, 225),
            ("POSKO_BJB", "Posko Manggala Banjarbaru", "posko", -3.4400, 114.8300, 490, 340),
            ("EVAK_BJB", "RSUD / Evakuasi Banjarbaru", "evacuation", -3.4550, 114.8100, 470, 370),
            ("POSKO_PTK", "Posko BPBD Kubu Raya", "posko", -0.0500, 109.3800, 110, 150),
            ("API_RAS", "Titik Api Rasau Jaya", "hotspot", -0.2400, 109.3500, 100, 195),
            ("AIR_KAP", "Sumber Air Sungai Kapuas", "water", -0.0200, 109.4200, 155, 145),
            ("POSKO_SMR", "Posko Karhutla Kutai", "posko", -0.4500, 117.1500, 620, 165),
        ]
        conn.executemany(
            "INSERT INTO graph_nodes (id, name, node_type, lat, lng, svg_x, svg_y) VALUES (?, ?, ?, ?, ?, ?, ?)",
            nodes,
        )

        edges = [
            ("POSKO_PLK", "EVAK_PLK", 4.5, "open"),
            ("POSKO_PLK", "AIR_KAH", 5.2, "open"),
            ("POSKO_PLK", "API_SEB", 18.0, "open"),
            ("AIR_KAH", "API_SEB", 14.5, "open"),
            ("API_SEB", "API_JAB", 31.0, "open"),
            ("POSKO_PLK", "API_JAB", 46.0, "open"),
            ("API_JAB", "POSKO_BJB", 112.0, "open"),
            ("POSKO_BJB", "EVAK_BJB", 3.8, "open"),
            ("POSKO_PTK", "AIR_KAP", 6.0, "open"),
            ("POSKO_PTK", "API_RAS", 22.5, "open"),
            ("AIR_KAP", "API_RAS", 24.0, "open"),
            ("POSKO_PTK", "POSKO_PLK", 540.0, "open"),
            ("POSKO_PLK", "POSKO_SMR", 480.0, "open"),
            ("POSKO_BJB", "POSKO_SMR", 420.0, "open"),
        ]
        conn.executemany(
            "INSERT INTO graph_edges (src, dst, distance_km, status) VALUES (?, ?, ?, ?)",
            edges,
        )

    log_count = conn.execute("SELECT COUNT(*) FROM activity_logs").fetchone()[0]
    if log_count == 0:
        conn.execute(
            "INSERT INTO activity_logs (actor, action_type, summary, undo_payload) VALUES (?, ?, ?, ?)",
            (
                "admin",
                "INIT",
                "Inisialisasi sistem pemantauan KARHUTLA Kalimantan",
                json.dumps({"type": "noop"}),
            ),
        )

    conn.commit()


def authenticate_user(username: str, password: str, db_path: str = DEFAULT_DB_PATH) -> Optional[dict[str, Any]]:
    """Verify user credentials and return user dict if valid."""
    conn = get_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM users WHERE username = ?", (username.strip(),)).fetchone()
        if row and check_password_hash(row["password_hash"], password):
            return {
                "id": row["id"],
                "username": row["username"],
                "full_name": row["full_name"],
                "role": row["role"],
            }
        return None
    finally:
        conn.close()


def create_user(
    username: str, password: str, full_name: str, role: str = "warga", db_path: str = DEFAULT_DB_PATH
) -> tuple[bool, str]:
    """Register a new user in SQLite."""
    if role not in ("admin", "relawan", "warga"):
        return False, "Peran pengguna tidak valid."
    if len(username.strip()) < 3 or len(password) < 4:
        return False, "Username minimal 3 karakter dan password minimal 4 karakter."
    conn = get_connection(db_path)
    try:
        conn.execute(
            "INSERT INTO users (username, password_hash, full_name, role) VALUES (?, ?, ?, ?)",
            (username.strip(), generate_password_hash(password), full_name.strip(), role),
        )
        conn.commit()
        return True, "Registrasi berhasil."
    except sqlite3.IntegrityError:
        return False, "Username sudah digunakan."
    finally:
        conn.close()
