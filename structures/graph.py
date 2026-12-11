"""Weighted Graph (Adjacency List) with Dijkstra, BFS, and recursive DFS for KARHUTLA routing."""

from __future__ import annotations
from collections import deque
import heapq
from typing import Any, Optional


class GraphNode:
    """Represents a physical location in Kalimantan (Posko, Sumber Air, Titik Api, Pengungsian)."""

    def __init__(
        self,
        node_id: str,
        name: str,
        node_type: str,
        lat: float,
        lng: float,
        svg_x: int = 100,
        svg_y: int = 100,
    ) -> None:
        self.id = node_id
        self.name = name
        self.node_type = node_type
        self.lat = lat
        self.lng = lng
        self.svg_x = svg_x
        self.svg_y = svg_y

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "node_type": self.node_type,
            "lat": self.lat,
            "lng": self.lng,
            "svg_x": self.svg_x,
            "svg_y": self.svg_y,
        }


class GraphEdge:
    """Weighted undirected edge representing a road/access route between two locations."""

    def __init__(self, src: str, dst: str, distance_km: float, status: str = "open") -> None:
        self.src = src
        self.dst = dst
        self.distance_km = distance_km
        self.status = status  # "open" | "blocked"

    def to_dict(self) -> dict[str, Any]:
        return {
            "src": self.src,
            "dst": self.dst,
            "distance_km": self.distance_km,
            "status": self.status,
        }


class KarhutlaGraph:
    """Manual Weighted Graph using an adjacency list.

    Time Complexity:
        - add_node, add_edge: O(1)
        - remove_edge, toggle_edge_blocked: O(deg(u))
        - dijkstra_shortest_path: O((V + E) log V)
        - bfs, dfs_recursive: O(V + E)
    Space Complexity: O(V + E)
    """

    def __init__(self) -> None:
        self.nodes: dict[str, GraphNode] = {}
        self.adjacency: dict[str, list[GraphEdge]] = {}

    def add_node(self, node: GraphNode) -> GraphNode:
        """Add or update a location node in the graph."""
        self.nodes[node.id] = node
        if node.id not in self.adjacency:
            self.adjacency[node.id] = []
        return node

    def add_edge(self, src: str, dst: str, distance_km: float, status: str = "open") -> bool:
        """Add an undirected weighted edge between src and dst."""
        if src not in self.nodes or dst not in self.nodes or src == dst:
            return False
        # Prevent duplicate parallel edges between the same pair
        self.remove_edge(src, dst)
        self.adjacency[src].append(GraphEdge(src, dst, distance_km, status))
        self.adjacency[dst].append(GraphEdge(dst, src, distance_km, status))
        return True

    def remove_edge(self, src: str, dst: str) -> bool:
        """Remove the undirected edge between src and dst."""
        if src not in self.adjacency or dst not in self.adjacency:
            return False
        before = len(self.adjacency[src])
        self.adjacency[src] = [e for e in self.adjacency[src] if e.dst != dst]
        self.adjacency[dst] = [e for e in self.adjacency[dst] if e.dst != src]
        return len(self.adjacency[src]) < before

    def set_edge_status(self, src: str, dst: str, status: str) -> bool:
        """Set edge status ('open' or 'blocked' due to smoke/fire)."""
        if src not in self.adjacency or dst not in self.adjacency:
            return False
        updated = False
        for edge in self.adjacency[src]:
            if edge.dst == dst:
                edge.status = status
                updated = True
        for edge in self.adjacency[dst]:
            if edge.dst == src:
                edge.status = status
        return updated

    def search_node(self, keyword: str) -> list[dict[str, Any]]:
        """Search graph nodes by name, ID, or type."""
        kw = keyword.strip().lower()
        results: list[dict[str, Any]] = []
        for node in self.nodes.values():
            if not kw or kw in node.name.lower() or kw in node.id.lower() or kw in node.node_type.lower():
                results.append(node.to_dict())
        return results

    def dijkstra_shortest_path(self, start_id: str, end_id: str) -> dict[str, Any]:
        """Find shortest open path from start_id to end_id using Dijkstra's algorithm."""
        if start_id not in self.nodes or end_id not in self.nodes:
            return {"found": False, "path": [], "path_names": [], "total_distance_km": None}

        distances: dict[str, float] = {nid: float("inf") for nid in self.nodes}
        previous: dict[str, Optional[str]] = {nid: None for nid in self.nodes}
        distances[start_id] = 0.0
        pq: list[tuple[float, str]] = [(0.0, start_id)]

        while pq:
            curr_dist, curr_id = heapq.heappop(pq)
            if curr_dist > distances[curr_id]:
                continue
            if curr_id == end_id:
                break
            for edge in self.adjacency.get(curr_id, []):
                if edge.status == "blocked":
                    continue
                new_dist = curr_dist + edge.distance_km
                if new_dist < distances[edge.dst]:
                    distances[edge.dst] = new_dist
                    previous[edge.dst] = curr_id
                    heapq.heappush(pq, (new_dist, edge.dst))

        if distances[end_id] == float("inf"):
            return {"found": False, "path": [], "path_names": [], "total_distance_km": None}

        path: list[str] = []
        step: Optional[str] = end_id
        while step is not None:
            path.append(step)
            step = previous[step]
        path.reverse()

        return {
            "found": True,
            "path": path,
            "path_names": [self.nodes[nid].name for nid in path],
            "total_distance_km": round(distances[end_id], 2),
        }

    def dijkstra_multi_waypoint(self, waypoints: list[str]) -> dict[str, Any]:
        """Find shortest connected path passing through multiple ordered waypoints."""
        clean_wp = [w for w in waypoints if w in self.nodes]
        if len(clean_wp) < 2:
            return {"found": False, "path": [], "path_names": [], "total_distance_km": None, "legs": []}

        full_path: list[str] = []
        legs: list[dict[str, Any]] = []
        total_dist = 0.0

        for idx in range(len(clean_wp) - 1):
            leg = self.dijkstra_shortest_path(clean_wp[idx], clean_wp[idx + 1])
            if not leg["found"]:
                return {
                    "found": False,
                    "path": [],
                    "path_names": [],
                    "total_distance_km": None,
                    "legs": [],
                    "failed_segment": f"{self.nodes[clean_wp[idx]].name} → {self.nodes[clean_wp[idx + 1]].name}",
                }
            total_dist += float(leg["total_distance_km"])
            legs.append(
                {
                    "from": clean_wp[idx],
                    "to": clean_wp[idx + 1],
                    "distance_km": leg["total_distance_km"],
                    "path": leg["path"],
                }
            )
            if not full_path:
                full_path.extend(leg["path"])
            else:
                full_path.extend(leg["path"][1:])

        return {
            "found": True,
            "path": full_path,
            "path_names": [self.nodes[nid].name for nid in full_path],
            "total_distance_km": round(total_dist, 2),
            "legs": legs,
        }

    def bfs(self, start_id: str) -> list[str]:
        """Breadth-First Search traversal over open edges."""
        if start_id not in self.nodes:
            return []
        visited: set[str] = {start_id}
        order: list[str] = []
        q: deque[str] = deque([start_id])
        while q:
            curr = q.popleft()
            order.append(curr)
            for edge in self.adjacency.get(curr, []):
                if edge.status != "blocked" and edge.dst not in visited:
                    visited.add(edge.dst)
                    q.append(edge.dst)
        return order

    def dfs_recursive(
        self, start_id: str, visited: Optional[set[str]] = None, order: Optional[list[str]] = None
    ) -> list[str]:
        """Recursive Depth-First Search traversal over open edges."""
        if start_id not in self.nodes:
            return []
        if visited is None:
            visited = set()
        if order is None:
            order = []
        visited.add(start_id)
        order.append(start_id)
        for edge in self.adjacency.get(start_id, []):
            if edge.status != "blocked" and edge.dst not in visited:
                self.dfs_recursive(edge.dst, visited, order)
        return order

    def _path_distance(self, path: list[str]) -> float:
        """Compute total distance in km along an explicit node path."""
        total = 0.0
        for idx in range(len(path) - 1):
            u, v = path[idx], path[idx + 1]
            edge = next((e for e in self.adjacency.get(u, []) if e.dst == v and e.status != "blocked"), None)
            if edge is None:
                return 0.0
            total += edge.distance_km
        return round(total, 2)

    def bfs_shortest_path(self, start_id: str, end_id: str) -> dict[str, Any]:
        """Find fewest-hop path from start_id to end_id using BFS."""
        if start_id not in self.nodes or end_id not in self.nodes:
            return {"found": False, "path": [], "hops": 0, "total_distance_km": None}
        q: deque[str] = deque([start_id])
        parent: dict[str, Optional[str]] = {start_id: None}
        while q:
            curr = q.popleft()
            if curr == end_id:
                break
            for edge in self.adjacency.get(curr, []):
                if edge.status != "blocked" and edge.dst not in parent:
                    parent[edge.dst] = curr
                    q.append(edge.dst)
        if end_id not in parent:
            return {"found": False, "path": [], "hops": 0, "total_distance_km": None}
        path: list[str] = []
        cur: Optional[str] = end_id
        while cur is not None:
            path.append(cur)
            cur = parent[cur]
        path.reverse()
        return {"found": True, "path": path, "hops": max(0, len(path) - 1), "total_distance_km": self._path_distance(path)}

    def dfs_path(self, start_id: str, end_id: str) -> dict[str, Any]:
        """Find an exploratory path from start_id to end_id using recursive DFS."""
        if start_id not in self.nodes or end_id not in self.nodes:
            return {"found": False, "path": [], "hops": 0, "total_distance_km": None}
        visited: set[str] = set()
        path: list[str] = []

        def _walk(node_id: str) -> bool:
            visited.add(node_id)
            path.append(node_id)
            if node_id == end_id:
                return True
            for edge in self.adjacency.get(node_id, []):
                if edge.status != "blocked" and edge.dst not in visited:
                    if _walk(edge.dst):
                        return True
            path.pop()
            return False

        if not _walk(start_id):
            return {"found": False, "path": [], "hops": 0, "total_distance_km": None}
        return {"found": True, "path": path, "hops": max(0, len(path) - 1), "total_distance_km": self._path_distance(path)}

    def compare_algorithms(self, start_id: str, end_id: str) -> dict[str, Any]:
        """Compare Dijkstra (shortest km), BFS (fewest hops), and DFS (alternative path)."""
        dij = self.dijkstra_shortest_path(start_id, end_id)
        bfs_res = self.bfs_shortest_path(start_id, end_id)
        dfs_res = self.dfs_path(start_id, end_id)
        return {
            "dijkstra": {
                "found": dij["found"],
                "path": dij["path"],
                "hops": max(0, len(dij["path"]) - 1),
                "total_distance_km": dij["total_distance_km"],
            },
            "bfs": bfs_res,
            "dfs": dfs_res,
        }

    def find_cut_edges(self) -> list[dict[str, str]]:
        """Identify critical bridge edges (cut-edges) on open edges using Tarjan's algorithm."""
        disc: dict[str, int] = {}
        low: dict[str, int] = {}
        bridges: list[dict[str, str]] = []
        timer = 0

        def _tarjan(u: str, parent: Optional[str]) -> None:
            nonlocal timer
            timer += 1
            disc[u] = low[u] = timer
            for edge in self.adjacency.get(u, []):
                if edge.status == "blocked":
                    continue
                v = edge.dst
                if v == parent:
                    continue
                if v not in disc:
                    _tarjan(v, u)
                    low[u] = min(low[u], low[v])
                    if low[v] > disc[u]:
                        a, b = sorted((u, v))
                        bridges.append({"src": a, "dst": b})
                else:
                    low[u] = min(low[u], disc[v])

        for nid in self.nodes:
            if nid not in disc:
                _tarjan(nid, None)
        return bridges

    def display(self) -> dict[str, Any]:
        """Return serialized nodes, unique undirected edges, and critical cut-edges for UI rendering."""
        seen_pairs: set[tuple[str, str]] = set()
        unique_edges: list[dict[str, Any]] = []
        cut_set = {tuple(sorted((b["src"], b["dst"]))) for b in self.find_cut_edges()}
        for src, edges in self.adjacency.items():
            for edge in edges:
                pair = tuple(sorted((src, edge.dst)))
                if pair not in seen_pairs:
                    seen_pairs.add(pair)
                    item = edge.to_dict()
                    item["is_cut_edge"] = pair in cut_set
                    unique_edges.append(item)
        return {
            "nodes": [n.to_dict() for n in self.nodes.values()],
            "edges": unique_edges,
            "cut_edges": [{"src": a, "dst": b} for a, b in sorted(cut_set)],
        }

    def clear(self) -> None:
        """Reset graph."""
        self.nodes.clear()
        self.adjacency.clear()
