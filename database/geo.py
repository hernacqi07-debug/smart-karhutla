"""Data geografi Indonesia: 38 provinsi, batas wilayah, dan penentuan provinsi terdekat dari koordinat.

Titik pusat provinsi bersifat perkiraan (centroid kasar). Dipakai sebagai nilai awal otomatis saat
pelapor menandai titik di peta; pelapor tetap dapat mengubah provinsi secara manual.
"""

from __future__ import annotations
from math import asin, cos, radians, sin, sqrt
from typing import Optional

# Batas kotak (bounding box) wilayah Indonesia, sedikit longgar agar pulau terluar tetap masuk.
INDONESIA_BOUNDS = {"south": -11.5, "north": 6.5, "west": 94.5, "east": 141.5}

# (nama provinsi, lintang, bujur, kelompok pulau)
PROVINCES: list[tuple[str, float, float, str]] = [
    # Sumatera
    ("Aceh", 4.70, 96.75, "Sumatera"),
    ("Sumatera Utara", 2.10, 99.05, "Sumatera"),
    ("Sumatera Barat", -0.95, 100.35, "Sumatera"),
    ("Riau", 0.55, 101.80, "Sumatera"),
    ("Kepulauan Riau", 1.10, 104.20, "Sumatera"),
    ("Jambi", -1.60, 102.70, "Sumatera"),
    ("Sumatera Selatan", -3.20, 104.20, "Sumatera"),
    ("Kepulauan Bangka Belitung", -2.40, 106.50, "Sumatera"),
    ("Bengkulu", -3.80, 102.30, "Sumatera"),
    ("Lampung", -4.90, 105.00, "Sumatera"),
    # Jawa
    ("DKI Jakarta", -6.20, 106.85, "Jawa"),
    ("Banten", -6.40, 106.10, "Jawa"),
    ("Jawa Barat", -6.90, 107.60, "Jawa"),
    ("Jawa Tengah", -7.20, 110.20, "Jawa"),
    ("DI Yogyakarta", -7.88, 110.40, "Jawa"),
    ("Jawa Timur", -7.60, 112.20, "Jawa"),
    # Bali & Nusa Tenggara
    ("Bali", -8.40, 115.20, "Bali & Nusa Tenggara"),
    ("Nusa Tenggara Barat", -8.60, 117.40, "Bali & Nusa Tenggara"),
    ("Nusa Tenggara Timur", -9.60, 121.30, "Bali & Nusa Tenggara"),
    # Kalimantan
    ("Kalimantan Barat", -0.10, 111.00, "Kalimantan"),
    ("Kalimantan Tengah", -1.60, 113.40, "Kalimantan"),
    ("Kalimantan Selatan", -3.10, 115.30, "Kalimantan"),
    ("Kalimantan Timur", 0.50, 116.40, "Kalimantan"),
    ("Kalimantan Utara", 3.10, 116.40, "Kalimantan"),
    # Sulawesi
    ("Sulawesi Utara", 1.00, 124.50, "Sulawesi"),
    ("Gorontalo", 0.60, 122.40, "Sulawesi"),
    ("Sulawesi Tengah", -1.40, 121.40, "Sulawesi"),
    ("Sulawesi Barat", -2.50, 119.30, "Sulawesi"),
    ("Sulawesi Selatan", -3.70, 120.00, "Sulawesi"),
    ("Sulawesi Tenggara", -4.10, 122.10, "Sulawesi"),
    # Maluku & Papua
    ("Maluku", -3.20, 129.50, "Maluku & Papua"),
    ("Maluku Utara", 1.00, 127.80, "Maluku & Papua"),
    ("Papua Barat", -1.40, 133.20, "Maluku & Papua"),
    ("Papua Barat Daya", -1.10, 131.50, "Maluku & Papua"),
    ("Papua", -3.40, 139.80, "Maluku & Papua"),
    ("Papua Tengah", -3.90, 136.00, "Maluku & Papua"),
    ("Papua Pegunungan", -4.20, 139.00, "Maluku & Papua"),
    ("Papua Selatan", -6.90, 139.50, "Maluku & Papua"),
]

PROVINCE_NAMES = {p[0] for p in PROVINCES}

# Skala proyeksi untuk tampilan skematik (viewBox 700 x 420).
_SVG_W, _SVG_H = 700, 420
_SVG_PAD_X, _SVG_PAD_Y = 40, 40


def in_indonesia(lat: float, lng: float) -> bool:
    """Cek apakah koordinat berada di dalam kotak batas Indonesia."""
    b = INDONESIA_BOUNDS
    return b["south"] <= lat <= b["north"] and b["west"] <= lng <= b["east"]


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    dlat, dlng = radians(lat2 - lat1), radians(lng2 - lng1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlng / 2) ** 2
    return 6371.0 * 2 * asin(sqrt(a))


def nearest_province(lat: float, lng: float) -> str:
    """Provinsi dengan titik pusat terdekat dari koordinat (perkiraan)."""
    return min(PROVINCES, key=lambda p: _haversine_km(lat, lng, p[1], p[2]))[0]


def project_svg(lat: float, lng: float) -> tuple[int, int]:
    """Proyeksi equirectangular sederhana ke koordinat SVG (viewBox 700x420)."""
    b = INDONESIA_BOUNDS
    x = _SVG_PAD_X + (lng - b["west"]) / (b["east"] - b["west"]) * (_SVG_W - 2 * _SVG_PAD_X)
    y = _SVG_PAD_Y + (b["north"] - lat) / (b["north"] - b["south"]) * (_SVG_H - 2 * _SVG_PAD_Y)
    return round(x), round(y)


def provinces_payload() -> list[dict]:
    """Daftar provinsi untuk dikirim ke frontend."""
    return [{"name": n, "lat": la, "lng": lo, "group": g} for n, la, lo, g in PROVINCES]


def parse_coordinates(lat_raw: object, lng_raw: object) -> Optional[tuple[float, float]]:
    """Ubah input mentah menjadi (lat, lng); None bila kosong; ValueError bila tidak valid."""
    if lat_raw in (None, "") and lng_raw in (None, ""):
        return None
    try:
        lat, lng = float(lat_raw), float(lng_raw)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ValueError("Koordinat tidak valid.") from exc
    if not in_indonesia(lat, lng):
        raise ValueError("Titik berada di luar wilayah Indonesia.")
    return lat, lng
