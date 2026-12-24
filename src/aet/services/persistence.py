"""Repository abstractions and in-memory implementations (SDS-002 §8.9, §9).

Application services depend on the :class:`Repository` protocol, never on a
concrete storage engine, so the in-memory stores used today can be replaced
by a relational database without breaking application contracts
(SDS-002 §9.5).

:class:`RepositoryAuditSink` is the audit store of SDS-002 §11.4: it is the
sink that turns emitted audit events into the audit-and-logs data domain of
§9.2.7, so the two stay in step without every call site writing twice.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from aet.core.logging import AUDIT_LOGGER_NAME
from aet.models.asset import Asset, AssetRelation
from aet.models.drawing import DrawingSnapshot
from aet.models.project import Project, SourceInput
from aet.models.reference import (
    ReferenceDocument,
    ReferenceEdition,
    ReferenceRevision,
)
from aet.models.report import Report, ReportArtifact
from aet.models.validation import ValidationResult, ValidationRun


class Repository[T](Protocol):
    """Minimal repository contract exposed to application services."""

    def add(self, item: T) -> None: ...

    def get(self, item_id: str) -> T | None: ...

    # Declared before `list`: that method shadows the builtin inside the class
    # body, leaving any later `list[T]` annotation unresolvable.
    def list_for_project(self, project_id: str) -> list[T]:
        """Entities belonging to one project.

        Part of the contract rather than a SQLite extra: every use case reads
        this way, so a caller must be able to ask for it without knowing
        which store answers. A store with an index serves it as a lookup; one
        without scans, but the caller does not have to care (SDS-013 §5.1).
        """
        ...

    def list(self) -> list[T]: ...


class InMemoryRepository[T]:
    """Dictionary-backed repository keyed by a stable entity identifier."""

    def __init__(self, key: Callable[[T], str]) -> None:
        self._key = key
        self._items: dict[str, T] = {}

    def add(self, item: T) -> None:
        self._items[self._key(item)] = item

    def get(self, item_id: str) -> T | None:
        return self._items.get(item_id)

    # Declared before `list`, for the same shadowing reason as the protocol.
    def list_for_project(self, project_id: str) -> list[T]:
        return [
            item
            for item in self._items.values()
            if getattr(item, "project_id", None) == project_id
        ]

    def list(self) -> list[T]:
        return list(self._items.values())


class AuditTrail(Protocol):
    """Append-only record of significant processing actions (§9.2.7)."""

    def record(self, event: dict[str, str]) -> None: ...

    def events(self) -> list[dict[str, str]]: ...


class InMemoryAuditTrail:
    """List-backed audit trail."""

    def __init__(self) -> None:
        self._events: list[dict[str, str]] = []

    def record(self, event: dict[str, str]) -> None:
        self._events.append(dict(event))

    def events(self) -> list[dict[str, str]]:
        return list(self._events)


def _nothing_to_release() -> None:
    """Default release hook: an in-memory store holds no resources."""


@dataclass(frozen=True, slots=True)
class Repositories:
    """Bundle of repositories covering the SDS-002 §9.2 data domains.

    Typed to the :class:`Repository` protocol, not to a concrete store, so a
    SQLite-backed bundle substitutes for an in-memory one without anything
    above this boundary changing (SDS-002 §9.5).
    """

    projects: Repository[Project]
    sources: Repository[SourceInput]
    snapshots: Repository[DrawingSnapshot]
    assets: Repository[Asset]
    relations: Repository[AssetRelation]
    validation_runs: Repository[ValidationRun]
    validation_results: Repository[ValidationResult]
    reports: Repository[Report]
    report_artifacts: Repository[ReportArtifact]
    # The reference library is project-independent: the same ICAO Annex
    # governs every project, so these entities carry no project and a
    # project-scoped read returns none of them (SDS-016 §12.1).
    reference_documents: Repository[ReferenceDocument]
    reference_editions: Repository[ReferenceEdition]
    reference_revisions: Repository[ReferenceRevision]
    audit: AuditTrail = field(default_factory=InMemoryAuditTrail)
    release: Callable[[], None] = _nothing_to_release

    @property
    def audit_events(self) -> list[dict[str, str]]:
        """Audit records recorded so far (SDS-002 §9.2.7)."""
        return self.audit.events()

    def record_audit_event(self, event: dict[str, str]) -> None:
        """Append an audit record (SDS-002 §9.2.7)."""
        self.audit.record(event)

    def close(self) -> None:
        """Release whatever the store holds open, such as a connection."""
        self.release()


class RepositoryAuditSink(logging.Handler):
    """Routes emitted audit events into the audit store (SDS-002 §9.2.7).

    Attached to the audit logger, so an event recorded once through the
    logging API reaches both the audit log file and the audit data domain.
    """

    def __init__(self, repositories: Repositories) -> None:
        super().__init__(level=logging.INFO)
        self._repositories = repositories

    def emit(self, record: logging.LogRecord) -> None:
        """Append one structured audit event; ignore anything unparsable."""
        try:
            event = json.loads(record.getMessage())
        except (TypeError, ValueError):
            return
        if not isinstance(event, dict):
            return
        self._repositories.record_audit_event(
            {str(key): str(value) for key, value in event.items() if value is not None}
        )


def attach_audit_sink(repositories: Repositories) -> RepositoryAuditSink:
    """Install the audit store sink, replacing any previously attached one.

    Raises the audit logger to INFO so audit events are not filtered out
    before reaching the store when logging is otherwise unconfigured.
    """
    detach_audit_sink()
    logger = logging.getLogger(AUDIT_LOGGER_NAME)
    if logger.getEffectiveLevel() > logging.INFO:
        logger.setLevel(logging.INFO)
    sink = RepositoryAuditSink(repositories)
    logger.addHandler(sink)
    return sink


def detach_audit_sink() -> None:
    """Remove any audit store sink previously attached to the audit logger."""
    logger = logging.getLogger(AUDIT_LOGGER_NAME)
    for handler in [
        handler
        for handler in logger.handlers
        if isinstance(handler, RepositoryAuditSink)
    ]:
        logger.removeHandler(handler)
        handler.close()


def in_memory_repositories() -> Repositories:
    """Build a fresh set of in-memory repositories."""
    return Repositories(
        projects=InMemoryRepository(lambda item: item.project_id),
        sources=InMemoryRepository(lambda item: item.input_id),
        snapshots=InMemoryRepository(lambda item: item.snapshot_id),
        assets=InMemoryRepository(lambda item: item.asset_id),
        relations=InMemoryRepository(lambda item: item.relation_id),
        validation_runs=InMemoryRepository(lambda item: item.run_id),
        validation_results=InMemoryRepository(lambda item: item.result_id),
        reports=InMemoryRepository(lambda item: item.report_id),
        report_artifacts=InMemoryRepository(lambda item: item.artifact_id),
        reference_documents=InMemoryRepository(lambda item: item.reference_id),
        reference_editions=InMemoryRepository(lambda item: item.edition_id),
        reference_revisions=InMemoryRepository(lambda item: item.revision_id),
    )
