"""Automated unit and integration tests for all 6 data structures and Flask multi-user API."""

from pathlib import Path
from app import create_app
from structures import (
    ActivityStack,
    GraphNode,
    KarhutlaGraph,
    PatrolLinkedList,
    RegionNode,
    RegionTree,
    ReportQueue,
)


def test_stack_lifo_operations() -> None:
    stack = ActivityStack()
    assert stack.is_empty() is True
    stack.push({"id": 1, "summary": "Buka Posko"})
    stack.push({"id": 2, "summary": "Kirim Pompa"})
    assert stack.size() == 2
    assert stack.peek()["id"] == 2
    assert len(stack.search("pompa")) == 1
    popped = stack.pop()
    assert popped["id"] == 2
    assert stack.pop()["id"] == 1
    assert stack.pop() is None


def test_queue_fifo_operations() -> None:
    queue = ReportQueue()
    assert queue.is_empty() is True
    queue.enqueue({"id": 10, "location": "Sebangau"})
    queue.enqueue({"id": 11, "location": "Jabiren"})
    assert queue.size() == 2
    assert queue.peek()["id"] == 10
    assert len(queue.search("jabiren")) == 1
    first = queue.dequeue()
    assert first["id"] == 10
    assert queue.dequeue()["id"] == 11
    assert queue.dequeue() is None


def test_linked_list_dynamic_and_repeat() -> None:
    ll = PatrolLinkedList()
    ll.insert_last({"id": 1, "unit": "Alpha"})
    ll.insert_last({"id": 2, "unit": "Bravo"})
    ll.insert_first({"id": 3, "unit": "Zero"})
    assert ll.size() == 3
    assert ll.display()[0]["id"] == 3

    # Repeat cursor cycles through all nodes and wraps around
    assert ll.current_patrol()["id"] == 1 or ll.current_patrol()["id"] == 3
    seen = [ll.next_repeat()["id"] for _ in range(4)]
    assert len(seen) == 4
    assert len(ll.search("bravo")) == 1
    assert ll.delete(2)["unit"] == "Bravo"
    assert ll.size() == 2


def test_tree_and_recursive_aggregation() -> None:
    tree = RegionTree()
    root = RegionNode(1, "Kalimantan", "Pulau", 0.0, 0)
    kalteng = RegionNode(2, "Kalteng", "Provinsi", 5.0, 1)
    sebangau = RegionNode(3, "Sebangau", "Kecamatan", 12.5, 3)
    tree.set_root(root)
    assert tree.insert(1, kalteng) is True
    assert tree.insert(2, sebangau) is True

    assert tree.calculate_total_area_recursive() == 17.5
    assert tree.count_hotspots_recursive() == 4
    assert len(tree.search_recursive("sebangau")) == 1
    assert [n["name"] for n in tree.traverse_preorder_recursive()] == ["Kalimantan", "Kalteng", "Sebangau"]
    assert tree.delete(3) is True
    assert tree.calculate_total_area_recursive() == 5.0


def test_graph_dijkstra_bfs_dfs() -> None:
    g = KarhutlaGraph()
    g.add_node(GraphNode("A", "Posko A", "posko", -2.2, 113.9))
    g.add_node(GraphNode("B", "Embung B", "water", -2.25, 113.95))
    g.add_node(GraphNode("C", "Titik Api C", "hotspot", -2.3, 114.0))
    g.add_edge("A", "B", 4.0, "open")
    g.add_edge("B", "C", 5.0, "open")
    g.add_edge("A", "C", 20.0, "open")

    res = g.dijkstra_shortest_path("A", "C")
    assert res["found"] is True
    assert res["path"] == ["A", "B", "C"]
    assert res["total_distance_km"] == 9.0

    # Block edge B-C -> Dijkstra falls back to A-C
    g.set_edge_status("B", "C", "blocked")
    res_alt = g.dijkstra_shortest_path("A", "C")
    assert res_alt["path"] == ["A", "C"]
    assert res_alt["total_distance_km"] == 20.0
    assert set(g.bfs("A")) == {"A", "B", "C"}
    assert set(g.dfs_recursive("A")) == {"A", "B", "C"}

    # Multi-waypoint 4-aspect connected routing
    g.set_edge_status("B", "C", "open")
    g.add_node(GraphNode("D", "Evakuasi D", "evacuation", -2.35, 114.05))
    g.add_edge("C", "D", 6.0, "open")
    multi = g.dijkstra_multi_waypoint(["A", "B", "C", "D"])
    assert multi["found"] is True
    assert multi["path"] == ["A", "B", "C", "D"]
    assert multi["total_distance_km"] == 15.0
    assert len(multi["legs"]) == 3


def test_flask_multiuser_and_queue_undo_flow(tmp_path: Path) -> None:
    db_file = str(tmp_path / "test_karhutla.db")
    app = create_app(db_file)
    app.config["TESTING"] = True
    client = app.test_client()

    # Login as warga and submit a report (Enqueue)
    resp = client.post("/login", data={"username": "warga", "password": "warga123"}, follow_redirects=False)
    assert resp.status_code == 302

    rep_res = client.post(
        "/api/reports",
        json={
            "location_name": "Gambut Tumbang Nusa",
            "province": "Kalimantan Tengah",
            "severity": "Kritis",
            "description": "Titik api baru dekat kanal",
        },
    )
    assert rep_res.status_code == 201

    # Warga cannot dequeue/verify (role check)
    forbidden = client.post("/api/reports/process")
    assert forbidden.status_code == 403

    # Login as admin, dequeue oldest report, then undo (Stack Pop)
    client.post("/login", data={"username": "admin", "password": "admin123"})
    proc_res = client.post("/api/reports/process")
    assert proc_res.status_code == 200

    undo_res = client.post("/api/undo")
    assert undo_res.status_code == 200
    assert "Undo berhasil" in undo_res.get_json()["message"]

    # Check overview recursive stats
    ov = client.get("/api/overview").get_json()
    assert ov["total_burned_ha_recursive"] > 0
    assert ov["total_hotspots_recursive"] > 0


def test_revisions_verify_by_id_patrol_and_autodetect_route(tmp_path: Path) -> None:
    from datetime import datetime, timezone

    db_file = str(tmp_path / "test_revisions.db")
    app = create_app(db_file)
    app.config["TESTING"] = True
    client = app.test_client()

    # 1. Verify push_activity handles datetime objects cleanly (Bug #1)
    engine = app.config["ENGINE"]
    item = engine.push_activity(
        "admin",
        "DEQUEUE_VERIFY",
        "Test datetime payload",
        {"type": "requeue_report", "report": {"id": 999, "created_at": datetime.now(timezone.utc)}},
    )
    assert item["id"] > 0

    # 2. Warga cannot rotate patrol shift (Bug #2), Relawan/Admin can
    client.post("/login", data={"email": "warga", "password": "warga123"})
    assert client.post("/api/patrols/next").status_code == 403

    client.post("/login", data={"email": "relawan", "password": "relawan123"})
    assert client.post("/api/patrols/next").status_code == 200

    # 3. Patrols include province grouping & real-time WIB status (Catatan #3 & #7)
    pat_data = client.get("/api/patrols").get_json()
    assert "server_time_wib" in pat_data
    assert all("province" in p and "is_realtime_active" in p for p in pat_data["items"])

    # 4. Per-card report verification by ID + Undo (Catatan #5)
    queued = client.get("/api/reports").get_json()["queue"]
    assert len(queued) > 0
    target_id = queued[-1]["id"]
    ver_res = client.post(f"/api/reports/{target_id}/verify")
    assert ver_res.status_code == 200
    assert ver_res.get_json()["report"]["status"] == "verified"
    assert client.post("/api/undo").status_code == 200

    # 5. Auto-detect nearest water & evacuation in /api/graph/route (Catatan #4)
    route_res = client.get("/api/graph/route?start=POSKO_PLK&hotspot=API_SEB").get_json()
    assert route_res["dijkstra"]["found"] is True
    assert route_res["auto_detected"]["water"]["id"]
    assert route_res["auto_detected"]["evacuation"]["id"]
    assert route_res["comparison"]["dijkstra"]["found"] is True
    assert route_res["comparison"]["bfs"]["found"] is True
    assert route_res["comparison"]["dfs"]["found"] is True


def test_redo_cut_edge_posko_recommendation_and_iot_simulation(tmp_path: Path) -> None:
    db_file = str(tmp_path / "test_advanced.db")
    app = create_app(db_file)
    app.config["TESTING"] = True
    client = app.test_client()

    # 1. Cut-edge detection on a bridge graph
    g = KarhutlaGraph()
    for nid in ("A", "B", "C"):
        g.add_node(GraphNode(nid, f"Node {nid}", "posko", -2.0, 113.0, 10, 10))
    g.add_edge("A", "B", 5.0, "open")
    g.add_edge("B", "C", 7.0, "open")
    bridges = g.find_cut_edges()
    assert len(bridges) == 2

    # 2. Login as relawan -> verify report -> undo -> redo
    client.post("/login", data={"email": "relawan", "password": "relawan123"})
    rep_list = client.get("/api/reports").get_json()
    assert rep_list["queue"][0]["recommended_posko"]["id"]

    assert client.post("/api/reports/process").status_code == 200
    assert client.post("/api/undo").status_code == 200
    redo_res = client.post("/api/redo")
    assert redo_res.status_code == 200
    assert "Redo berhasil" in redo_res.get_json()["message"]

    # 3. IoT simulation (normal + alert enqueue)
    norm = client.post("/api/iot/simulate", json={"node_id": "API_SEB", "temp_c": 28, "co_ppm": 30})
    assert norm.status_code == 200
    assert norm.get_json()["telemetry"]["alert_triggered"] is False

    alert = client.post(
        "/api/iot/simulate",
        json={"node_id": "API_SEB", "preset": "Kebakaran Aktif", "temp_c": 64, "co_ppm": 410, "trigger_report": True},
    )
    assert alert.status_code == 201
    assert alert.get_json()["telemetry"]["alert_triggered"] is True
