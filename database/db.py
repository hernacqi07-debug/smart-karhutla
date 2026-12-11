"""SQLite database initialization, multi-user auth helpers, and Indonesia-wide KARHUTLA seed data."""

from __future__ import annotations
import json
import os
import socket
import sqlite3
import time
from typing import Any, Optional
import urllib.error
import urllib.request
from werkzeug.security import generate_password_hash, check_password_hash

from database.geo import project_svg

BASE_DIR = os.path.dirname(os.path.dirname(__file__))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "karhutla.db")


def _load_dotenv() -> None:
    """Load key=value pairs from .env if present (without overwriting existing env vars)."""
    env_path = os.path.join(BASE_DIR, ".env")
    if not os.path.isfile(env_path):
        return
    with open(env_path, encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


_load_dotenv()


class _PgCursorWrapper:
    """Wraps a psycopg dict cursor to expose sqlite3-compatible lastrowid."""

    def __init__(self, cur: Any, lastrowid: Optional[int] = None) -> None:
        self._cur = cur
        self.lastrowid = lastrowid

    def fetchone(self) -> Any:
        return self._cur.fetchone()

    def fetchall(self) -> list[Any]:
        return self._cur.fetchall()

    def __iter__(self) -> Any:
        return iter(self._cur)


class PostgresCompatConnection:
    """Lightweight adapter so existing SQLite `?` queries run seamlessly on Supabase PostgreSQL."""

    def __init__(self, dsn: str) -> None:
        import psycopg
        from psycopg.rows import dict_row

        self._conn = psycopg.connect(dsn, row_factory=dict_row)

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> _PgCursorWrapper:
        pg_sql = sql.replace("?", "%s")
        stripped = pg_sql.lstrip().upper()
        lastrowid: Optional[int] = None
        if stripped.startswith("INSERT") and "RETURNING" not in stripped:
            pg_sql = f"{pg_sql.rstrip(';')} RETURNING id"
            cur = self._conn.execute(pg_sql, params)
            row = cur.fetchone()
            if row and "id" in row:
                lastrowid = row["id"]
            return _PgCursorWrapper(cur, lastrowid)
        cur = self._conn.execute(pg_sql, params)
        return _PgCursorWrapper(cur)

    def executemany(self, sql: str, seq_of_params: list[tuple[Any, ...]]) -> None:
        pg_sql = sql.replace("?", "%s")
        with self._conn.cursor() as cur:
            cur.executemany(pg_sql, seq_of_params)

    def commit(self) -> None:
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()


def _resolve_dsn(db_path: str) -> Optional[str]:
    """Return Postgres DSN if db_path is a Postgres URL or DATABASE_URL is configured for default DB."""
    if db_path.startswith(("postgres://", "postgresql://")):
        return db_path
    if db_path == DEFAULT_DB_PATH:
        env_url = os.environ.get("DATABASE_URL", "").strip()
        if env_url.startswith(("postgres://", "postgresql://")):
            return env_url
    return None


def get_connection(db_path: str = DEFAULT_DB_PATH) -> Any:
    """Open a PostgreSQL (Supabase) or SQLite connection with dict-like row access."""
    pg_dsn = _resolve_dsn(db_path)
    if pg_dsn:
        return PostgresCompatConnection(pg_dsn)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: str = DEFAULT_DB_PATH) -> None:
    """Create tables if they do not exist and populate initial simulation data."""
    if _resolve_dsn(db_path):
        # Schema and seed data are managed via Supabase migrations
        return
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
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                lat REAL,
                lng REAL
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
        migrate_schema(conn)
        seed_initial_data(conn)
        migrate_nationwide(conn)
    finally:
        conn.close()


def seed_initial_data(conn: sqlite3.Connection) -> None:
    """Insert realistic simulation seed data only when tables are empty."""
    user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if user_count == 0:
        demo_users = [
            ("admin", generate_password_hash("admin123"), "Petugas BPBD Nasional", "admin"),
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
                "Inisialisasi sistem pemantauan KARHUTLA Indonesia",
                json.dumps({"type": "noop"}),
            ),
        )

    conn.commit()


# ---------------------------------------------------------------------------
# Migrasi: dari cakupan Kalimantan ke seluruh Indonesia
# Seed awal tetap berisi data Kalimantan; migrasi di bawah memperluasnya. Karena dijalankan di jalur
# yang sama untuk database baru maupun lama, hasil akhirnya identik dan data pengguna tidak hilang.
# ---------------------------------------------------------------------------

def _column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    return any(row["name"] == column for row in conn.execute(f"PRAGMA table_info({table})"))


def migrate_schema(conn: sqlite3.Connection) -> None:
    """Tambahkan kolom koordinat (lat, lng) pada tabel reports untuk database versi lama."""
    for col in ("lat", "lng"):
        if not _column_exists(conn, "reports", col):
            conn.execute(f"ALTER TABLE reports ADD COLUMN {col} REAL")
    conn.commit()


def _add_region(conn: sqlite3.Connection, name: str, level: str, area: float, hot: int, status: str, parent: int) -> int:
    cur = conn.execute(
        "INSERT INTO regions (name, level, burned_area_ha, hotspot_count, status, parent_id) VALUES (?, ?, ?, ?, ?, ?)",
        (name, level, area, hot, status, parent),
    )
    return int(cur.lastrowid)


# (id, nama, tipe, lintang, bujur)
NATIONWIDE_NODES = [
    ("POSKO_PKU", "Posko BPBD Riau, Pekanbaru", "posko", 0.5071, 101.4478),
    ("AIR_SIAK", "Embung Sungai Siak", "water", 0.5640, 101.4300),
    ("API_RHL", "Titik Api Rokan Hilir", "hotspot", 1.9800, 100.9500),
    ("EVAK_PKU", "Posko Pengungsian Pekanbaru", "evacuation", 0.4800, 101.4000),
    ("POSKO_JMB", "Posko Manggala Agni Jambi", "posko", -1.6101, 103.6131),
    ("API_MJB", "Titik Api Muaro Jambi", "hotspot", -1.5400, 103.9000),
    ("AIR_BTG", "Sumber Air Sungai Batanghari", "water", -1.6300, 103.6500),
    ("POSKO_PLM", "Posko BPBD Sumsel, Palembang", "posko", -2.9761, 104.7754),
    ("API_OKI", "Titik Api Ogan Komering Ilir", "hotspot", -3.4500, 105.2000),
    ("AIR_MUS", "Embung Sungai Musi", "water", -2.9500, 104.7500),
    ("EVAK_PLM", "Posko Pengungsian Palembang", "evacuation", -2.9900, 104.7300),
    ("POSKO_PAL", "Posko BPBD Sulteng, Palu", "posko", -0.8917, 119.8707),
    ("API_POS", "Titik Api Poso", "hotspot", -1.3900, 120.7500),
    ("EVAK_PAL", "Posko Pengungsian Palu", "evacuation", -0.9000, 119.8400),
    ("POSKO_MRK", "Posko BPBD Papua Selatan, Merauke", "posko", -8.4932, 140.4018),
    ("AIR_MRO", "Sumber Air Sungai Maro", "water", -8.4900, 140.3900),
    ("API_MRK", "Titik Api Merauke", "hotspot", -8.6500, 140.7000),
    ("EVAK_MRK", "Posko Pengungsian Merauke", "evacuation", -8.5100, 140.4300),
    ("POSKO_KPG", "Posko BPBD NTT, Kupang", "posko", -10.1772, 123.6070),
    ("AIR_KPG", "Embung Kupang", "water", -10.2200, 123.5900),
    ("API_SMB", "Titik Api Sumba Timur", "hotspot", -9.9500, 120.2000),
    ("EVAK_KPG", "Posko Pengungsian Kupang", "evacuation", -10.1600, 123.6200),
]

# (asal, tujuan, jarak km). Ruas antar-posko adalah koridor logistik antar-pulau (estimasi).
NATIONWIDE_EDGES = [
    ("POSKO_PKU", "AIR_SIAK", 5.8), ("POSKO_PKU", "API_RHL", 215.0), ("AIR_SIAK", "API_RHL", 205.0),
    ("POSKO_PKU", "EVAK_PKU", 4.2),
    ("POSKO_JMB", "AIR_BTG", 3.5), ("POSKO_JMB", "API_MJB", 34.0), ("AIR_BTG", "API_MJB", 31.0),
    ("POSKO_PLM", "AIR_MUS", 4.0), ("POSKO_PLM", "API_OKI", 98.0), ("AIR_MUS", "API_OKI", 101.0),
    ("POSKO_PLM", "EVAK_PLM", 3.2),
    ("POSKO_PAL", "API_POS", 205.0), ("POSKO_PAL", "EVAK_PAL", 3.8),
    ("POSKO_MRK", "AIR_MRO", 4.5), ("POSKO_MRK", "API_MRK", 28.0), ("AIR_MRO", "API_MRK", 25.0),
    ("POSKO_MRK", "EVAK_MRK", 3.0),
    ("POSKO_KPG", "AIR_KPG", 7.5), ("AIR_KPG", "API_SMB", 365.0), ("POSKO_KPG", "API_SMB", 360.0),
    ("POSKO_KPG", "EVAK_KPG", 3.4),
    ("POSKO_PKU", "POSKO_JMB", 560.0), ("POSKO_JMB", "POSKO_PLM", 270.0),
    ("POSKO_PLM", "POSKO_PLK", 760.0), ("POSKO_SMR", "POSKO_PAL", 690.0),
    ("POSKO_BJB", "POSKO_KPG", 1900.0), ("POSKO_KPG", "POSKO_MRK", 1850.0),
]

# (pelapor, peran, lokasi, provinsi, tingkat, deskripsi, status, lintang, bujur)
NATIONWIDE_REPORTS = [
    ("Dimas Pratama (Warga)", "warga", "Rokan Hilir, Bagansiapiapi", "Riau", "Tinggi",
     "Api menjalar di lahan gambut dekat kebun sawit, asap menutupi jalan lintas.", "queued", 2.15, 100.82),
    ("Tim Manggala Agni 01", "relawan", "Ogan Komering Ilir, Tulung Selapan", "Sumatera Selatan", "Kritis",
     "Kebakaran lahan gambut luas, dibutuhkan pengeboman air dari udara.", "queued", -3.20, 105.00),
    ("Yohanes Gebze (Warga)", "warga", "Savana Taman Nasional Wasur", "Papua Selatan", "Sedang",
     "Titik api di savana, angin kencang mengarah ke kampung.", "queued", -8.62, 140.85),
    ("Maria Lalamentik (Warga)", "warga", "Savana Sumba Timur", "Nusa Tenggara Timur", "Rendah",
     "Kebakaran savana kecil, warga sudah memadamkan sebagian.", "queued", -9.90, 120.30),
    ("Rudi Hartono (Warga)", "warga", "Muaro Jambi, Sekernan", "Jambi", "Tinggi",
     "Asap tebal menutupi jalan lintas, jarak pandang sekitar 50 meter.", "verified", -1.52, 103.95),
]

LEGACY_REPORT_COORDS = {
    "Hutan Gambut Sebangau": (-2.3300, 113.8500),
    "Lahan Rasau Jaya": (-0.2300, 109.4000),
    "Kec. Jabiren Raya": (-2.5000, 114.0500),
}


def migrate_nationwide(conn: sqlite3.Connection) -> None:
    """Perluas data dari Kalimantan ke seluruh Indonesia. Aman dijalankan berulang (idempoten)."""
    # 1. Pohon wilayah: akar "Pulau Kalimantan" diubah menjadi "Indonesia".
    root = conn.execute("SELECT id, name FROM regions WHERE parent_id IS NULL ORDER BY id LIMIT 1").fetchone()
    if root and root["name"] == "Pulau Kalimantan":
        root_id = root["id"]
        conn.execute(
            "UPDATE regions SET name = 'Indonesia', level = 'Negara', status = 'Siaga Nasional' WHERE id = ?", (root_id,)
        )
        kal = _add_region(conn, "Pulau Kalimantan", "Pulau", 0.0, 0, "Siaga Darurat", root_id)
        conn.execute("UPDATE regions SET parent_id = ? WHERE parent_id = ? AND level = 'Provinsi'", (kal, root_id))

        sumatera = _add_region(conn, "Pulau Sumatera", "Pulau", 0.0, 0, "Siaga Darurat", root_id)
        riau = _add_region(conn, "Riau", "Provinsi", 0.0, 0, "Siaga Darurat", sumatera)
        _add_region(conn, "Kab. Rokan Hilir", "Kab/Kota", 31.5, 5, "Kritis", riau)
        _add_region(conn, "Kab. Bengkalis", "Kab/Kota", 22.8, 3, "Tinggi", riau)
        _add_region(conn, "Kota Dumai", "Kab/Kota", 6.1, 1, "Sedang", riau)
        jambi = _add_region(conn, "Jambi", "Provinsi", 0.0, 0, "Waspada", sumatera)
        _add_region(conn, "Kab. Muaro Jambi", "Kab/Kota", 26.4, 4, "Tinggi", jambi)
        _add_region(conn, "Kab. Tanjung Jabung Timur", "Kab/Kota", 11.9, 2, "Sedang", jambi)
        sumsel = _add_region(conn, "Sumatera Selatan", "Provinsi", 0.0, 0, "Siaga Darurat", sumatera)
        _add_region(conn, "Kab. Ogan Komering Ilir", "Kab/Kota", 38.7, 6, "Kritis", sumsel)
        _add_region(conn, "Kab. Musi Banyuasin", "Kab/Kota", 14.3, 2, "Tinggi", sumsel)

        sulawesi = _add_region(conn, "Pulau Sulawesi", "Pulau", 0.0, 0, "Waspada", root_id)
        sulteng = _add_region(conn, "Sulawesi Tengah", "Provinsi", 0.0, 0, "Waspada", sulawesi)
        _add_region(conn, "Kab. Poso", "Kab/Kota", 8.4, 1, "Sedang", sulteng)
        sulsel = _add_region(conn, "Sulawesi Selatan", "Provinsi", 0.0, 0, "Normal", sulawesi)
        _add_region(conn, "Kab. Luwu Utara", "Kab/Kota", 3.1, 1, "Rendah", sulsel)

        nusa = _add_region(conn, "Bali & Nusa Tenggara", "Pulau", 0.0, 0, "Waspada", root_id)
        ntt = _add_region(conn, "Nusa Tenggara Timur", "Provinsi", 0.0, 0, "Waspada", nusa)
        _add_region(conn, "Kab. Sumba Timur", "Kab/Kota", 5.2, 1, "Sedang", ntt)

        papua = _add_region(conn, "Pulau Papua", "Pulau", 0.0, 0, "Waspada", root_id)
        papsel = _add_region(conn, "Papua Selatan", "Provinsi", 0.0, 0, "Waspada", papua)
        _add_region(conn, "Kab. Merauke", "Kab/Kota", 21.7, 3, "Tinggi", papsel)

    # 2. Graf: simpul & ruas baru ditambahkan bila belum ada.
    existing_nodes = {r["id"] for r in conn.execute("SELECT id FROM graph_nodes")}
    for nid, name, ntype, lat, lng in NATIONWIDE_NODES:
        if nid not in existing_nodes:
            sx, sy = project_svg(lat, lng)
            conn.execute(
                "INSERT INTO graph_nodes (id, name, node_type, lat, lng, svg_x, svg_y) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (nid, name, ntype, lat, lng, sx, sy),
            )
            existing_nodes.add(nid)
    existing_edges = {frozenset((r["src"], r["dst"])) for r in conn.execute("SELECT src, dst FROM graph_edges")}
    for src, dst, km in NATIONWIDE_EDGES:
        if src in existing_nodes and dst in existing_nodes and frozenset((src, dst)) not in existing_edges:
            conn.execute("INSERT INTO graph_edges (src, dst, distance_km, status) VALUES (?, ?, ?, 'open')", (src, dst, km))
            existing_edges.add(frozenset((src, dst)))
    # Tampilan skematik kini berskala nasional, jadi seluruh posisi SVG dihitung ulang dari lat/lng.
    for row in conn.execute("SELECT id, lat, lng FROM graph_nodes").fetchall():
        sx, sy = project_svg(row["lat"], row["lng"])
        conn.execute("UPDATE graph_nodes SET svg_x = ?, svg_y = ? WHERE id = ?", (sx, sy, row["id"]))

    # 3. Laporan: beri koordinat pada laporan demo lama, lalu tambahkan laporan demo nasional.
    for loc, (lat, lng) in LEGACY_REPORT_COORDS.items():
        conn.execute("UPDATE reports SET lat = ?, lng = ? WHERE location_name = ? AND lat IS NULL", (lat, lng, loc))
    if conn.execute("SELECT COUNT(*) FROM reports WHERE location_name = ?", (NATIONWIDE_REPORTS[0][2],)).fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO reports (reporter_name, reporter_role, location_name, province, severity, description, status, lat, lng) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            NATIONWIDE_REPORTS,
        )

    # 4. Patroli: tambah unit nasional bila belum ada.
    if conn.execute("SELECT COUNT(*) FROM patrols WHERE unit_name = ?", ("Unit Echo - BPBD Riau",)).fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO patrols (unit_name, area_target, schedule_time, personnel_count, equipment, status) VALUES (?, ?, ?, ?, ?, ?)",
            [
                ("Unit Echo - BPBD Riau", "Rokan Hilir & Bengkalis (Gambut)", "06:00 - 12:00 WIB", 7, "2 Pompa Apung, Drone Termal", "Siaga"),
                ("Unit Foxtrot - Sumsel", "Ogan Komering Ilir", "12:00 - 18:00 WIB", 9, "1 Mobil Tangki 8000L, 600m Selang", "Siaga"),
            ],
        )
    conn.commit()


def _supabase_auth_config() -> Optional[tuple[str, str]]:
    """Return (SUPABASE_URL, SUPABASE_ANON_KEY) when configured."""
    url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    key = os.environ.get("SUPABASE_ANON_KEY", "").strip()
    if url and key:
        return url, key
    return None


def _supabase_auth_request(path: str, payload: dict[str, Any], url: str, key: str) -> tuple[int, dict[str, Any]]:
    """Perform a JSON POST request to Supabase Auth REST API with transient DNS retry."""
    body_bytes = json.dumps(payload).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "apikey": key,
        "Authorization": f"Bearer {key}",
    }
    last_err: Optional[Exception] = None
    for attempt in range(3):
        req = urllib.request.Request(f"{url}{path}", data=body_bytes, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8") or "{}"
            try:
                return exc.code, json.loads(err_body)
            except json.JSONDecodeError:
                return exc.code, {"msg": err_body}
        except (urllib.error.URLError, OSError) as exc:
            last_err = exc
            time.sleep(0.15 * (attempt + 1))

    # Fallback: resolve IPv4 explicitly in case AF_UNSPEC getaddrinfo hits EBUSY in serverless runtime
    try:
        from urllib.parse import urlparse
        import http.client
        import ssl

        parsed = urlparse(url)
        host = parsed.hostname or ""
        port = parsed.port or 443
        ip_addr = socket.gethostbyname(host)
        raw_sock = socket.create_connection((ip_addr, port), timeout=10)
        ssl_sock = ssl.create_default_context().wrap_socket(raw_sock, server_hostname=host)
        conn = http.client.HTTPSConnection(host, port=port, timeout=10)
        conn.sock = ssl_sock
        conn.request("POST", path, body=body_bytes, headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8") or "{}"
        conn.close()
        try:
            return resp.status, json.loads(raw)
        except json.JSONDecodeError:
            return resp.status, {"msg": raw}
    except Exception as exc:
        last_err = exc

    return 503, {"msg": f"Gagal terhubung ke layanan autentikasi: {last_err}"}


def authenticate_user(username: str, password: str, db_path: str = DEFAULT_DB_PATH) -> Optional[dict[str, Any]]:
    """Verify user credentials via Supabase Auth (when configured) or SQLite fallback."""
    sb = _supabase_auth_config() if db_path == DEFAULT_DB_PATH else None
    if sb:
        url, key = sb
        status, data = _supabase_auth_request(
            "/auth/v1/token?grant_type=password",
            {"email": username.strip(), "password": password},
            url,
            key,
        )
        if status != 200:
            return None
        user = data.get("user") or {}
        meta = user.get("user_metadata") or {}
        role = meta.get("role") if meta.get("role") in ("admin", "relawan", "warga") else "warga"
        email = user.get("email") or username.strip()
        full_name = (meta.get("full_name") or email.split("@")[0]).strip()
        return {
            "id": user.get("id"),
            "username": email,
            "email": email,
            "full_name": full_name,
            "role": role,
        }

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
    """Register a new user via Supabase Auth (when configured) or SQLite fallback."""
    if role not in ("admin", "relawan", "warga"):
        return False, "Peran pengguna tidak valid."

    sb = _supabase_auth_config() if db_path == DEFAULT_DB_PATH else None
    if sb:
        email = username.strip()
        if "@" not in email or "." not in email.split("@")[-1]:
            return False, "Masukkan alamat email yang valid."
        if len(password) < 6:
            return False, "Kata sandi minimal 6 karakter."
        url, key = sb
        status, data = _supabase_auth_request(
            "/auth/v1/signup",
            {
                "email": email,
                "password": password,
                "data": {"full_name": (full_name or email.split("@")[0]).strip(), "role": role},
            },
            url,
            key,
        )
        if status in (200, 201):
            if data.get("session") or data.get("access_token"):
                return True, "Registrasi berhasil."
            return True, "Registrasi berhasil. Cek email untuk verifikasi akun sebelum login."
        err_msg = data.get("msg") or data.get("error_description") or data.get("message") or "Registrasi gagal."
        return False, str(err_msg)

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
    except Exception as exc:
        if isinstance(exc, sqlite3.IntegrityError) or type(exc).__name__ in ("IntegrityError", "UniqueViolation"):
            return False, "Username sudah digunakan."
        raise
    finally:
        conn.close()
