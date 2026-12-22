#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Core domain models and value objects.
Uses Python standard library dataclasses with dictionary-access compatibility
so both typed services and dictionary-based callers operate seamlessly.
"""

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterator, List, Optional


class _DictCompatibleMixin:
    """Provides mapping-style read access (__getitem__, get, keys, __contains__) on dataclasses."""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def __getitem__(self, key: str) -> Any:
        return getattr(self, key)

    def get(self, key: str, default: Any = None) -> Any:
        return getattr(self, key, default)

    def __contains__(self, key: str) -> bool:
        return hasattr(self, key)

    def keys(self) -> Iterator[str]:
        return iter(self.__dataclass_fields__.keys())


@dataclass
class ParsedDocument(_DictCompatibleMixin):
    """Represents the output of the Markdown lexical/syntactic compiler."""

    title: str
    body: str
    toc: str = ""
    title_id: str = ""
    badge: str = ""
    subtitle: str = ""
    frontmatter: Dict[str, str] = field(default_factory=dict)
    has_mermaid: bool = False
    has_math: bool = False
    has_code: bool = False
    has_table: bool = False
    table_count: int = 0
    code_count: int = 0
    mermaid_count: int = 0


@dataclass
class ConversionResult(_DictCompatibleMixin):
    """Represents the result of compiling a document and updating the library catalog."""

    success: bool
    file_path: str
    file_url: str
    filename: str
    title: str
    index_path: str = ""
    index_url: str = ""
    latest_url: str = ""
    words: int = 0
    reading_time: Any = ""
    root_dir: str = ""
    timestamp: str = ""


@dataclass(frozen=True)
class WindowGeometry:
    """Calculated native window dimensions and screen coordinates."""

    width: int
    height: int
    pos_x: int
    pos_y: int

    def as_tuple(self) -> tuple:
        return (self.width, self.height, self.pos_x, self.pos_y)

    def __iter__(self) -> Iterator[int]:
        return iter((self.width, self.height, self.pos_x, self.pos_y))


def format_storage_size(total_bytes: int) -> str:
    """Formats a byte count into a human-readable KB or MB string."""
    safe_bytes = max(0, int(total_bytes))
    if safe_bytes < 1024 * 1024:
        return f"{round(safe_bytes / 1024)} KB"
    return f"{safe_bytes / (1024 * 1024):.1f} MB"


@dataclass
class LibraryStats(_DictCompatibleMixin):
    """Aggregated storage metrics for generated HTML documents in the library root."""

    doc_count: int = 0
    total_bytes: int = 0
    total_mb: float = 0.0
    total_size_label: str = "0 KB"


@dataclass
class CleanupSummary(_DictCompatibleMixin):
    """Result of planning or executing library retention cleanup."""

    dry_run: bool = False
    exceeded: bool = False
    deleted_count: int = 0
    freed_bytes: int = 0
    freed_mb: float = 0.0
    deleted_filenames: List[str] = field(default_factory=list)
    remaining_count: int = 0
    remaining_bytes: int = 0
    remaining_mb: float = 0.0
    max_bytes: int = 0
    target_bytes: int = 0
