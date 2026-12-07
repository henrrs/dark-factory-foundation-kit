"""One local authority, immutable definitions, execution journal and published bytes."""

from contextlib import contextmanager
import fcntl
import json
from pathlib import Path
import sqlite3
import threading
import uuid

from .domain import definition, envelope
from .implementations import Implementations
from .wire import canonical, need, Problem


class Store:
    def __init__(self, directory: Path, implementations=None):
        self.registry = Registry(self, implementations or Implementations())
        self.root = directory.resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.owner = (self.root / "authority.lock").open("a")
        try:
            fcntl.flock(self.owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            self.owner.close()
            raise Problem("state", "data directory already has an active runtime") from exc
        self.changed = threading.Condition(threading.RLock())
        self.db = sqlite3.connect(self.root / "studio.sqlite3", check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS definitions(id TEXT, version TEXT, digest TEXT, document BLOB,
                PRIMARY KEY(id, version));
            CREATE TABLE IF NOT EXISTS implementation_pins (
                id TEXT, version TEXT, reference BLOB NOT NULL, PRIMARY KEY(id, version),
                FOREIGN KEY(id, version) REFERENCES definitions(id, version));
            CREATE TABLE IF NOT EXISTS package_objects (
                archive_digest TEXT PRIMARY KEY, bytes BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS package_pins (
                id TEXT, version TEXT, package_digest TEXT NOT NULL, archive_digest TEXT NOT NULL,
                PRIMARY KEY(id, version),
                FOREIGN KEY(id, version) REFERENCES definitions(id, version),
                FOREIGN KEY(archive_digest) REFERENCES package_objects(archive_digest));
            CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, status TEXT NOT NULL, document BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS events(cursor INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, document BLOB);
            CREATE INDEX IF NOT EXISTS stream ON events(run_id,cursor);
            CREATE TABLE IF NOT EXISTS blobs(id TEXT PRIMARY KEY, bytes BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS descriptors(ref BLOB PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS receipts(effect_key TEXT PRIMARY KEY, receipt TEXT NOT NULL);
        """)

    @contextmanager
    def transaction(self, after_commit=None):
        with self.changed:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield self.db
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            if after_commit:
                after_commit()
            self.changed.notify_all()

    def close(self):
        with self.changed:
            self.db.close()
            self.owner.close()

    def load(self, key):
        with self.changed:
            row = self.db.execute("SELECT document FROM runs WHERE id=?", (key,)).fetchone()
            need(row, "execution_id", "execution not found", "NOT_FOUND")
            return json.loads(row[0])

    def save(self, r):
        envelope("execution", r)
        self.db.execute(
            "INSERT INTO runs VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status,document=excluded.document",
            (r["id"], r["status"], canonical(r)),
        )

    def event(self, r, now, name, data, channel="control"):
        a = r["attempts"][-1] if r["attempts"] else None
        r["sequence"] += 1
        e = {
            "protocol_version": "1.0",
            "event_id": uuid.uuid4().hex,
            "event_type": name,
            "execution_id": r["id"],
            "attempt_id": a["id"] if a else None,
            "lease_generation": a["generation"] if a else 0,
            "sequence": r["sequence"],
            "time": now,
            "trace_id": r["id"],
            "status": r["status"],
            "channel": channel,
            "data": data,
        }
        envelope("event", e)
        self.db.execute("INSERT INTO events(run_id,document) VALUES(?,?)", (r["id"], canonical(e)))

    def stream(self, key, after=0):
        with self.changed:
            return [
                (c, json.loads(d))
                for c, d in self.db.execute(
                    "SELECT cursor,document FROM events WHERE run_id=? AND cursor>? ORDER BY cursor LIMIT 500",
                    (key, after),
                )
            ]


class Registry:
    def __init__(self, store, implementations):
        self.store = store
        self.implementations = implementations

    def validate(self, value):
        d = definition(value)
        self.implementations.select(value["implementation"])
        return d

    def publish(self, value, package=None):
        d = definition(value)
        ref = d.ref
        implementation = self.implementations.reference(value["implementation"])
        package_pin = None
        if package is not None:
            need(
                isinstance(package, dict)
                and set(package) == {"package_digest", "bytes"}
                and isinstance(package["package_digest"], str)
                and bool(package["package_digest"])
                and isinstance(package["bytes"], bytes),
                "package", "validated package bytes and digest are required",
            )
            archive_digest = __import__("hashlib").sha256(package["bytes"]).hexdigest()
            package_pin = (package["package_digest"], archive_digest, package["bytes"])
        with self.store.transaction() as db:
            inserted = db.execute(
                "INSERT OR IGNORE INTO definitions VALUES(?,?,?,?)",
                (ref["id"], ref["version"], ref["digest"], d.document),
            ).rowcount
            if inserted:
                db.execute(
                    "INSERT INTO implementation_pins VALUES(?,?,?)",
                    (ref["id"], ref["version"], canonical(implementation)),
                )
            if package_pin:
                package_digest, archive_digest, archive = package_pin
                db.execute(
                    "INSERT OR IGNORE INTO package_objects VALUES(?,?)",
                    (archive_digest, archive),
                )
                stored = db.execute(
                    "SELECT bytes FROM package_objects WHERE archive_digest=?", (archive_digest,)
                ).fetchone()
                need(stored is not None and bytes(stored[0]) == archive,
                     "package.archive_digest", "content-addressed package integrity conflict", "CONFLICT")
                db.execute(
                    "INSERT OR IGNORE INTO package_pins VALUES(?,?,?,?)",
                    (ref["id"], ref["version"], package_digest, archive_digest),
                )
            _, pinned = self.publication(ref)
            need(
                pinned == implementation,
                "implementation_ref",
                "published implementation differs or has no historical pin. Publish a new version",
                "CONFLICT",
            )
            if package_pin:
                pinned_package = db.execute(
                    "SELECT package_digest,archive_digest FROM package_pins WHERE id=? AND version=?",
                    (ref["id"], ref["version"]),
                ).fetchone()
                need(
                    pinned_package == (package_pin[0], package_pin[1]),
                    "package_digest",
                    "published revision already pins a different Step Package; publish a new version",
                    "CONFLICT",
                )
        return ref

    def publication(self, ref):
        envelope("component_ref", ref)
        with self.store.changed:
            row = self.store.db.execute(
                """SELECT d.digest,d.document,p.reference FROM definitions d
                   LEFT JOIN implementation_pins p USING(id,version)
                   WHERE d.id=? AND d.version=?""",
                (ref["id"], ref["version"]),
            ).fetchone()
            need(row, "definition_ref", "unknown version", "NOT_FOUND")
            need(
                row[0] == ref["digest"],
                "definition_ref.digest",
                "immutable version has a different digest",
                "CONFLICT",
            )
            pin = json.loads(row[2]) if row[2] else None
            if pin is not None:
                envelope("implementation_ref", pin)
            return json.loads(row[1]), pin

    def get(self, ref):
        return self.publication(ref)[0]

    def package_info(self, ref):
        # Validate that the immutable component revision exists first.
        self.publication(ref)
        with self.store.changed:
            row = self.store.db.execute(
                "SELECT package_digest,archive_digest FROM package_pins WHERE id=? AND version=?",
                (ref["id"], ref["version"]),
            ).fetchone()
        if not row:
            return None
        return {"package_digest": row[0], "archive_digest": row[1]}

    def package(self, ref):
        info = self.package_info(ref)
        need(info is not None, "package", "published revision has no persisted Step Package", "NOT_FOUND")
        with self.store.changed:
            row = self.store.db.execute(
                "SELECT bytes FROM package_objects WHERE archive_digest=?", (info["archive_digest"],)
            ).fetchone()
        need(row is not None, "package", "published Step Package object is missing", "STORAGE_ERROR")
        payload = bytes(row[0])
        need(__import__("hashlib").sha256(payload).hexdigest() == info["archive_digest"],
             "package", "published Step Package failed its archive digest", "STORAGE_ERROR")
        return info, payload

    def require_implementation(self, definition, pin):
        need(
            pin is not None,
            "implementation_ref",
            "historical revision has no implementation pin",
            "IMPLEMENTATION_UNPINNED",
        )
        need(
            self.implementations.reference(definition["implementation"]) == pin,
            "implementation_ref",
            "published implementation is unavailable at its pinned digest",
            "IMPLEMENTATION_CHANGED",
        )

    def catalog(self):
        with self.store.changed:
            return [
                {
                    "ref": {"id": i, "version": v, "digest": h},
                    "definition": json.loads(d),
                    "implementation_ref": json.loads(pin) if pin else None,
                    "package": self.package_info({"id": i, "version": v, "digest": h}),
                }
                for i, v, h, d, pin in self.store.db.execute(
                    """SELECT d.id,d.version,d.digest,d.document,p.reference FROM definitions d
                       LEFT JOIN implementation_pins p USING(id,version) ORDER BY d.id,d.version"""
                )
            ]
