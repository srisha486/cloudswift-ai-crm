import crm_pg
"""One local FastAPI worker. Process committed paste events; never approve or send."""
import asyncio
from contextlib import asynccontextmanager, closing
from datetime import datetime, timezone
from pathlib import Path
import logging
import sqlite3
from threading import Event, Lock, Thread

from approval_queue import router as drafts
from client_memory import router as memory
from client_memory import memory_service
from paste_sync import changes_after, ensure
from src import score_risk_data as scores
from src.score_and_risk import score_deal

log = logging.getLogger("uvicorn.error")
STREAMS = ("deals", "memory")


class LiveSync:
    def __init__(self, path, interval=5):
        self.path = Path(path).resolve()
        self.interval = interval
        self.stop = Event()
        self.lock = Lock()
        self.thread = None
        self.info = {"last_poll": None, "latest_version": None, "errors": {},
                     "interval_seconds": interval, "checkpoints": {}}
        self.refresh_memory = True

    def _db(self):
        if crm_pg.enabled():
            return crm_pg.connect()
        return sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=3)

    def initialize(self):
        # Establish the baseline before the API accepts its first save.
        if Path(drafts.service.DB_PATH).resolve() != self.path:
            raise RuntimeError("Approval Queue and central database paths differ.")
        # Initialize approval tables on the backend, not on a frontend page load.
        if not crm_pg.enabled() and not self.path.is_file():
            raise RuntimeError("Shared CRM database is missing.")
        drafts.service.init_db()
        with closing(self._db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            ensure(db)
            latest = db.execute("SELECT coalesce(max(version),0) FROM paste_changes").fetchone()[0]
            if not crm_pg.enabled():
                db.execute("""CREATE TABLE IF NOT EXISTS live_sync_checkpoint (
                consumer TEXT PRIMARY KEY, version INTEGER NOT NULL CHECK(version>=0))""")
            for name in STREAMS:
                db.execute("INSERT INTO live_sync_checkpoint VALUES (?,?) ON CONFLICT(consumer) DO NOTHING",
                           (name, latest if name == "deals" else 0))
        self.refresh_memory = True

    def _advance(self, name, old, new):
        with closing(self._db()) as db, db:
            result = db.execute("""UPDATE live_sync_checkpoint SET version=?
                                   WHERE consumer=? AND version=?""", (new, name, old))
            if result.rowcount != 1:
                raise RuntimeError("Checkpoint changed. Use one server worker.")

    def _memory(self):
        with memory.index_lock:
            report = memory_service.sync_memory_index(
                store=memory.get_store(), db_path=self.path, sqlite_only=True)
        return report["total_vectors"]

    def _deals(self, event):
        # Score the current linked snapshot. Corrections refresh scores only.
        saved = event["action"] == "SAVED"
        ids = set(event["deal_ids"]) if saved else None
        if saved and not ids:
            return {}
        rows = scores.load_score_risk_records(db_path=self.path)
        outcomes = {}
        for row in rows:
            deal = row["deal_id"]
            if saved and deal not in ids:
                continue
            inputs = row["score_inputs"]
            scores.save_score_result(
                deal, row["conversation_id"], inputs, score_deal(inputs),
                manual_overrides=row["manual_overrides"], db_path=self.path,
                expected_revision=scores.score_revision(row))
            if not saved or row["conversation_id"] != event["conversation_id"]:
                outcomes[deal] = "refreshed"
                continue
            # Same transaction and eligibility checks as POST /approvals/sync.
            # Never generate a draft for a different conversation during replay.
            with closing(self._db()) as db, db:
                db.row_factory = sqlite3.Row
                db.execute("BEGIN IMMEDIATE")
                candidate = db.execute(drafts._CANDIDATES, (deal, deal)).fetchone()
                if not candidate or candidate["conversation_id"] != event["conversation_id"]:
                    outcomes[deal] = "superseded"
                    continue
                reason = drafts._skip(db, candidate, allow_unset=True)
                if reason == "calculate_score_first":
                    raise RuntimeError("Score snapshot changed.")
                if not reason:
                    drafts._insert(db, candidate)
                outcomes[deal] = reason or "created"
        for deal in (ids or set()) - outcomes.keys():
            outcomes[deal] = "no_longer_linked"
        return outcomes

    def _update(self, **values):
        with self.lock:
            self.info.update(values)

    def health(self):
        with self.lock:
            state = self.info.copy()
        running = bool(self.thread and self.thread.is_alive())
        if not running:
            status = "stopped"
        elif state["errors"]:
            status = "retrying"
        elif state["last_poll"] is None:
            status = "starting"
        elif any(v < state["latest_version"] for v in state["checkpoints"].values()):
            status = "catching_up"
        else:
            status = "ready"
        return dict(state, status=status, running=running)

    def poll(self):
        with closing(self._db()) as db:
            latest = db.execute("SELECT coalesce(max(version),0) FROM paste_changes").fetchone()[0]
            positions = dict(db.execute("SELECT consumer,version FROM live_sync_checkpoint"))
        errors = {}
        for name in STREAMS:
            try:
                previous = positions[name]
                if previous > latest:
                    raise RuntimeError("Feed behind checkpoint. Verify database restoration.")
                if name == "memory":
                    if self.refresh_memory or previous < latest:
                        count = self._memory()
                        self._advance(name, previous, latest)
                        positions[name] = latest
                        self.refresh_memory = False
                        self._update(indexed_chunks=count)
                elif previous < latest:
                    for event in changes_after(previous, self.path):
                        if self.stop.is_set() or event["version"] > latest:
                            break
                        outcomes = self._deals(event)
                        self._advance(name, previous, event["version"])
                        positions[name] = previous = event["version"]
                        self._update(last_deal_actions=outcomes)
            except Exception as exc:
                errors[name] = type(exc).__name__
                log.error("Live sync %s after version %s failed (%s). Will retry.",
                          name, positions.get(name), errors[name])
        self._update(checkpoints=positions, errors=errors, latest_version=latest,
                     last_poll=datetime.now(timezone.utc).isoformat())

    def _run(self):
        while not self.stop.is_set():
            try:
                self.poll()
            except Exception as exc:
                self._update(errors={"feed": type(exc).__name__})
                log.error("Live sync feed error (%s). Will retry.", type(exc).__name__)
            self.stop.wait(self.interval)

    def start(self):
        self.initialize()
        self.stop.clear()
        self.thread = Thread(target=self._run, name="cloudswift-live-sync", daemon=True)
        self.thread.start()


def install(app, path, *, interval=5):
    worker = LiveSync(path, interval)
    previous = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application):
        async with previous(application) as state:
            worker.start()
            try:
                yield state
            finally:
                worker.stop.set()
                await asyncio.to_thread(worker.thread.join)

    app.router.lifespan_context = lifespan
    app.state.live_sync = worker
    app.add_api_route("/sync/health", worker.health, methods=["GET"], tags=["Synchronization"])
