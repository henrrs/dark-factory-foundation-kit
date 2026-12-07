import csv
from pathlib import Path
import re

from .domain import envelope
from .wire import LIMIT, SECRET_TEXT, Problem, canonical, check_tree, digest, need, parse, safe_path

MEDIA = {
    "markdown": "text/markdown",
    "text": "text/plain",
    "json": "application/json",
    "csv": "text/csv",
    "binary": "application/octet-stream",
    "pdf": "application/pdf",
    "parquet": "application/vnd.apache.parquet",
}


def local_file(work: Path, relative: str, direction: str) -> Path:
    safe_path(relative, direction)
    p = work
    for part in relative.split("/"):
        p = p / part
        need(not p.is_symlink(), "bindings.path", "symbolic link rejected")
    return p


def bytes_at(path):
    need(path.is_file() and path.stat().st_size <= LIMIT, "bindings.path", "missing or oversized bound file")
    with path.open("rb") as f:
        data = f.read(LIMIT + 1)
    need(len(data) <= LIMIT, "bindings.path", "size limit exceeded")
    return data


def markdown_headings(text):
    headings = set()
    fence = ""
    for line in text.splitlines():
        boundary = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence:
            if boundary and boundary[1].startswith(fence) and not boundary[2].strip():
                fence = ""
        elif boundary:
            fence = boundary[1]
        else:
            title = re.match(r"^ {0,3}#{1,6}[ \t]+(.+)$", line)
            if title:
                headings.add(re.sub(r"[ \t]+#+$", "", title[1].strip()).strip())
    return headings


def inspect_bytes(data, port):
    cs = port.get("constraints", {})
    need(
        len(data) <= cs.get("max_size_bytes", LIMIT) and (data or not cs.get("nonempty")),
        "artifact.size_bytes",
        "invalid artifact size",
    )
    if (
        port["format"] in ("text", "markdown", "json", "csv")
        or cs.get("encoding")
        or cs.get("required_sections")
    ):
        try:
            text = data.decode("utf-8")
        except UnicodeError as exc:
            raise Problem("artifact.encoding", "UTF-8 required") from exc
        need(not SECRET_TEXT.search(text), "artifact", "credential-like content rejected", "SENSITIVE_DATA")
        headings = markdown_headings(text) if cs.get("required_sections") else set()
        need(
            set(cs.get("required_sections", [])) <= headings,
            "artifact.required_sections",
            "missing Markdown heading",
        )
    if port["format"] == "json":
        parse(data)
    elif port["format"] == "csv":
        try:
            rows = csv.reader(text.splitlines(keepends=True), strict=True)
            first = next(rows, [])
            need(
                first and all(len(row) == len(first) for row in rows),
                "artifact.csv",
                "CSV must have consistent columns",
            )
        except csv.Error as exc:
            raise Problem("artifact.csv", "invalid CSV") from exc


class ArtifactStore:
    def __init__(self, store):
        self.store = store

    def stage(self, data, filename, port):
        inspect_bytes(data, port)
        h = digest(data)
        ref = {
            "kind": "artifact",
            "artifact_id": h[7:],
            "checksum": h,
            "size_bytes": len(data),
            "filename": filename,
            "media_type": MEDIA[port["format"]],
            "semantic_type": port["type"],
        }
        envelope("artifact", ref)
        return ref

    def read(self, ref, port=None):
        envelope("artifact", ref)
        with self.store.changed:
            row = self.store.db.execute(
                "SELECT bytes FROM blobs WHERE id=? AND EXISTS (SELECT 1 FROM descriptors WHERE ref=?)",
                (ref["artifact_id"], canonical(ref)),
            ).fetchone()
        need(row, "artifact", "unknown published descriptor")
        data = row[0]
        self.verify(ref, data, port)
        return data

    @staticmethod
    def verify(ref, data, port):
        need(
            digest(data) == ref["checksum"] == "sha256:" + ref["artifact_id"]
            and len(data) == ref["size_bytes"],
            "artifact.checksum",
            "integrity check failed",
        )
        if port:
            need(
                ref["media_type"] == MEDIA[port["format"]] and ref["semantic_type"] == port["type"],
                "artifact",
                "incompatible representation",
            )
            inspect_bytes(data, port)

    def publish(self, prepared):
        # Called inside the successful terminal transaction. Verify an existing blob on dedup too.
        for ref, data in prepared:
            db = self.store.db
            db.execute("INSERT OR IGNORE INTO blobs VALUES(?,?)", (ref["artifact_id"], data))
            db.execute("INSERT OR IGNORE INTO descriptors VALUES(?)", (canonical(ref),))
            self.read(ref)

    def materialize(self, d, inputs, work):
        for name, b in d["bindings"]["inputs"].items():
            if name not in inputs or b["target"] not in ("file", "json_file"):
                continue
            p = local_file(work, b["path"], "inputs")
            p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            data = (
                self.read(inputs[name], d["contract"]["inputs"][name])
                if b["target"] == "file"
                else canonical(inputs[name])
            )
            p.write_bytes(data)

    def collect(self, d, proposal, work):
        values = dict(proposal["outputs"])
        prepared = []
        declared = d["contract"]["outputs"]
        for name, b in d["bindings"]["outputs"].items():
            if b["source"] not in ("file", "json_file"):
                continue
            need(name not in values, "outputs." + name, "ambiguous output source")
            path = local_file(work, b["path"], "outputs")
            if not path.exists():
                continue
            data = bytes_at(path)
            if b["source"] == "file":
                ref = self.stage(data, path.name, declared[name])
                values[name] = ref
                prepared.append((ref, data))
            else:
                values[name] = parse(data)
        check_tree(values)
        need(len(canonical(values)) <= LIMIT, "outputs", "inline size limit exceeded")
        return values, prepared
