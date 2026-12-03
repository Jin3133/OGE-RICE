"""Restart-safe discovery and mutually exclusive reconciliation of OGE operations."""
from __future__ import annotations

import logging
from collections.abc import Callable
from contextlib import contextmanager
from hashlib import sha256
from threading import Event, Thread

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from oge_main.infrastructure.database.models import OperationRow

logger = logging.getLogger(__name__)


@contextmanager
def operation_guard(factory, operation_id: str):
    """Hold a dedicated DB connection, without a long transaction, during one step.

    A process exit closes the connection and PostgreSQL releases its session lock.
    Explicit unlock is required before returning a connection to SQLAlchemy's pool.
    """
    with factory() as session:
        engine = session.get_bind()
    key = int.from_bytes(sha256(operation_id.encode()).digest()[:4], signed=True)
    with engine.connect() as connection:
        locked = connection.scalar(select(func.pg_try_advisory_lock(320615, key)))
        connection.commit()
        try:
            yield bool(locked)
        finally:
            if locked:
                try:
                    connection.execute(select(func.pg_advisory_unlock(320615, key)))
                    connection.commit()
                except SQLAlchemyError:
                    # Never return a possibly still locked connection to the pool.
                    connection.invalidate()
                    raise


class OgeRecoveryWorker:
    """Scan durable pending operations on startup and at bounded intervals."""

    def __init__(self, factory_provider, reconcile: Callable[[str], None],
                 operation_type: str, interval: float = 6.0):
        self.factory_provider = factory_provider
        self.reconcile = reconcile
        self.operation_type = operation_type
        self.interval = interval
        self.stopping = Event()
        self.thread = Thread(target=self._loop, name="oge-task-recovery", daemon=True)

    def start(self):
        self.thread.start()

    def stop(self):
        self.stopping.set()
        # An in-flight HTTP request may finish persisting its task ID; no new steps start.
        self.thread.join(timeout=0.5)

    def run_once(self):
        with self.factory_provider()() as session:
            ids = list(session.scalars(select(OperationRow.operation_id).where(
                OperationRow.operation_type == self.operation_type,
                OperationRow.status.in_(("queued", "running")),
            ).order_by(OperationRow.submitted_at, OperationRow.operation_id)))
        for operation_id in ids:
            if self.stopping.is_set():
                break
            try:
                self.reconcile(operation_id)
            except (SQLAlchemyError, RuntimeError, ValueError, OSError) as error:
                # Keep DB state retryable; do not log credentials or raw HTTP exceptions.
                logger.warning("OGE reconciliation deferred for %s (%s)",
                               operation_id, type(error).__name__)

    def _loop(self):
        had_error = False
        while not self.stopping.is_set():
            try:
                self.run_once()
                had_error = False
            except (SQLAlchemyError, RuntimeError, ValueError, OSError) as error:
                if not had_error:
                    logger.warning("OGE recovery scan deferred (%s)", type(error).__name__)
                had_error = True
            self.stopping.wait(self.interval)
