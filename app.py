"""Flask web application for Smart Karhutla Indonesia."""

from __future__ import annotations
from datetime import datetime, date, timedelta, timezone
from functools import wraps
import json
import os
import re
import secrets
from typing import Any, Callable
from flask import Flask, has_request_context, jsonify, redirect, render_template, request, session, url_for

from database.db import DEFAULT_DB_PATH, authenticate_user, create_user, get_connection, init_db
from database.geo import INDONESIA_BOUNDS, PROVINCE_NAMES, PROVINCES, _haversine_km, nearest_province, parse_coordinates, provinces_payload
from structures import (
    ActivityStack,
    GraphNode,
    KarhutlaGraph,
    PatrolLinkedList,
    RegionNode,
    RegionTree,
    ReportQueue,
)


def _serialize_row(row: Any) -> dict[str, Any]:
    """Convert a database row to a dict with ISO-formatted datetime values."""
    data = dict(row)
    for key, val in data.items():
        if isinstance(val, (datetime, date)):
            data[key] = val.isoformat()
    return data


_PATROL_PROVINCE_HINTS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("kalteng", "kalimantan tengah", "sebangau", "jabiren", "palangka", "kapuas", "pulang pisau", "manggala agni"), "Kalimantan Tengah"),
    (("kalbar", "kalimantan barat", "rasau", "kubu raya", "ketapang", "pontianak"), "Kalimantan Barat"),
    (("kalsel", "kalimantan selatan", "syamsudin noor", "banjarbaru", "banjarmasin"), "Kalimantan Selatan"),
    (("kaltim", "kalimantan timur", "kutai", "samarinda", "balikpapan"), "Kalimantan Timur"),
    (("riau", "rokan", "bengkalis", "pekanbaru", "siak", "kampar"), "Riau"),
    (("sumsel", "sumatera selatan", "ogan", "palembang", "musi"), "Sumatera Selatan"),
    (("jambi", "tanjung jabung", "muaro jambi"), "Jambi"),
)


def _infer_patrol_province(patrol: dict[str, Any]) -> str:
    """Infer province name from patrol fields for provincial grouping."""
    explicit = (patrol.get("province") or "").strip()
    if explicit:
        return explicit
    haystack = f"{patrol.get('unit_name', '')} {patrol.get('area_target', '')}".lower()
    for prov in PROVINCE_NAMES:
        if prov.lower() in haystack:
            return prov
    for keywords, prov in _PATROL_PROVINCE_HINTS:
        if any(kw in haystack for kw in keywords):
            return prov
    return "Lainnya"


def _is_schedule_active_wib(schedule_time: str, now_wib: datetime | None = None) -> bool:
    """Return True if current WIB (UTC+7) time falls within 'HH:MM - HH:MM' schedule."""
    match = re.search(r"(\d{1,2}):(\d{2})\s*[-–]\s*(\d{1,2}):(\d{2})", schedule_time or "")
    if not match:
        return False
    sh, sm, eh, em = (int(match.group(i)) for i in range(1, 5))
    start_min = sh * 60 + sm
    end_min = eh * 60 + em
    if end_min == 0 and start_min > 0:
        end_min = 24 * 60
    if now_wib is None:
        now_wib = datetime.now(timezone(timedelta(hours=7)))
    cur_min = now_wib.hour * 60 + now_wib.minute
    if start_min <= end_min:
        return start_min <= cur_min < end_min
    return cur_min >= start_min or cur_min < end_min


_PROVINCE_GROUP_MAP: dict[str, str] = {name: group for name, _, _, group in PROVINCES}
_GROUP_NODE_NAMES: dict[str, str] = {
    "Sumatera": "Pulau Sumatera",
    "Jawa": "Pulau Jawa",
    "Bali & Nusa Tenggara": "Bali & Nusa Tenggara",
    "Kalimantan": "Pulau Kalimantan",
    "Sulawesi": "Pulau Sulawesi",
    "Maluku & Papua": "Pulau Papua",
}


class KarhutlaEngine:
    """In-memory data structure engine synchronized with SQLite."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self.report_queue = ReportQueue()
        self.activity_stack = ActivityStack()
        self.redo_stack = ActivityStack()
        self.patrol_list = PatrolLinkedList()
        self.region_tree = RegionTree()
        self.road_graph = KarhutlaGraph()

        # Isolated sandbox instances for the Data Structure Lab tab
        self.lab_stack = ActivityStack()
        self.lab_queue = ReportQueue()
        self.lab_list = PatrolLinkedList()
        self.lab_tree = RegionTree()
        self.lab_graph = KarhutlaGraph()
        self.reset_lab()
        self.reload_from_db()

    def sync_queue(self, conn: Any | None = None) -> None:
        own = conn is None
        if own:
            conn = get_connection(self.db_path)
        try:
            self.report_queue.clear()
            for row in conn.execute("SELECT * FROM reports WHERE status = 'queued' ORDER BY id ASC"):
                self.report_queue.enqueue(_serialize_row(row))
        finally:
            if own:
                conn.close()

    def sync_stack(self, conn: Any | None = None) -> None:
        own = conn is None
        if own:
            conn = get_connection(self.db_path)
        try:
            self.activity_stack.clear()
            for row in conn.execute("SELECT * FROM activity_logs ORDER BY id ASC"):
                item = _serialize_row(row)
                item["undo_payload"] = json.loads(item["undo_payload"])
                self.activity_stack.push(item)
        finally:
            if own:
                conn.close()

    def sync_patrols(self, conn: Any | None = None) -> None:
        own = conn is None
        if own:
            conn = get_connection(self.db_path)
        try:
            cur_item = self.patrol_list.current_patrol()
            cur_id = cur_item.get("id") if cur_item else None
            self.patrol_list.clear()
            for row in conn.execute("SELECT * FROM patrols ORDER BY id ASC"):
                self.patrol_list.insert_last(_serialize_row(row))
            if cur_id is not None and self.patrol_list.size() > 0:
                for _ in range(self.patrol_list.size()):
                    c = self.patrol_list.current_patrol()
                    if c and c.get("id") == cur_id:
                        break
                    self.patrol_list.next_repeat()
        finally:
            if own:
                conn.close()

    def sync_regions(self, conn: Any | None = None) -> None:
        own = conn is None
        if own:
            conn = get_connection(self.db_path)
        try:
            self.region_tree.clear()
            rows = conn.execute("SELECT * FROM regions ORDER BY id ASC").fetchall()
            nodes_by_id: dict[int, RegionNode] = {}
            for row in rows:
                node = RegionNode(
                    node_id=row["id"],
                    name=row["name"],
                    level=row["level"],
                    burned_area_ha=float(row["burned_area_ha"]),
                    hotspot_count=int(row["hotspot_count"]),
                    status=row["status"],
                    parent_id=row["parent_id"],
                )
                nodes_by_id[node.id] = node
            for node in nodes_by_id.values():
                if node.parent_id is None:
                    self.region_tree.set_root(node)
                elif node.parent_id in nodes_by_id:
                    nodes_by_id[node.parent_id].children.append(node)
        finally:
            if own:
                conn.close()

    def sync_graph(self, conn: Any | None = None) -> None:
        own = conn is None
        if own:
            conn = get_connection(self.db_path)
        try:
            self.road_graph.clear()
            for row in conn.execute("SELECT * FROM graph_nodes"):
                self.road_graph.add_node(
                    GraphNode(
                        node_id=row["id"],
                        name=row["name"],
                        node_type=row["node_type"],
                        lat=float(row["lat"]),
                        lng=float(row["lng"]),
                        svg_x=int(row["svg_x"]),
                        svg_y=int(row["svg_y"]),
                    )
                )
            for row in conn.execute("SELECT * FROM graph_edges"):
                self.road_graph.add_edge(row["src"], row["dst"], float(row["distance_km"]), row["status"])
        finally:
            if own:
                conn.close()

    def reload_from_db(self) -> None:
        """Load persistent SQLite/Postgres state into all 6 data structures."""
        conn = get_connection(self.db_path)
        try:
            self.sync_queue(conn)
            self.sync_stack(conn)
            self.redo_stack.clear()
            self.sync_patrols(conn)
            self.sync_regions(conn)
            self.sync_graph(conn)

            # Ensure provinces from existing reports exist in regions tree
            report_provs = [
                r["province"]
                for r in conn.execute("SELECT DISTINCT province FROM reports WHERE province IS NOT NULL AND province != ''")
            ]
        finally:
            conn.close()

        for prov in report_provs:
            self.ensure_province_in_tree(prov)

    def ensure_province_in_tree(self, province_name: str, status: str = "Waspada") -> RegionNode | None:
        """Ensure the island group and province node exist in DB and RegionTree."""
        prov = (province_name or "").strip()
        if not prov or prov not in PROVINCE_NAMES:
            return None
        all_nodes = self.region_tree.traverse_preorder_recursive()
        existing = next((n for n in all_nodes if n["name"].lower() == prov.lower() and n["level"] == "Provinsi"), None)
        if existing:
            return self.region_tree.find_by_id_recursive(existing["id"])

        group = _PROVINCE_GROUP_MAP.get(prov, "Kalimantan")
        island_name = _GROUP_NODE_NAMES.get(group, f"Pulau {group}")
        island = next(
            (
                n
                for n in all_nodes
                if n["level"] == "Pulau" and (n["name"].lower() == island_name.lower() or group.lower() in n["name"].lower())
            ),
            None,
        )

        conn = get_connection(self.db_path)
        try:
            if island is None:
                root_id = self.region_tree.root.id if self.region_tree.root else 1
                cur = conn.execute(
                    "INSERT INTO regions (name, level, burned_area_ha, hotspot_count, status, parent_id) "
                    "VALUES (?, 'Pulau', 0.0, 0, 'Waspada', ?)",
                    (island_name, root_id),
                )
                conn.commit()
                island_node = RegionNode(cur.lastrowid, island_name, "Pulau", 0.0, 0, "Waspada", root_id)
                self.region_tree.insert(root_id, island_node)
                island_id = island_node.id
            else:
                island_id = island["id"]

            cur = conn.execute(
                "INSERT INTO regions (name, level, burned_area_ha, hotspot_count, status, parent_id) "
                "VALUES (?, 'Provinsi', 0.0, 1, ?, ?)",
                (prov, status, island_id),
            )
            conn.commit()
            prov_node = RegionNode(cur.lastrowid, prov, "Provinsi", 0.0, 1, status, island_id)
            self.region_tree.insert(island_id, prov_node)
            return prov_node
        finally:
            conn.close()

    def push_activity(
        self, actor: str, action_type: str, summary: str, undo_payload: dict[str, Any], clear_redo: bool = True
    ) -> dict[str, Any]:
        """Persist activity log to SQLite and push onto ActivityStack."""
        conn = get_connection(self.db_path)
        try:
            cur = conn.execute(
                "INSERT INTO activity_logs (actor, action_type, summary, undo_payload) VALUES (?, ?, ?, ?)",
                (actor, action_type, summary, json.dumps(undo_payload, default=str)),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM activity_logs WHERE id = ?", (cur.lastrowid,)).fetchone()
            item = _serialize_row(row)
            item["undo_payload"] = undo_payload
            self.activity_stack.push(item)
            if clear_redo:
                self.redo_stack.clear()
                if has_request_context():
                    session.pop("redo_stack", None)
            return item
        finally:
            conn.close()

    def reset_lab(self) -> None:
        """Initialize or reset the Data Structure Lab playground."""
        self.lab_stack.clear()
        self.lab_stack.push({"id": 1, "label": "Buka Posko Palangka"})
        self.lab_stack.push({"id": 2, "label": "Kirim Pompa Sebangau"})

        self.lab_queue.clear()
        self.lab_queue.enqueue({"id": 1, "label": "Laporan Asap #1 (Sebangau)"})
        self.lab_queue.enqueue({"id": 2, "label": "Laporan Asap #2 (Jabiren)"})

        self.lab_list.clear()
        self.lab_list.insert_last({"id": 1, "label": "Patroli Pagi - Sektor A"})
        self.lab_list.insert_last({"id": 2, "label": "Patroli Siang - Sektor B"})
        self.lab_list.insert_last({"id": 3, "label": "Patroli Malam - Sektor C"})

        self.lab_tree.clear()
        root = RegionNode(1, "Kalimantan", "Pulau", 0.0, 0, "Siaga")
        kalteng = RegionNode(2, "Kalteng", "Provinsi", 10.0, 2, "Kritis", 1)
        kalbar = RegionNode(3, "Kalbar", "Provinsi", 5.0, 1, "Waspada", 1)
        sebangau = RegionNode(4, "Sebangau", "Kecamatan", 15.0, 3, "Kritis", 2)
        self.lab_tree.set_root(root)
        self.lab_tree.insert(1, kalteng)
        self.lab_tree.insert(1, kalbar)
        self.lab_tree.insert(2, sebangau)

        self.lab_graph.clear()
        self.lab_graph.add_node(GraphNode("A", "Posko A", "posko", -2.2, 113.9, 80, 120))
        self.lab_graph.add_node(GraphNode("B", "Embung B", "water", -2.25, 113.95, 220, 70))
        self.lab_graph.add_node(GraphNode("C", "Titik Api C", "hotspot", -2.3, 114.0, 360, 120))
        self.lab_graph.add_node(GraphNode("D", "Evakuasi D", "evacuation", -2.35, 114.05, 220, 190))
        self.lab_graph.add_edge("A", "B", 6.0, "open")
        self.lab_graph.add_edge("B", "C", 8.0, "open")
        self.lab_graph.add_edge("A", "D", 10.0, "open")
        self.lab_graph.add_edge("D", "C", 5.0, "open")


def create_app(db_path: str = DEFAULT_DB_PATH) -> Flask:
    """Create and configure the Flask application."""
    app = Flask(__name__, static_folder="public/static", static_url_path="/static")
    secret = os.environ.get("KARHUTLA_SECRET_KEY", "").strip()
    if not secret:
        if os.environ.get("VERCEL"):
            raise RuntimeError("KARHUTLA_SECRET_KEY wajib diset di environment Vercel.")
        secret = secrets.token_hex(32)
    app.secret_key = secret

    init_db(db_path)
    engine = KarhutlaEngine(db_path)
    app.config["ENGINE"] = engine
    app.config["DB_PATH"] = db_path

    def login_required(fn: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            if "user" not in session:
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Silakan login terlebih dahulu."}), 401
                return redirect(url_for("login"))
            return fn(*args, **kwargs)

        return wrapper

    def role_required(*roles: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            @wraps(fn)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                user = session.get("user")
                if not user:
                    return jsonify({"error": "Unauthorized"}), 401
                if user["role"] not in roles:
                    return jsonify({"error": f"Akses ditolak. Fitur ini khusus peran: {', '.join(roles)}."}), 403
                return fn(*args, **kwargs)

            return wrapper

        return decorator

    # -------------------- Auth & Page Routes --------------------
    @app.route("/")
    def index() -> Any:
        if "user" not in session:
            return redirect(url_for("login"))
        return redirect(url_for("dashboard"))

    @app.route("/login", methods=["GET", "POST"])
    def login() -> Any:
        if request.method == "POST":
            identifier = request.form.get("email") or request.form.get("username") or ""
            password = request.form.get("password", "")
            user = authenticate_user(identifier, password, db_path)
            if user:
                session["user"] = user
                return redirect(url_for("dashboard"))
            return render_template("login.html", error="Email atau kata sandi salah.")
        return render_template("login.html")

    @app.route("/register", methods=["GET", "POST"])
    def register() -> Any:
        if request.method == "GET":
            return render_template("login.html", active_tab="register")
        identifier = request.form.get("email") or request.form.get("username") or ""
        password = request.form.get("password", "")
        full_name = request.form.get("full_name", "") or identifier
        # Public self-registration is strictly restricted to 'warga' (BUG-001)
        ok, msg = create_user(identifier, password, full_name, "warga", db_path)
        if ok:
            return render_template("login.html", success=f"{msg} Silakan login.", active_tab="login")
        return render_template("login.html", error=msg, active_tab="register")

    @app.route("/logout")
    def logout() -> Any:
        session.pop("user", None)
        return redirect(url_for("login"))

    @app.route("/dashboard")
    @login_required
    def dashboard() -> Any:
        return render_template("dashboard.html", user=session["user"])

    # -------------------- Overview & Stats --------------------
    @app.route("/api/overview", methods=["GET"])
    @login_required
    def api_overview() -> Any:
        conn = get_connection(db_path)
        try:
            engine.sync_regions(conn)
            engine.sync_patrols(conn)
            engine.sync_stack(conn)
            all_reports = [_serialize_row(r) for r in conn.execute("SELECT * FROM reports ORDER BY id DESC").fetchall()]
            verified_count = sum(1 for r in all_reports if r["status"] == "verified")
            resolved_count = sum(1 for r in all_reports if r["status"] == "resolved")
        finally:
            conn.close()

        engine.report_queue.clear()
        for r in reversed(all_reports):
            if r["status"] == "queued":
                engine.report_queue.enqueue(dict(r))

        return jsonify(
            {
                "total_burned_ha_recursive": engine.region_tree.calculate_total_area_recursive(),
                "total_hotspots_recursive": engine.region_tree.count_hotspots_recursive(),
                "queued_reports_count": engine.report_queue.size(),
                "verified_reports_count": verified_count,
                "resolved_reports_count": resolved_count,
                "patrol_units_count": engine.patrol_list.size(),
                "stack_history_count": engine.activity_stack.size(),
                "graph_nodes_count": len(engine.road_graph.nodes),
                "all_reports": all_reports,
            }
        )

    def _recommend_nearest_posko(report: dict[str, Any]) -> dict[str, Any] | None:
        poskos = [n for n in engine.road_graph.nodes.values() if n.node_type == "posko"]
        if not poskos:
            return None
        lat, lng = report.get("lat"), report.get("lng")
        if lat is not None and lng is not None:
            best = min(poskos, key=lambda p: _haversine_km(float(lat), float(lng), p.lat, p.lng))
            dist = round(_haversine_km(float(lat), float(lng), best.lat, best.lng), 1)
            return {"id": best.id, "name": best.name, "distance_km": dist}
        return {"id": poskos[0].id, "name": poskos[0].name, "distance_km": None}

    # -------------------- Queue (Reports) & Stack (Undo/Redo) --------------------
    @app.route("/api/reports", methods=["GET"])
    @login_required
    def api_get_reports() -> Any:
        keyword = request.args.get("q", "")
        conn = get_connection(db_path)
        try:
            all_reports = [_serialize_row(r) for r in conn.execute("SELECT * FROM reports ORDER BY id DESC").fetchall()]
        finally:
            conn.close()
        engine.report_queue.clear()
        for r in reversed(all_reports):
            if r["status"] == "queued":
                engine.report_queue.enqueue(dict(r))
        queued = engine.report_queue.search(keyword) if keyword else engine.report_queue.display()
        for r in queued:
            r["recommended_posko"] = _recommend_nearest_posko(r)
        for r in all_reports:
            r["recommended_posko"] = _recommend_nearest_posko(r)
        return jsonify(
            {
                "queue": queued,
                "queue_size": engine.report_queue.size(),
                "all_reports": all_reports,
            }
        )

    @app.route("/api/meta", methods=["GET"])
    @login_required
    def api_meta() -> Any:
        """Metadata nasional: daftar 38 provinsi dan batas wilayah Indonesia (untuk peta & formulir)."""
        return jsonify({"provinces": provinces_payload(), "bounds": INDONESIA_BOUNDS})

    @app.route("/api/reports", methods=["POST"])
    @login_required
    def api_submit_report() -> Any:
        data = request.get_json(silent=True) or {}
        location_name = (data.get("location_name") or "").strip()[:120]
        province = (data.get("province") or "").strip()
        severity = (data.get("severity") or "Sedang").strip()
        description = (data.get("description") or "").strip()[:400]

        try:
            coords = parse_coordinates(data.get("lat"), data.get("lng"))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        lat, lng = coords if coords else (None, None)

        # Provinsi: pakai pilihan pelapor bila valid, jika tidak tentukan otomatis dari titik di peta.
        if province not in PROVINCE_NAMES:
            if coords:
                province = nearest_province(lat, lng)
            elif province:
                return jsonify({"error": "Provinsi tidak dikenali."}), 400
            else:
                province = "Kalimantan Tengah"
        if not location_name and coords:
            location_name = f"Titik {lat:.4f}, {lng:.4f}"
        if not location_name or not description:
            return jsonify({"error": "Nama lokasi dan deskripsi wajib diisi."}), 400
        if severity not in ("Rendah", "Sedang", "Tinggi", "Kritis"):
            severity = "Sedang"

        user = session["user"]
        conn = get_connection(db_path)
        try:
            cur = conn.execute(
                "INSERT INTO reports (reporter_name, reporter_role, location_name, province, severity, description, status, lat, lng) "
                "VALUES (?, ?, ?, ?, ?, ?, 'queued', ?, ?)",
                (user["full_name"], user["role"], location_name, province, severity, description, lat, lng),
            )
            conn.commit()
            report = _serialize_row(conn.execute("SELECT * FROM reports WHERE id = ?", (cur.lastrowid,)).fetchone())
        finally:
            conn.close()

        engine.report_queue.enqueue(report)
        engine.ensure_province_in_tree(province, status="Waspada" if severity in ("Rendah", "Sedang") else severity)
        engine.push_activity(
            user["username"],
            "ENQUEUE_REPORT",
            f"Laporan baru masuk antrean: {location_name} ({severity})",
            {"type": "delete_report", "report_id": report["id"]},
        )
        return jsonify(
            {
                "message": "Laporan masuk ke Queue antrean.",
                "report": report,
                "queue_position": engine.report_queue.size(),
            }
        ), 201

    def _complete_report_verification(report: dict[str, Any], user: dict[str, Any], summary_prefix: str) -> dict[str, Any]:
        conn = get_connection(db_path)
        try:
            conn.execute("UPDATE reports SET status = 'verified' WHERE id = ?", (report["id"],))
            conn.commit()
        finally:
            conn.close()

        report["status"] = "verified"
        engine.push_activity(
            user["username"],
            "DEQUEUE_VERIFY",
            f"{summary_prefix} #{report['id']}: {report['location_name']}",
            {"type": "requeue_report", "report": {**report, "status": "queued"}},
        )
        return report

    @app.route("/api/reports/process", methods=["POST"])
    @login_required
    @role_required("admin", "relawan")
    def api_process_next_report() -> Any:
        report = engine.report_queue.dequeue()
        if report is None:
            return jsonify({"error": "Antrean laporan (Queue) kosong."}), 404
        _complete_report_verification(report, session["user"], "Verifikasi antrean terdepan")
        return jsonify({"message": "Laporan terdepan berhasil diproses (Dequeue).", "report": report})

    @app.route("/api/reports/<int:report_id>/verify", methods=["POST"])
    @login_required
    @role_required("admin", "relawan")
    def api_verify_report_by_id(report_id: int) -> Any:
        report = engine.report_queue.remove_by_id(report_id)
        if report is None:
            conn = get_connection(db_path)
            try:
                row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
            finally:
                conn.close()
            if row is None:
                return jsonify({"error": "Laporan tidak ditemukan."}), 404
            row_dict = _serialize_row(row)
            if row_dict.get("status") != "queued":
                return jsonify({"error": f"Laporan #{report_id} sudah berstatus {row_dict.get('status')}."}), 400
            report = row_dict
        _complete_report_verification(report, session["user"], "Verifikasi laporan")
        return jsonify({"message": f"Laporan #{report_id} berhasil diverifikasi.", "report": report})

    def _redo_size() -> int:
        sess_redo = session.get("redo_stack") or []
        return max(len(sess_redo), engine.redo_stack.size())

    def _push_redo(item: dict[str, Any]) -> None:
        engine.redo_stack.push(item)
        compact = {
            "action_type": item.get("action_type"),
            "summary": item.get("summary"),
            "undo_payload": item.get("undo_payload"),
        }
        sess_redo = list(session.get("redo_stack") or [])
        sess_redo.append(compact)
        session["redo_stack"] = sess_redo[-10:]
        session.modified = True

    def _pop_redo() -> dict[str, Any] | None:
        sess_redo = list(session.get("redo_stack") or [])
        if sess_redo:
            item = sess_redo.pop()
            session["redo_stack"] = sess_redo
            session.modified = True
            engine.redo_stack.pop()
            return item
        return engine.redo_stack.pop()

    @app.route("/api/stack", methods=["GET"])
    @login_required
    def api_get_stack() -> Any:
        engine.sync_stack()
        keyword = request.args.get("q", "")
        raw_items = engine.activity_stack.search(keyword) if keyword else engine.activity_stack.display()
        items = [
            {**it, "actor": str(it.get("actor", "")).split("@", 1)[0]}
            for it in raw_items
        ]
        return jsonify({"items": items, "size": engine.activity_stack.size(), "redo_size": _redo_size()})

    @app.route("/api/undo", methods=["POST"])
    @login_required
    @role_required("admin", "relawan")
    def api_undo() -> Any:
        top = engine.activity_stack.pop()
        if top is None:
            return jsonify({"error": "Stack riwayat kosong, tidak ada aksi untuk di-Undo."}), 404

        payload = top.get("undo_payload") or {}
        action_type = payload.get("type", "noop")
        if action_type == "noop":
            # Push back init entry if it's the only base log
            engine.activity_stack.push(top)
            return jsonify({"error": "Tidak ada aksi operasional terbaru yang bisa di-Undo."}), 400

        conn = get_connection(db_path)
        try:
            conn.execute("DELETE FROM activity_logs WHERE id = ?", (top["id"],))
            if action_type == "requeue_report":
                rep = payload["report"]
                conn.execute("UPDATE reports SET status = 'queued' WHERE id = ?", (rep["id"],))
                engine.report_queue.prepend_front(rep)
            elif action_type == "delete_report":
                rep_id = payload["report_id"]
                conn.execute("DELETE FROM reports WHERE id = ?", (rep_id,))
                engine.report_queue.remove_by_id(rep_id)
            elif action_type == "toggle_edge":
                conn.execute(
                    "UPDATE graph_edges SET status = ? WHERE (src = ? AND dst = ?) OR (src = ? AND dst = ?)",
                    (payload["prev_status"], payload["src"], payload["dst"], payload["dst"], payload["src"]),
                )
                engine.road_graph.set_edge_status(payload["src"], payload["dst"], payload["prev_status"])
            elif action_type == "delete_region":
                conn.execute("DELETE FROM regions WHERE id = ?", (payload["region_id"],))
                conn.commit()
                engine.reload_from_db()
                return jsonify({"message": f"Undo berhasil: {top['summary']}", "undone": top})
            conn.commit()
        finally:
            conn.close()

        _push_redo(top)
        return jsonify({"message": f"Undo berhasil (Stack Pop): {top['summary']}", "undone": top, "redo_size": _redo_size()})

    @app.route("/api/redo", methods=["POST"])
    @login_required
    @role_required("admin", "relawan")
    def api_redo() -> Any:
        item = _pop_redo()
        if item is None:
            return jsonify({"error": "Tidak ada aksi untuk di-Redo."}), 404

        payload = item.get("undo_payload") or {}
        action_type = payload.get("type", "noop")
        user = session["user"]
        conn = get_connection(db_path)
        try:
            if action_type == "requeue_report":
                rep = payload["report"]
                engine.report_queue.remove_by_id(rep["id"])
                conn.execute("UPDATE reports SET status = 'verified' WHERE id = ?", (rep["id"],))
                conn.commit()
            elif action_type == "toggle_edge":
                new_status = "blocked" if payload["prev_status"] == "open" else "open"
                conn.execute(
                    "UPDATE graph_edges SET status = ? WHERE (src = ? AND dst = ?) OR (src = ? AND dst = ?)",
                    (new_status, payload["src"], payload["dst"], payload["dst"], payload["src"]),
                )
                engine.road_graph.set_edge_status(payload["src"], payload["dst"], new_status)
                conn.commit()
            else:
                conn.commit()
                return jsonify({"error": "Aksi ini tidak mendukung Redo otomatis."}), 400
        finally:
            conn.close()

        engine.push_activity(user["username"], item["action_type"], item["summary"], payload, clear_redo=False)
        return jsonify({"message": f"Redo berhasil: {item['summary']}", "redone": item, "redo_size": _redo_size()})

    # -------------------- Linked List (Patrols) --------------------
    @app.route("/api/patrols", methods=["GET"])
    @login_required
    def api_get_patrols() -> Any:
        engine.sync_patrols()
        keyword = request.args.get("q", "")
        raw_items = engine.patrol_list.search(keyword) if keyword else engine.patrol_list.display()
        now_wib = datetime.now(timezone(timedelta(hours=7)))
        items = [
            {
                **item,
                "province": _infer_patrol_province(item),
                "is_realtime_active": _is_schedule_active_wib(item.get("schedule_time", ""), now_wib),
            }
            for item in raw_items
        ]
        return jsonify(
            {
                "items": items,
                "size": engine.patrol_list.size(),
                "current": engine.patrol_list.current_patrol(),
                "server_time_wib": now_wib.strftime("%H:%M WIB"),
            }
        )

    @app.route("/api/patrols", methods=["POST"])
    @login_required
    @role_required("admin", "relawan")
    def api_add_patrol() -> Any:
        data = request.get_json(silent=True) or {}
        unit_name = (data.get("unit_name") or "").strip()
        area_target = (data.get("area_target") or "").strip()
        schedule_time = (data.get("schedule_time") or "08:00 - 14:00 WIB").strip()
        personnel_count = int(data.get("personnel_count") or 4)
        equipment = (data.get("equipment") or "Pompa Portabel").strip()
        position = data.get("position", "last")

        if not unit_name or not area_target:
            return jsonify({"error": "Nama unit dan target wilayah wajib diisi."}), 400
        if not re.match(r"^(?:[01]\d|2[0-3]):[0-5]\d\s*[-–]\s*(?:[01]\d|2[0-3]):[0-5]\d(?:\s*WIB)?$", schedule_time):
            return jsonify({"error": "Format jam patroli tidak valid. Gunakan format HH:MM - HH:MM WIB (00:00 - 23:59)."}), 400

        conn = get_connection(db_path)
        try:
            cur = conn.execute(
                "INSERT INTO patrols (unit_name, area_target, schedule_time, personnel_count, equipment, status) "
                "VALUES (?, ?, ?, ?, ?, 'Siaga')",
                (unit_name, area_target, schedule_time, personnel_count, equipment),
            )
            conn.commit()
            patrol = _serialize_row(conn.execute("SELECT * FROM patrols WHERE id = ?", (cur.lastrowid,)).fetchone())
        finally:
            conn.close()

        if position == "first":
            engine.patrol_list.insert_first(patrol)
        else:
            engine.patrol_list.insert_last(patrol)

        return jsonify({"message": "Jadwal patroli ditambahkan ke Linked List.", "patrol": patrol}), 201

    @app.route("/api/patrols/next", methods=["POST"])
    @login_required
    @role_required("admin", "relawan")
    def api_next_patrol() -> Any:
        nxt = engine.patrol_list.next_repeat()
        if nxt is None:
            return jsonify({"error": "Daftar patroli kosong."}), 404
        return jsonify({"message": "Berpindah ke jadwal patroli berikutnya (Repeat).", "current": nxt})

    @app.route("/api/patrols/<int:patrol_id>", methods=["DELETE"])
    @login_required
    @role_required("admin", "relawan")
    def api_delete_patrol(patrol_id: int) -> Any:
        removed = engine.patrol_list.delete(patrol_id)
        if removed is None:
            return jsonify({"error": "Jadwal patroli tidak ditemukan."}), 404
        conn = get_connection(db_path)
        try:
            conn.execute("DELETE FROM patrols WHERE id = ?", (patrol_id,))
            conn.commit()
        finally:
            conn.close()
        return jsonify({"message": "Jadwal patroli dihapus dari Linked List.", "removed": removed})

    # -------------------- Tree & Recursive (Regions) --------------------
    @app.route("/api/regions", methods=["GET"])
    @login_required
    def api_get_regions() -> Any:
        engine.sync_regions()
        keyword = request.args.get("q", "")
        return jsonify(
            {
                "tree": engine.region_tree.to_nested_dict(),
                "preorder": engine.region_tree.traverse_preorder_recursive(),
                "level_order": engine.region_tree.traverse_level_order(),
                "search_results": engine.region_tree.search_recursive(keyword) if keyword else [],
                "total_burned_ha": engine.region_tree.calculate_total_area_recursive(),
                "total_hotspots": engine.region_tree.count_hotspots_recursive(),
            }
        )

    @app.route("/api/regions", methods=["POST"])
    @login_required
    @role_required("admin", "relawan")
    def api_add_region() -> Any:
        data = request.get_json(silent=True) or {}
        parent_id = int(data.get("parent_id") or 1)
        name = (data.get("name") or "").strip()
        level = (data.get("level") or "Titik Api").strip()
        try:
            burned_area_ha = float(data.get("burned_area_ha") if data.get("burned_area_ha") not in (None, "") else 0.0)
            hotspot_count = int(data.get("hotspot_count") if data.get("hotspot_count") not in (None, "") else 1)
        except (TypeError, ValueError):
            return jsonify({"error": "Luas terbakar dan jumlah titik api harus berupa angka."}), 400
        status = (data.get("status") or "Waspada").strip()

        if not name:
            return jsonify({"error": "Nama wilayah/titik wajib diisi."}), 400
        if engine.region_tree.find_by_id_recursive(parent_id) is None:
            return jsonify({"error": "Parent wilayah tidak ditemukan."}), 404

        conn = get_connection(db_path)
        try:
            cur = conn.execute(
                "INSERT INTO regions (name, level, burned_area_ha, hotspot_count, status, parent_id) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (name, level, burned_area_ha, hotspot_count, status, parent_id),
            )
            conn.commit()
            new_id = cur.lastrowid
        finally:
            conn.close()

        node = RegionNode(new_id, name, level, burned_area_ha, hotspot_count, status, parent_id)
        engine.region_tree.insert(parent_id, node)
        engine.push_activity(
            session["user"]["username"],
            "ADD_REGION",
            f"Tambah simpul Tree: {name} ({burned_area_ha} ha)",
            {"type": "delete_region", "region_id": new_id},
        )
        return jsonify({"message": "Simpul wilayah ditambahkan ke Tree.", "node": node.to_dict()}), 201

    @app.route("/api/regions/<int:region_id>", methods=["DELETE"])
    @login_required
    @role_required("admin")
    def api_delete_region(region_id: int) -> Any:
        if region_id == 1:
            return jsonify({"error": "Root (Indonesia) tidak dapat dihapus."}), 400
        ok = engine.region_tree.delete(region_id)
        if not ok:
            return jsonify({"error": "Simpul wilayah tidak ditemukan."}), 404
        conn = get_connection(db_path)
        try:
            conn.execute("DELETE FROM regions WHERE id = ?", (region_id,))
            conn.commit()
        finally:
            conn.close()
        return jsonify({"message": "Simpul wilayah & sub-cabangnya dihapus dari Tree."})

    # -------------------- Graph (Map & Routing) --------------------
    @app.route("/api/graph", methods=["GET"])
    @login_required
    def api_get_graph() -> Any:
        engine.sync_graph()
        return jsonify(engine.road_graph.display())

    def _best_intermediate_water(start_id: str, hotspot_id: str) -> str | None:
        waters = [n for n in engine.road_graph.nodes.values() if n.node_type == "water"]
        best_id, best_dist = None, float("inf")
        for w in waters:
            leg1 = engine.road_graph.dijkstra_shortest_path(start_id, w.id)
            leg2 = engine.road_graph.dijkstra_shortest_path(w.id, hotspot_id)
            if leg1.get("found") and leg2.get("found"):
                total = float(leg1["total_distance_km"]) + float(leg2["total_distance_km"])
                if total < best_dist:
                    best_id, best_dist = w.id, total
        if best_id:
            return best_id
        ref = engine.road_graph.nodes.get(hotspot_id) or engine.road_graph.nodes.get(start_id)
        if ref and waters:
            return min(waters, key=lambda w: (w.lat - ref.lat) ** 2 + (w.lng - ref.lng) ** 2).id
        return None

    def _nearest_evacuation(hotspot_id: str) -> str | None:
        evacs = [n for n in engine.road_graph.nodes.values() if n.node_type == "evacuation"]
        best_id, best_dist = None, float("inf")
        for ev in evacs:
            leg = engine.road_graph.dijkstra_shortest_path(hotspot_id, ev.id)
            if leg.get("found") and float(leg["total_distance_km"]) < best_dist:
                best_id, best_dist = ev.id, float(leg["total_distance_km"])
        if best_id:
            return best_id
        ref = engine.road_graph.nodes.get(hotspot_id)
        if ref and evacs:
            return min(evacs, key=lambda ev: (ev.lat - ref.lat) ** 2 + (ev.lng - ref.lng) ** 2).id
        return None

    @app.route("/api/graph/route", methods=["GET"])
    @login_required
    def api_find_route() -> Any:
        waypoints_param = request.args.get("waypoints", "").strip()
        auto_detected: dict[str, Any] = {}
        compare_target = None
        if waypoints_param:
            waypoints = [w.strip() for w in waypoints_param.split(",") if w.strip()]
            dijkstra = engine.road_graph.dijkstra_multi_waypoint(waypoints)
            start_id = waypoints[0] if waypoints else "POSKO_PLK"
            compare_target = waypoints[-1] if len(waypoints) > 1 else None
        elif request.args.get("hotspot"):
            start_id = request.args.get("start", "POSKO_PLK")
            hotspot_id = request.args.get("hotspot", "API_SEB")
            compare_target = hotspot_id
            water_id = _best_intermediate_water(start_id, hotspot_id)
            evac_id = _nearest_evacuation(hotspot_id)
            waypoints = [w for w in (start_id, water_id, hotspot_id, evac_id) if w]
            dijkstra = engine.road_graph.dijkstra_multi_waypoint(waypoints)
            if water_id and water_id in engine.road_graph.nodes:
                auto_detected["water"] = {"id": water_id, "name": engine.road_graph.nodes[water_id].name}
            if evac_id and evac_id in engine.road_graph.nodes:
                auto_detected["evacuation"] = {"id": evac_id, "name": engine.road_graph.nodes[evac_id].name}
        else:
            start_id = request.args.get("start", "POSKO_PLK")
            end_id = request.args.get("end", "API_SEB")
            compare_target = end_id
            dijkstra = engine.road_graph.dijkstra_shortest_path(start_id, end_id)
        bfs_order = engine.road_graph.bfs(start_id)
        dfs_order = engine.road_graph.dfs_recursive(start_id)
        comparison = engine.road_graph.compare_algorithms(start_id, compare_target) if compare_target else {}
        return jsonify(
            {
                "dijkstra": dijkstra,
                "bfs": bfs_order,
                "dfs_recursive": dfs_order,
                "auto_detected": auto_detected,
                "comparison": comparison,
            }
        )

    @app.route("/api/iot/simulate", methods=["POST"])
    @login_required
    @role_required("admin", "relawan")
    def api_iot_simulate() -> Any:
        """Simulate virtual ESP32 + LoRa telemetry and optionally enqueue an alert report."""
        data = request.get_json(silent=True) or {}
        node_id = (data.get("node_id") or "API_SEB").strip()
        preset = (data.get("preset") or "Normal").strip()
        temp_c = float(data.get("temp_c") or 29.0)
        co_ppm = float(data.get("co_ppm") or 35.0)
        humidity_pct = float(data.get("humidity_pct") or 65.0)
        soil_pct = float(data.get("soil_moisture_pct") or 52.0)
        trigger_report = bool(data.get("trigger_report", False))

        node = engine.road_graph.nodes.get(node_id)
        if node is None:
            return jsonify({"error": "Node sensor tidak ditemukan pada Graph."}), 404

        telemetry = {
            "device": "ESP32-WROOM-32 + LoRa-SX1278",
            "node_id": node.id,
            "node_name": node.name,
            "preset": preset,
            "sensors": {
                "temp_c": round(temp_c, 1),
                "co_ppm": round(co_ppm, 1),
                "humidity_pct": round(humidity_pct, 1),
                "soil_moisture_pct": round(soil_pct, 1),
            },
            "alert_triggered": False,
        }

        if trigger_report or temp_c >= 45.0 or co_ppm >= 150.0:
            severity = "Kritis" if (temp_c >= 55.0 or co_ppm >= 300.0) else ("Tinggi" if co_ppm >= 150.0 else "Sedang")
            province = nearest_province(node.lat, node.lng)
            desc = (
                f"[Telemetri IoT ESP32 · {preset}] Suhu {temp_c:.1f}°C, Asap CO {co_ppm:.0f} ppm, "
                f"Kelembapan {humidity_pct:.0f}%, Tanah {soil_pct:.0f}%."
            )
            conn = get_connection(db_path)
            try:
                cur = conn.execute(
                    "INSERT INTO reports (reporter_name, reporter_role, location_name, province, severity, description, status, lat, lng) "
                    "VALUES (?, ?, ?, ?, ?, ?, 'queued', ?, ?)",
                    (f"Sensor {node.id}", "iot", node.name, province, severity, desc, node.lat, node.lng),
                )
                conn.commit()
                report = _serialize_row(conn.execute("SELECT * FROM reports WHERE id = ?", (cur.lastrowid,)).fetchone())
            finally:
                conn.close()
            engine.report_queue.enqueue(report)
            engine.ensure_province_in_tree(province, status="Waspada" if severity in ("Rendah", "Sedang") else severity)
            engine.push_activity(
                session["user"]["username"],
                "ENQUEUE_REPORT",
                f"Alert IoT ESP32 ({node.id}): {node.name} ({severity})",
                {"type": "delete_report", "report_id": report["id"]},
            )
            telemetry["alert_triggered"] = True
            telemetry["report"] = report
            return jsonify({"message": f"Alert IoT dari {node.name} masuk ke Queue antrean.", "telemetry": telemetry}), 201

        return jsonify({"message": f"Telemetri normal dari {node.name} diterima.", "telemetry": telemetry})

    @app.route("/api/graph/edge/toggle", methods=["POST"])
    @login_required
    @role_required("admin", "relawan")
    def api_toggle_edge() -> Any:
        data = request.get_json(silent=True) or {}
        src = data.get("src", "")
        dst = data.get("dst", "")
        new_status = data.get("status", "blocked")
        if new_status not in ("open", "blocked"):
            return jsonify({"error": "Status jalur harus 'open' atau 'blocked'."}), 400
        prev_status = "open" if new_status == "blocked" else "blocked"

        if not engine.road_graph.set_edge_status(src, dst, new_status):
            return jsonify({"error": "Jalur tidak ditemukan pada Graph."}), 404

        conn = get_connection(db_path)
        try:
            conn.execute(
                "UPDATE graph_edges SET status = ? WHERE (src = ? AND dst = ?) OR (src = ? AND dst = ?)",
                (new_status, src, dst, dst, src),
            )
            conn.commit()
        finally:
            conn.close()

        engine.push_activity(
            session["user"]["username"],
            "TOGGLE_EDGE",
            f"Ubah status jalur {src} ↔ {dst} menjadi {new_status}",
            {"type": "toggle_edge", "src": src, "dst": dst, "prev_status": prev_status},
        )
        return jsonify({"message": f"Status jalur {src} ↔ {dst} diubah menjadi {new_status}."})

    @app.route("/api/graph/edge", methods=["POST"])
    @login_required
    @role_required("admin")
    def api_add_edge() -> Any:
        data = request.get_json(silent=True) or {}
        src = data.get("src", "")
        dst = data.get("dst", "")
        distance_km = float(data.get("distance_km") or 10.0)
        if not engine.road_graph.add_edge(src, dst, distance_km, "open"):
            return jsonify({"error": "Simpul asal/tujuan tidak valid."}), 400
        conn = get_connection(db_path)
        try:
            conn.execute(
                "DELETE FROM graph_edges WHERE (src = ? AND dst = ?) OR (src = ? AND dst = ?)",
                (src, dst, dst, src),
            )
            conn.execute(
                "INSERT INTO graph_edges (src, dst, distance_km, status) VALUES (?, ?, ?, 'open')",
                (src, dst, distance_km),
            )
            conn.commit()
        finally:
            conn.close()
        return jsonify({"message": f"Jalur baru {src} ↔ {dst} ({distance_km} km) ditambahkan."}), 201

    # -------------------- Lab Struktur Data (Testing Playground) --------------------
    @app.route("/api/lab/state", methods=["GET"])
    @login_required
    def api_lab_state() -> Any:
        return jsonify(
            {
                "stack": engine.lab_stack.display(),
                "queue": engine.lab_queue.display(),
                "linked_list": engine.lab_list.display(),
                "tree": engine.lab_tree.to_nested_dict(),
                "tree_preorder": engine.lab_tree.traverse_preorder_recursive(),
                "tree_total_area": engine.lab_tree.calculate_total_area_recursive(),
                "graph": engine.lab_graph.display(),
            }
        )

    @app.route("/api/lab/reset", methods=["POST"])
    @login_required
    def api_lab_reset() -> Any:
        engine.reset_lab()
        return jsonify({"message": "Lab Struktur Data berhasil di-reset ke kondisi awal."})

    @app.route("/api/lab/action", methods=["POST"])
    @login_required
    def api_lab_action() -> Any:
        data = request.get_json(silent=True) or {}
        structure = data.get("structure")
        op = data.get("op")
        val = (data.get("value") or "").strip()

        if structure == "stack":
            if op == "push":
                item = {"id": engine.lab_stack.size() + 1, "label": val or f"Aksi #{engine.lab_stack.size() + 1}"}
                engine.lab_stack.push(item)
                return jsonify({"result": f"Push berhasil: {item['label']}", "items": engine.lab_stack.display()})
            if op == "pop":
                popped = engine.lab_stack.pop()
                return jsonify({"result": f"Pop: {popped['label'] if popped else 'Stack kosong'}", "items": engine.lab_stack.display()})
            if op == "peek":
                top = engine.lab_stack.peek()
                return jsonify({"result": f"Peek: {top['label'] if top else 'Stack kosong'}", "items": engine.lab_stack.display()})

        elif structure == "queue":
            if op == "enqueue":
                item = {"id": engine.lab_queue.size() + 1, "label": val or f"Laporan #{engine.lab_queue.size() + 1}"}
                engine.lab_queue.enqueue(item)
                return jsonify({"result": f"Enqueue berhasil: {item['label']}", "items": engine.lab_queue.display()})
            if op == "dequeue":
                deq = engine.lab_queue.dequeue()
                return jsonify({"result": f"Dequeue: {deq['label'] if deq else 'Queue kosong'}", "items": engine.lab_queue.display()})
            if op == "peek":
                front = engine.lab_queue.peek()
                return jsonify({"result": f"Front/Peek: {front['label'] if front else 'Queue kosong'}", "items": engine.lab_queue.display()})

        elif structure == "linked_list":
            if op == "insert_last":
                new_id = max((x["id"] for x in engine.lab_list.display()), default=0) + 1
                item = {"id": new_id, "label": val or f"Patroli #{new_id}"}
                engine.lab_list.insert_last(item)
                return jsonify({"result": f"Insert Last: {item['label']}", "items": engine.lab_list.display()})
            if op == "insert_first":
                new_id = max((x["id"] for x in engine.lab_list.display()), default=0) + 1
                item = {"id": new_id, "label": val or f"Patroli Prioritas #{new_id}"}
                engine.lab_list.insert_first(item)
                return jsonify({"result": f"Insert First: {item['label']}", "items": engine.lab_list.display()})
            if op == "next_repeat":
                nxt = engine.lab_list.next_repeat()
                return jsonify({"result": f"Repeat Cursor → {nxt['label'] if nxt else 'Kosong'}", "items": engine.lab_list.display()})
            if op == "delete_id":
                if not val:
                    cur = engine.lab_list.current_patrol()
                    if cur is None:
                        return jsonify({"error": "Linked List kosong."}), 404
                    rem = engine.lab_list.delete(cur["id"])
                    return jsonify({"result": f"Delete CUR (#{cur['id']} {cur['label']}): {'Berhasil' if rem else 'Tidak ditemukan'}", "items": engine.lab_list.display()})
                if not val.isdigit() or int(val) <= 0:
                    return jsonify({"error": "Masukkan angka ID patroli yang valid (contoh: 1), atau kosongkan untuk hapus CUR."}), 400
                target_id = int(val)
                rem = engine.lab_list.delete(target_id)
                return jsonify({"result": f"Delete ID {target_id}: {'Berhasil' if rem else 'Tidak ditemukan'}", "items": engine.lab_list.display()})

        elif structure == "tree":
            if op == "search":
                if not val:
                    return jsonify({"error": "Masukkan kata kunci wilayah untuk dicari."}), 400
                matches = engine.lab_tree.search_recursive(val)
                names = ", ".join(m["name"] for m in matches)
                suffix = f" ({names})" if names else ""
                return jsonify({"result": f"Cari Rekursif '{val}': {len(matches)} simpul ditemukan{suffix}", "matches": matches})
            if op == "preorder":
                order = engine.lab_tree.traverse_preorder_recursive()
                return jsonify({"result": " → ".join(n["name"] for n in order), "order": order})
            if op == "level_order":
                order = engine.lab_tree.traverse_level_order()
                return jsonify({"result": " → ".join(n["name"] for n in order), "order": order})

        elif structure == "graph":
            start_node = data.get("start", "A")
            end_node = data.get("end", "C")
            if op == "dijkstra":
                res = engine.lab_graph.dijkstra_shortest_path(start_node, end_node)
                route_txt = " → ".join(res["path"]) if res["path"] else "Tidak ada jalur"
                return jsonify({"result": f"Dijkstra {start_node}→{end_node}: {route_txt} ({res['total_distance_km']} km)", "route": res})
            if op == "bfs":
                order = engine.lab_graph.bfs(start_node)
                return jsonify({"result": f"BFS dari {start_node}: {' → '.join(order)}"})
            if op == "dfs":
                order = engine.lab_graph.dfs_recursive(start_node)
                return jsonify({"result": f"DFS Rekursif dari {start_node}: {' → '.join(order)}"})

        return jsonify({"error": "Operasi Lab tidak dikenali."}), 400

    @app.errorhandler(404)
    def handle_404(_err: Any) -> Any:
        if request.path.startswith("/api/"):
            return jsonify({"error": "Endpoint tidak ditemukan."}), 404
        return render_template("error.html", code=404, title="Halaman tidak ditemukan", message="Alamat yang Anda buka tidak tersedia atau sudah dipindahkan."), 404

    @app.errorhandler(405)
    def handle_405(_err: Any) -> Any:
        if request.path.startswith("/api/"):
            return jsonify({"error": "Metode HTTP tidak diizinkan."}), 405
        return render_template("error.html", code=405, title="Metode tidak diizinkan", message="Permintaan ini tidak didukung untuk halaman tersebut."), 405

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True, port=5000)
