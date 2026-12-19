"""Controlled maintenance transaction engine and crash recovery.

Public results are structured dictionaries (never exceptions for expected
blocked/refused paths)::

    {"ok": bool, "exit_code": 0|1|2|3|4|5, "status": str, "message": str, ...}

Exit codes follow ``INTERFACES.md``: 0 ok, 1 check/verification failure,
2 invalid argument/unknown ID, 3 stale/missing artifact, 4 blocked
(approval/eligibility/verification/recovery refusal), 5 verification
infrastructure unavailable.  Expected refusals return ``ok=False`` with a
non-zero ``exit_code``; callers (CLI) never need to catch custom exceptions.
Unexpected internal failures are also converted into structured results.

Locking uses ``state_dir/lock`` created with ``O_CREAT|O_EXCL`` and JSON
metadata (pid, transaction id, plan id, lock token).  Staged output lives under
``state_dir/staging/<tx>/files``.  Full before/after bytes are stored as
content-addressed blobs in the maintenance history before the ``prepared``
journal event is appended.  Crash injection for tests uses
``MIGRATION_INDEX_CRASH_AT`` = ``after_prepare | mid_apply |
after_apply_before_commit | after_commit_before_cleanup`` raising
``SystemExit(90)`` at that boundary without cleanup/rollback.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
from typing import Any, Callable

from . import ORDERING_POLICY, SCHEMA_VERSION, TOOL_VERSION
from .config import Config
from .discovery import discover
from .history import (
    GENESIS_PREV_HASH,
    History,
    _manifest_files_from_discovery,
    derive_transactions,
    manifest_object,
)
from .model import (
    EXIT_BLOCKED,
    EXIT_CHECK_FAILED,
    EXIT_INVALID,
    EXIT_OK,
    EXIT_STALE,
    EXIT_UNAVAILABLE,
    digest_object,
    schema_fingerprint,
)
from .util import (
    ConfigError,
    ScopeError,
    append_jsonl_durable,
    assert_no_symlink_components,
    atomic_write_bytes,
    atomic_write_text,
    canonical_json,
    normalize_relpath,
    pretty_json,
    read_json,
    sha256_bytes,
    sha256_text,
    utc_now_iso,
    validate_active_relpath,
    write_json_atomic,
)

_PLAN_ID_RE = re.compile(r"^plan_[0-9a-z_]+$")
_TX_ID_RE = re.compile(r"^tx_[A-Za-z0-9_]+$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_NATIVE_NAME = re.compile(r"^(.+)_(world|characters|logon|logs)\.sql$")
_PLAN_REQUIRED_KEYS = (
    "plan_id",
    "plan_kind",
    "schema_version",
    "tool_version",
    "created_at",
    "target_head",
    "active_corpus_digest",
    "config_fingerprint",
    "schema_fingerprint",
    "candidate_ids",
    "strategy",
    "target",
    "files",
    "affected_paths",
    "before_hashes",
    "after_hashes",
    "intended_effects",
    "expected_differences",
    "eligibility_evidence",
    "dependency_analysis",
    "verification_requirements",
    "verification_required",
    "rollback_feasibility",
    "owner_reason",
    "approval_scope",
    "plan_digest",
)
_PLAN_KINDS = ("consolidation", "manual-edit", "semantic-change", "rollback")
_CRASH_POINTS = frozenset(
    {"after_prepare", "mid_apply", "after_apply_before_commit", "after_commit_before_cleanup"}
)


# --------------------------------------------------------------------------- results
def _result(ok: bool, exit_code: int, status: str, message: str | None = None, **extra: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"ok": bool(ok), "exit_code": int(exit_code), "status": status}
    if message:
        out["message"] = message
    out.setdefault("errors", [])
    out.setdefault("warnings", [])
    for key, value in extra.items():
        if key == "warnings" and isinstance(value, list):
            out["warnings"] = list(value)
        elif key == "errors" and isinstance(value, list):
            out["errors"] = list(value)
        else:
            out[key] = value
    return out


def _blocked(exit_code: int, code: str, message: str, **extra: Any) -> dict[str, Any]:
    errors = extra.pop("errors", None)
    status = extra.pop("status", "blocked")
    if errors is None:
        errors = [{"code": code, "message": message}]
    extra.setdefault("code", code)
    return _result(False, exit_code, status, message, errors=errors, **extra)


class _StateVerificationError(RuntimeError):
    def __init__(self, message: str, errors: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.errors = errors or [{"code": "state_verification_failed", "message": message}]


# --------------------------------------------------------------------------- helpers
def _is_hex64(value: Any) -> bool:
    return isinstance(value, str) and bool(_HEX64.fullmatch(value))


def _capital_plan_digest(plan: dict[str, Any]) -> str:
    body = {k: v for k, v in plan.items() if k != "plan_digest"}
    return digest_object(body)


# Backwards-friendly alias
def compute_plan_digest(plan: dict[str, Any]) -> str:
    return _capital_plan_digest(plan)


def validate_actor_label(actor_label: Any) -> str | None:
    """Return a validation error message or None for a valid owner label."""
    if not isinstance(actor_label, str):
        return "actor_label must be a non-empty owner label string"
    label = actor_label.strip()
    if not label:
        return "actor_label must be a non-empty owner label (no automatic/agent approval)"
    low = label.lower()
    if low in {"unknown", "auto", "automatic", "any", "none", "system", "agent", "ai", "bot"}:
        return f"actor_label {label!r} is not an accepted owner approval label"
    if "agent" in low or "bypass" in low or low.startswith("auto"):
        return f"actor_label {label!r} looks like an automated/agent bypass label"
    return None


def _validate_active_path(cfg: Config, relpath: str) -> str:
    rel = validate_active_relpath(relpath, cfg.migrations_rel)
    if normalize_relpath(relpath) != rel:
        raise ScopeError(f"non-canonical active path rejected: {relpath!r}")
    assert_no_symlink_components(cfg.repo_root / rel, cfg.repo_root)
    return rel


def _active_path(cfg: Config, relpath: str) -> Path:
    rel = _validate_active_path(cfg, relpath)
    return cfg.repo_root / rel


def _read_active_file(cfg: Config, relpath: str) -> bytes | None:
    path = _active_path(cfg, relpath)
    if not path.exists():
        if path.is_symlink():
            raise ScopeError(f"symlink rejected: {relpath}")
        return None
    if path.is_symlink() or not path.is_file():
        raise ScopeError(f"active migration path is not a regular file: {relpath}")
    return path.read_bytes()


def _write_active_file(cfg: Config, relpath: str, data: bytes) -> None:
    path = _active_path(cfg, relpath)
    if path.is_symlink():
        raise ScopeError(f"symlink target rejected: {relpath}")
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, data)
    _fsync_dir(path.parent)


def _delete_active_file(cfg: Config, relpath: str) -> bool:
    path = _active_path(cfg, relpath)
    if path.is_symlink():
        raise ScopeError(f"symlink target rejected: {relpath}")
    if not path.exists():
        return False
    if not path.is_file():
        raise ScopeError(f"active migration path is not a regular file: {relpath}")
    path.unlink()
    _fsync_dir(path.parent)
    return True


def _fsync_dir(path: Path) -> None:
    try:
        fd = os.open(str(path), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


def _corpus_digest_from_hashes(hashes: dict[str, str]) -> str:
    payload = "".join(f"{path}\0{hashes[path]}\n" for path in sorted(hashes))
    return sha256_text(payload)


def _native_id_for_path(relpath: str) -> str | None:
    match = _NATIVE_NAME.match(Path(relpath).name)
    return match.group(1) if match else None


def _maybe_crash(point: str) -> None:
    if os.environ.get("MIGRATION_INDEX_CRASH_AT", "").strip() == point:
        raise SystemExit(90)


# --------------------------------------------------------------------------- lock
def lock_path(cfg: Config) -> Path:
    return cfg.state_dir / "lock"


def _read_lock_info(cfg: Config) -> dict[str, Any] | None:
    path = lock_path(cfg)
    if not path.exists():
        return None
    try:
        obj = read_json(path)
        if not isinstance(obj, dict):
            return {"present": True, "corrupt": True, "reason": "lock metadata is not a JSON object"}
        info = dict(obj)
        info["present"] = True
        return info
    except Exception as exc:  # noqa: BLE001 - corrupt lock must be reported
        return {"present": True, "corrupt": True, "reason": str(exc)}


def _acquire_lock(cfg: Config, meta: dict[str, Any], token: str) -> tuple[bool, dict[str, Any] | None]:
    cfg.state_dir.mkdir(parents=True, exist_ok=True)
    path = lock_path(cfg)
    payload = dict(meta)
    payload["pid"] = os.getpid()
    payload["lock_token"] = token
    payload.setdefault("created_at", utc_now_iso())
    try:
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return False, _read_lock_info(cfg)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(pretty_json(payload))
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        try:
            path.unlink()
        except OSError:
            pass
        raise
    _fsync_dir(cfg.state_dir)
    return True, payload


def _rewrite_lock(cfg: Config, meta: dict[str, Any]) -> None:
    path = lock_path(cfg)
    if not path.exists():
        raise RuntimeError("lock disappeared while rewriting metadata")
    atomic_write_bytes(path, pretty_json(meta).encode("utf-8"))
    _fsync_dir(cfg.state_dir)


def _release_lock(cfg: Config, *, tx_id: str | None = None, token: str | None = None) -> bool:
    path = lock_path(cfg)
    info = _read_lock_info(cfg)
    if info is None or info.get("corrupt"):
        return False
    match = False
    if tx_id is not None and info.get("transaction_id") == tx_id:
        match = True
    if token is not None and info.get("lock_token") == token:
        match = True
    if not match:
        return False
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    _fsync_dir(cfg.state_dir)
    return True


# --------------------------------------------------------------------------- staging
def _staging_tx_dir(cfg: Config, tx_id: str) -> Path:
    if not isinstance(tx_id, str) or not re.fullmatch(r"[A-Za-z0-9_]+", tx_id):
        raise ValueError(f"invalid transaction id for staging: {tx_id!r}")
    return cfg.state_dir / "staging" / tx_id


def _remove_staging(cfg: Config, tx_id: str) -> None:
    base = (cfg.state_dir / "staging").resolve()
    try:
        target = _staging_tx_dir(cfg, tx_id)
    except ValueError:
        return
    if not target.exists() and not target.is_symlink():
        return
    try:
        resolved = target.resolve()
    except OSError:
        resolved = target
    if resolved.parent != base:
        return
    try:
        if target.is_symlink() or target.is_file():
            target.unlink()
        else:
            shutil.rmtree(target)
    except OSError:
        pass
    try:
        base.rmdir()
    except OSError:
        pass


def _new_transaction_id(cfg: Config, hist: History, plan_digest: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    seq = hist.next_seq()
    existing_txs = set(hist.transactions()) if hist.journal_path.exists() else set()
    base = f"tx_{stamp}_{seq:06d}_{plan_digest[:8]}"
    candidate = base
    suffix = 1
    while candidate in existing_txs or hist.transaction_dir(candidate).exists():
        suffix += 1
        candidate = f"{base}_{suffix}"
    return candidate


# --------------------------------------------------------------------------- plan loading
def load_plan_artifact(plan_id: str, cfg: Config) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    if not isinstance(plan_id, str) or not _PLAN_ID_RE.fullmatch(plan_id):
        return None, _blocked(
            EXIT_INVALID,
            "invalid_plan_id",
            f"invalid plan id: {plan_id!r}",
            errors=[{"code": "invalid_plan_id", "message": f"invalid plan id: {plan_id!r}"}],
        )
    path = cfg.state_dir / "plans" / f"{plan_id}.json"
    if not path.is_file():
        return None, _blocked(
            EXIT_INVALID,
            "unknown_plan",
            f"unknown plan id: {plan_id}",
            errors=[{"code": "unknown_plan", "message": f"plan artifact not found: {plan_id}"}],
        )
    try:
        plan = read_json(path)
    except Exception as exc:  # noqa: BLE001
        return None, _blocked(
            EXIT_STALE,
            "stale_plan_artifact",
            f"plan artifact unreadable: {exc}",
            errors=[{"code": "stale_plan_artifact", "message": str(exc)}],
        )
    if not isinstance(plan, dict):
        return None, _blocked(
            EXIT_STALE,
            "stale_plan_artifact",
            "plan artifact must be a JSON object",
            errors=[{"code": "stale_plan_artifact", "message": "plan artifact is not an object"}],
        )
    return plan, None


def _validate_sha_field(errors: list[dict[str, Any]], value: Any, *, allow_none: bool, path: str, field: str) -> None:
    if value is None:
        if not allow_none:
            errors.append({"code": "invalid_plan_field", "message": f"{field} cannot be null for {path}", "path": path})
        return
    if not _is_hex64(value):
        errors.append({"code": "invalid_plan_field", "message": f"{field} must be 64 lowercase hex for {path}", "path": path})


def validate_plan_structure(
    plan: dict[str, Any], cfg: Config, allowed_kinds: tuple[str, ...] | list[str]
) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []

    def add(code: str, message: str, **extra: Any) -> None:
        entry: dict[str, Any] = {"code": code, "message": message}
        entry.update(extra)
        errors.append(entry)

    if not isinstance(plan, dict):
        add("plan_invalid", "plan must be an object")
        return errors
    for key in _PLAN_REQUIRED_KEYS:
        if key not in plan:
            add("missing_plan_field", f"plan missing required field {key}", field=key)
    plan_kind = plan.get("plan_kind")
    if plan_kind not in _PLAN_KINDS:
        add("invalid_plan_kind", f"unknown plan_kind {plan_kind!r}", plan_kind=plan_kind)
    elif plan_kind not in allowed_kinds:
        add(
            "plan_kind_not_allowed",
            f"plan_kind {plan_kind!r} is not accepted by this operation (allowed: {', '.join(allowed_kinds)})",
            plan_kind=plan_kind,
            allowed=list(allowed_kinds),
        )
    plan_id = plan.get("plan_id")
    if not isinstance(plan_id, str) or not _PLAN_ID_RE.fullmatch(plan_id):
        add("invalid_plan_id", f"invalid plan_id {plan_id!r}")
    if plan.get("schema_version") != 1:
        add("invalid_schema_version", "plan schema_version must be 1")
    if not isinstance(plan.get("tool_version"), str):
        add("invalid_tool_version", "plan tool_version must be a string")
    if plan.get("approval_scope") != "single-plan-bound":
        add("invalid_approval_scope", "plan approval_scope must be single-plan-bound")
    if not isinstance(plan.get("owner_reason"), str) or not str(plan.get("owner_reason", "")).strip():
        add("missing_owner_reason", "plan owner_reason must be a non-empty string")
    if not isinstance(plan.get("target_head"), str):
        add("invalid_target_head", "plan target_head must be a string")
    if not isinstance(plan.get("strategy"), str):
        add("invalid_strategy", "plan strategy must be a string")
    if plan.get("target") is not None and not isinstance(plan.get("target"), str):
        add("invalid_target", "plan target must be a string or null")
    if not isinstance(plan.get("created_at"), str):
        add("invalid_created_at", "plan created_at must be a string")
    if not _is_hex64(plan.get("active_corpus_digest")):
        add("invalid_active_corpus_digest", "plan active_corpus_digest must be 64 lowercase hex")
    if plan.get("config_fingerprint") != cfg.config_fingerprint:
        add(
            "plan_config_stale",
            "plan config_fingerprint does not match current configuration",
            expected=cfg.config_fingerprint,
            actual=plan.get("config_fingerprint"),
        )
    plan_schema_fp = plan.get("schema_fingerprint")
    expected_schema_fp = schema_fingerprint()
    schema_ok = isinstance(plan_schema_fp, dict) and all(
        plan_schema_fp.get(key) == value for key, value in expected_schema_fp.items()
    )
    if schema_ok and "schema_catalog_sha256" in plan_schema_fp:
        catalog_path = cfg.schema_catalog_path
        if catalog_path.is_file():
            from .util import sha256_file

            schema_ok = plan_schema_fp.get("schema_catalog_sha256") == sha256_file(catalog_path)
        else:
            schema_ok = False
    if not schema_ok:
        add("plan_schema_stale", "plan schema_fingerprint does not match current schema/tool fingerprint")
    for list_key in ("candidate_ids", "affected_paths", "intended_effects", "expected_differences", "verification_requirements"):
        if not isinstance(plan.get(list_key), list):
            add("invalid_plan_field", f"plan {list_key} must be a list", field=list_key)
    for obj_key in ("before_hashes", "after_hashes", "eligibility_evidence", "dependency_analysis", "rollback_feasibility"):
        if not isinstance(plan.get(obj_key), dict):
            add("invalid_plan_field", f"plan {obj_key} must be an object", field=obj_key)
    if not isinstance(plan.get("verification_required"), bool):
        add("invalid_plan_field", "plan verification_required must be a boolean")
    if plan.get("verification_required") is not True:
        add("verification_required_false", "plan verification_required must be true before apply")
    if plan.get("plan_kind") == "rollback":
        if not isinstance(plan.get("rollback_of"), str) or not str(plan.get("rollback_of", "")).strip():
            add("missing_rollback_of", "rollback plan must name rollback_of transaction id")
        if plan.get("expected_differences") != []:
            add("rollback_expected_differences", "rollback plans must have empty expected_differences")

    files = plan.get("files")
    if not isinstance(files, list) or not files:
        add("invalid_plan_files", "plan files must be a non-empty list")
        files = []
    seen_paths: set[str] = set()
    before_hashes = plan.get("before_hashes") if isinstance(plan.get("before_hashes"), dict) else {}
    after_hashes = plan.get("after_hashes") if isinstance(plan.get("after_hashes"), dict) else {}
    for idx, item in enumerate(files):
        if not isinstance(item, dict):
            add("invalid_plan_file", f"files[{idx}] must be an object")
            continue
        raw_path = item.get("path")
        if not isinstance(raw_path, str):
            add("invalid_plan_file", f"files[{idx}].path must be a string")
            continue
        try:
            path = validate_plan_active_path(cfg, raw_path)
        except ScopeError as exc:
            add("unsafe_plan_path", f"unsafe plan path {raw_path!r}: {exc}", path=raw_path)
            continue
        if path in seen_paths:
            add("duplicate_plan_path", f"duplicate plan path {path}", path=path)
        seen_paths.add(path)
        action = item.get("action")
        if action not in ("modify", "delete", "create"):
            add("invalid_plan_action", f"invalid action {action!r} for {path}", path=path)
        _validate_sha_field(errors, item.get("before_sha256"), allow_none=True, path=path, field="before_sha256")
        _validate_sha_field(errors, item.get("after_sha256"), allow_none=True, path=path, field="after_sha256")
        before_sha = item.get("before_sha256")
        after_sha = item.get("after_sha256")
        if action == "create":
            if before_sha is not None or after_sha is None:
                add("inconsistent_file_action", f"create requires before_sha256=null and after_sha256 set for {path}", path=path)
        elif action == "delete":
            if before_sha is None or after_sha is not None:
                add("inconsistent_file_action", f"delete requires before_sha256 set and after_sha256=null for {path}", path=path)
        elif action == "modify":
            if before_sha is None or after_sha is None:
                add("inconsistent_file_action", f"modify requires before_sha256 and after_sha256 for {path}", path=path)
        if not isinstance(item.get("patch"), str):
            add("invalid_plan_file", f"files[{idx}].patch must be a string", path=path)
        if not isinstance(item.get("edits"), list):
            add("invalid_plan_file", f"files[{idx}].edits must be a list", path=path)
        if after_sha is not None and not _NATIVE_NAME.match(Path(path).name):
            add(
                "runner_ineligible_filename",
                f"target active path is not discoverable by the native runner: {path}",
                path=path,
            )
        if path not in before_hashes or before_hashes.get(path) != before_sha:
            add("before_hashes_mismatch", f"before_hashes out of sync for {path}", path=path)
        if path not in after_hashes or after_hashes.get(path) != after_sha:
            add("after_hashes_mismatch", f"after_hashes out of sync for {path}", path=path)
    if isinstance(plan.get("affected_paths"), list):
        affected = plan.get("affected_paths")
        if sorted(affected) != sorted(seen_paths):
            add("affected_paths_mismatch", "affected_paths must equal the set of plan file paths")
        if set(before_hashes) != seen_paths or set(after_hashes) != seen_paths:
            add("plan_hash_keys_mismatch", "before_hashes/after_hashes keys must equal plan file paths")

    plan_digest_value = plan.get("plan_digest")
    if not _is_hex64(plan_digest_value):
        add("invalid_plan_digest", "plan_digest must be 64 lowercase hex")
    else:
        recomputed = _capital_plan_digest(plan)
        if recomputed != plan_digest_value:
            add(
                "plan_digest_mismatch",
                "plan_digest does not match canonical plan payload (tampered or stale plan)",
                stored=plan_digest_value,
                recomputed=recomputed,
            )
    return errors


# Alias used by rollback module to validate active plan paths.
def validate_plan_active_path(cfg: Config, relpath: str) -> str:
    rel = validate_active_relpath(relpath, cfg.migrations_rel)
    if normalize_relpath(relpath) != rel:
        raise ScopeError(f"non-canonical active path rejected: {relpath!r}")
    assert_no_symlink_components(cfg.repo_root / rel, cfg.repo_root)
    return rel


# --------------------------------------------------------------------------- verification / eligibility hooks
def _load_verification_evidence(plan_digest: str, cfg: Config) -> dict[str, Any] | None:
    """Load sealed plan-bound verification evidence; fail closed on any failure."""
    if not isinstance(plan_digest, str) or not _is_hex64(plan_digest):
        return None
    try:
        from . import verification  # lazy import
    except Exception:  # noqa: BLE001
        return None
    loader = getattr(verification, "load_verification", None)
    if not callable(loader):
        return None
    try:
        evidence = loader(plan_digest, cfg)
    except Exception:  # noqa: BLE001
        return None
    return evidence if isinstance(evidence, dict) else None


def validate_verification_evidence(
    evidence: Any,
    plan: dict[str, Any],
    cfg: Config,
    *,
    current_corpus_digest: str | None = None,
) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []

    def add(code: str, message: str, **extra: Any) -> None:
        entry: dict[str, Any] = {"code": code, "message": message}
        entry.update(extra)
        errors.append(entry)

    if not isinstance(evidence, dict):
        add(
            "verification_missing",
            "fresh verification evidence bound to the plan digest is required",
            plan_digest=plan.get("plan_digest"),
        )
        return errors
    if evidence.get("schema_version") != 1:
        add("verification_invalid", "verification schema_version must be 1")
    if not isinstance(evidence.get("tool_version"), str) or not evidence.get("tool_version"):
        add("verification_invalid", "verification tool_version missing")
    if evidence.get("plan_digest") != plan.get("plan_digest"):
        add(
            "verification_plan_mismatch",
            "verification evidence is not bound to this plan digest",
            expected=plan.get("plan_digest"),
            actual=evidence.get("plan_digest"),
        )
    if not _is_hex64(evidence.get("verification_digest")):
        add("verification_invalid", "verification_digest must be 64 lowercase hex")
    kind = evidence.get("verification_kind")
    if kind not in ("mariadb-disposable", "fixture-synthetic"):
        add("verification_invalid", f"unknown verification_kind {kind!r}")
    runtime_verified = evidence.get("runtime_verified")
    if not isinstance(runtime_verified, bool):
        add("verification_invalid", "runtime_verified must be a boolean")
    if kind == "fixture-synthetic":
        if not cfg.fixture_mode:
            add(
                "fixture_verification_not_allowed",
                "fixture-synthetic verification is accepted only in fixture_mode",
            )
        if runtime_verified is not False:
            add(
                "fixture_runtime_flag_invalid",
                "fixture-synthetic verification must record runtime_verified=false",
            )
    elif kind == "mariadb-disposable":
        if runtime_verified is not True:
            add(
                "runtime_not_verified",
                "mariadb-disposable verification requires runtime_verified=true",
            )
    if evidence.get("verified") is not True:
        add("verification_not_verified", "verification evidence must record verified=true")
    if evidence.get("config_fingerprint") != cfg.config_fingerprint:
        add(
            "verification_config_mismatch",
            "verification config_fingerprint does not match current configuration",
            expected=cfg.config_fingerprint,
            actual=evidence.get("config_fingerprint"),
        )
    expected_corpus = plan.get("active_corpus_digest")
    if evidence.get("active_corpus_digest") != expected_corpus:
        add(
            "verification_corpus_mismatch",
            "verification active_corpus_digest is not bound to the plan's active corpus",
            expected=expected_corpus,
            actual=evidence.get("active_corpus_digest"),
        )
    if current_corpus_digest is not None and evidence.get("active_corpus_digest") != current_corpus_digest:
        add(
            "verification_corpus_stale",
            "verification active_corpus_digest does not match the current active corpus",
            expected=current_corpus_digest,
            actual=evidence.get("active_corpus_digest"),
        )
    if not isinstance(evidence.get("profile_fingerprint"), str) or not evidence.get("profile_fingerprint"):
        add("verification_invalid", "profile_fingerprint missing")
    if not isinstance(evidence.get("environment"), dict):
        add("verification_invalid", "environment must be an object")
    if not isinstance(evidence.get("mismatches"), list):
        add("verification_invalid", "mismatches must be a list")
    elif evidence.get("mismatches"):
        add(
            "verification_mismatches",
            "verification evidence records mismatches",
            mismatches=evidence.get("mismatches"),
        )
    if not isinstance(evidence.get("generated_at"), str) or not evidence.get("generated_at"):
        add("verification_invalid", "generated_at missing")
    static_mismatches = evidence.get("static_vs_runtime_mismatches")
    if static_mismatches:
        add(
            "static_runtime_mismatch",
            "verification evidence records static-vs-runtime mismatches",
            mismatches=static_mismatches if isinstance(static_mismatches, list) else [static_mismatches],
        )
    try:
        from . import verification  # lazy import
        validator = getattr(verification, "verification_is_valid_for", None)
    except Exception:  # noqa: BLE001
        validator = None
        add(
            "verification_validator_unavailable",
            "verification validator module unavailable; refusing evidence",
        )
    if callable(validator):
        try:
            valid = bool(validator(evidence, plan, cfg))
        except Exception as exc:  # noqa: BLE001
            valid = False
            add("verification_validation_error", f"verification validation failed: {exc}")
        if not valid:
            add(
                "verification_invalid",
                "verification evidence failed strict plan/config/corpus/digest validation",
            )
    return errors


def _interpret_eligibility_result(raw: Any, pairs: list[tuple[str, str]]) -> dict[str, Any]:
    if raw is None:
        return {
            "eligible": False,
            "reasons": [{"code": "eligibility_unavailable", "message": "eligibility assessment returned no result"}],
            "files": [],
        }
    if isinstance(raw, bool):
        return {
            "eligible": raw,
            "reasons": [] if raw else [{"code": "eligibility_ineligible", "message": "eligibility blocked"}],
            "files": [],
        }
    if not isinstance(raw, dict):
        return {
            "eligible": False,
            "reasons": [{"code": "eligibility_result_unrecognized", "message": "unrecognized eligibility result"}],
            "files": [],
        }
    reasons = raw.get("reasons") or raw.get("errors") or raw.get("blockers") or []
    if not isinstance(reasons, list):
        reasons = [reasons]
    files_val = raw.get("files", raw.get("results", raw.get("assessments")))
    file_results: list[dict[str, Any]] = []
    per_file_ok = True
    blocked_statuses = {"applied", "distributed", "unknown", "blocked", "ineligible", "expired"}
    if isinstance(files_val, dict):
        for key, value in files_val.items():
            if isinstance(value, dict):
                item = dict(value)
                item.setdefault("path", key)
                file_results.append(item)
    elif isinstance(files_val, list):
        for value in files_val:
            if isinstance(value, dict):
                file_results.append(value)
    for item in file_results:
        status = item.get("status")
        if isinstance(item.get("eligible"), bool) and item["eligible"] is False:
            per_file_ok = False
        if isinstance(status, str) and status in blocked_statuses:
            per_file_ok = False
        if item.get("eligible") is None and status is not None and status not in ("unreleased-confirmed", "eligible", "ok"):
            per_file_ok = False
        if item.get("expired") is True:
            per_file_ok = False
    overall = raw.get("eligible")
    if not isinstance(overall, bool):
        overall = raw.get("ok") if isinstance(raw.get("ok"), bool) else None
    if overall is None:
        if file_results:
            ok = per_file_ok
        else:
            ok = False
            reasons = list(reasons) + [
                {"code": "eligibility_result_unrecognized", "message": "eligibility result lacks eligible status"}
            ]
    else:
        ok = bool(overall) and per_file_ok
        if not per_file_ok:
            reasons = list(reasons) + [
                {"code": "eligibility_file_blocked", "message": "one or more assessed files is ineligible"}
            ]
    if ok and any(r.get("status") in blocked_statuses for r in file_results if isinstance(r, dict)):
        ok = False
    return {
        "eligible": ok,
        "reasons": reasons,
        "files": file_results,
        "pairs": [{"path": p, "sha256": s} for p, s in pairs],
    }


def _default_eligibility_pairs(plan: dict[str, Any]) -> list[tuple[str, str]]:
    """Eligibility targets are derived exclusively from plan.files.

    Plan-supplied decoy eligibility path lists are ignored so a plan cannot
    point the eligibility gate at a different eligible file than the files it
    actually mutates. For rollback plans the protected original migration
    identity is the restored target hash (``after_sha256``) for modify/create
    actions; normal consolidation plans assess the current ``before_sha256``.
    """
    pairs: list[tuple[str, str]] = []
    plan_kind = str(plan.get("plan_kind") or "").lower()
    for f in plan.get("files", []) or []:
        if not isinstance(f, dict) or not isinstance(f.get("path"), str):
            continue
        if plan_kind == "rollback":
            if f.get("action") in ("modify", "create"):
                sha = f.get("after_sha256") if f.get("after_sha256") is not None else f.get("before_sha256")
            else:
                sha = f.get("before_sha256")
        else:
            sha = f.get("before_sha256") if f.get("before_sha256") is not None else f.get("after_sha256")
        if _is_hex64(sha):
            pairs.append((f["path"], sha))
    return pairs


def _assess_eligibility(plan: dict[str, Any], cfg: Config) -> dict[str, Any]:
    """Fresh eligibility assessment (monkeypatchable in unit tests)."""
    pairs = _default_eligibility_pairs(plan)
    if not pairs:
        return {"eligible": False, "reasons": [{"code": "no_eligibility_subjects", "message": "no paths to assess"}], "files": [], "pairs": []}
    try:
        from . import eligibility  # lazy import
    except Exception as exc:  # noqa: BLE001
        return {
            "eligible": False,
            "reasons": [{"code": "eligibility_unavailable", "message": f"eligibility module unavailable: {exc}"}],
            "files": [],
            "pairs": [{"path": p, "sha256": s} for p, s in pairs],
        }
    assess_paths = getattr(eligibility, "assess_paths", None)
    if not callable(assess_paths):
        return {
            "eligible": False,
            "reasons": [{"code": "eligibility_unavailable", "message": "eligibility.assess_paths is unavailable"}],
            "files": [],
            "pairs": [{"path": p, "sha256": s} for p, s in pairs],
        }
    try:
        raw = assess_paths(pairs, cfg)
    except Exception as exc:  # noqa: BLE001
        return {
            "eligible": False,
            "reasons": [{"code": "eligibility_error", "message": str(exc)}],
            "files": [],
            "pairs": [{"path": p, "sha256": s} for p, s in pairs],
        }
    result = _interpret_eligibility_result(raw, pairs)
    return result


# --------------------------------------------------------------------------- editing / index hooks
def _materialize_plan(plan: dict[str, Any], cfg: Config) -> dict[str, bytes | None]:
    """Materialize a plan's proposed active files using the editing module.

    Non-delete files go through ``editing.validate_plan_files`` and
    ``editing.materialize_plan`` (strict unified patches).  Delete entries are
    validated here against the exact current bytes (safe whole-file deletion is
    exact by construction and needs no patch application); this also keeps
    deletion working independently of patch-inspector edge cases.
    """
    from . import editing  # lazy import

    files = plan.get("files")
    if not isinstance(files, list):
        raise RuntimeError("plan.files must be a list")
    result: dict[str, bytes | None] = {}
    delete_files: list[dict[str, Any]] = []
    other_files: list[dict[str, Any]] = []
    for entry in files:
        if isinstance(entry, dict) and entry.get("action") == "delete":
            delete_files.append(entry)
        else:
            other_files.append(entry)

    for entry in delete_files:
        if not isinstance(entry, dict):
            raise RuntimeError("delete plan entry must be an object")
        path = entry.get("path")
        if not isinstance(path, str):
            raise RuntimeError("delete plan entry lacks path")
        _validate_active_path(cfg, path)
        before_sha = entry.get("before_sha256")
        after_sha = entry.get("after_sha256")
        if not _is_hex64(before_sha) or after_sha is not None:
            raise RuntimeError(f"invalid delete hashes for {path}")
        current = _read_active_file(cfg, path)
        if current is None:
            raise RuntimeError(f"delete target does not exist: {path}")
        if sha256_bytes(current) != before_sha:
            raise RuntimeError(f"before hash mismatch for delete target {path}")
        result[path] = None

    if other_files:
        full_plan = len(other_files) == len(files)
        if full_plan:
            sub_plan = plan
            validation_plan = plan
        else:
            sub_plan = dict(plan)
            sub_plan["files"] = list(other_files)
            # Exclude subset paths from helper fields and drop the whole-plan digest
            # so validator does not compare a subset against the original digest.
            sub_paths = {f["path"] for f in other_files if isinstance(f, dict) and isinstance(f.get("path"), str)}
            if isinstance(sub_plan.get("affected_paths"), list):
                sub_plan["affected_paths"] = sorted(p for p in sub_plan["affected_paths"] if p in sub_paths)
            for map_key in ("before_hashes", "after_hashes"):
                if isinstance(sub_plan.get(map_key), dict):
                    sub_plan[map_key] = {k: v for k, v in sub_plan[map_key].items() if k in sub_paths}
            sub_plan.pop("plan_digest", None)
            validation_plan = sub_plan
        validate = getattr(editing, "validate_plan_files", None)
        if callable(validate):
            try:
                validation = validate(validation_plan, cfg)
            except Exception as exc:  # noqa: BLE001
                raise RuntimeError(f"plan file validation failed: {exc}") from exc
            problems: list[Any] = []
            if isinstance(validation, list):
                problems = validation
            elif isinstance(validation, dict):
                if validation.get("ok") is False or validation.get("errors"):
                    problems = validation.get("errors") or [validation]
            if problems:
                raise RuntimeError(f"plan file validation failed: {problems}")
        materialize = getattr(editing, "materialize_plan", None)
        if not callable(materialize):
            raise RuntimeError("editing.materialize_plan is unavailable")
        materialized = materialize(sub_plan, lambda relpath: _read_active_file(cfg, relpath))
        if not isinstance(materialized, dict):
            raise RuntimeError("editing.materialize_plan returned an invalid result")
        expected_paths = {f["path"] for f in other_files if isinstance(f, dict) and isinstance(f.get("path"), str)}
        extra = set(materialized) - expected_paths
        if extra:
            raise RuntimeError(f"materialize_plan returned unexpected paths: {sorted(extra)}")
        for path in expected_paths:
            if path not in materialized:
                raise RuntimeError(f"materialize_plan did not return bytes for {path}")
            result[path] = materialized[path]
    return result


def _rebuild_index(cfg: Config) -> Any:
    """Rebuild the canonical index after a managed change (monkeypatchable)."""
    from . import storage  # lazy import

    return storage.build_index(cfg)


# --------------------------------------------------------------------------- state verification
def _current_corpus(cfg: Config) -> tuple[dict[str, Any], Any, str]:
    disc = discover(cfg)
    return {m.relpath: m for m in disc.migrations}, disc, disc.corpus_digest()


def _compute_after_digest(plan: dict[str, Any], before_map: dict[str, Any]) -> str:
    after_hashes = {path: item.sha256 for path, item in before_map.items()}
    for f in plan["files"]:
        path = f["path"]
        if f["after_sha256"] is None:
            after_hashes.pop(path, None)
        else:
            after_hashes[path] = f["after_sha256"]
    return _corpus_digest_from_hashes(after_hashes)


def _verify_final_state(
    plan: dict[str, Any],
    cfg: Config,
    before_map: dict[str, Any],
    after_digest: str,
) -> dict[str, Any]:
    errors: list[dict[str, Any]] = []
    affected = {f["path"] for f in plan["files"]}

    index_result: Any = None
    try:
        index_result = _rebuild_index(cfg)
        if isinstance(index_result, dict) and index_result.get("ok") is False:
            errors.append(
                {
                    "code": "index_rebuild_failed",
                    "message": "index rebuild reported failure",
                    "details": index_result.get("errors"),
                }
            )
    except Exception as exc:  # noqa: BLE001
        errors.append({"code": "index_rebuild_failed", "message": f"index rebuild failed: {exc}"})

    disc_after = discover(cfg)
    after_map = {m.relpath: m for m in disc_after.migrations}
    for f in plan["files"]:
        path = f["path"]
        after_sha = f["after_sha256"]
        try:
            data = _read_active_file(cfg, path)
        except Exception as exc:  # noqa: BLE001
            errors.append({"code": "after_state_unreadable", "message": str(exc), "path": path})
            continue
        if after_sha is None:
            if data is not None:
                errors.append({"code": "deleted_file_still_present", "message": f"deleted path still exists: {path}", "path": path})
            if path in after_map:
                errors.append({"code": "deleted_file_still_discovered", "message": f"deleted path still discovered: {path}", "path": path})
        else:
            if data is None:
                errors.append({"code": "after_file_missing", "message": f"expected file missing after apply: {path}", "path": path})
            elif sha256_bytes(data) != after_sha:
                errors.append(
                    {
                        "code": "after_hash_mismatch",
                        "message": f"after hash mismatch for {path}",
                        "path": path,
                        "expected": after_sha,
                        "actual": sha256_bytes(data),
                    }
                )
            if path not in after_map:
                errors.append(
                    {"code": "runner_inventory_missing", "message": f"file not discovered by native runner: {path}", "path": path}
                )
            elif after_map[path].sha256 != after_sha:
                errors.append(
                    {
                        "code": "runner_inventory_hash_mismatch",
                        "message": f"discovery hash mismatch for {path}",
                        "path": path,
                        "expected": after_sha,
                        "actual": after_map[path].sha256,
                    }
                )

    unaffected_before = {p: m.sha256 for p, m in before_map.items() if p not in affected}
    unaffected_after = {p: m.sha256 for p, m in after_map.items() if p not in affected}
    if unaffected_before != unaffected_after:
        errors.append(
            {
                "code": "unrelated_paths_changed",
                "message": "active corpus files outside the plan's affected paths changed",
                "before": unaffected_before,
                "after": unaffected_after,
            }
        )
    actual_digest = disc_after.corpus_digest()
    if actual_digest != after_digest:
        errors.append(
            {
                "code": "after_corpus_digest_mismatch",
                "message": "active corpus digest after apply does not match the plan's expected after state",
                "expected": after_digest,
                "actual": actual_digest,
            }
        )
    hv = History(cfg).verify()
    if not hv.get("ok"):
        errors.append(
            {
                "code": "history_verification_failed",
                "message": "journal verification failed after apply",
                "details": hv.get("errors"),
            }
        )
    if errors:
        raise _StateVerificationError(
            "; ".join(str(e.get("message")) for e in errors[:3]), errors=errors
        )
    return {
        "index_result": index_result,
        "after_corpus_digest": actual_digest,
        "discovered_files": len(disc_after.migrations),
    }


def _restore_preimages(
    cfg: Config,
    hist: History,
    affected: list[str],
    before_blobs: list[dict[str, Any]],
) -> dict[str, Any]:
    before_map: dict[str, str | None] = {}
    for entry in before_blobs:
        if isinstance(entry, dict) and isinstance(entry.get("path"), str):
            before_map[entry["path"]] = entry.get("sha256")
    errors: list[dict[str, Any]] = []
    restored: list[str] = []
    removed: list[str] = []
    already_before: list[str] = []
    for path in sorted(affected):
        if path not in before_map:
            errors.append({"code": "missing_before_entry", "message": f"no before blob entry for {path}", "path": path})
            continue
        before_sha = before_map[path]
        try:
            current = _read_active_file(cfg, path)
        except Exception as exc:  # noqa: BLE001
            errors.append({"code": "read_failed", "message": str(exc), "path": path})
            continue
        if before_sha is None:
            if current is None:
                already_before.append(path)
            else:
                try:
                    _delete_active_file(cfg, path)
                    removed.append(path)
                except Exception as exc:  # noqa: BLE001
                    errors.append({"code": "delete_failed", "message": str(exc), "path": path})
        else:
            if current is not None and sha256_bytes(current) == before_sha:
                already_before.append(path)
                continue
            if not hist.has_blob(before_sha):
                errors.append(
                    {
                        "code": "missing_preimage",
                        "message": f"before blob {before_sha} is missing for {path}",
                        "path": path,
                        "sha256": before_sha,
                    }
                )
                continue
            try:
                data = hist.get_blob(before_sha)
                _write_active_file(cfg, path, data)
                restored.append(path)
            except Exception as exc:  # noqa: BLE001
                errors.append({"code": "restore_failed", "message": str(exc), "path": path})
    return {
        "ok": not errors,
        "restored_paths": restored,
        "removed_paths": removed,
        "already_before": already_before,
        "errors": errors,
    }


def _build_manifests(
    hist: History,
    plan: dict[str, Any],
    before_map: dict[str, Any],
    after_bytes_by_path: dict[str, bytes | None],
) -> tuple[dict[str, Any], dict[str, Any]]:
    before_files = [
        {"path": path, "sha256": item.sha256, "bytes": item.bytes}
        for path, item in sorted(before_map.items())
    ]
    after_files_map = {
        path: {"path": path, "sha256": item.sha256, "bytes": item.bytes}
        for path, item in before_map.items()
    }
    for f in plan["files"]:
        path = f["path"]
        if f["after_sha256"] is None:
            after_files_map.pop(path, None)
        else:
            after_files_map[path] = {
                "path": path,
                "sha256": f["after_sha256"],
                "bytes": len(after_bytes_by_path[path] or b""),
            }
    before_ref = hist.write_manifest(before_files)
    after_ref = hist.write_manifest(list(after_files_map.values()))
    return before_ref, after_ref


# --------------------------------------------------------------------------- engine
def _execute_plan_transaction(
    plan_id: str,
    approve_digest: Any,
    cfg: Config,
    *,
    actor_label: Any = "owner",
    reason: str | None = None,
    allowed_kinds: tuple[str, ...] | list[str],
    extra_preflight: Callable[[dict[str, Any], Config, History], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    actor_error = validate_actor_label(actor_label)
    if actor_error:
        return _blocked(
            EXIT_BLOCKED,
            "invalid_actor_label",
            actor_error,
            errors=[{"code": "invalid_actor_label", "message": actor_error}],
        )
    actor = str(actor_label).strip()

    plan, err = load_plan_artifact(plan_id, cfg)
    if err is not None:
        return err
    assert plan is not None
    struct_errors = validate_plan_structure(plan, cfg, allowed_kinds)
    if struct_errors:
        return _blocked(
            EXIT_BLOCKED,
            "plan_invalid",
            "plan validation failed (stale/tampered plan or disallowed kind)",
            errors=struct_errors,
            plan_id=plan_id,
        )
    plan_digest = plan["plan_digest"]
    if not isinstance(approve_digest, str) or approve_digest != plan_digest:
        return _blocked(
            EXIT_BLOCKED,
            "approval_digest_mismatch",
            "approve_digest must exactly match the plan digest (owner approval required)",
            errors=[
                {
                    "code": "approval_digest_mismatch",
                    "message": "approve_digest does not match plan_digest",
                    "plan_digest": plan_digest,
                }
            ],
            plan_id=plan_id,
            plan_digest=plan_digest,
        )

    hist = History(cfg)
    warnings: list[dict[str, Any]] = []
    token = os.urandom(12).hex()
    lock_base: dict[str, Any] = {
        "mode": "apply",
        "transaction_id": None,
        "plan_id": plan_id,
        "plan_digest": plan_digest,
        "actor_label": actor,
        "reason": reason,
    }
    acquired = False
    lock_info: dict[str, Any] | None = None
    for attempt in range(2):
        ok, info = _acquire_lock(cfg, lock_base, token)
        if ok:
            acquired = True
            lock_info = info
            break
        cleaned = False
        if isinstance(info, dict) and not info.get("corrupt"):
            lock_tx = info.get("transaction_id")
            if isinstance(lock_tx, str):
                hv = hist.verify()
                if hv.get("ok"):
                    txs = hv.get("transactions", {})
                    rec = txs.get(lock_tx)
                    incomplete = [tid for tid, r in txs.items() if r.get("incomplete")]
                    if rec is not None and not rec.get("incomplete") and not incomplete:
                        _remove_staging(cfg, lock_tx)
                        _release_lock(cfg, tx_id=lock_tx, token=info.get("lock_token"))
                        warnings.append(
                            {
                                "code": "stale_terminal_lock_cleaned",
                                "message": f"cleaned stale lock left by terminal transaction {lock_tx}",
                            }
                        )
                        cleaned = True
        if cleaned and attempt == 0:
            continue
        return _blocked(
            EXIT_BLOCKED,
            "lock_held",
            "state_dir/lock is held by another transaction or stale lock",
            errors=[{"code": "lock_held", "message": "active lock present", "lock": info}],
            lock=info,
        )
    if not acquired:
        return _blocked(
            EXIT_BLOCKED,
            "lock_held",
            "could not acquire state_dir/lock",
            errors=[{"code": "lock_held", "message": "lock acquisition failed"}],
        )

    tx_id: str | None = None

    def release_and_block(exit_code: int, code: str, message: str, **extra: Any) -> dict[str, Any]:
        _release_lock(cfg, tx_id=tx_id, token=token)
        if warnings and "warnings" not in extra:
            extra["warnings"] = list(warnings)
        elif warnings and isinstance(extra.get("warnings"), list):
            extra["warnings"] = list(warnings) + list(extra["warnings"])
        return _blocked(exit_code, code, message, **extra)

    try:
        # Reload the plan under the lock and ensure it did not change.
        plan_again, err_again = load_plan_artifact(plan_id, cfg)
        if err_again is not None:
            return release_and_block(
                err_again.get("exit_code", EXIT_BLOCKED),
                err_again.get("code", "plan_changed"),
                err_again.get("message", "plan changed while acquiring lock"),
                errors=err_again.get("errors", []),
            )
        if (
            not isinstance(plan_again, dict)
            or plan_again.get("plan_digest") != plan_digest
            or _capital_plan_digest(plan_again) != plan_digest
        ):
            return release_and_block(
                EXIT_BLOCKED,
                "plan_changed",
                "plan artifact changed or became stale while acquiring lock",
                errors=[{"code": "plan_changed", "message": "plan digest changed under lock"}],
            )

        hv = hist.verify()
        if not hv.get("ok"):
            return release_and_block(
                EXIT_BLOCKED,
                "journal_invalid",
                "history journal failed verification; refusing to append",
                errors=list(hv.get("errors", [])),
            )
        incomplete = [tid for tid, r in hv.get("transactions", {}).items() if r.get("incomplete")]
        if incomplete:
            return release_and_block(
                EXIT_BLOCKED,
                "incomplete_transaction_exists",
                "an incomplete transaction exists; recover it before applying another plan",
                errors=[
                    {
                        "code": "incomplete_transaction_exists",
                        "message": "recovery_restore required before new transactions",
                        "incomplete_transactions": incomplete,
                    }
                ],
                incomplete_transactions=incomplete,
                recommendation="run recovery status and recovery restore for the incomplete transaction",
            )

        tx_id = _new_transaction_id(cfg, hist, plan_digest)
        lock_meta = dict(lock_base)
        lock_meta.update(
            {
                "transaction_id": tx_id,
                "pid": os.getpid(),
                "lock_token": token,
                "plan_id": plan_id,
                "plan_digest": plan_digest,
                "actor_label": actor,
                "reason": reason,
                "created_at": (lock_info or {}).get("created_at", utc_now_iso()),
            }
        )
        _rewrite_lock(cfg, lock_meta)

        # Current active corpus and affected files.
        before_map, before_disc, before_digest = _current_corpus(cfg)
        if plan.get("active_corpus_digest") != before_digest:
            return release_and_block(
                EXIT_BLOCKED,
                "plan_stale",
                "active corpus digest no longer matches the plan (stale plan)",
                errors=[
                    {
                        "code": "plan_stale",
                        "message": "active_corpus_digest mismatch",
                        "expected": plan.get("active_corpus_digest"),
                        "actual": before_digest,
                    }
                ],
            )

        file_errors: list[dict[str, Any]] = []
        before_bytes_by_path: dict[str, bytes | None] = {}
        for f in plan["files"]:
            path = f["path"]
            try:
                data = _read_active_file(cfg, path)
            except Exception as exc:  # noqa: BLE001
                file_errors.append({"code": "unsafe_path", "message": str(exc), "path": path})
                continue
            before_sha = f["before_sha256"]
            if before_sha is None:
                if data is not None:
                    file_errors.append(
                        {"code": "file_unexpectedly_exists", "message": f"create target already exists: {path}", "path": path}
                    )
                else:
                    before_bytes_by_path[path] = None
            else:
                if data is None:
                    file_errors.append({"code": "before_file_missing", "message": f"plan before file missing: {path}", "path": path})
                    continue
                actual_sha = sha256_bytes(data)
                if actual_sha != before_sha:
                    file_errors.append(
                        {
                            "code": "before_hash_mismatch",
                            "message": f"current file hash does not match plan before_sha256 for {path}",
                            "path": path,
                            "expected": before_sha,
                            "actual": actual_sha,
                        }
                    )
                    continue
                if path not in before_map:
                    file_errors.append(
                        {"code": "path_not_in_active_corpus", "message": f"path is not an active discovered migration: {path}", "path": path}
                    )
                    continue
                if before_map[path].sha256 != before_sha:
                    file_errors.append(
                        {"code": "discovery_hash_mismatch", "message": f"discovery hash differs for {path}", "path": path}
                    )
                    continue
                before_bytes_by_path[path] = data
        if file_errors:
            return release_and_block(
                EXIT_BLOCKED,
                "plan_stale_files",
                "current files do not match the plan's expected before state",
                errors=file_errors,
            )

        evidence = _load_verification_evidence(plan_digest, cfg)
        verification_errors = validate_verification_evidence(
            evidence, plan, cfg, current_corpus_digest=before_digest
        )
        if verification_errors:
            return release_and_block(
                EXIT_BLOCKED,
                "verification_failed",
                "fresh bound verification evidence is missing or invalid",
                errors=verification_errors,
            )
        assert isinstance(evidence, dict)

        try:
            eligibility_result = _assess_eligibility(plan, cfg)
        except Exception as exc:  # noqa: BLE001
            eligibility_result = {
                "eligible": False,
                "reasons": [{"code": "eligibility_error", "message": str(exc)}],
                "files": [],
            }
        if not isinstance(eligibility_result, dict) or eligibility_result.get("eligible") is not True:
            reasons = eligibility_result.get("reasons", []) if isinstance(eligibility_result, dict) else []
            return release_and_block(
                EXIT_BLOCKED,
                "eligibility_blocked",
                "fresh eligibility assessment blocked the transaction",
                errors=[
                    {
                        "code": "eligibility_blocked",
                        "message": "plan eligibility is not fresh/eligible",
                        "reasons": reasons,
                        "files": eligibility_result.get("files", []) if isinstance(eligibility_result, dict) else [],
                    }
                ],
                eligibility=eligibility_result,
            )

        if extra_preflight is not None:
            try:
                pre_errors = extra_preflight(plan, cfg, hist) or []
            except Exception as exc:  # noqa: BLE001
                pre_errors = [{"code": "preflight_error", "message": str(exc)}]
            if pre_errors:
                return release_and_block(
                    EXIT_BLOCKED,
                    "preflight_blocked",
                    "transaction preflight checks blocked apply",
                    errors=pre_errors,
                    conflicts=pre_errors,
                )

        after_bytes_by_path: dict[str, bytes | None] = {}
        try:
            materialized = _materialize_plan(plan, cfg)
            mat_errors: list[dict[str, Any]] = []
            if not isinstance(materialized, dict):
                mat_errors.append({"code": "materialize_failed", "message": "materialize_plan did not return a mapping"})
            else:
                expected_paths = {f["path"] for f in plan["files"]}
                extra_paths = sorted(set(materialized) - expected_paths)
                if extra_paths:
                    mat_errors.append(
                        {"code": "materialize_extra_paths", "message": "materialized paths outside plan", "paths": extra_paths}
                    )
                for f in plan["files"]:
                    path = f["path"]
                    after_sha = f["after_sha256"]
                    value = materialized.get(path)
                    if after_sha is None:
                        if value is not None:
                            mat_errors.append(
                                {"code": "materialize_delete_nonnull", "message": f"delete produced bytes for {path}", "path": path}
                            )
                        after_bytes_by_path[path] = None
                    else:
                        if not isinstance(value, (bytes, bytearray)):
                            mat_errors.append(
                                {"code": "materialize_missing_bytes", "message": f"no bytes materialized for {path}", "path": path}
                            )
                            continue
                        raw = bytes(value)
                        actual_sha = sha256_bytes(raw)
                        if actual_sha != after_sha:
                            mat_errors.append(
                                {
                                    "code": "materialize_hash_mismatch",
                                    "message": f"materialized bytes do not match after_sha256 for {path}",
                                    "path": path,
                                    "expected": after_sha,
                                    "actual": actual_sha,
                                }
                            )
                            continue
                        after_bytes_by_path[path] = raw
        except Exception as exc:  # noqa: BLE001
            mat_errors = [{"code": "materialize_failed", "message": str(exc)}]
        if mat_errors:
            return release_and_block(
                EXIT_BLOCKED,
                "materialize_failed",
                "could not materialize proposed files with verified hashes",
                errors=mat_errors,
            )

        after_digest = _compute_after_digest(plan, before_map)
        affected_paths = sorted(f["path"] for f in plan["files"])
        reason_text = reason if reason is not None else str(plan.get("owner_reason") or "")
        rollback_of = plan.get("rollback_of") if plan.get("plan_kind") == "rollback" else None
        if rollback_of is not None and not isinstance(rollback_of, str):
            return release_and_block(
                EXIT_BLOCKED,
                "rollback_of_invalid",
                "rollback_of must be a transaction id string",
            )

        # Store blobs, manifests, artifacts and staging before the prepared event.
        before_blobs: list[dict[str, Any]] = []
        after_blobs: list[dict[str, Any]] = []
        for f in sorted(plan["files"], key=lambda item: item["path"]):
            path = f["path"]
            before_sha = f["before_sha256"]
            after_sha = f["after_sha256"]
            if before_sha is None:
                before_blobs.append(
                    {
                        "path": path,
                        "sha256": None,
                        "bytes": None,
                        "present": False,
                        "missing_preimage": False,
                    }
                )
            else:
                raw = before_bytes_by_path[path]
                assert raw is not None
                stored = hist.put_blob(raw)
                if stored != before_sha:
                    raise RuntimeError(f"before blob hash mismatch for {path}: {stored} != {before_sha}")
                before_blobs.append(
                    {
                        "path": path,
                        "sha256": before_sha,
                        "bytes": len(raw),
                        "present": True,
                        "missing_preimage": False,
                    }
                )
            if after_sha is None:
                after_blobs.append(
                    {
                        "path": path,
                        "sha256": None,
                        "bytes": None,
                        "present": False,
                        "missing_preimage": False,
                    }
                )
            else:
                raw = after_bytes_by_path[path]
                assert raw is not None
                stored = hist.put_blob(raw)
                if stored != after_sha:
                    raise RuntimeError(f"after blob hash mismatch for {path}: {stored} != {after_sha}")
                after_blobs.append(
                    {
                        "path": path,
                        "sha256": after_sha,
                        "bytes": len(raw),
                        "present": True,
                        "missing_preimage": False,
                    }
                )

        before_manifest_ref, after_manifest_ref = _build_manifests(hist, plan, before_map, after_bytes_by_path)
        if before_manifest_ref["corpus_digest"] != before_digest:
            raise RuntimeError("before manifest digest does not match current corpus digest")
        if after_manifest_ref["corpus_digest"] != after_digest:
            raise RuntimeError("after manifest digest does not match planned after corpus digest")

        original_ids = sorted(
            {
                nid
                for f in plan["files"]
                if f["before_sha256"] is not None
                for nid in [_native_id_for_path(f["path"])]
                if nid
            }
        )
        new_ids = sorted(
            {
                nid
                for f in plan["files"]
                if f["after_sha256"] is not None
                for nid in [_native_id_for_path(f["path"])]
                if nid
            }
        )
        order_info = {
            "policy": ORDERING_POLICY,
            "files": [
                {
                    "path": f["path"],
                    "action": f["action"],
                    "before_sha256": f["before_sha256"],
                    "after_sha256": f["after_sha256"],
                }
                for f in sorted(plan["files"], key=lambda item: item["path"])
            ],
        }
        approved_at = utc_now_iso()
        approval = {
            "actor_label": actor,
            "approval_digest": approve_digest,
            "plan_digest": plan_digest,
            "approved_at": approved_at,
            "scope": "single-plan-bound",
            "verification_digest": evidence["verification_digest"],
            "reason": reason_text,
        }
        event_kwargs: dict[str, Any] = {
            "transaction_id": tx_id,
            "actor_label": actor,
            "reason": reason_text,
            "plan_digest": plan_digest,
            "source_head": plan.get("target_head"),
            "before_corpus_digest": before_digest,
            "after_corpus_digest": after_digest,
            "affected_paths": affected_paths,
            "before_blobs": before_blobs,
            "after_blobs": after_blobs,
            "original_migration_ids": original_ids,
            "new_migration_ids": new_ids,
            "order": order_info,
            "candidate_ids": list(plan.get("candidate_ids") or []),
            "verification_digest": evidence["verification_digest"],
            "approval": approval,
            "rollback_of": rollback_of,
            "before_manifest": before_manifest_ref,
            "after_manifest": after_manifest_ref,
            "before_manifest_sha256": before_manifest_ref["sha256"],
            "after_manifest_sha256": after_manifest_ref["sha256"],
        }

        tx_dir = hist.transaction_dir(tx_id)
        if tx_dir.exists():
            raise RuntimeError(f"transaction artifact directory already exists: {tx_id}")
        tx_dir.mkdir(parents=True)
        write_json_atomic(tx_dir / "plan.json", plan)
        write_json_atomic(tx_dir / "approval.json", approval)
        write_json_atomic(
            tx_dir / "diff.json",
            {
                "transaction_id": tx_id,
                "plan_id": plan_id,
                "plan_digest": plan_digest,
                "before_corpus_digest": before_digest,
                "after_corpus_digest": after_digest,
                "affected_paths": affected_paths,
                "files": [
                    {
                        "path": f["path"],
                        "action": f["action"],
                        "before_sha256": f["before_sha256"],
                        "after_sha256": f["after_sha256"],
                        "patch": f.get("patch", ""),
                    }
                    for f in plan["files"]
                ],
            },
        )
        write_json_atomic(
            tx_dir / "verification.json",
            {
                "verification_digest": evidence.get("verification_digest"),
                "verification_kind": evidence.get("verification_kind"),
                "runtime_verified": evidence.get("runtime_verified"),
                "verified": evidence.get("verified"),
                "plan_digest": evidence.get("plan_digest"),
                "config_fingerprint": evidence.get("config_fingerprint"),
                "active_corpus_digest": evidence.get("active_corpus_digest"),
            },
        )

        stage_dir = _staging_tx_dir(cfg, tx_id)
        if stage_dir.exists():
            _remove_staging(cfg, tx_id)
        files_dir = stage_dir / "files"
        files_dir.mkdir(parents=True, exist_ok=True)
        for f in plan["files"]:
            path = f["path"]
            if f["after_sha256"] is None:
                continue
            raw = after_bytes_by_path[path]
            assert raw is not None
            staged_path = files_dir / path
            atomic_write_bytes(staged_path, raw)
            if sha256_bytes(staged_path.read_bytes()) != f["after_sha256"]:
                raise RuntimeError(f"staged bytes hash mismatch for {path}")
        write_json_atomic(
            stage_dir / "meta.json",
            {
                "transaction_id": tx_id,
                "plan_id": plan_id,
                "plan_digest": plan_digest,
                "files": affected_paths,
                "created_at": approved_at,
            },
        )

        prepared_event = hist.append_event("prepared", **event_kwargs)
        _maybe_crash("after_prepare")

        # Apply phase.
        applied_actions: list[dict[str, Any]] = []
        try:
            for idx, f in enumerate(plan["files"]):
                path = f["path"]
                after_sha = f["after_sha256"]
                if after_sha is None:
                    existed = _delete_active_file(cfg, path)
                    applied_actions.append({"path": path, "action": "delete", "existed": existed})
                else:
                    staged_path = files_dir / path
                    raw = staged_path.read_bytes()
                    if sha256_bytes(raw) != after_sha:
                        raise RuntimeError(f"staged bytes changed before apply for {path}")
                    _write_active_file(cfg, path, raw)
                    applied_actions.append({"path": path, "action": "write", "sha256": after_sha})
                if idx == 0:
                    _maybe_crash("mid_apply")

            applied_kwargs = dict(event_kwargs)
            applied_kwargs["applied_actions"] = applied_actions
            applied_event = hist.append_event("applied", **applied_kwargs)
            _maybe_crash("after_apply_before_commit")

            state_info = _verify_final_state(plan, cfg, before_map, after_digest)

            terminal_type = "rolled_back" if plan.get("plan_kind") == "rollback" else "committed"
            terminal_kwargs = dict(event_kwargs)
            if terminal_type == "rolled_back":
                terminal_kwargs["rollback_evidence"] = {
                    "original_transaction_id": rollback_of,
                    "rollback_plan_id": plan.get("plan_id"),
                    "rollback_plan_digest": plan_digest,
                    "restored_before_corpus_digest": before_digest,
                    "restored_after_corpus_digest": after_digest,
                    "verification_digest": evidence.get("verification_digest"),
                }
            terminal_event = hist.append_event(terminal_type, **terminal_kwargs)
            _maybe_crash("after_commit_before_cleanup")
        except SystemExit:
            # Crash injection must leave the filesystem/journal exactly at the boundary.
            raise
        except Exception as exc:  # noqa: BLE001
            error_info: dict[str, Any] = {
                "code": "apply_failed",
                "message": str(exc),
                "error_type": type(exc).__name__,
            }
            if isinstance(exc, _StateVerificationError):
                error_info["details"] = exc.errors
            restore_info = _restore_preimages(cfg, hist, affected_paths, before_blobs)
            index_error: str | None = None
            try:
                _rebuild_index(cfg)
            except Exception as idx_exc:  # noqa: BLE001
                index_error = str(idx_exc)
            if restore_info["ok"]:
                disc_after = discover(cfg)
                restored_digest = disc_after.corpus_digest()
                actual_after_manifest = hist.write_manifest(_manifest_files_from_discovery(disc_after))
                abort_kwargs = dict(event_kwargs)
                abort_kwargs.update(
                    {
                        "after_corpus_digest": restored_digest,
                        "after_manifest": actual_after_manifest,
                        "after_manifest_sha256": actual_after_manifest["sha256"],
                        "planned_after_corpus_digest": after_digest,
                        "planned_after_manifest_sha256": after_manifest_ref["sha256"],
                        "error": error_info,
                        "recovery_info": {
                            "restored": True,
                            "restored_paths": restore_info["restored_paths"],
                            "removed_paths": restore_info["removed_paths"],
                            "already_before": restore_info["already_before"],
                            "index_rebuilt": index_error is None,
                            "index_error": index_error,
                            "corpus_digest": restored_digest,
                            "corpus_matches_before": restored_digest == before_digest,
                        },
                    }
                )
                abort_event = hist.append_event("aborted", **abort_kwargs)
                _remove_staging(cfg, tx_id)
                _release_lock(cfg, tx_id=tx_id, token=token)
                return _blocked(
                    EXIT_BLOCKED,
                    "apply_failed",
                    f"apply failed and was rolled back to exact preimages: {exc}",
                    status="aborted",
                    transaction_id=tx_id,
                    plan_id=plan_id,
                    plan_digest=plan_digest,
                    errors=[error_info],
                    restore_info=restore_info,
                    abort_event_seq=abort_event.get("seq"),
                    before_corpus_digest=before_digest,
                    after_corpus_digest=restored_digest,
                    warnings=warnings,
                )
            # Restoration itself failed: keep the transaction incomplete so
            # recovery_restore can retry using the intact journal/blobs.
            _release_lock(cfg, tx_id=tx_id, token=token)
            return _blocked(
                EXIT_BLOCKED,
                "restore_failed",
                f"apply failed and automatic restoration was incomplete: {exc}",
                status="restore_failed",
                transaction_id=tx_id,
                plan_id=plan_id,
                plan_digest=plan_digest,
                errors=[error_info] + list(restore_info.get("errors", [])),
                restore_info=restore_info,
                recovery_required=True,
                recommendation=f"run recovery restore {tx_id}",
                warnings=warnings,
            )

        _remove_staging(cfg, tx_id)
        _release_lock(cfg, tx_id=tx_id, token=token)
        result = _result(
            True,
            EXIT_OK,
            terminal_type,
            f"transaction {tx_id} {terminal_type}",
            transaction_id=tx_id,
            plan_id=plan_id,
            plan_digest=plan_digest,
            rollback_of=rollback_of,
            before_corpus_digest=before_digest,
            after_corpus_digest=after_digest,
            affected_paths=affected_paths,
            before_blobs=before_blobs,
            after_blobs=after_blobs,
            approval=approval,
            verification_digest=evidence["verification_digest"],
            events=[prepared_event.get("seq"), applied_event.get("seq"), terminal_event.get("seq")],
            terminal_event_type=terminal_type,
            index_result=state_info.get("index_result"),
            warnings=warnings,
        )
        return result
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - unexpected error before prepared
        _release_lock(cfg, tx_id=tx_id, token=token)
        return _blocked(
            EXIT_CHECK_FAILED,
            "internal_error",
            f"unexpected transaction error: {exc}",
            errors=[{"code": "internal_error", "message": str(exc), "error_type": type(exc).__name__}],
            transaction_id=tx_id,
        )


def apply_plan(
    plan_id: str,
    approve_digest: Any,
    cfg: Config,
    *,
    actor_label: str = "owner",
    reason: str | None = None,
) -> dict[str, Any]:
    """Apply an approved consolidation/manual-edit/semantic-change plan.

    Returns a structured result dict (``ok``, ``exit_code``, ``status``,
    ``message``, errors/evidence).  Never raises for expected refusals; crash
    injection raises ``SystemExit(90)``.
    """
    try:
        return _execute_plan_transaction(
            plan_id,
            approve_digest,
            cfg,
            actor_label=actor_label,
            reason=reason,
            allowed_kinds=("consolidation", "manual-edit", "semantic-change"),
            extra_preflight=None,
        )
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        return _blocked(
            EXIT_CHECK_FAILED,
            "internal_error",
            f"unexpected apply_plan error: {exc}",
            errors=[{"code": "internal_error", "message": str(exc), "error_type": type(exc).__name__}],
        )


def execute_rollback(
    plan_id: str,
    approve_digest: Any,
    cfg: Config,
    *,
    actor_label: str = "owner",
    reason: str | None = None,
    extra_preflight: Callable[[dict[str, Any], Config, History], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Internal entry used by rollback.apply_rollback to share the engine."""
    try:
        return _execute_plan_transaction(
            plan_id,
            approve_digest,
            cfg,
            actor_label=actor_label,
            reason=reason,
            allowed_kinds=("rollback",),
            extra_preflight=extra_preflight,
        )
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        return _blocked(
            EXIT_CHECK_FAILED,
            "internal_error",
            f"unexpected rollback error: {exc}",
            errors=[{"code": "internal_error", "message": str(exc), "error_type": type(exc).__name__}],
        )


# --------------------------------------------------------------------------- recovery status
def _filesystem_state_for_tx(
    cfg: Config, hist: History, events: list[dict[str, Any]]
) -> tuple[list[str], list[dict[str, Any]], dict[str, str | None], dict[str, str | None]]:
    prepared = next((ev for ev in events if ev.get("event_type") == "prepared"), None)
    base_event = prepared or (events[0] if events else {})
    affected = [p for p in (base_event.get("affected_paths") or []) if isinstance(p, str)]
    before_map: dict[str, str | None] = {}
    after_map: dict[str, str | None] = {}
    for entry in base_event.get("before_blobs") or []:
        if isinstance(entry, dict) and isinstance(entry.get("path"), str):
            before_map[entry["path"]] = entry.get("sha256")
    for entry in base_event.get("after_blobs") or []:
        if isinstance(entry, dict) and isinstance(entry.get("path"), str):
            after_map[entry["path"]] = entry.get("sha256")
    return affected, [], before_map, after_map


def recovery_status(cfg: Config) -> dict[str, Any]:
    """Read-only report on journal, incomplete transactions, lock and staging."""
    hist = History(cfg)
    verify = hist.verify()
    try:
        events = hist.events()
    except ValueError:
        events = []
    transactions = derive_transactions(events) if events else verify.get("transactions", {})
    incomplete_ids = [tid for tid, rec in transactions.items() if rec.get("incomplete")]

    warnings: list[dict[str, Any]] = []
    if not verify.get("ok"):
        warnings.append({"code": "journal_invalid", "message": "history journal failed verification"})

    lock_info = _read_lock_info(cfg)
    lock_status: dict[str, Any] | None = None
    if lock_info is not None:
        lock_status = dict(lock_info)
        if lock_info.get("corrupt"):
            lock_status["state"] = "corrupt"
        else:
            lock_tx = lock_info.get("transaction_id")
            rec = transactions.get(lock_tx) if isinstance(lock_tx, str) else None
            if not isinstance(lock_tx, str):
                lock_status["state"] = "pending_or_unknown"
            elif rec is None:
                lock_status["state"] = "unknown_transaction"
            elif rec.get("incomplete"):
                lock_status["state"] = "incomplete_transaction"
            else:
                lock_status["state"] = "stale_terminal"

    staging_entries: list[dict[str, Any]] = []
    staging_root = cfg.state_dir / "staging"
    if staging_root.is_dir():
        try:
            names = sorted(p.name for p in staging_root.iterdir())
        except OSError:
            names = []
        for name in names:
            staging_entries.append(
                {
                    "transaction_id": name,
                    "path": f"{cfg.state_rel}/staging/{name}",
                    "matches_incomplete": name in incomplete_ids,
                    "stale": name not in incomplete_ids,
                }
            )

    incomplete_reports: list[dict[str, Any]] = []
    discrepancies: list[dict[str, Any]] = []
    for tx_id in incomplete_ids:
        rec = transactions[tx_id]
        events_tx = rec.get("events", [])
        prepared = next((ev for ev in events_tx if ev.get("event_type") == "prepared"), None)
        base = prepared or (events_tx[0] if events_tx else {})
        affected = [p for p in (base.get("affected_paths") or []) if isinstance(p, str)]
        before_map: dict[str, str | None] = {}
        after_map: dict[str, str | None] = {}
        for entry in base.get("before_blobs") or []:
            if isinstance(entry, dict) and isinstance(entry.get("path"), str):
                before_map[entry["path"]] = entry.get("sha256")
        for entry in base.get("after_blobs") or []:
            if isinstance(entry, dict) and isinstance(entry.get("path"), str):
                after_map[entry["path"]] = entry.get("sha256")
        files_status: list[dict[str, Any]] = []
        missing_preimages: list[dict[str, Any]] = []
        for path in affected:
            before_sha = before_map.get(path)
            after_sha = after_map.get(path)
            try:
                data = _read_active_file(cfg, path)
                current_sha = sha256_bytes(data) if data is not None else None
                exists = data is not None
                read_error = None
            except Exception as exc:  # noqa: BLE001
                current_sha = None
                exists = False
                read_error = str(exc)
            if read_error is None and current_sha == before_sha and exists == (before_sha is not None):
                state = "before"
            elif read_error is None and current_sha == after_sha and exists == (after_sha is not None):
                state = "after"
            else:
                state = "external_or_unknown"
            before_blob_present = bool(before_sha and hist.has_blob(before_sha))
            after_blob_present = bool(after_sha and hist.has_blob(after_sha))
            if before_sha is not None and not before_blob_present:
                missing_preimages.append({"path": path, "sha256": before_sha})
            files_status.append(
                {
                    "path": path,
                    "exists": exists,
                    "current_sha256": current_sha,
                    "before_sha256": before_sha,
                    "after_sha256": after_sha,
                    "state": state,
                    "before_blob_present": before_blob_present,
                    "after_blob_present": after_blob_present,
                    "read_error": read_error,
                }
            )
            if state == "external_or_unknown":
                discrepancies.append(
                    {
                        "code": "external_edit_conflict",
                        "message": f"affected path {path} matches neither expected before nor after state",
                        "transaction_id": tx_id,
                        "path": path,
                        "current_sha256": current_sha,
                        "before_sha256": before_sha,
                        "after_sha256": after_sha,
                    }
                )
            if state != "before" and before_sha is not None and not before_blob_present:
                discrepancies.append(
                    {
                        "code": "missing_preimage",
                        "message": f"before blob for {path} is missing and cannot be restored",
                        "transaction_id": tx_id,
                        "path": path,
                        "sha256": before_sha,
                    }
                )
        incomplete_reports.append(
            {
                "transaction_id": tx_id,
                "status": rec.get("status"),
                "incomplete": True,
                "plan_digest": rec.get("plan_digest"),
                "rollback_of": rec.get("rollback_of"),
                "last_event_seq": rec.get("last_event_seq"),
                "event_seqs": rec.get("event_seqs", []),
                "affected_paths": affected,
                "files": files_status,
                "missing_preimages": missing_preimages,
                "staging_present": any(entry["transaction_id"] == tx_id for entry in staging_entries),
                "lock_matches": bool(
                    lock_status and not lock_status.get("corrupt") and lock_status.get("transaction_id") == tx_id
                ),
                "recommendation": f"run recovery restore {tx_id}",
            }
        )
        for item in files_status:
            if item["state"] == "external_or_unknown":
                pass  # already recorded in discrepancies

    transaction_summaries = [
        {
            "transaction_id": tid,
            "status": rec.get("status"),
            "incomplete": bool(rec.get("incomplete")),
            "rollback_of": rec.get("rollback_of"),
            "rolled_back_by": rec.get("rolled_back_by", []),
            "plan_digest": rec.get("plan_digest"),
            "event_types": rec.get("event_types", []),
            "last_event_seq": rec.get("last_event_seq"),
        }
        for tid, rec in transactions.items()
    ]

    lock_needs_recovery = bool(
        lock_status
        and lock_status.get("state") in ("incomplete_transaction", "stale_terminal", "corrupt")
    )
    stale_staging = any(entry.get("stale") for entry in staging_entries)
    needs_recovery = bool(incomplete_reports) or lock_needs_recovery or stale_staging or bool(discrepancies)
    if not verify.get("ok"):
        overall_status = "journal_invalid"
    elif needs_recovery or incomplete_reports:
        overall_status = "recovery_required"
    else:
        overall_status = "clean"
    errors: list[dict[str, Any]] = list(verify.get("errors", []))
    errors.extend(discrepancies)
    return {
        "ok": bool(verify.get("ok")),
        "exit_code": 0 if verify.get("ok") else EXIT_CHECK_FAILED,
        "status": overall_status,
        "needs_recovery": needs_recovery,
        "journal_ok": bool(verify.get("ok")),
        "journal_errors": list(verify.get("errors", [])),
        "incomplete_transactions": incomplete_reports,
        "incomplete": incomplete_reports,
        "transactions": transaction_summaries,
        "lock": lock_status,
        "staging": staging_entries,
        "discrepancies": discrepancies,
        "errors": errors,
        "warnings": warnings,
    }


# --------------------------------------------------------------------------- recovery restore
def recovery_restore(
    transaction_id: str,
    cfg: Config,
    *,
    actor_label: str = "owner",
) -> dict[str, Any]:
    """Idempotently restore the exact preimages of an incomplete transaction."""
    try:
        return _recovery_restore_impl(transaction_id, cfg, actor_label=actor_label)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        return _blocked(
            EXIT_CHECK_FAILED,
            "internal_error",
            f"unexpected recovery error: {exc}",
            errors=[{"code": "internal_error", "message": str(exc), "error_type": type(exc).__name__}],
            transaction_id=transaction_id,
        )


def _recovery_restore_impl(transaction_id: str, cfg: Config, *, actor_label: str) -> dict[str, Any]:
    actor_error = validate_actor_label(actor_label)
    if actor_error:
        return _blocked(
            EXIT_BLOCKED,
            "invalid_actor_label",
            actor_error,
            errors=[{"code": "invalid_actor_label", "message": actor_error}],
        )
    actor = str(actor_label).strip()
    if not isinstance(transaction_id, str) or not _TX_ID_RE.fullmatch(transaction_id):
        return _blocked(
            EXIT_INVALID,
            "invalid_transaction_id",
            f"invalid transaction id: {transaction_id!r}",
            errors=[{"code": "invalid_transaction_id", "message": f"invalid transaction id: {transaction_id!r}"}],
        )
    hist = History(cfg)
    verify = hist.verify()
    if not verify.get("ok"):
        non_blob_errors = [
            e
            for e in verify.get("errors", [])
            if e.get("code") not in ("blob_missing", "blob_hash_mismatch")
        ]
        if non_blob_errors:
            return _blocked(
                EXIT_BLOCKED,
                "journal_invalid",
                "history journal failed verification; refusing recovery",
                errors=non_blob_errors,
            )
    try:
        events = hist.events()
    except ValueError as exc:
        return _blocked(
            EXIT_BLOCKED,
            "journal_invalid",
            f"cannot read journal: {exc}",
            errors=[{"code": "journal_invalid", "message": str(exc)}],
        )
    transactions = derive_transactions(events)
    rec = transactions.get(transaction_id)
    if rec is None:
        return _blocked(
            EXIT_INVALID,
            "unknown_transaction",
            f"unknown transaction id: {transaction_id}",
            errors=[{"code": "unknown_transaction", "message": f"transaction not found: {transaction_id}"}],
        )
    if rec.get("status") == "recovered":
        return _result(
            True,
            EXIT_OK,
            "already_recovered",
            f"transaction {transaction_id} was already recovered; no duplicate event appended",
            transaction_id=transaction_id,
            idempotent=True,
            recovered_already=True,
        )
    if not rec.get("incomplete"):
        return _blocked(
            EXIT_BLOCKED,
            "transaction_not_incomplete",
            f"transaction {transaction_id} is {rec.get('status')}; recovery only handles incomplete transactions",
            errors=[
                {
                    "code": "transaction_not_incomplete",
                    "message": f"refusing recovery of terminal transaction in status {rec.get('status')}",
                    "transaction_id": transaction_id,
                    "status": rec.get("status"),
                }
            ],
            transaction_id=transaction_id,
            transaction_status=rec.get("status"),
        )
    incomplete_ids = [tid for tid, r in transactions.items() if r.get("incomplete")]
    if len(incomplete_ids) > 1:
        return _blocked(
            EXIT_BLOCKED,
            "multiple_incomplete_transactions",
            "multiple incomplete transactions exist; refusing ambiguous recovery",
            errors=[
                {
                    "code": "multiple_incomplete_transactions",
                    "message": "multiple incomplete transactions present",
                    "incomplete_transactions": incomplete_ids,
                }
            ],
            transaction_id=transaction_id,
            incomplete_transactions=incomplete_ids,
        )

    events_tx = rec.get("events", [])
    prepared = next((ev for ev in events_tx if ev.get("event_type") == "prepared"), None)
    if prepared is None:
        return _blocked(
            EXIT_BLOCKED,
            "corrupt_transaction_events",
            f"transaction {transaction_id} lacks a prepared journal event",
            errors=[{"code": "corrupt_transaction_events", "message": "prepared event missing"}],
            transaction_id=transaction_id,
        )
    affected = sorted(p for p in (prepared.get("affected_paths") or []) if isinstance(p, str))
    before_map: dict[str, str | None] = {}
    after_map: dict[str, str | None] = {}
    for entry in prepared.get("before_blobs") or []:
        if isinstance(entry, dict) and isinstance(entry.get("path"), str):
            before_map[entry["path"]] = entry.get("sha256")
    for entry in prepared.get("after_blobs") or []:
        if isinstance(entry, dict) and isinstance(entry.get("path"), str):
            after_map[entry["path"]] = entry.get("sha256")
    for path in affected:
        if path not in before_map or path not in after_map:
            return _blocked(
                EXIT_BLOCKED,
                "corrupt_transaction_events",
                f"transaction {transaction_id} lacks blob metadata for {path}",
                errors=[{"code": "corrupt_transaction_events", "message": f"missing before/after blob entry for {path}"}],
                transaction_id=transaction_id,
            )

    # Lock adoption/acquire.
    existing_lock = _read_lock_info(cfg)
    adopted_lock = False
    lock_token = os.urandom(12).hex()
    if existing_lock is not None:
        if existing_lock.get("corrupt"):
            return _blocked(
                EXIT_BLOCKED,
                "invalid_lock",
                "state_dir/lock is corrupt; refusing recovery",
                errors=[{"code": "invalid_lock", "message": str(existing_lock.get("reason"))}],
                transaction_id=transaction_id,
                lock=existing_lock,
            )
        if existing_lock.get("transaction_id") != transaction_id:
            return _blocked(
                EXIT_BLOCKED,
                "lock_held",
                "state_dir/lock is held by another transaction",
                errors=[
                    {
                        "code": "lock_held",
                        "message": "lock belongs to another transaction",
                        "lock_transaction_id": existing_lock.get("transaction_id"),
                    }
                ],
                transaction_id=transaction_id,
                lock=existing_lock,
            )
        adopted_lock = True
    else:
        lock_meta = {
            "mode": "recovery",
            "transaction_id": transaction_id,
            "plan_digest": prepared.get("plan_digest"),
            "actor_label": actor,
        }
        ok, info = _acquire_lock(cfg, lock_meta, lock_token)
        if not ok:
            return _blocked(
                EXIT_BLOCKED,
                "lock_held",
                "could not acquire lock for recovery",
                errors=[{"code": "lock_held", "message": "lock acquisition failed", "lock": info}],
                transaction_id=transaction_id,
                lock=info,
            )

    def release_if_new() -> None:
        if not adopted_lock:
            _release_lock(cfg, tx_id=transaction_id, token=lock_token)

    # Preflight every affected path before mutating anything.
    preflight_errors: list[dict[str, Any]] = []
    actions: list[tuple[str, str, bytes | None]] = []
    restored_plan: list[str] = []
    removed_plan: list[str] = []
    already_before: list[str] = []
    missing_preimages: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    for path in affected:
        before_sha = before_map.get(path)
        after_sha = after_map.get(path)
        try:
            _validate_active_path(cfg, path)
            data = _read_active_file(cfg, path)
        except Exception as exc:  # noqa: BLE001
            preflight_errors.append({"code": "unreadable_path", "message": str(exc), "path": path})
            continue
        exists = data is not None
        current_sha = sha256_bytes(data) if data is not None else None
        matches_before = current_sha == before_sha and exists == (before_sha is not None)
        matches_after = current_sha == after_sha and exists == (after_sha is not None)
        if matches_before:
            already_before.append(path)
            continue
        if not matches_after:
            entry = {
                "code": "external_edit_conflict",
                "message": f"affected path {path} matches neither expected before nor after state",
                "path": path,
                "current_sha256": current_sha,
                "expected_before_sha256": before_sha,
                "expected_after_sha256": after_sha,
            }
            conflicts.append(entry)
            preflight_errors.append(entry)
            continue
        if before_sha is None:
            actions.append((path, "delete", None))
            removed_plan.append(path)
        else:
            if not hist.has_blob(before_sha):
                entry = {
                    "code": "missing_preimage",
                    "message": f"before blob {before_sha} is missing for {path}",
                    "path": path,
                    "sha256": before_sha,
                }
                missing_preimages.append(entry)
                preflight_errors.append(entry)
                continue
            try:
                blob = hist.get_blob(before_sha)
            except Exception as exc:  # noqa: BLE001
                entry = {"code": "blob_corrupt", "message": str(exc), "path": path, "sha256": before_sha}
                preflight_errors.append(entry)
                continue
            actions.append((path, "restore", blob))
            restored_plan.append(path)

    if preflight_errors:
        release_if_new()
        return _blocked(
            EXIT_BLOCKED,
            "recovery_conflict",
            "recovery refused: external edits or missing preimages would be overwritten",
            errors=preflight_errors,
            conflicts=conflicts,
            missing_preimages=missing_preimages,
            transaction_id=transaction_id,
            files=[
                {
                    "path": path,
                    "before_sha256": before_map.get(path),
                    "after_sha256": after_map.get(path),
                    "state": "already_before" if path in already_before else "conflict",
                }
                for path in affected
            ],
            recommendation="resolve conflicts or restore missing blobs, then retry recovery restore",
        )

    # Apply restorations.
    restored_paths: list[str] = []
    removed_paths: list[str] = []
    try:
        for path, action, blob in actions:
            if action == "delete":
                _delete_active_file(cfg, path)
                removed_paths.append(path)
            else:
                assert blob is not None
                _write_active_file(cfg, path, blob)
                restored_paths.append(path)
    except Exception as exc:  # noqa: BLE001
        release_if_new()
        return _blocked(
            EXIT_CHECK_FAILED,
            "restore_failed",
            f"recovery restoration failed partway: {exc}",
            errors=[{"code": "restore_failed", "message": str(exc)}],
            transaction_id=transaction_id,
            restored_paths=restored_paths,
            removed_paths=removed_paths,
            already_before=already_before,
            recovery_required=True,
        )

    # Rebuild canonical index.
    index_error: str | None = None
    try:
        _rebuild_index(cfg)
    except Exception as exc:  # noqa: BLE001
        index_error = str(exc)
    if index_error is not None:
        release_if_new()
        return _blocked(
            EXIT_CHECK_FAILED,
            "index_rebuild_failed",
            f"files restored but index rebuild failed: {index_error}",
            errors=[{"code": "index_rebuild_failed", "message": index_error}],
            transaction_id=transaction_id,
            restored_paths=restored_paths,
            removed_paths=removed_paths,
            already_before=already_before,
            recovery_required=True,
        )

    disc_after = discover(cfg)
    after_files_map = {m.relpath: {"path": m.relpath, "sha256": m.sha256, "bytes": m.bytes} for m in disc_after.migrations}
    after_manifest_ref = hist.write_manifest(list(after_files_map.values()))
    after_digest = disc_after.corpus_digest()
    if after_manifest_ref["corpus_digest"] != after_digest:
        after_manifest_ref = hist.write_manifest(_manifest_files_from_discovery(disc_after))
        after_digest = disc_after.corpus_digest()

    # Re-read the final journal state before appending recovered.
    before_manifest_ref = prepared.get("before_manifest")
    concurrent_edit_paths: list[dict[str, Any]] = []
    if isinstance(before_manifest_ref, dict) and isinstance(before_manifest_ref.get("sha256"), str):
        try:
            before_manifest_obj = hist.load_manifest(before_manifest_ref["sha256"])
            before_hash_map = {f["path"]: f["sha256"] for f in before_manifest_obj.get("files", [])}
            after_hash_map = {
                f["path"]: f["sha256"]
                for f in (after_manifest_ref.get("files") if isinstance(after_manifest_ref, dict) and "files" in after_manifest_ref else [])
            }
            if not after_hash_map:
                loaded_after = hist.load_manifest(after_manifest_ref["sha256"]) if isinstance(after_manifest_ref, dict) and isinstance(after_manifest_ref.get("sha256"), str) else {}
                after_hash_map = {f["path"]: f["sha256"] for f in loaded_after.get("files", [])}
            affected_set = set(affected)
            for p in sorted(set(before_hash_map) | set(after_hash_map)):
                if p in affected_set:
                    continue
                if before_hash_map.get(p) != after_hash_map.get(p):
                    concurrent_edit_paths.append(
                        {
                            "path": p,
                            "before_sha256": before_hash_map.get(p),
                            "after_sha256": after_hash_map.get(p),
                        }
                    )
        except Exception:  # noqa: BLE001 - verification will report missing/bad manifests
            concurrent_edit_paths = []
    event_kwargs: dict[str, Any] = {
        "transaction_id": transaction_id,
        "actor_label": actor,
        "reason": f"recovery restore of incomplete transaction {transaction_id}",
        "plan_digest": prepared.get("plan_digest"),
        "source_head": prepared.get("source_head"),
        "before_corpus_digest": prepared.get("before_corpus_digest"),
        "after_corpus_digest": after_digest,
        "affected_paths": affected,
        "before_blobs": prepared.get("before_blobs") or [],
        "after_blobs": prepared.get("after_blobs") or [],
        "original_migration_ids": prepared.get("original_migration_ids") or [],
        "new_migration_ids": prepared.get("new_migration_ids") or [],
        "order": prepared.get("order"),
        "candidate_ids": prepared.get("candidate_ids") or [],
        "verification_digest": prepared.get("verification_digest"),
        "approval": prepared.get("approval"),
        "rollback_of": prepared.get("rollback_of"),
        "before_manifest": before_manifest_ref,
        "after_manifest": after_manifest_ref,
        "before_manifest_sha256": before_manifest_ref.get("sha256") if isinstance(before_manifest_ref, dict) else None,
        "after_manifest_sha256": after_manifest_ref["sha256"],
        "concurrent_edit_paths": concurrent_edit_paths,
        "recovery": {
            "previous_status": rec.get("status"),
            "restored_paths": restored_paths,
            "removed_paths": removed_paths,
            "already_before": already_before,
            "lock_was_present": adopted_lock,
            "corpus_digest": after_digest,
            "corpus_matches_before": after_digest == prepared.get("before_corpus_digest"),
        },
    }
    recovered_event = hist.append_event("recovered", **event_kwargs)
    _remove_staging(cfg, transaction_id)
    _release_lock(cfg, tx_id=transaction_id, token=lock_token)
    return _result(
        True,
        EXIT_OK,
        "recovered",
        f"transaction {transaction_id} restored to exact preimages",
        transaction_id=transaction_id,
        recovered_event=recovered_event,
        recovered_event_seq=recovered_event.get("seq"),
        restored_paths=restored_paths,
        removed_paths=removed_paths,
        already_before=already_before,
        corpus_digest=after_digest,
        corpus_matches_before=after_digest == prepared.get("before_corpus_digest"),
        lock_was_present=adopted_lock,
    )
