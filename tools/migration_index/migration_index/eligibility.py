"""Fail-closed deployment eligibility assessment for active migrations.

Every migration in the active migration root is protected by default.  A file
may become eligible for owner-authorized consolidation/edit planning only when
the eligibility manifest (``tools/migration_index/eligibility.json``) contains
an explicit, fresh owner attestation for that exact active path and SHA-256,
marks it ``unreleased-confirmed``, uses a supported deployment scope, and
proves upgrade compatibility (the consolidated body does not rely on the
original placement and contains no supported starting point's ledger id).

There is deliberately no force/override/bypass flag or environment variable.
Missing manifests or entries, malformed manifests, hash mismatches, expired
assessments and unproven upgrade compatibility all fail closed (blocked).

This module is read-only and standard-library only.  It never reads migration
SQL files and never touches excluded directories such as ``old_migrations``.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, timezone
import json
import re
from typing import Any

from . import SCHEMA_VERSION
from .config import Config
from .util import ScopeError, normalize_relpath, validate_active_relpath

ELIGIBILITY_SCHEMA_VERSION = SCHEMA_VERSION

ALLOWED_DATABASES = ("world", "characters", "logon", "logs")
ALLOWED_STATUSES = ("unreleased-confirmed", "applied", "distributed", "unknown")
BLOCKING_STATUSES = ("applied", "distributed", "unknown")

#: Deployment scopes the maintainer has declared supported for this repository.
#: The maintained realm is a private solo-play GM realm; any other scope is
#: rejected unless a future reviewed change expands this allowlist.
SUPPORTED_DEPLOYMENT_SCOPES = frozenset({"solo-gm-realm"})

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_NATIVE_FILENAME_RE = re.compile(r"^(.+)_(world|characters|logon|logs)\.sql$")

_UNPROVEN_PLACEMENT_RE = re.compile(
    r"\b(?:unknown|unproven|unchecked|unverified|pending|todo|tbd|suspected|"
    r"possible|possibly|maybe|probably|not\s+(?:checked|proven|verified|confirmed|"
    r"assessed)|no\s+evidence)\b",
    re.IGNORECASE,
)
_NO_SUPPORTED_DEP_RE = re.compile(
    r"^no supported (?:starting point|starting points|start|starts)\b.*"
    r"\bdepend(?:s|ed|ence|encies)?\b",
    re.IGNORECASE,
)
_NONE_EXACT_RE = re.compile(r"^none(?:\s*[:;\-\u2014].*)?$", re.IGNORECASE)


class EligibilityError(ValueError):
    """Raised when the eligibility manifest cannot be loaded safely."""


def default_manifest() -> dict[str, Any]:
    """Fresh fail-closed default manifest (empty = every migration blocked)."""
    return {"schema_version": ELIGIBILITY_SCHEMA_VERSION, "migrations": {}}


def placement_dependencies_proven(value: object) -> bool:
    """Return True only for an affirmative no-dependency placement proof.

    Accepted forms (case-insensitive, surrounding whitespace ignored):
    - ``none`` (optionally followed by ``:``/``;``/``-``/em dash and rationale);
    - text starting with ``no supported starting point(s)``/``start(s)`` and
      containing a dependency word, e.g. the canonical phrase
      ``no supported starting point depends on original placement``;
    - text starting with ``proven:`` that also states ``no``/``none``/
      ``independent``/``independence``.

    Any unproven/unknown/pending/negated marker anywhere rejects the proof.
    """
    if not isinstance(value, str):
        return False
    text = " ".join(value.strip().lower().split())
    if not text:
        return False
    if _UNPROVEN_PLACEMENT_RE.search(text):
        return False
    if _NONE_EXACT_RE.match(text):
        return True
    if _NO_SUPPORTED_DEP_RE.match(text):
        return True
    if text.startswith("proven:") or text.startswith("proven -") or text.startswith("proven \u2014"):
        if re.search(r"\b(?:no|none|independent|independence)\b", text):
            return True
    return False


def _parse_date(value: object) -> date | None:
    if not isinstance(value, str) or not _DATE_RE.match(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _parse_assessed_at(value: object) -> date | None:
    """Accept strict ``YYYY-MM-DD`` or timezone-aware ISO-8601 timestamp."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if _DATE_RE.match(text):
        return _parse_date(text)
    try:
        normalized = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc).date()


def _today_date(today: str | None) -> date:
    if today is None:
        return datetime.now(timezone.utc).date()
    parsed = _parse_date(today)
    if parsed is None:
        raise ValueError(f"today must be an ISO date YYYY-MM-DD, got {today!r}")
    return parsed


def _nonempty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    duplicates: list[str] = []
    for key, value in pairs:
        if key in obj:
            duplicates.append(key)
        obj[key] = value
    if duplicates:
        unique = sorted(set(duplicates))
        raise EligibilityError(
            "eligibility manifest contains duplicate JSON key(s): " + ", ".join(repr(k) for k in unique)
        )
    return obj


def _reject_constants(token: str) -> Any:
    raise EligibilityError(f"eligibility manifest contains non-JSON numeric constant: {token}")


def load_eligibility(cfg: Config) -> dict[str, Any]:
    """Load and minimally parse the eligibility manifest.

    - Missing manifest file => fail-closed empty manifest
      ``{"schema_version": 1, "migrations": {}}`` (no crash).
    - Unreadable, non-UTF-8, malformed JSON, duplicate JSON keys, non-object
      root or symlink manifest => raise :class:`EligibilityError`.  Assessment
      helpers catch that error and block every file; callers must not treat a
      load failure as an empty-but-valid authorization to deploy.
    """
    path = cfg.eligibility_path
    if path.is_symlink():
        raise EligibilityError(f"eligibility manifest is a symlink: {cfg.eligibility_rel}")
    try:
        raw_bytes = path.read_bytes()
    except FileNotFoundError:
        return default_manifest()
    except OSError as exc:
        raise EligibilityError(f"cannot read eligibility manifest {cfg.eligibility_rel}: {exc}") from exc
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise EligibilityError(f"eligibility manifest is not valid UTF-8: {exc}") from exc
    try:
        data = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_constants,
        )
    except EligibilityError:
        raise
    except json.JSONDecodeError as exc:
        raise EligibilityError(f"malformed eligibility JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise EligibilityError("eligibility manifest root must be a JSON object")
    return data


def _check_owner_attestation(att: Any, where: str, errors: list[str]) -> None:
    if not isinstance(att, dict):
        errors.append(f"{where}: owner_attestation must be an object")
        return
    if not _nonempty_str(att.get("actor")):
        errors.append(f"{where}: owner_attestation.actor must be a non-empty string")
    if not _nonempty_str(att.get("date")):
        errors.append(f"{where}: owner_attestation.date must be a non-empty string")
    elif _parse_date(att.get("date")) is None:
        errors.append(f"{where}: owner_attestation.date must be an ISO date YYYY-MM-DD")
    if not _nonempty_str(att.get("statement")):
        errors.append(f"{where}: owner_attestation.statement must be a non-empty string")


def _check_upgrade_compatibility(uc: Any, where: str, errors: list[str]) -> None:
    if not isinstance(uc, dict):
        errors.append(f"{where}: upgrade_compatibility must be an object")
        return
    if not isinstance(uc.get("checked"), bool):
        errors.append(f"{where}: upgrade_compatibility.checked must be a boolean")
    starting_points = uc.get("starting_points")
    if not isinstance(starting_points, list) or not all(_nonempty_str(item) for item in starting_points):
        errors.append(
            f"{where}: upgrade_compatibility.starting_points must be a list of non-empty strings"
        )
    if not isinstance(uc.get("contains_id"), bool):
        errors.append(f"{where}: upgrade_compatibility.contains_id must be a boolean")
    if not isinstance(uc.get("placement_dependencies"), str):
        errors.append(f"{where}: upgrade_compatibility.placement_dependencies must be a string")


def validate_eligibility(data: dict, cfg: Config) -> list[str]:
    """Validate manifest schema, path safety and filename identity consistency.

    Returns a deterministic list of human-readable error strings (empty when
    valid).  Duplicate exact JSON keys cannot survive parsing and are rejected
    by :func:`load_eligibility`; this validator additionally rejects
    non-canonical paths, excluded/traversal/nested/merge paths, case-insensitive
    path collisions, filename/native_id/database mismatches, invalid SHA-256
    formats, invalid statuses/scopes and malformed attestation/date fields.
    """
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["manifest: root must be a JSON object"]
    schema_version = data.get("schema_version")
    if type(schema_version) is not int or schema_version != ELIGIBILITY_SCHEMA_VERSION:
        errors.append(
            f"manifest: schema_version must be integer {ELIGIBILITY_SCHEMA_VERSION}"
        )
    migrations = data.get("migrations")
    if not isinstance(migrations, dict):
        errors.append("manifest: migrations must be an object")
        return errors

    string_keys = [key for key in migrations.keys() if isinstance(key, str)]
    if len(string_keys) != len(migrations):
        errors.append("manifest: all migration keys must be strings")
    ordered_keys = sorted(string_keys)

    # Duplicate/case/normalized collisions (Windows case-insensitive filesystems).
    seen_lower: dict[str, str] = {}
    seen_norm_lower: dict[str, str] = {}
    for key in ordered_keys:
        lower = key.lower()
        if lower in seen_lower:
            errors.append(
                f"{key!r}: path collides case-insensitively with {seen_lower[lower]!r}"
            )
        else:
            seen_lower[lower] = key
        normalized_lower = normalize_relpath(key).lower()
        if normalized_lower in seen_norm_lower:
            errors.append(
                f"{key!r}: path collides after normalization with {seen_norm_lower[normalized_lower]!r}"
            )
        else:
            seen_norm_lower[normalized_lower] = key

    for key in ordered_keys:
        where = key
        try:
            canonical = validate_active_relpath(key, cfg.migrations_rel)
        except ScopeError as exc:
            errors.append(f"{where!r}: invalid active migration path: {exc}")
            canonical = None
        if canonical is not None and canonical != key:
            errors.append(
                f"{where!r}: path is not canonical (must be {canonical!r})"
            )

        basename = key.replace("\\", "/").rsplit("/", 1)[-1]
        filename_match = _NATIVE_FILENAME_RE.match(basename)
        file_native_id = filename_match.group(1) if filename_match else None
        file_database = filename_match.group(2) if filename_match else None
        if filename_match is None:
            errors.append(
                f"{where!r}: filename does not match <native_id>_<world|characters|logon|logs>.sql"
            )

        entry = migrations[key]
        if not isinstance(entry, dict):
            errors.append(f"{where}: entry must be an object")
            continue

        native_id = entry.get("native_id")
        if not _nonempty_str(native_id):
            errors.append(f"{where}: native_id must be a non-empty string")
        elif file_native_id is not None and native_id != file_native_id:
            errors.append(
                f"{where}: native_id {native_id!r} does not match filename id {file_native_id!r}"
            )

        database = entry.get("database")
        if database not in ALLOWED_DATABASES:
            errors.append(
                f"{where}: database must be one of {', '.join(ALLOWED_DATABASES)}"
            )
        elif file_database is not None and database != file_database:
            errors.append(
                f"{where}: database {database!r} does not match filename stream {file_database!r}"
            )

        sha256 = entry.get("sha256")
        if not isinstance(sha256, str) or not _HEX64_RE.match(sha256):
            errors.append(f"{where}: sha256 must be 64 lowercase hexadecimal characters")

        status = entry.get("status")
        if status not in ALLOWED_STATUSES:
            errors.append(
                f"{where}: status must be one of {', '.join(ALLOWED_STATUSES)}"
            )

        if not _nonempty_str(entry.get("evidence")):
            errors.append(f"{where}: evidence must be a non-empty string")

        _check_owner_attestation(entry.get("owner_attestation"), where, errors)

        scope = entry.get("supported_deployment_scope")
        if not _nonempty_str(scope):
            errors.append(f"{where}: supported_deployment_scope must be a non-empty string")
        elif scope not in SUPPORTED_DEPLOYMENT_SCOPES:
            errors.append(
                f"{where}: unsupported supported_deployment_scope {scope!r} "
                f"(supported: {', '.join(sorted(SUPPORTED_DEPLOYMENT_SCOPES))})"
            )

        _check_upgrade_compatibility(entry.get("upgrade_compatibility"), where, errors)

        assessed_at = entry.get("assessed_at")
        if not _nonempty_str(assessed_at):
            errors.append(f"{where}: assessed_at must be a non-empty ISO date/timestamp string")
        elif _parse_assessed_at(assessed_at) is None:
            errors.append(
                f"{where}: assessed_at must be YYYY-MM-DD or timezone-aware ISO-8601 timestamp"
            )

        if "expires" in entry and entry.get("expires") is not None:
            expires = entry.get("expires")
            if not _nonempty_str(expires) or _parse_date(expires) is None:
                errors.append(f"{where}: expires must be null or an ISO date YYYY-MM-DD")

    return errors


def _blocked_result(
    *,
    reasons: list[str],
    evidence: dict[str, Any],
    attested_sha256: Any,
) -> dict[str, Any]:
    clean_reasons: list[str] = []
    for reason in reasons:
        if reason not in clean_reasons:
            clean_reasons.append(reason)
    if not clean_reasons:
        clean_reasons = ["blocked"]
    return {
        "eligible": False,
        "status": clean_reasons[0],
        "reasons": clean_reasons,
        "evidence": evidence,
        "attested_sha256": attested_sha256,
    }


def _assess(
    relpath: str,
    sha256: str,
    cfg: Config,
    data: dict[str, Any] | None,
    *,
    today_date: date,
    manifest_error: str | None = None,
) -> dict[str, Any]:
    today_str = today_date.isoformat()
    reasons: list[str] = []

    if not isinstance(relpath, str):
        relpath = str(relpath)
    requested_sha = sha256 if isinstance(sha256, str) else None

    canonical_path: str | None = None
    path_error: str | None = None
    try:
        canonical_path = validate_active_relpath(relpath, cfg.migrations_rel)
    except ScopeError as exc:
        path_error = str(exc)
        reasons.append("invalid_path")

    sha_valid = isinstance(sha256, str) and bool(_HEX64_RE.match(sha256))
    if not sha_valid:
        reasons.append("invalid_sha256")

    evidence: dict[str, Any] = {
        "path": canonical_path if canonical_path is not None else relpath,
        "requested_path": relpath,
        "requested_sha256": requested_sha,
        "attested_sha256": None,
        "native_id": None,
        "database": None,
        "manifest_status": None,
        "supported_deployment_scope": None,
        "owner_attestation": None,
        "attestation_evidence": None,
        "upgrade_compatibility": None,
        "assessed_at": None,
        "expires": None,
        "today": today_str,
        "manifest_validation_errors": [],
    }
    if path_error:
        evidence["path_error"] = path_error

    if manifest_error is not None:
        evidence["load_error"] = manifest_error
        reasons.append("eligibility_manifest_invalid")
        return _blocked_result(reasons=reasons, evidence=evidence, attested_sha256=None)

    if not isinstance(data, dict):
        evidence["load_error"] = "eligibility data is not an object"
        reasons.append("eligibility_manifest_invalid")
        reasons.append("manifest_invalid")
        return _blocked_result(reasons=reasons, evidence=evidence, attested_sha256=None)

    validation_errors = validate_eligibility(data, cfg)
    evidence["manifest_validation_errors"] = list(validation_errors)

    attested_sha: Any = None
    migrations = data.get("migrations")
    if path_error is None:
        if not isinstance(migrations, dict):
            # validation_errors already reports the malformed manifest.
            reasons.append("missing_manifest_entry")
        elif canonical_path not in migrations:
            reasons.append("missing_manifest_entry")
        else:
            entry = migrations[canonical_path]
            if not isinstance(entry, dict):
                reasons.append("invalid_manifest_entry")
            else:
                attested_raw = entry.get("sha256")
                attested_sha = attested_raw if isinstance(attested_raw, str) else None
                evidence["attested_sha256"] = attested_sha
                evidence["native_id"] = entry.get("native_id")
                evidence["database"] = entry.get("database")
                evidence["manifest_status"] = entry.get("status")
                evidence["supported_deployment_scope"] = entry.get(
                    "supported_deployment_scope"
                )
                evidence["owner_attestation"] = deepcopy(entry.get("owner_attestation"))
                evidence["attestation_evidence"] = entry.get("evidence")
                evidence["upgrade_compatibility"] = deepcopy(
                    entry.get("upgrade_compatibility")
                )
                evidence["assessed_at"] = entry.get("assessed_at")
                evidence["expires"] = entry.get("expires")

                # Exact SHA-256 binding.
                if not isinstance(attested_raw, str) or not _HEX64_RE.match(attested_raw):
                    reasons.append("invalid_attested_sha256")
                elif sha_valid and attested_raw != sha256:
                    reasons.append("sha256_mismatch")
                elif not sha_valid and attested_raw != sha256:
                    # Already blocked by invalid_sha256; no redundant mismatch.
                    pass

                # Release status: only unreleased-confirmed can be eligible.
                status = entry.get("status")
                if not isinstance(status, str) or not status.strip():
                    reasons.append("status_missing")
                elif status in BLOCKING_STATUSES:
                    reasons.append(f"status_{status}")
                elif status != "unreleased-confirmed":
                    reasons.append("invalid_status")

                # Explicit evidence.
                if not _nonempty_str(entry.get("evidence")):
                    reasons.append("evidence_missing")

                # Owner attestation actor/date/statement.
                att = entry.get("owner_attestation")
                if not isinstance(att, dict):
                    reasons.append("owner_attestation_missing")
                else:
                    if not _nonempty_str(att.get("actor")):
                        reasons.append("owner_attestation_actor_missing")
                    att_date_raw = att.get("date")
                    if not _nonempty_str(att_date_raw):
                        reasons.append("owner_attestation_date_missing")
                    else:
                        att_date = _parse_date(att_date_raw)
                        if att_date is None:
                            reasons.append("owner_attestation_date_invalid")
                        elif att_date > today_date:
                            reasons.append("owner_attestation_date_in_future")
                    if not _nonempty_str(att.get("statement")):
                        reasons.append("owner_attestation_statement_missing")

                # Supported deployment scope.
                scope = entry.get("supported_deployment_scope")
                if not _nonempty_str(scope):
                    reasons.append("deployment_scope_missing")
                elif scope not in SUPPORTED_DEPLOYMENT_SCOPES:
                    reasons.append("deployment_scope_unsupported")

                # Upgrade compatibility proof.
                uc = entry.get("upgrade_compatibility")
                if not isinstance(uc, dict):
                    reasons.append("upgrade_compatibility_missing")
                else:
                    if uc.get("checked") is not True:
                        reasons.append("upgrade_compatibility_not_checked")
                    contains = uc.get("contains_id")
                    if contains is not False:
                        if contains is True:
                            reasons.append("upgrade_compatibility_contains_id")
                        else:
                            reasons.append("upgrade_compatibility_contains_id_invalid")
                    starting_points = uc.get("starting_points")
                    if not isinstance(starting_points, list) or not all(
                        _nonempty_str(item) for item in starting_points
                    ):
                        reasons.append("upgrade_compatibility_starting_points_invalid")
                    if not placement_dependencies_proven(uc.get("placement_dependencies")):
                        reasons.append("placement_dependencies_unproven")

                # Assessment freshness.
                assessed_raw = entry.get("assessed_at")
                if not _nonempty_str(assessed_raw):
                    reasons.append("assessed_at_invalid")
                else:
                    assessed_date = _parse_assessed_at(assessed_raw)
                    if assessed_date is None:
                        reasons.append("assessed_at_invalid")
                    elif assessed_date > today_date:
                        reasons.append("assessed_at_in_future")

                if "expires" in entry and entry.get("expires") is not None:
                    expires_raw = entry.get("expires")
                    if not _nonempty_str(expires_raw):
                        reasons.append("expires_invalid")
                    else:
                        expires_date = _parse_date(expires_raw)
                        if expires_date is None:
                            reasons.append("expires_invalid")
                        elif expires_date < today_date:
                            reasons.append("eligibility_expired")

    if validation_errors:
        reasons.append("manifest_invalid")

    if reasons:
        return _blocked_result(
            reasons=reasons, evidence=evidence, attested_sha256=attested_sha
        )
    return {
        "eligible": True,
        "status": "eligible",
        "reasons": [],
        "evidence": evidence,
        "attested_sha256": attested_sha,
    }


def assess_file(
    relpath: str,
    sha256: str,
    cfg: Config,
    data: dict | None = None,
    *,
    today: str | None = None,
) -> dict:
    """Assess one active migration file against the eligibility manifest.

    Returns ``{"eligible", "status", "reasons", "evidence", "attested_sha256"}``.
    ``status`` is ``"eligible"`` or the first blocking reason code.  Fail-closed:
    missing/malformed manifests and entries, hash mismatches, blocked statuses,
    missing/invalid attestations, unsupported scopes, unproven upgrade
    compatibility and expired/future/invalid dates all produce ``eligible:false``.
    There is no force/override parameter or environment bypass.
    """
    today_date = _today_date(today)
    if data is None:
        try:
            data = load_eligibility(cfg)
        except EligibilityError as exc:
            return _assess(
                relpath,
                sha256,
                cfg,
                None,
                today_date=today_date,
                manifest_error=str(exc),
            )
    return _assess(relpath, sha256, cfg, data, today_date=today_date)


def assess_paths(paths: list[tuple[str, str]], cfg: Config) -> dict:
    """Assess a list of ``(relpath, sha256)`` pairs with one manifest load.

    Overall ``eligible`` is True only when the list is non-empty and every file
    is eligible.  Blocked files are listed under ``blockers`` (with their
    primary ``status`` and all ``reasons``); all per-file results (including the
    requested ``path`` and its own evidence snapshot) stay under ``files``.
    """
    today_date = _today_date(None)
    today_str = today_date.isoformat()
    data: dict[str, Any] | None = None
    manifest_error: str | None = None
    try:
        data = load_eligibility(cfg)
    except EligibilityError as exc:
        manifest_error = str(exc)

    files: list[dict[str, Any]] = []
    for item in paths:
        if not isinstance(item, (tuple, list)) or len(item) != 2:
            raise ValueError(f"paths entries must be (relpath, sha256) pairs, got {item!r}")
        relpath, sha256 = item
        result = _assess(
            relpath,
            sha256,
            cfg,
            data,
            today_date=today_date,
            manifest_error=manifest_error,
        )
        file_result = {"path": relpath}
        file_result.update(result)
        files.append(file_result)

    blockers = [
        {
            "path": item["path"],
            "status": item["status"],
            "reasons": list(item["reasons"]),
        }
        for item in files
        if not item["eligible"]
    ]
    all_eligible = bool(files) and all(item["eligible"] for item in files)
    if all_eligible:
        overall_status = "eligible"
    elif not files:
        overall_status = "no_paths"
    else:
        overall_status = blockers[0]["status"]
    return {
        "eligible": all_eligible,
        "status": overall_status,
        "files": files,
        "blockers": blockers,
        "eligible_count": sum(1 for item in files if item["eligible"]),
        "blocked_count": len(blockers),
        "today": today_str,
    }
