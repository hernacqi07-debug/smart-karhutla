"""Queue (FIFO) implementation for incoming KARHUTLA hotspot reports."""

from __future__ import annotations
from typing import Any, Optional


class QueueNode:
    """Single node in the linked-based Queue."""

    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data
        self.next: Optional[QueueNode] = None


class ReportQueue:
    """Manual FIFO Queue using head and tail pointers.

    Time Complexity:
        - enqueue, dequeue, peek, is_empty: O(1)
        - search, display, remove_by_id: O(n)
    Space Complexity: O(n)
    """

    def __init__(self) -> None:
        self._head: Optional[QueueNode] = None
        self._tail: Optional[QueueNode] = None
        self._size: int = 0

    def is_empty(self) -> bool:
        """Return True if the queue is empty."""
        return self._head is None

    def size(self) -> int:
        """Return total queued reports."""
        return self._size

    def enqueue(self, report: dict[str, Any]) -> dict[str, Any]:
        """Add a new report to the rear of the queue (O(1))."""
        new_node = QueueNode(report)
        if self._tail is None:
            self._head = new_node
            self._tail = new_node
        else:
            self._tail.next = new_node
            self._tail = new_node
        self._size += 1
        return report

    def dequeue(self) -> Optional[dict[str, Any]]:
        """Remove and return the oldest report at the front of the queue (O(1))."""
        if self.is_empty():
            return None
        assert self._head is not None
        removed = self._head.data
        self._head = self._head.next
        if self._head is None:
            self._tail = None
        self._size -= 1
        return removed

    def peek(self) -> Optional[dict[str, Any]]:
        """Inspect the front report without removing it (O(1))."""
        return self._head.data if self._head is not None else None

    def remove_by_id(self, report_id: int) -> Optional[dict[str, Any]]:
        """Remove a specific report by ID (used during Undo or deletion) (O(n))."""
        prev: Optional[QueueNode] = None
        current = self._head
        while current is not None:
            if current.data.get("id") == report_id:
                if prev is None:
                    self._head = current.next
                else:
                    prev.next = current.next
                if current is self._tail:
                    self._tail = prev
                self._size -= 1
                return current.data
            prev = current
            current = current.next
        return None

    def prepend_front(self, report: dict[str, Any]) -> dict[str, Any]:
        """Restore a dequeued report back to the front (used for Undo) (O(1))."""
        new_node = QueueNode(report)
        if self._head is None:
            self._head = new_node
            self._tail = new_node
        else:
            new_node.next = self._head
            self._head = new_node
        self._size += 1
        return report

    def search(self, keyword: str) -> list[dict[str, Any]]:
        """Search queued reports matching keyword (O(n))."""
        kw = keyword.strip().lower()
        if not kw:
            return self.display()
        matches: list[dict[str, Any]] = []
        current = self._head
        while current is not None:
            haystack = " ".join(str(v) for v in current.data.values()).lower()
            if kw in haystack:
                matches.append(current.data)
            current = current.next
        return matches

    def display(self) -> list[dict[str, Any]]:
        """Return all queued reports from front to rear (O(n))."""
        items: list[dict[str, Any]] = []
        current = self._head
        while current is not None:
            items.append(current.data)
            current = current.next
        return items

    def clear(self) -> None:
        """Reset queue to empty."""
        self._head = None
        self._tail = None
        self._size = 0
