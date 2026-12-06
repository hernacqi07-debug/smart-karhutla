"""Stack (LIFO) implementation for activity history and Undo functionality."""

from __future__ import annotations
from typing import Any, Optional


class StackNode:
    """Single node in the linked-based Stack."""

    def __init__(self, data: dict[str, Any], next_node: Optional[StackNode] = None) -> None:
        self.data = data
        self.next = next_node


class ActivityStack:
    """Manual LIFO Stack using linked nodes.

    Time Complexity:
        - push, pop, peek, is_empty: O(1)
        - search, display: O(n)
    Space Complexity: O(n)
    """

    def __init__(self) -> None:
        self._top: Optional[StackNode] = None
        self._size: int = 0

    def is_empty(self) -> bool:
        """Return True if the stack has no elements."""
        return self._top is None

    def size(self) -> int:
        """Return the number of items in the stack."""
        return self._size

    def push(self, action: dict[str, Any]) -> dict[str, Any]:
        """Push an activity record onto the top of the stack (O(1))."""
        new_node = StackNode(action, self._top)
        self._top = new_node
        self._size += 1
        return action

    def pop(self) -> Optional[dict[str, Any]]:
        """Remove and return the top activity record for Undo (O(1))."""
        if self.is_empty():
            return None
        assert self._top is not None
        removed = self._top.data
        self._top = self._top.next
        self._size -= 1
        return removed

    def peek(self) -> Optional[dict[str, Any]]:
        """Return the top activity record without removing it (O(1))."""
        return self._top.data if self._top is not None else None

    def search(self, keyword: str) -> list[dict[str, Any]]:
        """Search activity records matching keyword (case-insensitive) (O(n))."""
        kw = keyword.strip().lower()
        if not kw:
            return self.display()
        matches: list[dict[str, Any]] = []
        current = self._top
        while current is not None:
            haystack = " ".join(str(v) for v in current.data.values()).lower()
            if kw in haystack:
                matches.append(current.data)
            current = current.next
        return matches

    def display(self) -> list[dict[str, Any]]:
        """Return all stack items from top (most recent) to bottom (O(n))."""
        items: list[dict[str, Any]] = []
        current = self._top
        while current is not None:
            items.append(current.data)
            current = current.next
        return items

    def clear(self) -> None:
        """Reset stack to empty."""
        self._top = None
        self._size = 0
