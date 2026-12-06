"""Singly Linked List with repeat-cursor support for dynamic patrol schedules."""

from __future__ import annotations
from typing import Any, Optional


class PatrolNode:
    """Node representing a dynamic patrol unit or recurring peatland check."""

    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data
        self.next: Optional[PatrolNode] = None


class PatrolLinkedList:
    """Manual Linked List supporting dynamic insert, delete, search, and repeat cycling.

    Time Complexity:
        - insert_first: O(1)
        - insert_last, delete, search, display: O(n)
        - next_repeat: O(1)
    Space Complexity: O(n)
    """

    def __init__(self) -> None:
        self._head: Optional[PatrolNode] = None
        self._current: Optional[PatrolNode] = None
        self._size: int = 0

    def is_empty(self) -> bool:
        """Return True if there are no patrol entries."""
        return self._head is None

    def size(self) -> int:
        """Return the number of nodes in the linked list."""
        return self._size

    def insert_first(self, data: dict[str, Any]) -> dict[str, Any]:
        """Insert a patrol entry at the beginning of the list (O(1))."""
        new_node = PatrolNode(data)
        new_node.next = self._head
        self._head = new_node
        if self._current is None:
            self._current = new_node
        self._size += 1
        return data

    def insert_last(self, data: dict[str, Any]) -> dict[str, Any]:
        """Append a patrol entry at the end of the list (O(n))."""
        new_node = PatrolNode(data)
        if self._head is None:
            self._head = new_node
            self._current = new_node
        else:
            curr = self._head
            while curr.next is not None:
                curr = curr.next
            curr.next = new_node
        self._size += 1
        return data

    def delete(self, patrol_id: int) -> Optional[dict[str, Any]]:
        """Delete a patrol node by its ID and update repeat cursor safely (O(n))."""
        prev: Optional[PatrolNode] = None
        curr = self._head
        while curr is not None:
            if curr.data.get("id") == patrol_id:
                if prev is None:
                    self._head = curr.next
                else:
                    prev.next = curr.next

                if self._current is curr:
                    self._current = curr.next if curr.next is not None else self._head

                self._size -= 1
                return curr.data
            prev = curr
            curr = curr.next
        return None

    def search(self, keyword: str) -> list[dict[str, Any]]:
        """Find patrol entries matching keyword (O(n))."""
        kw = keyword.strip().lower()
        if not kw:
            return self.display()
        matches: list[dict[str, Any]] = []
        curr = self._head
        while curr is not None:
            haystack = " ".join(str(v) for v in curr.data.values()).lower()
            if kw in haystack:
                matches.append(curr.data)
            curr = curr.next
        return matches

    def current_patrol(self) -> Optional[dict[str, Any]]:
        """Return the currently active patrol in the repeat cycle (O(1))."""
        if self._current is None:
            self._current = self._head
        return self._current.data if self._current is not None else None

    def next_repeat(self) -> Optional[dict[str, Any]]:
        """Advance to the next patrol node; wrap around to head at the end (repeat) (O(1))."""
        if self._head is None:
            self._current = None
            return None
        if self._current is None or self._current.next is None:
            self._current = self._head
        else:
            self._current = self._current.next
        return self._current.data

    def display(self) -> list[dict[str, Any]]:
        """Return all patrol nodes in sequence, marking the active repeat cursor (O(n))."""
        items: list[dict[str, Any]] = []
        curr = self._head
        while curr is not None:
            entry = dict(curr.data)
            entry["is_current"] = curr is self._current
            items.append(entry)
            curr = curr.next
        return items

    def clear(self) -> None:
        """Reset linked list to empty."""
        self._head = None
        self._current = None
        self._size = 0
