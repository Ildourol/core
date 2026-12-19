"""Rollback planning and application built on the shared transaction engine.

``build_rollback_plan(transaction_id, cfg)`` returns the saved rollback plan
(on success, containing ``plan_id``/``plan_digest`` and ``plan_kind="rollback"``)
or a structured blocked result dict ``{"ok": False, "exit_code": 4|..., ...}``
on refusal.  ``apply_rollback(plan_id, approve_digest, cfg, ...)`` always
returns the shared transaction-engine structured result dict.

Rollback never executes SQL.  It restores exact pre-transaction bytes from the
content-addressed history blob store through a new linked transaction
(``rollback_of`` original transaction) whose terminal journal event is
``rolled_back``; the original transaction's journal history is preserved.
"""

from __future__ import annotations

import difflib
import re
from typing import Any

from . import SCHEMA_VERSION, TOOL_VERSION
from .config import Config
from .discovery import discover
from .history import History, derive_transactions
from .model import (
    EXIT_BLOCKED,
    EXIT_CHECK_FAILED,
    EXIT_INVALID,
    EXIT_OK,
    digest_object,
    schema_fingerprint,
)
from .util import (
    ScopeError,
    normalize_relpath,
    read_json,
    sha256_bytes,
    sha256_text,
    utc_now_iso,
    write_json_atomic,
)

_TX_ID_RE = re.compile(r"^tx_[A-Za-z0-9_]+$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_NATIVE_NAME = re.compile(r"^(.+)_(world|characters|logon|logs)\.sql$")
_DDL_KINDS = {
    "create_table",
    "alter_table",
    "drop_table",
    "truncate",
    "create_index",
    "drop_index",
    "ddl",
}


def _blocked(exit_code: int, code: str, message: str, **extra: Any) -> dict[str, Any]:
    errors = extra.pop("errors", None)
    if errors is None:
        errors = [{"code": code, "message": message}]
    out: dict[str, Any] = {
        "ok": False,
        "exit_code": int(exit_code),
        "status": "blocked",
        "blocked": True,
        "code": code,
        "message": message,
        "errors": errors,
    }
    out.setdefault("warnings", [])
    out.update(extra)
    return out


def _native_id_for_path(relpath: str) -> str | None:
    match = _NATIVE_NAME.match(relpath.rsplit("/", 1)[-1])
    return match.group(1) if match else None


def _load_tx_plan_artifact(cfg: Config, tx_id: str) -> dict[str, Any] | None:
    if not isinstance(tx_id, str) or not _TX_ID_RE.fullmatch(tx_id):
        return None
    path = cfg.history_dir / "transactions" / tx_id / "plan.json"
    if not path.is_file():
        return None
    try:
        obj = read_json(path)
        return obj if isinstance(obj, dict) else None
    except Exception:  # noqa: BLE001
        return None


def _extract_tables(plan: dict[str, Any] | None) -> set[str]:
    tables: set[str] = set()

    def add_value(value: Any) -> None:
        if isinstance(value, str) and value.strip():
            tables.add(value.strip().lower())
        elif isinstance(value, list):
            for item in value:
                add_value(item)
        elif isinstance(value, dict):
            for key in value:
                add_value(key)

    def walk(obj: Any) -> None:
        if isinstance(obj, dict):
            for key, value in obj.items():
                low = str(key).lower()
                if low in ("table", "target_table", "source_table", "table_name"):
                    add_value(value)
                elif low == "tables":
                    add_value(value)
                else:
                    walk(value)
        elif isinstance(obj, list):
            for item in obj:
                walk(item)

    if isinstance(plan, dict):
        walk(plan)
    return tables


def _plan_schema_changes(plan: dict[str, Any] | None) -> bool:
    if not isinstance(plan, dict):
        return False
    if plan.get("schema_changes"):
        return True
    if plan.get("ddl"):
        return True
    effects = plan.get("intended_effects")
    if isinstance(effects, list):
        for item in effects:
            if not isinstance(item, dict):
                continue
            for key in ("kind", "action", "type", "operation"):
                val = item.get(key)
                if isinstance(val, str) and val.lower() in _DDL_KINDS:
                    return True
            if item.get("ddl"):
                return True
            if item.get("schema_change") is True:
                return True
    return False


def _plan_independent(later_plan: dict[str, Any] | None, original_tx: str) -> bool:
    if not isinstance(later_plan, dict):
        return False
    dep = later_plan.get("dependency_analysis")
    if isinstance(dep, dict):
        if dep.get("independent") is True or dep.get("no_dependency") is True:
            return True
        indep_of = dep.get("independent_of")
        if isinstance(indep_of, list) and original_tx in indep_of:
            return True
        if dep.get("overlaps_earlier_transactions") is False and dep.get("checked") is True:
            return True
    top = later_plan.get("independent_of")
    if isinstance(top, list) and original_tx in top:
        return True
    if later_plan.get("independent_of_transactions"):
        val = later_plan.get("independent_of_transactions")
        if isinstance(val, list) and original_tx in val:
            return True
    return False


def _original_context(cfg: Config, tx_id: str, rec: dict[str, Any]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    errors: list[dict[str, Any]] = []
    events = rec.get("events", []) or []
    prepared = next((ev for ev in events if ev.get("event_type") == "prepared"), None)
    committed = next((ev for ev in events if ev.get("event_type") == "committed"), None)
    base = prepared or committed or (events[0] if events else None)
    if not isinstance(base, dict):
        return None, [{"code": "corrupt_transaction_events", "message": f"transaction {tx_id} has no usable events"}]
    affected = sorted(p for p in (base.get("affected_paths") or []) if isinstance(p, str))
    before_map: dict[str, str | None] = {}
    after_map: dict[str, str | None] = {}
    for source in (prepared, committed, base):
        if not isinstance(source, dict):
            continue
        for entry in source.get("before_blobs") or []:
            if isinstance(entry, dict) and isinstance(entry.get("path"), str) and entry["path"] not in before_map:
                before_map[entry["path"]] = entry.get("sha256")
        for entry in source.get("after_blobs") or []:
            if isinstance(entry, dict) and isinstance(entry.get("path"), str) and entry["path"] not in after_map:
                after_map[entry["path"]] = entry.get("sha256")
    for path in affected:
        if path not in before_map or path not in after_map:
            errors.append(
                {
                    "code": "corrupt_transaction_events",
                    "message": f"transaction {tx_id} lacks before/after blob metadata for {path}",
                    "path": path,
                }
            )
    if not affected and not errors:
        errors.append({"code": "corrupt_transaction_events", "message": f"transaction {tx_id} has no affected paths"})
    plan_artifact = _load_tx_plan_artifact(cfg, tx_id) or {}
    ctx = {
        "transaction_id": tx_id,
        "affected_paths": affected,
        "before_map": before_map,
        "after_map": after_map,
        "original_migration_ids": sorted(set(base.get("original_migration_ids") or [])),
        "new_migration_ids": sorted(set(base.get("new_migration_ids") or [])),
        "plan_digest": rec.get("plan_digest") or base.get("plan_digest"),
        "source_head": base.get("source_head"),
        "plan": plan_artifact,
        "events": events,
        "prepared": prepared,
        "committed": committed,
    }
    return (ctx if not errors else None), errors


def _collect_later_conflicts(
    original_tx: str,
    original_ctx: dict[str, Any],
    cfg: Config,
    hist: History,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    events = hist.events()
    transactions = derive_transactions(events)
    orig_rec = transactions.get(original_tx, {})
    orig_terminal_seq = orig_rec.get("terminal_seq")
    if not isinstance(orig_terminal_seq, int):
        committed = next((ev for ev in original_ctx.get("events", []) if ev.get("event_type") == "committed"), None)
        orig_terminal_seq = committed.get("seq") if isinstance(committed, dict) else 0

    orig_paths = set(original_ctx.get("affected_paths") or [])
    orig_ids = set(original_ctx.get("original_migration_ids") or [])
    orig_ids |= set(original_ctx.get("new_migration_ids") or [])
    orig_ids |= {nid for nid in (_native_id_for_path(p) for p in orig_paths) if nid}
    orig_plan = original_ctx.get("plan")
    orig_tables = _extract_tables(orig_plan)
    orig_schema = _plan_schema_changes(orig_plan)

    conflicts: list[dict[str, Any]] = []
    later_summaries: list[dict[str, Any]] = []
    for tid, rec in transactions.items():
        if tid == original_tx:
            continue
        terminal_ev = rec.get("terminal_event") or {}
        terminal_type = terminal_ev.get("event_type")
        terminal_seq = rec.get("terminal_seq")
        if terminal_type not in ("committed", "rolled_back"):
            continue
        if not isinstance(terminal_seq, int) or terminal_seq <= orig_terminal_seq:
            continue
        if rec.get("incomplete"):
            continue
        later_events = rec.get("events", []) or []
        prepared = next((ev for ev in later_events if ev.get("event_type") == "prepared"), None) or (later_events[0] if later_events else {})
        later_paths = set(prepared.get("affected_paths") or [])
        later_ids = set(prepared.get("original_migration_ids") or [])
        later_ids |= set(prepared.get("new_migration_ids") or [])
        later_ids |= {nid for nid in (_native_id_for_path(p) for p in later_paths) if nid}
        later_plan = _load_tx_plan_artifact(cfg, tid)
        later_tables = _extract_tables(later_plan) if later_plan else set()
        later_schema = _plan_schema_changes(later_plan) if later_plan else False
        independent = _plan_independent(later_plan, original_tx)

        tx_conflicts: list[dict[str, Any]] = []
        path_overlap = sorted(orig_paths & later_paths)
        if path_overlap:
            tx_conflicts.append(
                {
                    "kind": "path_overlap",
                    "later_transaction_id": tid,
                    "paths": path_overlap,
                    "message": f"later committed transaction {tid} overlaps affected paths: {', '.join(path_overlap)}",
                }
            )
        id_overlap = sorted(orig_ids & later_ids)
        if id_overlap:
            tx_conflicts.append(
                {
                    "kind": "migration_id_overlap",
                    "later_transaction_id": tid,
                    "migration_ids": id_overlap,
                    "message": f"later committed transaction {tid} overlaps migration IDs: {', '.join(id_overlap)}",
                }
            )
        table_overlap = sorted(orig_tables & later_tables)
        if table_overlap:
            tx_conflicts.append(
                {
                    "kind": "table_overlap",
                    "later_transaction_id": tid,
                    "tables": table_overlap,
                    "message": f"later committed transaction {tid} overlaps tables: {', '.join(table_overlap)}",
                }
            )
        if later_schema and not (independent and not path_overlap and not id_overlap and not table_overlap):
            tx_conflicts.append(
                {
                    "kind": "schema_change",
                    "later_transaction_id": tid,
                    "message": f"later committed transaction {tid} contains schema-changing effects without proven independence",
                }
            )
        if not independent:
            tx_conflicts.append(
                {
                    "kind": "dependency_unproven",
                    "later_transaction_id": tid,
                    "paths": sorted(later_paths),
                    "tables": sorted(later_tables),
                    "message": (
                        f"later committed transaction {tid} exists and has no conservative dependency-free proof; "
                        "refusing rollback underneath it"
                    ),
                }
            )
        elif orig_schema and not independent:
            tx_conflicts.append(
                {
                    "kind": "schema_dependency",
                    "later_transaction_id": tid,
                    "message": f"later transaction {tid} depends on schema changed by rolled-back transaction",
                }
            )
        conflicts.extend(tx_conflicts)
        later_summaries.append(
            {
                "transaction_id": tid,
                "terminal_type": terminal_type,
                "terminal_seq": terminal_seq,
                "affected_paths": sorted(later_paths),
                "migration_ids": sorted(later_ids),
                "tables": sorted(later_tables),
                "schema_changes": later_schema,
                "independent": independent,
                "conflicts": tx_conflicts,
            }
        )
    return conflicts, later_summaries


def _generate_patch(path: str, before_bytes: bytes | None, after_bytes: bytes | None) -> str:
    try:
        from . import editing  # lazy import

        builder = getattr(editing, "build_file_patch", None)
        if callable(builder):
            return builder(path, before_bytes, after_bytes)
    except Exception:  # noqa: BLE001
        pass
    before_text = before_bytes.decode("utf-8", errors="replace") if before_bytes is not None else ""
    after_text = after_bytes.decode("utf-8", errors="replace") if after_bytes is not None else ""
    fromfile = f"a/{path}" if before_bytes is not None else "/dev/null"
    tofile = f"b/{path}" if after_bytes is not None else "/dev/null"
    diff = difflib.unified_diff(
        before_text.splitlines(keepends=True),
        after_text.splitlines(keepends=True),
        fromfile=fromfile,
        tofile=tofile,
    )
    return "".join(diff)


def _save_plan(plan: dict[str, Any], cfg: Config) -> Any:
    try:
        from . import consolidation  # lazy import
    except ImportError:
        consolidation = None
    save = getattr(consolidation, "save_plan", None) if consolidation is not None else None
    if callable(save):
        return save(plan, cfg)
    path = cfg.state_dir / "plans" / f"{plan['plan_id']}.json"
    write_json_atomic(path, plan)
    return path


def build_rollback_plan(transaction_id: str, cfg: Config) -> dict[str, Any]:
    """Build and save a rollback plan for a committed transaction.

    Returns the saved plan dict on success or a blocked result dict
    (``ok=False, exit_code=4, conflicts=...)`` on refusal.
    """
    try:
        return _build_rollback_plan_impl(transaction_id, cfg)
    except Exception as exc:  # noqa: BLE001
        return _blocked(
            EXIT_CHECK_FAILED,
            "internal_error",
            f"unexpected rollback plan error: {exc}",
            errors=[{"code": "internal_error", "message": str(exc), "error_type": type(exc).__name__}],
        )


def _build_rollback_plan_impl(transaction_id: str, cfg: Config) -> dict[str, Any]:
    from . import transaction as txmod  # lazy cross-module import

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
                "history journal failed verification; refusing rollback planning",
                errors=non_blob_errors,
            )
    try:
        events = hist.events()
    except ValueError as exc:
        return _blocked(
            EXIT_BLOCKED,
            "journal_invalid",
            f"cannot read history journal: {exc}",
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
    if rec.get("status") == "rolled_back" or rec.get("rolled_back_by"):
        return _blocked(
            EXIT_BLOCKED,
            "already_rolled_back",
            f"transaction {transaction_id} has already been rolled back",
            errors=[
                {
                    "code": "already_rolled_back",
                    "message": "transaction already has a completed rollback",
                    "transaction_id": transaction_id,
                    "rolled_back_by": rec.get("rolled_back_by", []),
                }
            ],
            transaction_id=transaction_id,
            rolled_back_by=rec.get("rolled_back_by", []),
        )
    if rec.get("incomplete"):
        return _blocked(
            EXIT_BLOCKED,
            "transaction_incomplete",
            f"transaction {transaction_id} is incomplete ({rec.get('status')}); recover it instead of rolling back",
            errors=[
                {
                    "code": "transaction_incomplete",
                    "message": "incomplete transaction must be recovered, not rolled back",
                    "transaction_id": transaction_id,
                    "status": rec.get("status"),
                }
            ],
            transaction_id=transaction_id,
            recommendation=f"run recovery restore {transaction_id}",
        )
    if rec.get("status") != "committed":
        return _blocked(
            EXIT_BLOCKED,
            "transaction_not_committed",
            f"only committed transactions can be rolled back (status: {rec.get('status')})",
            errors=[
                {
                    "code": "transaction_not_committed",
                    "message": f"transaction status is {rec.get('status')}",
                    "transaction_id": transaction_id,
                }
            ],
            transaction_id=transaction_id,
        )

    ctx, ctx_errors = _original_context(cfg, transaction_id, rec)
    if ctx is None or ctx_errors:
        return _blocked(
            EXIT_BLOCKED,
            "corrupt_transaction_events",
            "transaction journal evidence is incomplete",
            errors=ctx_errors,
            transaction_id=transaction_id,
        )
    affected = ctx["affected_paths"]
    before_map = ctx["before_map"]
    after_map = ctx["after_map"]

    # Scope/path safety.
    path_errors: list[dict[str, Any]] = []
    for path in affected:
        try:
            txmod.validate_plan_active_path(cfg, path)
        except ScopeError as exc:
            path_errors.append({"code": "unsafe_path", "message": str(exc), "path": path})
    if path_errors:
        return _blocked(
            EXIT_BLOCKED,
            "unsafe_transaction_path",
            "transaction contains unsafe affected paths",
            errors=path_errors,
            transaction_id=transaction_id,
        )

    # Current files must still match the original transaction's after state.
    external_conflicts: list[dict[str, Any]] = []
    for path in affected:
        tx_after_sha = after_map.get(path)
        try:
            data = txmod._read_active_file(cfg, path)
            current_sha = sha256_bytes(data) if data is not None else None
            exists = data is not None
        except Exception as exc:  # noqa: BLE001
            external_conflicts.append(
                {
                    "code": "external_edit_conflict",
                    "kind": "external_edit",
                    "path": path,
                    "message": f"cannot read affected path {path}: {exc}",
                }
            )
            continue
        matches_after = current_sha == tx_after_sha and exists == (tx_after_sha is not None)
        if not matches_after:
            external_conflicts.append(
                {
                    "code": "external_edit_conflict",
                    "kind": "external_edit",
                    "path": path,
                    "message": f"affected path {path} changed since transaction {transaction_id}",
                    "expected_tx_after_sha256": tx_after_sha,
                    "current_sha256": current_sha,
                }
            )
    if external_conflicts:
        return _blocked(
            EXIT_BLOCKED,
            "external_edit_conflict",
            "affected files changed since the transaction; refusing rollback overwrite",
            errors=external_conflicts,
            conflicts=external_conflicts,
            transaction_id=transaction_id,
            recommendation="preserve external edits; use a forward repair plan instead of overwriting",
        )

    # Missing blobs (preimages/current bytes) are reported honestly.
    missing_errors: list[dict[str, Any]] = []
    for path in affected:
        tx_before = before_map.get(path)
        tx_after = after_map.get(path)
        for phase_label, sha in (("tx_before", tx_before), ("tx_after", tx_after)):
            if sha is None:
                continue
            if not hist.has_blob(sha):
                missing_errors.append(
                    {
                        "code": "missing_preimage" if phase_label == "tx_before" else "missing_blob",
                        "message": (
                            f"original preimage blob {sha} is missing for {path}; cannot restore exact bytes"
                            if phase_label == "tx_before"
                            else f"transaction after blob {sha} is missing for {path}"
                        ),
                        "path": path,
                        "sha256": sha,
                        "phase": phase_label,
                    }
                )
                continue
            try:
                hist.get_blob(sha)
            except Exception as exc:  # noqa: BLE001
                missing_errors.append(
                    {
                        "code": "missing_preimage" if phase_label == "tx_before" else "corrupt_blob",
                        "message": f"blob {sha} for {path} is corrupt: {exc}",
                        "path": path,
                        "sha256": sha,
                        "phase": phase_label,
                    }
                )
    if missing_errors:
        code = "missing_preimages" if any(e.get("code") == "missing_preimage" for e in missing_errors) else "corrupt_blobs"
        return _blocked(
            EXIT_BLOCKED,
            code,
            "required transaction/preimage blobs are missing or corrupt in the history store",
            errors=missing_errors,
            missing_preimages=[e for e in missing_errors if e.get("phase") == "tx_before"],
            transaction_id=transaction_id,
        )

    later_conflicts, later_summaries = _collect_later_conflicts(transaction_id, ctx, cfg, hist)
    if later_conflicts:
        return _blocked(
            EXIT_BLOCKED,
            "later_transaction_conflict",
            "cannot rollback an older transaction underneath later committed transactions",
            errors=later_conflicts,
            conflicts=later_conflicts,
            later_transactions=later_summaries,
            transaction_id=transaction_id,
            recommendation=(
                "Rollback later committed transactions first in LIFO order, or apply a forward repair plan; "
                "do not rollback an older transaction underneath dependent/later commits."
            ),
        )

    # Build exact rollback file list and patches.
    files: list[dict[str, Any]] = []
    eligibility_pairs: list[dict[str, str]] = []
    for path in affected:
        tx_before = before_map.get(path)
        tx_after = after_map.get(path)
        rb_before = tx_after
        rb_after = tx_before
        if rb_before is None:
            action = "create"
        elif rb_after is None:
            action = "delete"
        else:
            action = "modify"
        before_bytes = hist.get_blob(tx_after) if tx_after is not None else None
        after_bytes = hist.get_blob(tx_before) if tx_before is not None else None
        if action == "create":
            assert after_bytes is not None
        elif action == "delete":
            assert before_bytes is not None
        else:
            assert before_bytes is not None and after_bytes is not None
        patch = _generate_patch(path, before_bytes, after_bytes)
        files.append(
            {
                "path": path,
                "action": action,
                "before_sha256": rb_before,
                "after_sha256": rb_after,
                "patch": patch,
                "edits": [],
            }
        )
        eligibility_sha = tx_before if tx_before is not None else tx_after
        if isinstance(eligibility_sha, str) and _HEX64.fullmatch(eligibility_sha):
            eligibility_pairs.append({"path": path, "sha256": eligibility_sha})

    disc = discover(cfg)
    active_corpus_digest = disc.corpus_digest()
    try:
        from . import ordering

        runner_fingerprint = ordering.order_fingerprint(disc)
    except Exception:  # noqa: BLE001
        runner_fingerprint = sha256_text(
            "".join(
                f"{m.relpath}\0{m.sha256}\0{m.order_index}\n"
                for m in sorted(disc.migrations, key=lambda x: (x.stream, x.order_index))
            )
        )

    seed = {
        "rollback_of": transaction_id,
        "files": [
            {
                "path": f["path"],
                "action": f["action"],
                "before_sha256": f["before_sha256"],
                "after_sha256": f["after_sha256"],
            }
            for f in files
        ],
        "active_corpus_digest": active_corpus_digest,
        "config_fingerprint": cfg.config_fingerprint,
        "source_plan_digest": ctx.get("plan_digest"),
    }
    hash8 = digest_object(seed)[:8]
    tx_slug = re.sub(r"[^a-z0-9_]", "_", transaction_id.lower())
    plan_id = f"plan_rollback_{tx_slug}_{hash8}"

    plan: dict[str, Any] = {
        "plan_id": plan_id,
        "plan_kind": "rollback",
        "schema_version": SCHEMA_VERSION,
        "tool_version": TOOL_VERSION,
        "created_at": utc_now_iso(),
        "target_head": (
            ctx["plan"].get("target_head")
            if isinstance(ctx.get("plan"), dict) and isinstance(ctx["plan"].get("target_head"), str)
            else (ctx.get("source_head") or "unknown")
        ),
        "active_corpus_digest": active_corpus_digest,
        "config_fingerprint": cfg.config_fingerprint,
        "schema_fingerprint": schema_fingerprint(),
        "runner_fingerprint": runner_fingerprint,
        "candidate_ids": [],
        "strategy": "rollback",
        "target": None,
        "files": files,
        "affected_paths": affected,
        "before_hashes": {f["path"]: f["before_sha256"] for f in files},
        "after_hashes": {f["path"]: f["after_sha256"] for f in files},
        "intended_effects": [
            {
                "kind": "rollback",
                "transaction_id": transaction_id,
                "path": f["path"],
                "action": f["action"],
            }
            for f in files
        ],
        "expected_differences": [],
        "eligibility_evidence": {},
        "dependency_analysis": {
            "later_transactions": later_summaries,
            "conflicts": [],
            "checked": True,
            "independent": True,
        },
        "verification_requirements": ["fresh-bound-verification", "mariadb-disposable-verification"],
        "verification_required": True,
        "rollback_feasibility": {
            "feasible": True,
            "rollback_of": transaction_id,
            "lifo": True,
            "later_transactions": later_summaries,
        },
        "owner_reason": f"Rollback of transaction {transaction_id} to its exact pre-transaction bytes",
        "approval_scope": "single-plan-bound",
        "created_by": "rollback-plan",
        "rollback_of": transaction_id,
        "rollback_source_plan_digest": ctx.get("plan_digest"),
        "rollback_source_head": ctx.get("source_head"),
        "eligibility_paths": eligibility_pairs,
    }

    # Fresh eligibility (deployment/attestation evidence) before saving the plan.
    try:
        eligibility_result = txmod._assess_eligibility(plan, cfg)
    except Exception as exc:  # noqa: BLE001
        eligibility_result = {
            "eligible": False,
            "reasons": [{"code": "eligibility_error", "message": str(exc)}],
            "files": [],
        }
    if not isinstance(eligibility_result, dict) or eligibility_result.get("eligible") is not True:
        reasons = eligibility_result.get("reasons", []) if isinstance(eligibility_result, dict) else []
        return _blocked(
            EXIT_BLOCKED,
            "eligibility_blocked",
            "fresh eligibility/deployment evidence blocks rollback (migration may be applied/distributed or unattested)",
            errors=[
                {
                    "code": "eligibility_blocked",
                    "message": "rollback eligibility recheck failed",
                    "reasons": reasons,
                    "files": eligibility_result.get("files", []) if isinstance(eligibility_result, dict) else [],
                }
            ],
            transaction_id=transaction_id,
            eligibility=eligibility_result,
        )
    plan["eligibility_evidence"] = eligibility_result

    plan_without_digest = {k: v for k, v in plan.items() if k != "plan_digest"}
    plan["plan_digest"] = digest_object(plan_without_digest)

    structure_errors = txmod.validate_plan_structure(plan, cfg, ("rollback",))
    if structure_errors:
        return _blocked(
            EXIT_CHECK_FAILED,
            "rollback_plan_invalid",
            "generated rollback plan failed internal validation",
            errors=structure_errors,
            transaction_id=transaction_id,
        )
    _save_plan(plan, cfg)
    return plan


def _rollback_apply_preflight(plan: dict[str, Any], cfg: Config, hist: History) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    original_tx = plan.get("rollback_of")
    if not isinstance(original_tx, str) or not _TX_ID_RE.fullmatch(original_tx):
        return [{"code": "missing_rollback_of", "message": "rollback plan lacks a valid rollback_of transaction id"}]
    verify = hist.verify()
    if not verify.get("ok"):
        return [{"code": "journal_invalid", "message": "history journal failed verification"}]
    try:
        events = hist.events()
    except ValueError as exc:
        return [{"code": "journal_invalid", "message": str(exc)}]
    transactions = derive_transactions(events)
    rec = transactions.get(original_tx)
    if rec is None:
        return [{"code": "unknown_transaction", "message": f"rollback_of references unknown transaction {original_tx}"}]
    if rec.get("status") == "rolled_back" or rec.get("rolled_back_by"):
        return [
            {
                "code": "already_rolled_back",
                "message": f"transaction {original_tx} has already been rolled back",
                "rolled_back_by": rec.get("rolled_back_by", []),
            }
        ]
    if rec.get("incomplete"):
        return [
            {
                "code": "transaction_incomplete",
                "message": f"original transaction {original_tx} is incomplete; recover it instead",
                "status": rec.get("status"),
            }
        ]
    if rec.get("status") != "committed":
        return [
            {
                "code": "transaction_not_committed",
                "message": f"original transaction status changed to {rec.get('status')}",
            }
        ]
    ctx, ctx_errors = _original_context(cfg, original_tx, rec)
    if ctx is None or ctx_errors:
        return ctx_errors
    # The saved rollback plan must still describe this exact original transaction.
    expected_before = {p: ctx["after_map"].get(p) for p in ctx["affected_paths"]}
    expected_after = {p: ctx["before_map"].get(p) for p in ctx["affected_paths"]}
    if (
        sorted(plan.get("affected_paths") or []) != sorted(ctx["affected_paths"])
        or plan.get("before_hashes") != expected_before
        or plan.get("after_hashes") != expected_after
    ):
        errors.append(
            {
                "code": "rollback_plan_mismatch",
                "message": "rollback plan hashes no longer match the original transaction's before/after blobs",
            }
        )
    if plan.get("rollback_source_plan_digest") not in (None, ctx.get("plan_digest")):
        errors.append(
            {
                "code": "rollback_source_mismatch",
                "message": "rollback plan source plan digest does not match original transaction journal",
            }
        )
    later_conflicts, _ = _collect_later_conflicts(original_tx, ctx, cfg, hist)
    errors.extend(later_conflicts)
    return errors


def apply_rollback(
    plan_id: str,
    approve_digest: str,
    cfg: Config,
    *,
    actor_label: str = "owner",
    reason: str | None = None,
) -> dict[str, Any]:
    """Apply an approved, freshly verified rollback plan as a linked transaction."""
    try:
        from . import transaction as txmod  # lazy cross-module import

        result = txmod.execute_rollback(
            plan_id,
            approve_digest,
            cfg,
            actor_label=actor_label,
            reason=reason,
            extra_preflight=_rollback_apply_preflight,
        )
        if isinstance(result, dict) and result.get("ok") and result.get("status") == "rolled_back":
            result["rolled_back_original_transaction"] = result.get("rollback_of")
        return result
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        return _blocked(
            EXIT_CHECK_FAILED,
            "internal_error",
            f"unexpected apply_rollback error: {exc}",
            errors=[{"code": "internal_error", "message": str(exc), "error_type": type(exc).__name__}],
        )
