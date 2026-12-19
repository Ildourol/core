"""Durable append-only maintenance journal, content-addressed blob store and snapshots.

The history is a canonical dependency-free record of every maintenance
transaction, verification/drift observation and recovery.  It is designed to
survive index regeneration and never lives inside the active migration tree.

Design summary
--------------
* ``maintenance_history/history.jsonl`` is append-only UTF-8 JSONL.  Each event
  has a 1-based ``seq``, ``prev_event_hash`` (64 zeros for genesis), an
  ``event_hash`` and a derived ``event_id``.  The hashed payload is the
  canonical JSON of the event without ``event_id``/``event_hash`` (``event_id``
  is derived from ``seq`` and ``event_hash`` so it cannot participate in its own
  hash).
* Full pre/post file bytes are stored content-addressed under
  ``blobs/sha256/<sha256>``.  Initial corpus snapshots store only a manifest of
  path/SHA-256/size entries under ``manifests/<manifest_sha256>.json``; they
  never copy the ~60 MB active corpus into the blob store.
* ``verify()`` is strictly read-only and reports journal tamper/duplicate/missing
  events, hash-chain breakage, blob reference mismatches, manifest mismatches and
  derived transaction state.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from typing import Any, Iterable

from . import ORDERING_POLICY, SCHEMA_VERSION, TOOL_VERSION
from .config import Config
from .util import (
    ScopeError,
    append_jsonl_durable,
    atomic_write_bytes,
    canonical_json,
    normalize_relpath,
    read_json,
    sha256_bytes,
    sha256_file,
    sha256_text,
    utc_now_iso,
)

GENESIS_PREV_HASH = "0" * 64
_HEX64 = re.compile(r"^[0-9a-f]{64}$")

EVENT_TYPES = (
    "initial_snapshot",
    "verified",
    "prepared",
    "applied",
    "committed",
    "aborted",
    "recovered",
    "rolled_back",
    "observed_drift",
)
EVENT_TYPE_SET = frozenset(EVENT_TYPES)

TRANSACTION_EVENT_TYPES = frozenset(
    {"prepared", "applied", "committed", "aborted", "recovered", "rolled_back", "verified"}
)
TERMINAL_EVENT_TYPES = frozenset({"committed", "aborted", "recovered", "rolled_back"})

_REQUIRED_EVENT_FIELDS = (
    "seq",
    "event_id",
    "prev_event_hash",
    "event_hash",
    "timestamp",
    "transaction_id",
    "event_type",
    "actor_label",
    "plan_digest",
    "source_head",
)

_DEFAULT_EVENT_FIELDS: dict[str, Any] = {
    "transaction_id": None,
    "reason": None,
    "plan_digest": None,
    "source_head": None,
    "before_corpus_digest": None,
    "after_corpus_digest": None,
    "affected_paths": [],
    "before_blobs": [],
    "after_blobs": [],
    "original_migration_ids": [],
    "new_migration_ids": [],
    "order": None,
    "candidate_ids": [],
    "verification_digest": None,
    "approval": None,
    "rollback_of": None,
}


def _is_hex64(value: Any) -> bool:
    return isinstance(value, str) and bool(_HEX64.fullmatch(value))


def compute_event_hash(event: dict[str, Any]) -> str:
    """Hash an event payload (all fields except event_hash and derived event_id)."""
    payload = {k: v for k, v in event.items() if k not in ("event_hash", "event_id")}
    return sha256_text(canonical_json(payload))


def derive_event_id(seq: int, event_hash: str) -> str:
    return f"evt_{int(seq):06d}_{event_hash[:16]}"


def _manifest_files_from_discovery(discovery: Any) -> list[dict[str, Any]]:
    files: list[dict[str, Any]] = []
    seen: set[str] = set()
    for migration in getattr(discovery, "migrations", []) or []:
        path = normalize_relpath(getattr(migration, "relpath", ""))
        if not path or path in seen:
            continue
        seen.add(path)
        files.append(
            {
                "path": path,
                "sha256": str(getattr(migration, "sha256", "")),
                "bytes": int(getattr(migration, "bytes", 0)),
            }
        )
    files.sort(key=lambda item: item["path"])
    return files


def _normalize_manifest_files(files: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in files:
        if not isinstance(item, dict):
            raise ValueError("manifest file entry must be an object")
        path = normalize_relpath(str(item.get("path", "")))
        sha = item.get("sha256")
        size = item.get("bytes", 0)
        if not path or path in seen:
            raise ValueError(f"invalid or duplicate manifest path: {path!r}")
        if not _is_hex64(sha):
            raise ValueError(f"invalid manifest sha256 for {path!r}")
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            raise ValueError(f"invalid manifest size for {path!r}")
        seen.add(path)
        out.append({"path": path, "sha256": sha, "bytes": size})
    out.sort(key=lambda item: item["path"])
    return out


def corpus_digest_for_files(files: Iterable[dict[str, Any]]) -> str:
    normalized = _normalize_manifest_files(files)
    payload = "".join(f"{item['path']}\0{item['sha256']}\n" for item in normalized)
    return sha256_text(payload)


def manifest_object(files: Iterable[dict[str, Any]]) -> dict[str, Any]:
    normalized = _normalize_manifest_files(files)
    return {
        "schema_version": 1,
        "corpus_digest": corpus_digest_for_files(normalized),
        "files": normalized,
        "count": len(normalized),
        "total_bytes": sum(item["bytes"] for item in normalized),
    }


def manifest_ref(manifest_sha: str, manifest: dict[str, Any]) -> dict[str, Any]:
    return {
        "sha256": manifest_sha,
        "corpus_digest": manifest["corpus_digest"],
        "path": f"manifests/{manifest_sha}.json",
        "file_count": manifest["count"],
        "total_bytes": manifest["total_bytes"],
    }


def derive_transactions(events: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Derive per-transaction status and evidence from journal events."""
    transactions: dict[str, dict[str, Any]] = {}
    ordered: list[dict[str, Any]] = [ev for ev in events if isinstance(ev, dict)]

    for event in ordered:
        tx_id = event.get("transaction_id")
        if tx_id is None:
            continue
        rec = transactions.get(tx_id)
        if rec is None:
            rec = {
                "transaction_id": tx_id,
                "events": [],
                "event_seqs": [],
                "event_types": [],
                "status": "unknown",
                "incomplete": True,
                "first_seq": event.get("seq"),
                "last_event_seq": event.get("seq"),
                "plan_digest": None,
                "rollback_of": None,
                "rollback_evidence": None,
                "approval": None,
                "verification_digest": None,
                "actor_label": None,
                "reason": None,
                "source_head": None,
                "before_corpus_digest": None,
                "after_corpus_digest": None,
                "affected_paths": [],
                "before_blobs": [],
                "after_blobs": [],
                "before_manifest": None,
                "after_manifest": None,
                "before_manifest_sha256": None,
                "after_manifest_sha256": None,
                "original_migration_ids": [],
                "new_migration_ids": [],
                "order": None,
                "candidate_ids": [],
            }
            transactions[tx_id] = rec
        rec["events"].append(event)
        rec["event_seqs"].append(event.get("seq"))
        rec["event_types"].append(event.get("event_type"))
        rec["last_event_seq"] = event.get("seq")
        if event.get("plan_digest") is not None:
            rec["plan_digest"] = event.get("plan_digest")
        if event.get("rollback_of") is not None:
            rec["rollback_of"] = event.get("rollback_of")
        if event.get("approval") is not None:
            rec["approval"] = event.get("approval")
        if event.get("verification_digest") is not None:
            rec["verification_digest"] = event.get("verification_digest")
        if event.get("actor_label") is not None:
            rec["actor_label"] = event.get("actor_label")
        if event.get("reason") is not None:
            rec["reason"] = event.get("reason")
        if event.get("source_head") is not None:
            rec["source_head"] = event.get("source_head")
        if event.get("before_corpus_digest") is not None:
            rec["before_corpus_digest"] = event.get("before_corpus_digest")
        if event.get("after_corpus_digest") is not None:
            rec["after_corpus_digest"] = event.get("after_corpus_digest")
        for key in ("affected_paths", "before_blobs", "after_blobs", "original_migration_ids", "new_migration_ids", "candidate_ids"):
            value = event.get(key)
            if isinstance(value, list) and value:
                rec[key] = value
        for key in ("before_manifest", "after_manifest", "order", "rollback_evidence"):
            value = event.get(key)
            if value is not None:
                rec[key] = value
        for key in ("before_manifest_sha256", "after_manifest_sha256"):
            value = event.get(key)
            if value is not None:
                rec[key] = value

    terminal_by_tx: dict[str, dict[str, Any]] = {}
    for tx_id, rec in transactions.items():
        first_terminal = None
        last_nonterminal_phase = "unknown"
        has_prepared = False
        has_applied = False
        for event in rec["events"]:
            et = event.get("event_type")
            if et == "prepared":
                has_prepared = True
                if first_terminal is None:
                    last_nonterminal_phase = "prepared"
            elif et == "applied":
                has_applied = True
                if first_terminal is None:
                    last_nonterminal_phase = "applied"
            elif et in TERMINAL_EVENT_TYPES and first_terminal is None:
                first_terminal = event
        rec["has_prepared"] = has_prepared
        rec["has_applied"] = has_applied
        if first_terminal is not None:
            rec["status"] = str(first_terminal.get("event_type"))
            rec["terminal_seq"] = first_terminal.get("seq")
            rec["terminal_event"] = first_terminal
            rec["incomplete"] = False
            terminal_by_tx[tx_id] = first_terminal
        elif has_applied:
            rec["status"] = "applied"
            rec["incomplete"] = True
        elif has_prepared:
            rec["status"] = "prepared"
            rec["incomplete"] = True
        else:
            rec["status"] = "unknown"
            rec["incomplete"] = True

    # Link rollback transactions to their original transaction.
    for tx_id, rec in transactions.items():
        if rec["status"] == "rolled_back" and rec.get("rollback_of"):
            original_id = rec["rollback_of"]
            original = transactions.get(original_id)
            if original is not None:
                original.setdefault("rolled_back_by", [])
                if tx_id not in original["rolled_back_by"]:
                    original["rolled_back_by"].append(tx_id)
                original["rolled_back"] = True
                if original["status"] == "committed":
                    original["pre_rollback_status"] = "committed"
                    original["status"] = "rolled_back"
    return transactions


class History:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.history_dir = cfg.history_dir
        self.journal_path = self.history_dir / "history.jsonl"
        self.blobs_dir = self.history_dir / "blobs" / "sha256"
        self.transactions_dir = self.history_dir / "transactions"
        self.manifests_dir = self.history_dir / "manifests"

    # ------------------------------------------------------------------ paths
    def transaction_dir(self, tx_id: str) -> Path:
        if not isinstance(tx_id, str) or not re.fullmatch(r"[A-Za-z0-9_]+", tx_id):
            raise ValueError(f"invalid transaction id: {tx_id!r}")
        return self.transactions_dir / tx_id

    def blob_path(self, sha: str) -> Path:
        if not _is_hex64(sha):
            raise ValueError(f"invalid blob sha256: {sha!r}")
        return self.blobs_dir / sha

    def manifest_path(self, sha: str) -> Path:
        if not _is_hex64(sha):
            raise ValueError(f"invalid manifest sha256: {sha!r}")
        return self.manifests_dir / f"{sha}.json"

    # --------------------------------------------------------------- blob store
    def put_blob(self, data: bytes) -> str:
        if not isinstance(data, (bytes, bytearray)):
            raise TypeError("blob data must be bytes")
        raw = bytes(data)
        sha = sha256_bytes(raw)
        path = self.blob_path(sha)
        if path.is_file():
            try:
                if sha256_file(path) == sha:
                    return sha
            except OSError:
                pass
        self.blobs_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(path, raw)
        return sha

    def has_blob(self, sha: str) -> bool:
        if not _is_hex64(sha):
            return False
        path = self.blobs_dir / sha
        try:
            return path.is_file() and not path.is_symlink()
        except OSError:
            return False

    def get_blob(self, sha: str) -> bytes:
        if not _is_hex64(sha):
            raise ValueError(f"invalid blob sha256: {sha!r}")
        path = self.blobs_dir / sha
        if not path.is_file():
            raise FileNotFoundError(f"blob not found: {sha}")
        data = path.read_bytes()
        actual = sha256_bytes(data)
        if actual != sha:
            raise ValueError(f"blob content hash mismatch for {sha}: got {actual}")
        return data

    # ----------------------------------------------------------------- manifests
    def write_manifest(self, files: Iterable[dict[str, Any]]) -> dict[str, Any]:
        obj = manifest_object(files)
        sha = sha256_text(canonical_json(obj))
        self.manifests_dir.mkdir(parents=True, exist_ok=True)
        path = self.manifests_dir / f"{sha}.json"
        if not path.is_file():
            atomic_write_bytes(path, (canonical_json(obj) + "\n").encode("utf-8"))
        return manifest_ref(sha, obj)

    def load_manifest(self, ref_or_sha: Any) -> dict[str, Any]:
        if isinstance(ref_or_sha, dict):
            sha = ref_or_sha.get("sha256")
        else:
            sha = ref_or_sha
        if not _is_hex64(sha):
            raise ValueError(f"invalid manifest reference: {ref_or_sha!r}")
        raw = read_json(self.manifest_path(sha))
        if not isinstance(raw, dict):
            raise ValueError("manifest is not an object")
        actual = sha256_text(canonical_json(raw))
        if actual != sha:
            raise ValueError(f"manifest hash mismatch for {sha}: got {actual}")
        normalized = manifest_object(raw.get("files", []))
        if normalized.get("corpus_digest") != raw.get("corpus_digest"):
            raise ValueError("manifest corpus digest mismatch")
        if raw.get("count") != normalized["count"] or raw.get("total_bytes") != normalized["total_bytes"]:
            raise ValueError("manifest summary mismatch")
        return raw

    # ------------------------------------------------------------------- journal
    def _read_journal_lines(self) -> list[tuple[int, str]]:
        if not self.journal_path.exists():
            return []
        text = self.journal_path.read_text(encoding="utf-8")
        lines: list[tuple[int, str]] = []
        for lineno, line in enumerate(text.split("\n"), 1):
            if line.strip():
                lines.append((lineno, line))
        return lines

    def events(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for lineno, line in self._read_journal_lines():
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"history.jsonl:{lineno}: invalid JSON: {exc}") from exc
            if not isinstance(obj, dict):
                raise ValueError(f"history.jsonl:{lineno}: event is not an object")
            out.append(obj)
        return out

    def _tail(self) -> tuple[int, str]:
        """Return (last_seq, last_event_hash) checking only the tail structure."""
        lines = self._read_journal_lines()
        if not lines:
            return 0, GENESIS_PREV_HASH
        lineno, line = lines[-1]
        try:
            last = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"history.jsonl:{lineno}: invalid JSON: {exc}") from exc
        if not isinstance(last, dict):
            raise ValueError(f"history.jsonl:{lineno}: event is not an object")
        seq = last.get("seq")
        event_hash = last.get("event_hash")
        if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1:
            raise ValueError("history tail has invalid seq")
        if not _is_hex64(event_hash):
            raise ValueError("history tail has invalid event_hash")
        return seq, event_hash

    def last_seq(self) -> int:
        return self._tail()[0]

    def next_seq(self) -> int:
        return self._tail()[0] + 1

    def append_event(self, event_type: str, **fields: Any) -> dict[str, Any]:
        if event_type not in EVENT_TYPE_SET:
            raise ValueError(f"unknown history event_type: {event_type!r}")
        for reserved in ("seq", "event_hash", "prev_event_hash", "event_id"):
            if reserved in fields:
                raise ValueError(f"reserved event field cannot be supplied: {reserved}")
        timestamp = fields.pop("timestamp", None) or utc_now_iso()
        last_seq, prev_hash = self._tail()
        event: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "tool_version": TOOL_VERSION,
            "seq": last_seq + 1,
            "prev_event_hash": prev_hash,
            "timestamp": timestamp,
            "event_type": event_type,
        }
        for key, default in _DEFAULT_EVENT_FIELDS.items():
            value = fields.pop(key, default)
            if isinstance(value, list):
                value = list(value)
            elif isinstance(value, dict):
                value = dict(value)
            event[key] = value
        for key, value in fields.items():
            event[key] = value
        # Validate canonical serializability before touching disk.
        canonical_json(event)
        event_hash = compute_event_hash(event)
        event["event_hash"] = event_hash
        event["event_id"] = derive_event_id(event["seq"], event_hash)
        append_jsonl_durable(self.journal_path, event)
        try:
            dir_fd = os.open(str(self.journal_path.parent), os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass
        return event

    def transaction(self, tx_id: str) -> dict[str, Any] | None:
        if not isinstance(tx_id, str) or not tx_id:
            return None
        try:
            events = self.events()
        except ValueError:
            return None
        return derive_transactions(events).get(tx_id)

    def transactions(self) -> dict[str, dict[str, Any]]:
        try:
            events = self.events()
        except ValueError:
            return {}
        return derive_transactions(events)

    # --------------------------------------------------------------- verification
    def verify(self) -> dict[str, Any]:
        errors: list[dict[str, Any]] = []
        warnings: list[dict[str, Any]] = []
        events: list[dict[str, Any]] = []
        missing_preimages: list[dict[str, Any]] = []
        blob_refs = 0
        blob_checked: dict[str, bool] = {}
        manifest_cache: dict[str, dict[str, Any] | None] = {}

        def add_error(code: str, message: str, **extra: Any) -> None:
            entry: dict[str, Any] = {"code": code, "message": message}
            entry.update(extra)
            errors.append(entry)

        def add_warning(code: str, message: str, **extra: Any) -> None:
            entry: dict[str, Any] = {"code": code, "message": message}
            entry.update(extra)
            warnings.append(entry)

        if not self.journal_path.exists():
            add_warning("journal_missing", "history journal does not exist yet")
            return {
                "ok": True,
                "errors": errors,
                "warnings": warnings,
                "events": 0,
                "initialized": False,
                "transactions": {},
                "incomplete_transactions": [],
                "blob_references": 0,
                "missing_preimages": [],
            }

        try:
            raw_text = self.journal_path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            add_error("journal_unreadable", f"cannot read journal as UTF-8: {exc}")
            return {
                "ok": False,
                "errors": errors,
                "warnings": warnings,
                "events": 0,
                "initialized": True,
                "transactions": {},
                "incomplete_transactions": [],
                "blob_references": 0,
                "missing_preimages": [],
            }

        seen_seqs: set[int] = set()
        seen_event_ids: set[str] = set()
        expected_seq = 1
        expected_prev = GENESIS_PREV_HASH
        raw_events: list[dict[str, Any]] = []

        for lineno, line in enumerate(raw_text.split("\n"), 1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                add_error("invalid_json", f"line {lineno}: invalid JSON: {exc}", line=lineno)
                expected_seq += 1
                continue
            if not isinstance(event, dict):
                add_error("invalid_event", f"line {lineno}: event is not an object", line=lineno)
                expected_seq += 1
                continue
            raw_events.append(event)

            seq = event.get("seq")
            event_type = event.get("event_type")
            tx_id = event.get("transaction_id")
            if event_type not in EVENT_TYPE_SET:
                add_error(
                    "invalid_event_type",
                    f"event at line {lineno} has invalid event_type {event_type!r}",
                    line=lineno,
                    seq=seq,
                )
            for required in _REQUIRED_EVENT_FIELDS:
                if required not in event:
                    add_error(
                        "missing_required_field",
                        f"event seq {seq!r} missing required field {required}",
                        line=lineno,
                        seq=seq,
                        field=required,
                    )
            if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1:
                add_error("invalid_seq", f"line {lineno}: seq must be a positive integer", line=lineno)
                seq = None
            else:
                if seq in seen_seqs:
                    add_error(
                        "duplicate_seq",
                        f"duplicate event seq {seq}",
                        line=lineno,
                        seq=seq,
                    )
                if seq != expected_seq:
                    add_error(
                        "seq_mismatch",
                        f"expected seq {expected_seq}, found {seq}",
                        line=lineno,
                        seq=seq,
                        expected_seq=expected_seq,
                    )
                seen_seqs.add(seq)
                expected_seq = seq + 1

            event_id = event.get("event_id")
            if isinstance(event_id, str):
                if event_id in seen_event_ids:
                    add_error(
                        "duplicate_event_id",
                        f"duplicate event_id {event_id}",
                        line=lineno,
                        seq=seq,
                    )
                seen_event_ids.add(event_id)
            else:
                add_error("invalid_event_id", f"event seq {seq!r} has invalid event_id", line=lineno, seq=seq)

            prev_hash = event.get("prev_event_hash")
            if prev_hash != expected_prev:
                add_error(
                    "prev_hash_mismatch",
                    f"event seq {seq!r} prev_event_hash does not match previous event hash",
                    line=lineno,
                    seq=seq,
                    expected_prev_event_hash=expected_prev,
                    actual_prev_event_hash=prev_hash,
                )

            stored_hash = event.get("event_hash")
            try:
                recomputed = compute_event_hash(event)
            except (TypeError, ValueError) as exc:
                add_error("event_unhashable", f"event seq {seq!r} cannot be canonicalized: {exc}", line=lineno, seq=seq)
                recomputed = None
            if not _is_hex64(stored_hash):
                add_error("invalid_event_hash", f"event seq {seq!r} has invalid event_hash", line=lineno, seq=seq)
            elif recomputed is not None and stored_hash != recomputed:
                add_error(
                    "event_hash_mismatch",
                    f"event seq {seq!r} hash does not match canonical payload (tampering evidence)",
                    line=lineno,
                    seq=seq,
                    stored_event_hash=stored_hash,
                    recomputed_event_hash=recomputed,
                )
            if isinstance(stored_hash, str) and seq is not None:
                derived_id = derive_event_id(seq, stored_hash)
                if event_id != derived_id:
                    add_error(
                        "event_id_mismatch",
                        f"event seq {seq!r} event_id does not match seq+event_hash",
                        line=lineno,
                        seq=seq,
                        expected_event_id=derived_id,
                        actual_event_id=event_id,
                    )
            if isinstance(stored_hash, str):
                expected_prev = stored_hash
            else:
                expected_prev = ""

            timestamp = event.get("timestamp")
            if not isinstance(timestamp, str) or not timestamp:
                add_error("invalid_timestamp", f"event seq {seq!r} missing timestamp", line=lineno, seq=seq)
            else:
                try:
                    parsed_ts = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
                    if parsed_ts.tzinfo is None:
                        add_error("invalid_timestamp", f"event seq {seq!r} timestamp lacks timezone", line=lineno, seq=seq)
                except ValueError:
                    add_error("invalid_timestamp", f"event seq {seq!r} has invalid timestamp {timestamp!r}", line=lineno, seq=seq)

            if "actor_label" in event and (not isinstance(event.get("actor_label"), str) or not event.get("actor_label")):
                add_error("invalid_actor_label", f"event seq {seq!r} has invalid actor_label", line=lineno, seq=seq)
            if "affected_paths" in event and not isinstance(event.get("affected_paths"), list):
                add_error("invalid_affected_paths", f"event seq {seq!r} affected_paths must be a list", line=lineno, seq=seq)

            events.append(event)

            # Manifests referenced by the event.
            loaded_manifests: dict[str, dict[str, Any] | None] = {}
            for ref_key in ("manifest", "before_manifest", "after_manifest"):
                ref = event.get(ref_key)
                if ref is None:
                    loaded_manifests[ref_key] = None
                    continue
                if not isinstance(ref, dict):
                    add_error(
                        "invalid_manifest_ref",
                        f"event seq {seq!r} {ref_key} must be an object",
                        line=lineno,
                        seq=seq,
                        field=ref_key,
                    )
                    loaded_manifests[ref_key] = None
                    continue
                ref_sha = ref.get("sha256")
                if not _is_hex64(ref_sha):
                    add_error(
                        "invalid_manifest_ref",
                        f"event seq {seq!r} {ref_key} has invalid sha256",
                        line=lineno,
                        seq=seq,
                        field=ref_key,
                    )
                    loaded_manifests[ref_key] = None
                    continue
                if ref.get("path") != f"manifests/{ref_sha}.json":
                    add_error(
                        "manifest_path_mismatch",
                        f"event seq {seq!r} {ref_key} path does not match manifests/<sha>.json",
                        line=lineno,
                        seq=seq,
                        field=ref_key,
                    )
                manifest_obj = manifest_cache.get(ref_sha)
                if ref_sha not in manifest_cache:
                    mpath = self.manifest_path(ref_sha)
                    if not mpath.is_file():
                        add_error(
                            "manifest_missing",
                            f"manifest {ref_sha} referenced by event seq {seq!r} is missing",
                            line=lineno,
                            seq=seq,
                            manifest_sha256=ref_sha,
                        )
                        manifest_cache[ref_sha] = None
                    else:
                        try:
                            loaded = read_json(mpath)
                            actual_sha = sha256_text(canonical_json(loaded))
                            if actual_sha != ref_sha:
                                add_error(
                                    "manifest_hash_mismatch",
                                    f"manifest {ref_sha} content hash mismatch",
                                    line=lineno,
                                    seq=seq,
                                    actual_sha256=actual_sha,
                                )
                                manifest_cache[ref_sha] = None
                            elif not isinstance(loaded, dict):
                                add_error(
                                    "manifest_malformed",
                                    f"manifest {ref_sha} is not an object",
                                    line=lineno,
                                    seq=seq,
                                )
                                manifest_cache[ref_sha] = None
                            else:
                                normalized = manifest_object(loaded.get("files", []))
                                if (
                                    normalized["corpus_digest"] != loaded.get("corpus_digest")
                                    or normalized["count"] != loaded.get("count")
                                    or normalized["total_bytes"] != loaded.get("total_bytes")
                                    or loaded.get("schema_version") != 1
                                ):
                                    add_error(
                                        "manifest_malformed",
                                        f"manifest {ref_sha} summary/digest fields are inconsistent",
                                        line=lineno,
                                        seq=seq,
                                    )
                                    manifest_cache[ref_sha] = None
                                else:
                                    manifest_cache[ref_sha] = loaded
                                    manifest_obj = loaded
                        except (OSError, ValueError, TypeError) as exc:
                            add_error(
                                "manifest_malformed",
                                f"manifest {ref_sha} cannot be loaded: {exc}",
                                line=lineno,
                                seq=seq,
                            )
                            manifest_cache[ref_sha] = None
                            manifest_obj = None
                    manifest_obj = manifest_cache.get(ref_sha)
                loaded_manifests[ref_key] = manifest_obj
                if manifest_obj is not None and ref.get("corpus_digest") not in (None, manifest_obj["corpus_digest"]):
                    add_error(
                        "manifest_ref_mismatch",
                        f"event seq {seq!r} {ref_key} corpus digest does not match manifest",
                        line=lineno,
                        seq=seq,
                        field=ref_key,
                    )

            before_m = loaded_manifests.get("before_manifest")
            after_m = loaded_manifests.get("after_manifest")
            if before_m is not None and event.get("before_corpus_digest") is not None:
                if event.get("before_corpus_digest") != before_m["corpus_digest"]:
                    add_error(
                        "before_digest_mismatch",
                        f"event seq {seq!r} before_corpus_digest does not match before manifest",
                        line=lineno,
                        seq=seq,
                    )
            if after_m is not None and event.get("after_corpus_digest") is not None:
                if event.get("after_corpus_digest") != after_m["corpus_digest"]:
                    add_error(
                        "after_digest_mismatch",
                        f"event seq {seq!r} after_corpus_digest does not match after manifest",
                        line=lineno,
                        seq=seq,
                    )
            if event_type == "initial_snapshot":
                snap_manifest = loaded_manifests.get("after_manifest") or loaded_manifests.get("manifest")
                if snap_manifest is None:
                    add_error(
                        "initial_snapshot_manifest_missing",
                        f"initial_snapshot event seq {seq!r} lacks a valid manifest",
                        line=lineno,
                        seq=seq,
                    )
                else:
                    manifest_paths = [f["path"] for f in snap_manifest["files"]]
                    affected = event.get("affected_paths")
                    if isinstance(affected, list) and sorted(affected) != manifest_paths:
                        add_error(
                            "affected_paths_mismatch",
                            f"initial_snapshot event seq {seq!r} affected_paths differ from manifest",
                            line=lineno,
                            seq=seq,
                        )
            if (before_m is not None or after_m is not None) and loaded_manifests.get("before_manifest") is not None and loaded_manifests.get("after_manifest") is not None:
                before_map = {f["path"]: f["sha256"] for f in loaded_manifests["before_manifest"]["files"]}
                after_map = {f["path"]: f["sha256"] for f in loaded_manifests["after_manifest"]["files"]}
                changed = {
                    path
                    for path in set(before_map) | set(after_map)
                    if before_map.get(path) != after_map.get(path)
                }
                affected = event.get("affected_paths")
                affected_set = set(affected) if isinstance(affected, list) else set()
                concurrent_set: set[str] = set()
                concurrent = event.get("concurrent_edit_paths")
                if concurrent is not None:
                    if not isinstance(concurrent, list):
                        add_error(
                            "invalid_concurrent_edit_paths",
                            f"event seq {seq!r} concurrent_edit_paths must be a list",
                            line=lineno,
                            seq=seq,
                        )
                    else:
                        for idx, entry in enumerate(concurrent):
                            if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
                                add_error(
                                    "invalid_concurrent_edit_paths",
                                    f"event seq {seq!r} concurrent_edit_paths[{idx}] must be an object with path",
                                    line=lineno,
                                    seq=seq,
                                )
                                continue
                            cpath = entry["path"]
                            if (
                                cpath not in changed
                                or cpath in affected_set
                                or entry.get("before_sha256") != before_map.get(cpath)
                                or entry.get("after_sha256") != after_map.get(cpath)
                            ):
                                add_error(
                                    "invalid_concurrent_edit_paths",
                                    f"event seq {seq!r} concurrent_edit_paths[{idx}] does not match manifest change for {cpath!r}",
                                    line=lineno,
                                    seq=seq,
                                    path=cpath,
                                )
                                continue
                            concurrent_set.add(cpath)
                if isinstance(affected, list):
                    if not changed.issubset(affected_set | concurrent_set):
                        add_error(
                            "manifest_unlisted_change",
                            f"event seq {seq!r} manifests change paths outside affected_paths",
                            line=lineno,
                            seq=seq,
                            unlisted=sorted(changed - affected_set - concurrent_set),
                        )

            # Blob references.
            optional_blob_event = event_type in ("observed_drift", "initial_snapshot")
            for list_key in ("before_blobs", "after_blobs"):
                entries = event.get(list_key)
                if entries is None:
                    continue
                if not isinstance(entries, list):
                    add_error(
                        "invalid_blob_list",
                        f"event seq {seq!r} {list_key} must be a list",
                        line=lineno,
                        seq=seq,
                        field=list_key,
                    )
                    continue
                for idx, entry in enumerate(entries):
                    if not isinstance(entry, dict):
                        add_error(
                            "invalid_blob_entry",
                            f"event seq {seq!r} {list_key}[{idx}] is not an object",
                            line=lineno,
                            seq=seq,
                        )
                        continue
                    sha = entry.get("sha256")
                    if sha is None:
                        continue
                    blob_refs += 1
                    if not isinstance(sha, str) or not _is_hex64(sha):
                        add_error(
                            "invalid_blob_sha",
                            f"event seq {seq!r} {list_key}[{idx}] has invalid sha256",
                            line=lineno,
                            seq=seq,
                        )
                        continue
                    exists = self.has_blob(sha)
                    if exists:
                        if sha not in blob_checked:
                            try:
                                blob_checked[sha] = sha256_file(self.blob_path(sha)) == sha
                            except OSError:
                                blob_checked[sha] = False
                        if not blob_checked[sha]:
                            add_error(
                                "blob_hash_mismatch",
                                f"blob {sha} content does not match its sha256 (tampering evidence)",
                                line=lineno,
                                seq=seq,
                                sha256=sha,
                                path=entry.get("path"),
                            )
                    else:
                        entry_missing = bool(entry.get("missing_preimage"))
                        if optional_blob_event:
                            if list_key == "before_blobs" and entry_missing:
                                missing_preimages.append(
                                    {
                                        "seq": seq,
                                        "transaction_id": tx_id,
                                        "path": entry.get("path"),
                                        "sha256": sha,
                                        "list": list_key,
                                        "recorded_missing": True,
                                    }
                                )
                                add_warning(
                                    "missing_preimage",
                                    f"event seq {seq!r} recorded missing preimage for {entry.get('path')!r}",
                                    seq=seq,
                                    sha256=sha,
                                )
                            elif not entry_missing:
                                add_warning(
                                    "blob_not_stored",
                                    f"event seq {seq!r} references unstored blob {sha[:12]}",
                                    seq=seq,
                                    sha256=sha,
                                )
                        elif entry_missing:
                            missing_preimages.append(
                                {
                                    "seq": seq,
                                    "transaction_id": tx_id,
                                    "path": entry.get("path"),
                                    "sha256": sha,
                                    "list": list_key,
                                    "recorded_missing": True,
                                }
                            )
                            add_warning(
                                "missing_preimage",
                                f"event seq {seq!r} recorded missing preimage for {entry.get('path')!r}",
                                seq=seq,
                                sha256=sha,
                            )
                        else:
                            add_error(
                                "blob_missing",
                                f"blob {sha} referenced by event seq {seq!r} is missing",
                                line=lineno,
                                seq=seq,
                                sha256=sha,
                                path=entry.get("path"),
                                field=list_key,
                            )

        # Per-transaction transition consistency.
        tx_state: dict[str, dict[str, Any]] = {}
        for event in events:
            et = event.get("event_type")
            tx_id = event.get("transaction_id")
            if tx_id is None or et not in TRANSACTION_EVENT_TYPES:
                continue
            state = tx_state.setdefault(tx_id, {"phase": None, "terminal": False, "rollback_of": None})
            seq = event.get("seq")
            if et == "verified":
                # Verification journal entries may be recorded before or after a
                # transaction without changing its apply state machine.
                continue
            if state["terminal"]:
                add_error(
                    "event_after_terminal",
                    f"transaction {tx_id} has event {et!r} after a terminal event",
                    seq=seq,
                    transaction_id=tx_id,
                )
            if et == "prepared":
                if state["phase"] is not None:
                    add_error(
                        "duplicate_or_out_of_order_transition",
                        f"transaction {tx_id} has duplicate/misordered prepared event",
                        seq=seq,
                        transaction_id=tx_id,
                    )
                state["phase"] = "prepared"
            elif et == "applied":
                if state["phase"] != "prepared":
                    add_error(
                        "invalid_transition",
                        f"transaction {tx_id} applied event without preceding prepared",
                        seq=seq,
                        transaction_id=tx_id,
                    )
                state["phase"] = "applied"
            elif et in ("committed", "rolled_back"):
                if state["phase"] != "applied":
                    add_error(
                        "invalid_transition",
                        f"transaction {tx_id} terminal {et} event without applied event",
                        seq=seq,
                        transaction_id=tx_id,
                    )
                state["phase"] = et
                state["terminal"] = True
            elif et in ("aborted", "recovered"):
                if state["phase"] not in ("prepared", "applied"):
                    add_error(
                        "invalid_transition",
                        f"transaction {tx_id} {et} event without prepared/applied state",
                        seq=seq,
                        transaction_id=tx_id,
                    )
                state["phase"] = et
                state["terminal"] = True
            rb_of = event.get("rollback_of")
            if rb_of is not None:
                if state["rollback_of"] is None:
                    state["rollback_of"] = rb_of
                elif state["rollback_of"] != rb_of:
                    add_error(
                        "inconsistent_rollback_of",
                        f"transaction {tx_id} has inconsistent rollback_of values",
                        seq=seq,
                        transaction_id=tx_id,
                    )

        transactions = derive_transactions(events)
        incomplete = [
            tx_id for tx_id, rec in transactions.items() if rec.get("incomplete")
        ]
        return {
            "ok": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
            "events": len(events),
            "initialized": bool(events),
            "transactions": transactions,
            "incomplete_transactions": incomplete,
            "blob_references": blob_refs,
            "missing_preimages": missing_preimages,
        }

    # ------------------------------------------------------------- snapshots/drift
    @staticmethod
    def ensure_initial_snapshot(cfg: Config, discovery: Any, *, actor_label: str = "system") -> dict[str, Any] | None:
        hist = History(cfg)
        existing = hist.events()
        if existing:
            return None
        files = _manifest_files_from_discovery(discovery)
        ref = hist.write_manifest(files)
        streams_order: dict[str, list[str]] = {}
        for stream, items in (getattr(discovery, "streams", {}) or {}).items():
            streams_order[stream] = [getattr(m, "native_id", "") for m in items]
        order_info = {
            "policy": ORDERING_POLICY,
            "streams": streams_order,
            "file_count": len(files),
        }
        event = hist.append_event(
            "initial_snapshot",
            transaction_id=None,
            actor_label=actor_label or "system",
            reason="initial active corpus snapshot (hash-only manifest)",
            source_head=None,
            before_corpus_digest=None,
            after_corpus_digest=ref["corpus_digest"],
            affected_paths=[item["path"] for item in files],
            before_blobs=[],
            after_blobs=[],
            before_manifest=None,
            after_manifest=ref,
            after_manifest_sha256=ref["sha256"],
            original_migration_ids=[],
            new_migration_ids=[],
            order=order_info,
            candidate_ids=[],
            verification_digest=None,
            approval=None,
            rollback_of=None,
        )
        return event

    @staticmethod
    def record_drift(cfg: Config, discovery: Any) -> dict[str, Any] | None:
        hist = History(cfg)
        try:
            events = hist.events()
        except ValueError:
            raise
        if not events:
            return None
        known_sha: str | None = None
        for event in reversed(events):
            for key in ("after_manifest_sha256", "manifest_sha256"):
                value = event.get(key)
                if _is_hex64(value):
                    known_sha = value
                    break
            if known_sha:
                break
            ref = event.get("after_manifest") if isinstance(event.get("after_manifest"), dict) else event.get("manifest")
            if isinstance(ref, dict) and _is_hex64(ref.get("sha256")):
                known_sha = ref["sha256"]
                break
        if known_sha is None:
            return None
        known_manifest = hist.load_manifest(known_sha)
        known_ref = manifest_ref(known_sha, known_manifest)
        current_files = _manifest_files_from_discovery(discovery)
        current_obj = manifest_object(current_files)
        current_sha = sha256_text(canonical_json(current_obj))
        if current_sha == known_sha:
            return None

        known_map = {item["path"]: item for item in known_manifest["files"]}
        current_map = {item["path"]: item for item in current_obj["files"]}
        added: list[dict[str, Any]] = []
        removed: list[dict[str, Any]] = []
        modified: list[dict[str, Any]] = []
        before_blobs: list[dict[str, Any]] = []
        after_blobs: list[dict[str, Any]] = []
        affected: list[str] = []

        for path in sorted(set(known_map) | set(current_map)):
            old = known_map.get(path)
            new = current_map.get(path)
            if old is not None and new is not None and old["sha256"] == new["sha256"]:
                continue
            affected.append(path)
            if old is None:
                added.append({"path": path, "after_sha256": new["sha256"], "bytes": new["bytes"]})
                before_entry = {
                    "path": path,
                    "sha256": None,
                    "bytes": None,
                    "present": False,
                    "missing_preimage": False,
                }
                after_present = hist.has_blob(new["sha256"])
                after_entry = {
                    "path": path,
                    "sha256": new["sha256"],
                    "bytes": new["bytes"],
                    "present": after_present,
                    "missing_preimage": False,
                }
            elif new is None:
                removed.append({"path": path, "before_sha256": old["sha256"], "bytes": old["bytes"]})
                before_present = hist.has_blob(old["sha256"])
                before_entry = {
                    "path": path,
                    "sha256": old["sha256"],
                    "bytes": old["bytes"],
                    "present": before_present,
                    "missing_preimage": not before_present,
                }
                after_entry = {
                    "path": path,
                    "sha256": None,
                    "bytes": None,
                    "present": False,
                    "missing_preimage": False,
                }
            else:
                modified.append(
                    {
                        "path": path,
                        "before_sha256": old["sha256"],
                        "after_sha256": new["sha256"],
                        "before_bytes": old["bytes"],
                        "after_bytes": new["bytes"],
                    }
                )
                before_present = hist.has_blob(old["sha256"])
                before_entry = {
                    "path": path,
                    "sha256": old["sha256"],
                    "bytes": old["bytes"],
                    "present": before_present,
                    "missing_preimage": not before_present,
                }
                after_present = hist.has_blob(new["sha256"])
                after_entry = {
                    "path": path,
                    "sha256": new["sha256"],
                    "bytes": new["bytes"],
                    "present": after_present,
                    "missing_preimage": False,
                }
            before_blobs.append(before_entry)
            after_blobs.append(after_entry)

        if not affected:
            # Same hashes/sizes but canonical manifest somehow differed; treat as drift only if sha differs.
            return None

        after_ref = hist.write_manifest(current_obj["files"])
        before_corpus = known_manifest.get("corpus_digest")
        after_corpus = getattr(discovery, "corpus_digest")()
        event = hist.append_event(
            "observed_drift",
            transaction_id=None,
            actor_label="system",
            reason="active corpus changed outside a committed managed transaction",
            source_head=None,
            before_corpus_digest=before_corpus,
            after_corpus_digest=after_corpus,
            affected_paths=affected,
            before_blobs=before_blobs,
            after_blobs=after_blobs,
            before_manifest=known_ref,
            after_manifest=after_ref,
            before_manifest_sha256=known_sha,
            after_manifest_sha256=after_ref["sha256"],
            original_migration_ids=[],
            new_migration_ids=[],
            order={"policy": ORDERING_POLICY, "file_count": len(current_files)},
            candidate_ids=[],
            verification_digest=None,
            approval=None,
            rollback_of=None,
            drift={
                "added": added,
                "removed": removed,
                "modified": modified,
                "missing_preimages": [
                    {"path": e["path"], "sha256": e["sha256"]}
                    for e in before_blobs
                    if e.get("missing_preimage")
                ],
            },
        )
        return event
