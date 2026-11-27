"""Process-local expiring sessions and their owned datasets and analyses."""

import secrets
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from .errors import AppError
from .ingestion import Dataset
from .schemas import Analysis

IDLE_SECONDS = 30 * 60
MAX_SESSIONS = 32
MAX_DATASETS = 4
TOTAL_DATASETS = 24
MAX_ANALYSES = 12
COOKIE = "csv_agent_session"


@dataclass(slots=True)
class Session:
    id: str
    csrf_token: str
    last_seen: float
    datasets: dict[str, Dataset] = field(default_factory=dict)
    analyses: dict[str, tuple[str, Analysis]] = field(default_factory=dict)
    analyzing: bool = False


class Storage:
    def __init__(self, clock: Callable[[], float] = time.monotonic, ttl: float = IDLE_SECONDS):
        self.clock = clock
        self.ttl = ttl
        self.lock = threading.RLock()
        self.sessions: dict[str, Session] = {}

    def purge(self):
        with self.lock:
            now = self.clock()
            expired = [
                key
                for key, session in self.sessions.items()
                if now - session.last_seen >= self.ttl and not session.analyzing
            ]
            for key in expired:
                del self.sessions[key]

    def clear(self):
        with self.lock:
            self.sessions.clear()

    def create(self, current: str | None) -> Session:
        with self.lock:
            self.purge()
            session = self.sessions.get(current)
            if session is None:
                if len(self.sessions) >= MAX_SESSIONS:
                    raise AppError(
                        "session_limit",
                        "Local session limit reached. Try again later.",
                        status_code=429,
                    )
                session = Session(
                    secrets.token_urlsafe(24), secrets.token_urlsafe(24), self.clock()
                )
                self.sessions[session.id] = session
            session.last_seen = self.clock()
            return session

    def session(
        self, key: str | None, csrf: str | None = None, *, mutation: bool = False
    ) -> Session:
        with self.lock:
            self.purge()
            session = self.sessions.get(key)
            if session is None:
                raise AppError(
                    "not_found",
                    "The session or resource expired. Open a new local session.",
                    status_code=404,
                )
            if mutation and (
                not csrf or not secrets.compare_digest(csrf.encode(), session.csrf_token.encode())
            ):
                raise AppError(
                    "csrf_failed", "Refresh the page to get a valid session token.", status_code=403
                )
            return session

    def _current(self, session: Session):
        if session.id not in self.sessions:
            raise AppError("not_found", "This session expired.", status_code=404)

    def add(self, session: Session, dataset: Dataset) -> str:
        with self.lock:
            self._current(session)
            if (
                len(session.datasets) >= MAX_DATASETS
                or sum(len(row.datasets) for row in self.sessions.values()) >= TOTAL_DATASETS
            ):
                raise AppError(
                    "dataset_limit",
                    "Local dataset limit reached. Delete an uploaded dataset first.",
                    status_code=429,
                )
            dataset_id = secrets.token_urlsafe(24)
            session.datasets[dataset_id] = dataset
            session.last_seen = self.clock()
            return dataset_id

    def dataset(self, session: Session, dataset_id: str) -> Dataset:
        with self.lock:
            self._current(session)
            dataset = session.datasets.get(dataset_id)
            if dataset is None:
                raise AppError(
                    "not_found", "The dataset does not exist or expired.", status_code=404
                )
            session.last_seen = self.clock()
            return dataset

    def replace(self, session: Session, dataset_id: str, expected: Dataset, revision: Dataset):
        with self.lock:
            self._check_revision(session, dataset_id, expected)
            session.datasets[dataset_id] = revision
            self._forget(session, dataset_id)

    def delete(self, session: Session, dataset_id: str):
        with self.lock:
            self.dataset(session, dataset_id)
            del session.datasets[dataset_id]
            self._forget(session, dataset_id)

    def _forget(self, session: Session, dataset_id: str):
        session.analyses = {
            key: item for key, item in session.analyses.items() if item[0] != dataset_id
        }

    def _check_revision(self, session: Session, dataset_id: str, expected: Dataset):
        if self.dataset(session, dataset_id) is not expected:
            raise AppError(
                "stale_dataset",
                "The dataset changed while the request ran. Retry.",
                status_code=409,
            )

    @contextmanager
    def analyze(self, session: Session, dataset_id: str) -> Iterator[Dataset]:
        with self.lock:
            dataset = self.dataset(session, dataset_id)
            if session.analyzing:
                raise AppError(
                    "analysis_limit", "A local analysis is already running.", status_code=429
                )
            session.analyzing = True
        try:
            yield dataset
        finally:
            with self.lock:
                session.analyzing = False
                session.last_seen = self.clock()

    def save_analysis(
        self, session: Session, dataset_id: str, expected: Dataset, analysis: Analysis
    ):
        with self.lock:
            self._check_revision(session, dataset_id, expected)
            if len(session.analyses) >= MAX_ANALYSES:
                del session.analyses[next(iter(session.analyses))]
            session.analyses[analysis.analysis_id] = (dataset_id, analysis)

    def answer(self, session: Session, analysis_id: str) -> Analysis:
        with self.lock:
            self._current(session)
            item = session.analyses.get(analysis_id)
            if item is None:
                raise AppError(
                    "not_found", "The analysis does not exist or expired.", status_code=404
                )
            session.last_seen = self.clock()
            return item[1]
