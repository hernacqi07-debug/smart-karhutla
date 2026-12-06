"""General Tree + Recursive algorithms for Kalimantan KARHUTLA regional hierarchy."""

from __future__ import annotations
from collections import deque
from typing import Any, Optional


class RegionNode:
    """Node in the regional hierarchy tree (Kalimantan -> Provinsi -> Kab/Kota -> Kecamatan -> Titik Api)."""

    def __init__(
        self,
        node_id: int,
        name: str,
        level: str,
        burned_area_ha: float = 0.0,
        hotspot_count: int = 0,
        status: str = "Aman",
        parent_id: Optional[int] = None,
    ) -> None:
        self.id = node_id
        self.name = name
        self.level = level
        self.burned_area_ha = burned_area_ha
        self.hotspot_count = hotspot_count
        self.status = status
        self.parent_id = parent_id
        self.children: list[RegionNode] = []

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "level": self.level,
            "burned_area_ha": self.burned_area_ha,
            "hotspot_count": self.hotspot_count,
            "status": self.status,
            "parent_id": self.parent_id,
            "children_count": len(self.children),
        }


class RegionTree:
    """Hierarchical General Tree with recursive traversal and aggregation.

    Time Complexity:
        - insert, delete, search_recursive, traversals: O(n) where n = number of nodes
        - calculate_total_area_recursive, count_hotspots_recursive: O(n)
    Space Complexity: O(n) (plus O(h) recursion call stack, where h = tree height)
    """

    def __init__(self) -> None:
        self.root: Optional[RegionNode] = None

    def set_root(self, node: RegionNode) -> RegionNode:
        """Set or replace the root node of the tree."""
        self.root = node
        return node

    def find_by_id_recursive(
        self, node_id: int, current: Optional[RegionNode] = None, _started: bool = False
    ) -> Optional[RegionNode]:
        """Recursively find a node by its ID."""
        if not _started:
            current = self.root
        if current is None:
            return None
        if current.id == node_id:
            return current
        for child in current.children:
            found = self.find_by_id_recursive(node_id, child, True)
            if found is not None:
                return found
        return None

    def insert(self, parent_id: Optional[int], new_node: RegionNode) -> bool:
        """Insert a node under parent_id (or as root if parent_id is None)."""
        if parent_id is None or self.root is None:
            if self.root is None:
                self.root = new_node
                return True
            return False
        parent = self.find_by_id_recursive(parent_id)
        if parent is None:
            return False
        new_node.parent_id = parent_id
        parent.children.append(new_node)
        return True

    def delete(self, node_id: int) -> bool:
        """Delete a non-root node (and its subtree) by ID recursively."""
        if self.root is None or self.root.id == node_id:
            return False
        return self._delete_recursive(self.root, node_id)

    def _delete_recursive(self, current: RegionNode, target_id: int) -> bool:
        for idx, child in enumerate(current.children):
            if child.id == target_id:
                current.children.pop(idx)
                return True
            if self._delete_recursive(child, target_id):
                return True
        return False

    def search_recursive(
        self, keyword: str, current: Optional[RegionNode] = None, _started: bool = False
    ) -> list[dict[str, Any]]:
        """Recursively search all regions matching keyword."""
        if not _started:
            current = self.root
        if current is None:
            return []
        kw = keyword.strip().lower()
        results: list[dict[str, Any]] = []
        if not kw or kw in current.name.lower() or kw in current.level.lower() or kw in current.status.lower():
            results.append(current.to_dict())
        for child in current.children:
            results.extend(self.search_recursive(keyword, child, True))
        return results

    def calculate_total_area_recursive(
        self, current: Optional[RegionNode] = None, _started: bool = False
    ) -> float:
        """Recursively sum burned_area_ha across a node and all its descendants."""
        if not _started:
            current = self.root
        if current is None:
            return 0.0
        total = float(current.burned_area_ha)
        for child in current.children:
            total += self.calculate_total_area_recursive(child, True)
        return round(total, 2)

    def count_hotspots_recursive(
        self, current: Optional[RegionNode] = None, _started: bool = False
    ) -> int:
        """Recursively count total hotspots across a node and all its descendants."""
        if not _started:
            current = self.root
        if current is None:
            return 0
        total = int(current.hotspot_count)
        for child in current.children:
            total += self.count_hotspots_recursive(child, True)
        return total

    def traverse_preorder_recursive(
        self, current: Optional[RegionNode] = None, depth: int = 0, _started: bool = False
    ) -> list[dict[str, Any]]:
        """Preorder recursive traversal returning flat list with depth & recursive aggregates."""
        if not _started:
            current = self.root
        if current is None:
            return []
        node_info = current.to_dict()
        node_info["depth"] = depth
        node_info["subtree_burned_ha"] = self.calculate_total_area_recursive(current, True)
        node_info["subtree_hotspots"] = self.count_hotspots_recursive(current, True)
        result = [node_info]
        for child in current.children:
            result.extend(self.traverse_preorder_recursive(child, depth + 1, True))
        return result

    def traverse_level_order(self) -> list[dict[str, Any]]:
        """Level-order (BFS) traversal of the region tree."""
        if self.root is None:
            return []
        result: list[dict[str, Any]] = []
        queue: deque[tuple[RegionNode, int]] = deque([(self.root, 0)])
        while queue:
            node, depth = queue.popleft()
            info = node.to_dict()
            info["depth"] = depth
            result.append(info)
            for child in node.children:
                queue.append((child, depth + 1))
        return result

    def to_nested_dict(
        self, current: Optional[RegionNode] = None, _started: bool = False
    ) -> Optional[dict[str, Any]]:
        """Recursively serialize the tree into a nested dictionary for UI rendering."""
        if not _started:
            current = self.root
        if current is None:
            return None
        data = current.to_dict()
        data["subtree_burned_ha"] = self.calculate_total_area_recursive(current, True)
        data["subtree_hotspots"] = self.count_hotspots_recursive(current, True)
        data["children"] = [self.to_nested_dict(child, True) for child in current.children]
        return data

    def clear(self) -> None:
        """Reset tree."""
        self.root = None
