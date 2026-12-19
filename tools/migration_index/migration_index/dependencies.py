"""Dependency analysis over indexed migration operations.

Builds static dependency edges between operations in deterministic execution
order (stream order ``world, characters, logon, logs`` then migration order,
statement ordinal, operation ordinal).  Independent database streams never
share edges unless an operation explicitly qualifies a cross-database target
or read.

All state is bounded slicing of last-writer/last-reader indexes:
``write_after_write``, ``read_after_write``, ``write_after_read``,
``subquery_read``, ``schema_dependency``, ``foreign_key_possible`` and
``trigger_possible`` edges are emitted from the most recent relevant access
instead of enumerating every historical operation.  Broad/unknown selectors
use possible edges and never trigger all-pairs expansion.
"""

from __future__ import annotations

from typing import Any, Iterable

from . import model
from .util import canonical_json

STREAM_ORDER = ("world", "characters", "logon", "logs")
_STREAM_RANK = {name: index for index, name in enumerate(STREAM_ORDER)}

DDL_KINDS = frozenset(
    {
        "create_table",
        "alter_table",
        "drop_table",
        "truncate",
        "create_index",
        "drop_index",
    }
)

EDGE_TYPES = (
    "read_after_write",
    "write_after_read",
    "write_after_write",
    "schema_dependency",
    "foreign_key_possible",
    "subquery_read",
    "trigger_possible",
)

_PROVENANCE_RANK = {"unresolved": 0, "possible": 1, "proven": 2}

# Bounds keep memory and edge counts linear for large real corpora.
MAX_KEYS_PER_ACCESS = 256
MAX_RECORD_KEYS_PER_TABLE = 16384
MAX_RECORD_KEYS_GLOBAL = 262144
MAX_DIAGNOSTICS = 500

_ANY_COL = object()

_SELECTOR_EXACT_TYPES = frozenset({"exact_single_key", "exact_composite_key"})
_SELECTOR_BROAD_TYPES = frozenset(
    {
        "range",
        "predicate",
        "join_derived",
        "subquery_derived",
        "all_rows",
        "unknown",
    }
)


# ---------------------------------------------------------------------------
# Small normalization/value helpers
# ---------------------------------------------------------------------------


def _strip_ident(value: Any) -> str:
    text = str(value).strip()
    if len(text) >= 2 and text[0] == "`" and text[-1] == "`":
        text = text[1:-1].replace("``", "`")
    return text.strip()


def _norm(value: Any) -> str:
    if value is None:
        return ""
    return _strip_ident(value).lower()


def _split_qualified(raw: Any) -> tuple[str | None, str]:
    """Split ``db.table`` (backtick-aware) into normalized ``(db, table)``."""
    if raw is None:
        return None, ""
    text = str(raw).strip()
    if not text:
        return None, ""
    parts: list[str] = []
    buf: list[str] = []
    in_backtick = False
    for ch in text:
        if ch == "`":
            in_backtick = not in_backtick
            buf.append(ch)
        elif ch == "." and not in_backtick:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    cleaned = [_strip_ident(part) for part in parts if _strip_ident(part) != ""]
    if not cleaned:
        return None, ""
    if len(cleaned) >= 2:
        return cleaned[-2].lower(), cleaned[-1].lower()
    return None, cleaned[0].lower()


def _int_or_zero(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _canon_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return canonical_json(value)
    except (TypeError, ValueError):
        return str(value)


def _value_token(value: Any) -> tuple[Any, ...]:
    """Canonical comparable token for a ``Value`` object (or raw value)."""
    if isinstance(value, dict):
        kind = value.get("kind")
        if kind == "null":
            return ("null",)
        if kind == "default":
            return ("default",)
        if kind == "literal":
            raw_value = value.get("value")
            if raw_value is None:
                raw_value = value.get("raw")
            return ("literal", str(value.get("value_type") or ""), _canon_str(raw_value))
        if kind in ("expression", "variable"):
            ref = value.get("raw")
            if ref is None:
                ref = value.get("ref")
            if ref is None:
                ref = value.get("value")
            return (str(kind), _canon_str(ref))
        if kind in (None, "unknown"):
            raw_value = value.get("raw")
            if raw_value is None:
                raw_value = value.get("value")
            return ("unknown", _canon_str(raw_value))
        raw_value = value.get("value")
        if raw_value is None:
            raw_value = value.get("raw")
        return (str(kind), _canon_str(raw_value))
    if value is None:
        return ("null",)
    if isinstance(value, bool):
        return ("literal", "boolean", "true" if value else "false")
    return ("raw", _canon_str(value))


def _key_repr(key: tuple[tuple[str, tuple[Any, ...]], ...] | None) -> Any:
    if not key:
        return None
    return [[col, canonical_json(list(token))] for col, token in key]


def _norm_columns(columns: Any) -> tuple[str, ...]:
    if not columns:
        return ()
    out: set[str] = set()
    for column in columns:
        if column is None:
            continue
        name = _norm(column)
        if name:
            out.add(name)
    return tuple(sorted(out))


def _latest(specific: "_Access | None", allcols: "_Access | None") -> "_Access | None":
    if specific is None:
        return allcols
    if allcols is None:
        return specific
    # Prefer the more recent operation; a specific-column access wins ties.
    return specific if specific.seq >= allcols.seq else allcols


# ---------------------------------------------------------------------------
# Internal access/state records
# ---------------------------------------------------------------------------


class _Access:
    __slots__ = (
        "op",
        "op_id",
        "migration_id",
        "db",
        "table",
        "columns",
        "keys",
        "key_columns",
        "broad_keys",
        "sel_type",
        "source",
        "is_subquery",
        "is_write",
        "seq",
    )

    def __init__(
        self,
        *,
        op: dict,
        op_id: str,
        migration_id: str,
        db: str,
        table: str,
        columns: Iterable[str] = (),
        keys: Iterable[tuple[tuple[str, tuple[Any, ...]], ...]] = (),
        key_columns: tuple[str, ...] = (),
        broad_keys: bool = True,
        sel_type: str | None = None,
        source: str | None = None,
        is_subquery: bool = False,
        is_write: bool = False,
        seq: int = 0,
    ) -> None:
        self.op = op
        self.op_id = op_id
        self.migration_id = migration_id
        self.db = db
        self.table = table
        self.columns = tuple(columns)
        self.keys = tuple(keys)
        self.key_columns = tuple(key_columns)
        self.broad_keys = bool(broad_keys)
        self.sel_type = sel_type
        self.source = source
        self.is_subquery = bool(is_subquery)
        self.is_write = bool(is_write)
        self.seq = seq


class _TableState:
    __slots__ = (
        "db",
        "table",
        "last_write_col",
        "last_write_any",
        "last_writer",
        "last_broad_write_col",
        "last_broad_write_any",
        "last_broad_writer",
        "last_read_col",
        "last_read_any",
        "last_reader",
        "last_broad_read_col",
        "last_broad_read_any",
        "last_broad_reader",
        "record_writers",
        "record_readers",
    )

    def __init__(self, db: str, table: str) -> None:
        self.db = db
        self.table = table
        self.last_write_col: dict[str, _Access] = {}
        self.last_write_any: _Access | None = None
        self.last_writer: _Access | None = None
        self.last_broad_write_col: dict[str, _Access] = {}
        self.last_broad_write_any: _Access | None = None
        self.last_broad_writer: _Access | None = None
        self.last_read_col: dict[str, _Access] = {}
        self.last_read_any: _Access | None = None
        self.last_reader: _Access | None = None
        self.last_broad_read_col: dict[str, _Access] = {}
        self.last_broad_read_any: _Access | None = None
        self.last_broad_reader: _Access | None = None
        self.record_writers: dict[tuple[tuple[str, tuple[Any, ...]], ...], dict[Any, _Access]] = {}
        self.record_readers: dict[tuple[tuple[str, tuple[Any, ...]], ...], dict[Any, _Access]] = {}


# ---------------------------------------------------------------------------
# Foreign key catalog indexing
# ---------------------------------------------------------------------------


def _iter_catalog_tables(catalog: Any) -> Iterable[tuple[str, str, dict]]:
    if not isinstance(catalog, dict):
        return
    data = catalog.get("databases") if isinstance(catalog.get("databases"), dict) else catalog
    for db_key, db_value in data.items():
        if not isinstance(db_value, dict):
            continue
        if db_key in (
            "schema_version",
            "tool_version",
            "parser_version",
            "ordering_policy",
            "config_fingerprint",
            "diagnostics",
        ):
            continue
        tables = db_value.get("tables") if isinstance(db_value.get("tables"), dict) else db_value
        if not isinstance(tables, dict):
            continue
        db = _norm(db_key)
        for table_key, table_info in tables.items():
            if not isinstance(table_info, dict):
                continue
            if not ("foreign_keys" in table_info or "columns" in table_info or "name" in table_info or "primary_key" in table_info):
                continue
            table_name = _norm(table_info.get("name") or table_key)
            if not table_name:
                continue
            yield db, table_name, table_info


def _index_foreign_keys(
    catalog: Any,
) -> tuple[
    dict[tuple[str, str], list[tuple[str, str, tuple[str, ...], tuple[str, ...], str]]],
    dict[tuple[str, str], list[tuple[str, str, tuple[str, ...], tuple[str, ...], str]]],
]:
    children: dict[tuple[str, str], list[tuple[str, str, tuple[str, ...], tuple[str, ...], str]]] = {}
    parents: dict[tuple[str, str], list[tuple[str, str, tuple[str, ...], tuple[str, ...], str]]] = {}
    if not isinstance(catalog, dict):
        return children, parents
    for db, table, info in _iter_catalog_tables(catalog):
        fks = info.get("foreign_keys") or []
        if not isinstance(fks, list):
            continue
        for fk in fks:
            if not isinstance(fk, dict):
                continue
            ref_raw = fk.get("ref_table") or fk.get("referenced_table") or fk.get("references")
            if not ref_raw:
                continue
            ref_db_hint = fk.get("ref_database") or fk.get("referenced_database")
            qdb, ref_table = _split_qualified(ref_raw)
            parent_db = (qdb or (_norm(ref_db_hint) if ref_db_hint else db))
            if not ref_table or not parent_db:
                continue
            cols = _norm_columns(fk.get("columns") or ())
            ref_cols = _norm_columns(fk.get("ref_columns") or ())
            name = str(fk.get("name") or "")
            entry = (parent_db, ref_table, cols, ref_cols, name)
            children.setdefault((db, table), []).append(entry)
            parents.setdefault((parent_db, ref_table), []).append((db, table, cols, ref_cols, name))
    for mapping in (children, parents):
        for key in mapping:
            mapping[key].sort()
    return children, parents


# ---------------------------------------------------------------------------
# Builder
# ---------------------------------------------------------------------------


class _Builder:
    def __init__(self, schema_catalog: Any, cfg: Any) -> None:
        self.cfg = cfg
        raw_cap = getattr(cfg, "max_in_values", MAX_KEYS_PER_ACCESS) if cfg is not None else MAX_KEYS_PER_ACCESS
        try:
            cap = int(raw_cap)
        except (TypeError, ValueError):
            cap = MAX_KEYS_PER_ACCESS
        self.key_cap = max(1, min(cap, MAX_KEYS_PER_ACCESS))

        self.operations_considered = 0
        self.operations_skipped = 0
        self.read_accesses = 0
        self.write_accesses = 0
        self.record_key_total = 0
        self.record_key_cap_hits = 0
        self.key_set_cap_hits = 0
        self.dynamic_without_table = 0

        self.diagnostics: list[dict[str, Any]] = []
        self.diagnostic_total = 0
        self._diagnostic_codes: set[str] = set()
        self._record_cap_diag: set[tuple[str, str, str]] = set()

        self.states: dict[tuple[str, str], _TableState] = {}
        self.last_ddl: dict[tuple[str, str], _Access] = {}
        self.last_dml: dict[tuple[str, str], _Access] = {}
        self.last_access: dict[tuple[str, str], _Access] = {}
        self.pending_trigger: dict[tuple[str, str], _Access] = {}
        # Bounded "next relevant operation" expectations for FK relations.
        self.pending_fk_parent: dict[tuple[str, str], tuple[Any, ...]] = {}
        self.pending_fk_child: dict[tuple[str, str], tuple[Any, ...]] = {}

        self.fk_children, self.fk_parents = _index_foreign_keys(schema_catalog)

        self.dependencies: list[dict[str, Any]] = []
        self._used_edge_ids: dict[str, tuple[Any, ...]] = {}

        self._pending_edges: dict[tuple[Any, ...], dict[str, Any]] = {}
        self._op_counter = 0
        self._current_seq = 0
        self._current_op_id = ""
        self._op_id_cache: dict[int, str] = {}

    # -- diagnostics/stat helpers ------------------------------------------

    def _diag(self, code: str, severity: str, message: str, **fields: Any) -> None:
        self.diagnostic_total += 1
        if len(self.diagnostics) >= MAX_DIAGNOSTICS:
            return
        record: dict[str, Any] = {"code": code, "severity": severity, "message": message}
        for key in sorted(fields):
            value = fields[key]
            if value is not None:
                record[key] = value
        self.diagnostics.append(record)

    def _diag_once(self, code: str, severity: str, message: str, **fields: Any) -> None:
        if code in self._diagnostic_codes:
            return
        self._diagnostic_codes.add(code)
        self._diag(code, severity, message, **fields)

    def _record_key_cap(self, state: _TableState, kind: str) -> None:
        self.record_key_cap_hits += 1
        tag = (state.db, state.table, kind)
        if tag in self._record_cap_diag:
            return
        self._record_cap_diag.add(tag)
        self._diag(
            "record_key_tracking_capped",
            "info",
            "record-key tracking cap reached for table; later keys are tracked as possible/broad accesses",
            database=state.db,
            table=state.table,
            access_kind=kind,
            limit=MAX_RECORD_KEYS_PER_TABLE,
        )

    def _key_set_capped(self, op: dict, db: str, table: str) -> None:
        self.key_set_cap_hits += 1
        self._diag(
            "key_set_tracking_capped",
            "info",
            "selector key set exceeded per-operation tracking cap; remaining keys treated as possible",
            operation_id=self._op_id_for(op),
            migration_id=op.get("migration_id"),
            database=db,
            table=table,
            limit=self.key_cap,
        )

    # -- operation identity/order ------------------------------------------

    def _op_id_for(self, op: dict) -> str:
        cached = self._op_id_cache.get(id(op))
        if cached is not None:
            return cached
        raw = op.get("id")
        if raw:
            op_id = str(raw)
        else:
            op_id = model.operation_id(
                str(op.get("path") or ""),
                _int_or_zero(op.get("statement_ordinal")),
                _int_or_zero(op.get("operation_ordinal")),
                str(op.get("kind") or "unresolved"),
            )
        self._op_id_cache[id(op)] = op_id
        return op_id

    def _side(self, op: dict, sel_type: str | None, columns: Iterable[str] = ()) -> _Access:
        return _Access(
            op=op,
            op_id=self._op_id_for(op),
            migration_id=str(op.get("migration_id") or ""),
            db="",
            table="",
            columns=_norm_columns(columns),
            keys=(),
            key_columns=(),
            broad_keys=True,
            sel_type=sel_type,
            seq=self._current_seq,
        )

    # -- table/state helpers ------------------------------------------------

    def _state(self, db: str, table: str) -> _TableState:
        key = (db, table)
        state = self.states.get(key)
        if state is None:
            state = _TableState(db, table)
            self.states[key] = state
        return state

    def _state_for_access(self, access: _Access) -> _TableState:
        return self._state(access.db, access.table)

    @staticmethod
    def _op_stream(op: dict) -> str:
        return _norm(op.get("stream") or op.get("database") or "")

    @staticmethod
    def _op_db(op: dict) -> str:
        return _norm(op.get("database") or op.get("stream") or "")

    @staticmethod
    def _op_target_db(op: dict) -> str:
        target = op.get("target_database")
        if target:
            return _norm(target)
        return _norm(op.get("database") or op.get("stream") or "")

    @staticmethod
    def _op_table_norm(op: dict) -> str:
        raw = op.get("table")
        if not raw:
            return ""
        _qdb, tbl = _split_qualified(raw)
        return tbl

    @staticmethod
    def _selector_applies(selector: dict, db: str, table: str, op: dict) -> bool:
        raw_table = selector.get("table")
        if raw_table is None:
            op_raw = op.get("table")
            if op_raw:
                qdb, op_table = _split_qualified(op_raw)
                if op_table and op_table != table:
                    return False
                if qdb and qdb != db:
                    return False
            return True
        qdb, sel_table = _split_qualified(raw_table)
        if sel_table != table:
            return False
        if qdb and qdb != db:
            return False
        return True

    # -- selector/access extraction ----------------------------------------

    def _extract_keys(
        self,
        op: dict,
        selector: dict | None,
        db: str,
        table: str,
    ) -> tuple[
        tuple[tuple[tuple[str, tuple[Any, ...]], ...], ...],
        tuple[str, ...],
        bool,
        str | None,
    ]:
        if not isinstance(selector, dict):
            return (), (), True, None
        stype_raw = selector.get("type")
        stype = str(stype_raw) if stype_raw is not None else None
        keys: list[tuple[tuple[str, tuple[Any, ...]], ...]] = []
        key_columns: tuple[str, ...] = ()
        broad = True

        key_cols_raw = selector.get("key_columns")
        if stype in _SELECTOR_EXACT_TYPES:
            values = selector.get("key_values")
            if (
                isinstance(key_cols_raw, list)
                and key_cols_raw
                and isinstance(values, list)
                and len(key_cols_raw) == len(values)
            ):
                key_columns = _norm_columns(key_cols_raw)
                if len(key_columns) == len(key_cols_raw) and all(
                    isinstance(c, str) or c is not None for c in key_cols_raw
                ):
                    key = tuple(
                        sorted((_norm(col), _value_token(val)) for col, val in zip(key_cols_raw, values))
                    )
                    keys = [key]
                    broad = False
        elif stype == "finite_key_set":
            value_sets = selector.get("value_sets")
            if (
                isinstance(key_cols_raw, list)
                and key_cols_raw
                and isinstance(value_sets, list)
                and value_sets
            ):
                key_columns = _norm_columns(key_cols_raw)
                truncated = bool(selector.get("truncated"))
                original_count = selector.get("original_count")
                if isinstance(original_count, int) and not isinstance(original_count, bool):
                    if original_count > len(value_sets):
                        truncated = True
                if len(value_sets) > self.key_cap:
                    truncated = True
                    self._key_set_capped(op, db, table)
                if len(key_columns) != len(key_cols_raw):
                    truncated = True
                else:
                    for value_set in value_sets[: self.key_cap]:
                        if not isinstance(value_set, list) or len(value_set) != len(key_cols_raw):
                            continue
                        keys.append(
                            tuple(
                                sorted(
                                    (_norm(col), _value_token(val))
                                    for col, val in zip(key_cols_raw, value_set)
                                )
                            )
                        )
                if keys:
                    # Preserve deterministic unique ordering.
                    keys = list(dict.fromkeys(keys))
                    broad = truncated
                else:
                    keys = []
                    broad = True
            else:
                broad = True
        elif stype in _SELECTOR_BROAD_TYPES or stype is None:
            broad = True
        else:
            broad = True

        # Support schema-provided row_keys as an alternative to selector keys.
        if not keys:
            row_keys = selector.get("row_keys")
            insert_info = op.get("insert")
            if row_keys is None and isinstance(insert_info, dict):
                row_keys = insert_info.get("row_keys")
            if isinstance(row_keys, list) and row_keys:
                hint_cols = key_cols_raw
                if not hint_cols and isinstance(insert_info, dict):
                    # insert.columns may contain key columns; key_columns hint
                    # is normally provided by schema refinement.
                    hint_cols = insert_info.get("key_columns")
                parsed: list[tuple[tuple[str, tuple[Any, ...]], ...]] = []
                truncated = False
                if len(row_keys) > self.key_cap:
                    truncated = True
                    self._key_set_capped(op, db, table)
                for item in row_keys[: self.key_cap]:
                    if isinstance(item, dict):
                        cols_raw = item.get("key_columns") or hint_cols
                        vals = item.get("key_values")
                        if vals is None:
                            vals = item.get("values")
                        if (
                            isinstance(cols_raw, list)
                            and cols_raw
                            and isinstance(vals, list)
                            and len(cols_raw) == len(vals)
                        ):
                            parsed.append(
                                tuple(
                                    sorted(
                                        (_norm(col), _value_token(val))
                                        for col, val in zip(cols_raw, vals)
                                    )
                                )
                            )
                            if not key_columns:
                                key_columns = _norm_columns(cols_raw)
                    elif isinstance(item, (list, tuple)):
                        if isinstance(hint_cols, list) and hint_cols and len(hint_cols) == len(item):
                            parsed.append(
                                tuple(
                                    sorted(
                                        (_norm(col), _value_token(val))
                                        for col, val in zip(hint_cols, item)
                                    )
                                )
                            )
                            if not key_columns:
                                key_columns = _norm_columns(hint_cols)
                    if len(parsed) >= self.key_cap:
                        if len(row_keys) > len(parsed):
                            truncated = True
                        break
                if parsed:
                    keys = list(dict.fromkeys(parsed))
                    if isinstance(insert_info, dict) and insert_info.get("rows_truncated"):
                        truncated = True
                    if selector.get("truncated"):
                        truncated = True
                    broad = truncated
                    if stype is None:
                        stype = "finite_key_set" if len(keys) > 1 else "exact_single_key"
        return tuple(keys), key_columns, broad, stype

    def _make_access(
        self,
        op: dict,
        op_id: str,
        seq: int,
        entry: dict,
        *,
        is_write: bool,
    ) -> _Access | None:
        raw_table = entry.get("table")
        if raw_table is None or str(raw_table).strip() == "":
            return None
        qdb, table = _split_qualified(raw_table)
        if not table:
            return None
        op_db = self._op_db(op)
        op_target = self._op_target_db(op)
        if not qdb:
            for key in ("database", "target_database", "db"):
                value = entry.get(key)
                if value:
                    qdb = _norm(value)
                    break
        if not qdb:
            if is_write:
                qdb = op_target or op_db
            else:
                if op_target and self._op_table_norm(op) == table:
                    qdb = op_target
                else:
                    qdb = op_db
        db = qdb or op_db
        if not db:
            return None

        cols_raw = entry.get("columns")
        if cols_raw is None:
            derived: list[Any] = []
            if is_write:
                for assignment in op.get("assignments") or []:
                    if isinstance(assignment, dict):
                        target = assignment.get("target_table")
                        target_tbl = _split_qualified(target)[1] if target else table
                        if target is None or target_tbl == table:
                            column = assignment.get("column")
                            if column:
                                derived.append(column)
                if not derived and isinstance(op.get("insert"), dict):
                    op_tbl = self._op_table_norm(op)
                    if not op_tbl or op_tbl == table:
                        derived = list(op["insert"].get("columns") or [])
            cols_raw = derived
        columns = _norm_columns(cols_raw)

        source_raw = entry.get("source")
        source = str(source_raw).strip().lower() if source_raw is not None else None
        if source == "":
            source = None

        selector: dict | None = None
        entry_selector = entry.get("selector")
        if isinstance(entry_selector, dict):
            selector = entry_selector
        else:
            op_selector = op.get("selector")
            if isinstance(op_selector, dict) and self._selector_applies(op_selector, db, table, op):
                selector = op_selector

        keys, key_columns, broad_keys, sel_type = self._extract_keys(op, selector, db, table)
        is_subquery = bool(
            (not is_write)
            and (
                (source is not None and "subquery" in source)
                or (selector is not None and selector.get("type") == "subquery_derived")
            )
        )
        return _Access(
            op=op,
            op_id=op_id,
            migration_id=str(op.get("migration_id") or ""),
            db=db,
            table=table,
            columns=columns,
            keys=keys,
            key_columns=key_columns,
            broad_keys=broad_keys,
            sel_type=sel_type,
            source=source,
            is_subquery=is_subquery,
            is_write=is_write,
            seq=seq,
        )

    def _extract_accesses(self, op: dict) -> tuple[list[_Access], list[_Access]]:
        op_id = self._current_op_id
        seq = self._current_seq
        reads: list[_Access] = []
        writes: list[_Access] = []
        reads_raw = op.get("reads")
        if isinstance(reads_raw, list):
            for entry in reads_raw:
                if isinstance(entry, dict):
                    access = self._make_access(op, op_id, seq, entry, is_write=False)
                    if access is not None:
                        reads.append(access)
        writes_raw = op.get("writes")
        if isinstance(writes_raw, list):
            for entry in writes_raw:
                if isinstance(entry, dict):
                    access = self._make_access(op, op_id, seq, entry, is_write=True)
                    if access is not None:
                        writes.append(access)
        self.read_accesses += len(reads)
        self.write_accesses += len(writes)
        return reads, writes

    # -- map queries --------------------------------------------------------

    def _query_writers(self, state: _TableState, access: _Access) -> list[tuple[Any, ...]]:
        out: list[tuple[Any, ...]] = []
        if access.keys:
            for key in access.keys:
                rec = state.record_writers.get(key)
                if not rec:
                    continue
                if access.columns:
                    for column in access.columns:
                        writer = _latest(rec.get(column), rec.get(_ANY_COL))
                        if writer is not None:
                            out.append((writer, [column], "proven", "exact_record_column", key))
                else:
                    any_writer = rec.get(_ANY_COL)
                    if any_writer is not None:
                        out.append((any_writer, list(any_writer.columns), "proven", "exact_record", key))
                    for col_key, specific in rec.items():
                        if col_key is _ANY_COL:
                            continue
                        latest = _latest(specific, any_writer)
                        if latest is any_writer:
                            continue
                        out.append((latest, [col_key], "proven", "exact_record_column", key))
        if access.broad_keys:
            if access.columns:
                for column in access.columns:
                    writer = _latest(state.last_write_col.get(column), state.last_write_any)
                    if writer is not None:
                        out.append((writer, [column], "possible", "column_overlap", None))
                    broad_writer = _latest(
                        state.last_broad_write_col.get(column), state.last_broad_write_any
                    )
                    if broad_writer is not None:
                        out.append((broad_writer, [column], "possible", "broad_writer_column", None))
            else:
                writer = state.last_writer
                if writer is not None:
                    out.append((writer, list(writer.columns), "possible", "table_overlap", None))
                broad_writer = state.last_broad_writer
                if broad_writer is not None and broad_writer is not writer:
                    out.append(
                        (broad_writer, list(broad_writer.columns), "possible", "broad_writer_table", None)
                    )
        else:
            if access.columns:
                for column in access.columns:
                    broad_writer = _latest(
                        state.last_broad_write_col.get(column), state.last_broad_write_any
                    )
                    if broad_writer is not None:
                        out.append((broad_writer, [column], "possible", "broad_writer_column", None))
            else:
                broad_writer = state.last_broad_writer
                if broad_writer is not None:
                    out.append(
                        (broad_writer, list(broad_writer.columns), "possible", "broad_writer_table", None)
                    )
        return out

    def _query_readers(self, state: _TableState, access: _Access) -> list[tuple[Any, ...]]:
        out: list[tuple[Any, ...]] = []
        if access.keys:
            for key in access.keys:
                rec = state.record_readers.get(key)
                if not rec:
                    continue
                if access.columns:
                    for column in access.columns:
                        reader = _latest(rec.get(column), rec.get(_ANY_COL))
                        if reader is not None:
                            out.append((reader, [column], "proven", "exact_record_column", key))
                else:
                    any_reader = rec.get(_ANY_COL)
                    if any_reader is not None:
                        out.append((any_reader, list(any_reader.columns), "proven", "exact_record", key))
                    for col_key, specific in rec.items():
                        if col_key is _ANY_COL:
                            continue
                        latest = _latest(specific, any_reader)
                        if latest is any_reader:
                            continue
                        out.append((latest, [col_key], "proven", "exact_record_column", key))
        if access.broad_keys:
            if access.columns:
                for column in access.columns:
                    reader = _latest(state.last_read_col.get(column), state.last_read_any)
                    if reader is not None:
                        out.append((reader, [column], "possible", "column_overlap", None))
                    broad_reader = _latest(
                        state.last_broad_read_col.get(column), state.last_broad_read_any
                    )
                    if broad_reader is not None:
                        out.append((broad_reader, [column], "possible", "broad_reader_column", None))
            else:
                reader = state.last_reader
                if reader is not None:
                    out.append((reader, list(reader.columns), "possible", "table_overlap", None))
                broad_reader = state.last_broad_reader
                if broad_reader is not None and broad_reader is not reader:
                    out.append(
                        (broad_reader, list(broad_reader.columns), "possible", "broad_reader_table", None)
                    )
        else:
            if access.columns:
                for column in access.columns:
                    broad_reader = _latest(
                        state.last_broad_read_col.get(column), state.last_broad_read_any
                    )
                    if broad_reader is not None:
                        out.append((broad_reader, [column], "possible", "broad_reader_column", None))
            else:
                broad_reader = state.last_broad_reader
                if broad_reader is not None:
                    out.append(
                        (broad_reader, list(broad_reader.columns), "possible", "broad_reader_table", None)
                    )
        return out

    # -- map updates --------------------------------------------------------

    def _can_add_record_key(
        self,
        state: _TableState,
        mapping: dict[Any, Any],
        key: Any,
        kind: str,
    ) -> bool:
        if key in mapping:
            return True
        if len(mapping) >= MAX_RECORD_KEYS_PER_TABLE or self.record_key_total >= MAX_RECORD_KEYS_GLOBAL:
            self._record_key_cap(state, kind)
            return False
        self.record_key_total += 1
        return True

    @staticmethod
    def _update_broad_write(state: _TableState, access: _Access) -> None:
        state.last_broad_writer = access
        if access.columns:
            for column in access.columns:
                state.last_broad_write_col[column] = access
        else:
            state.last_broad_write_any = access

    @staticmethod
    def _update_broad_read(state: _TableState, access: _Access) -> None:
        state.last_broad_reader = access
        if access.columns:
            for column in access.columns:
                state.last_broad_read_col[column] = access
        else:
            state.last_broad_read_any = access

    def _update_write_maps(self, state: _TableState, access: _Access) -> None:
        state.last_writer = access
        if access.columns:
            for column in access.columns:
                state.last_write_col[column] = access
        else:
            state.last_write_any = access
        degraded = False
        if access.keys:
            for key in access.keys:
                rec = state.record_writers.get(key)
                if rec is None:
                    if not self._can_add_record_key(state, state.record_writers, key, "write"):
                        degraded = True
                        continue
                    rec = {}
                    state.record_writers[key] = rec
                if access.columns:
                    for column in access.columns:
                        rec[column] = access
                else:
                    rec[_ANY_COL] = access
        if access.broad_keys or degraded:
            self._update_broad_write(state, access)

    def _update_read_maps(self, state: _TableState, access: _Access) -> None:
        state.last_reader = access
        if access.columns:
            for column in access.columns:
                state.last_read_col[column] = access
        else:
            state.last_read_any = access
        degraded = False
        if access.keys:
            for key in access.keys:
                rec = state.record_readers.get(key)
                if rec is None:
                    if not self._can_add_record_key(state, state.record_readers, key, "read"):
                        degraded = True
                        continue
                    rec = {}
                    state.record_readers[key] = rec
                if access.columns:
                    for column in access.columns:
                        rec[column] = access
                else:
                    rec[_ANY_COL] = access
        if access.broad_keys or degraded:
            self._update_broad_read(state, access)

    # -- edge accumulation --------------------------------------------------

    @staticmethod
    def _selector_info(
        from_side: _Access,
        to_side: _Access,
        match: str,
        from_key: Any = None,
        to_key: Any = None,
    ) -> dict[str, Any]:
        return {
            "from_type": from_side.sel_type,
            "to_type": to_side.sel_type,
            "from_key": _key_repr(from_key) if from_key else None,
            "to_key": _key_repr(to_key) if to_key else None,
            "match": match,
        }

    def _add_edge(
        self,
        dep_type: str,
        from_side: _Access | None,
        to_side: _Access | None,
        db: str,
        table: str,
        columns: Iterable[str],
        provenance: str,
        match: str,
        reason: str,
        *,
        from_key: Any = None,
        to_key: Any = None,
    ) -> None:
        if from_side is None or to_side is None:
            return
        if from_side.op_id == to_side.op_id:
            return
        cols = set(_norm_columns(columns))
        key = (dep_type, from_side.op_id, to_side.op_id, db, table)
        draft = self._pending_edges.get(key)
        if draft is None:
            self._pending_edges[key] = {
                "type": dep_type,
                "from": from_side,
                "to": to_side,
                "database": db,
                "table": table,
                "columns": cols,
                "provenance": provenance,
                "reason": reason,
                "selector": self._selector_info(from_side, to_side, match, from_key, to_key),
            }
        else:
            draft["columns"].update(cols)
            if _PROVENANCE_RANK.get(provenance, 0) > _PROVENANCE_RANK.get(draft["provenance"], 0):
                draft["provenance"] = provenance
                draft["reason"] = reason
                draft["selector"] = self._selector_info(
                    from_side, to_side, match, from_key, to_key
                )

    @staticmethod
    def _edge_confidence(provenance: str, from_op: dict, to_op: dict) -> str:
        if provenance == "unresolved":
            return "unresolved"
        confs = []
        for op in (from_op, to_op):
            value = op.get("confidence") if isinstance(op, dict) else None
            if value:
                confs.append(str(value))
        if provenance == "proven":
            if not confs or all(value == "static_exact" for value in confs):
                return "static_exact"
            if any(value == "static_conditional" for value in confs):
                return "static_conditional"
            if any(value == "static_symbolic" for value in confs):
                return "static_symbolic"
            if any(value == "runtime_observed" for value in confs):
                return "runtime_observed"
            return "static_conditional"
        if any(value == "unresolved" for value in confs):
            return "unresolved"
        if any(value == "static_symbolic" for value in confs):
            return "static_symbolic"
        return "static_conditional"

    def _flush_edges(self) -> None:
        for draft in self._pending_edges.values():
            from_side: _Access = draft["from"]
            to_side: _Access = draft["to"]
            dep_type = draft["type"]
            db = draft["database"]
            table = draft["table"]
            columns = sorted(col for col in draft["columns"] if col)
            dep_id = model.dependency_id(
                dep_type, from_side.op_id, to_side.op_id, table, columns
            )
            identity = (db, table, tuple(columns), from_side.op_id, to_side.op_id, dep_type)
            if dep_id in self._used_edge_ids and self._used_edge_ids[dep_id] != identity:
                dep_id = model.dependency_id(
                    dep_type, from_side.op_id, to_side.op_id, db, table, columns
                )
            self._used_edge_ids[dep_id] = identity
            provenance = draft["provenance"]
            self.dependencies.append(
                {
                    "id": dep_id,
                    "type": dep_type,
                    "from_operation": from_side.op_id,
                    "to_operation": to_side.op_id,
                    "from_migration": from_side.migration_id,
                    "to_migration": to_side.migration_id,
                    "database": db,
                    "table": table,
                    "columns": columns,
                    "selector": draft["selector"],
                    "provenance": provenance,
                    "confidence": self._edge_confidence(provenance, from_side.op, to_side.op),
                    "reason": draft["reason"],
                }
            )
        self._pending_edges = {}

    # -- DDL / dynamic helpers ---------------------------------------------

    @staticmethod
    def _is_ddl(op: dict) -> bool:
        kind = str(op.get("kind") or "").lower()
        if kind in DDL_KINDS:
            return True
        ddl = op.get("ddl")
        if isinstance(ddl, dict):
            action = ddl.get("action")
            if action and str(action).lower() in DDL_KINDS:
                return True
        return False

    def _ddl_tables(self, op: dict) -> list[tuple[str, str]]:
        ddl = op.get("ddl") if isinstance(op.get("ddl"), dict) else {}
        raw_table = ddl.get("table") or op.get("table")
        fallback_db = ""
        for candidate in (
            ddl.get("database"),
            ddl.get("target_database"),
            op.get("target_database"),
            op.get("database"),
            op.get("stream"),
        ):
            if candidate:
                fallback_db = _norm(candidate)
                break
        tables: set[tuple[str, str]] = set()
        if raw_table:
            qdb, table = _split_qualified(raw_table)
            db = qdb or fallback_db
            if table and db:
                tables.add((db, table))
        if not tables:
            for entry in list(op.get("writes") or []) + list(op.get("reads") or []):
                if not isinstance(entry, dict) or not entry.get("table"):
                    continue
                qdb, table = _split_qualified(entry.get("table"))
                db = qdb or _norm(entry.get("database") or entry.get("target_database") or "") or fallback_db
                if table and db:
                    tables.add((db, table))
        return sorted(tables)

    @staticmethod
    def _dynamic_flags(op: dict) -> tuple[bool, bool]:
        kind = str(op.get("kind") or "").lower()
        flags = [str(flag).lower() for flag in (op.get("flags") or []) if flag is not None]
        trigger_flag = any("trigger" in flag for flag in flags)
        dynamic_flag = kind in ("execute", "prepare") or any(
            ("dynamic" in flag) or ("prepared" in flag) or ("prepare" in flag)
            for flag in flags
        )
        return trigger_flag, dynamic_flag

    def _consume_pending_trigger(
        self,
        key: tuple[str, str],
        current_side: _Access,
        op_id: str,
    ) -> None:
        pending = self.pending_trigger.pop(key, None)
        if pending is None or pending.op_id == op_id:
            return
        self._add_edge(
            "trigger_possible",
            pending,
            current_side,
            key[0],
            key[1],
            (),
            "unresolved",
            "trigger_or_dynamic_effect",
            "trigger_possible: earlier dynamic/trigger-flagged operation may affect this operation; unresolved",
        )

    # -- foreign keys -------------------------------------------------------

    def _process_foreign_keys(self, write_access: _Access) -> None:
        db = write_access.db
        table = write_access.table
        for parent_db, parent_table, child_cols, _ref_cols, fk_name in self.fk_children.get(
            (db, table), ()
        ):
            label = fk_name or f"{db}.{table}->{parent_db}.{parent_table}"
            previous = self.last_access.get((parent_db, parent_table))
            if previous is not None and previous.op_id != write_access.op_id:
                self._add_edge(
                    "foreign_key_possible",
                    previous,
                    write_access,
                    db,
                    table,
                    child_cols,
                    "possible",
                    "foreign_key_possible",
                    f"foreign_key_possible: {label}: write to {db}.{table} related to referenced table {parent_db}.{parent_table}",
                )
            # If no earlier access exists (or in addition to it), remember the
            # child write for the next relevant operation on the parent.
            self.pending_fk_parent[(parent_db, parent_table)] = (
                write_access,
                db,
                table,
                child_cols,
                label,
                parent_db,
                parent_table,
            )
        for child_db, child_table, child_cols, _ref_cols, fk_name in self.fk_parents.get(
            (db, table), ()
        ):
            label = fk_name or f"{child_db}.{child_table}->{db}.{table}"
            previous = self.last_access.get((child_db, child_table))
            if previous is not None and previous.op_id != write_access.op_id:
                self._add_edge(
                    "foreign_key_possible",
                    previous,
                    write_access,
                    child_db,
                    child_table,
                    child_cols,
                    "possible",
                    "foreign_key_possible",
                    f"foreign_key_possible: {label}: write to referenced table {db}.{table} related to child table {child_db}.{child_table}",
                )
            self.pending_fk_child[(child_db, child_table)] = (
                write_access,
                child_db,
                child_table,
                child_cols,
                label,
                db,
                table,
            )

    def _consume_pending_foreign_keys(
        self,
        key: tuple[str, str],
        current_side: _Access,
        op_id: str,
    ) -> None:
        pending_parent_child = self.pending_fk_parent.pop(key, None)
        if pending_parent_child is not None:
            (
                child_write,
                child_db,
                child_table,
                child_cols,
                label,
                _parent_db,
                parent_table,
            ) = pending_parent_child
            if child_write.op_id != op_id:
                self._add_edge(
                    "foreign_key_possible",
                    child_write,
                    current_side,
                    child_db,
                    child_table,
                    child_cols,
                    "possible",
                    "foreign_key_possible",
                    f"foreign_key_possible: {label}: operation on referenced table {key[0]}.{parent_table} after write to child table {child_db}.{child_table}",
                )
        pending_parent = self.pending_fk_child.pop(key, None)
        if pending_parent is not None:
            (
                parent_write,
                child_db,
                child_table,
                child_cols,
                label,
                _parent_db,
                parent_table,
            ) = pending_parent
            if parent_write.op_id != op_id:
                self._add_edge(
                    "foreign_key_possible",
                    parent_write,
                    current_side,
                    child_db,
                    child_table,
                    child_cols,
                    "possible",
                    "foreign_key_possible",
                    f"foreign_key_possible: {label}: operation on child table {child_db}.{child_table} after write to referenced table {key[0]}.{parent_table}",
                )

    # -- operation processing ----------------------------------------------

    def _process_ddl(self, op: dict, op_id: str) -> None:
        ddl = op.get("ddl") if isinstance(op.get("ddl"), dict) else {}
        action = str(ddl.get("action") or op.get("kind") or "ddl").lower()
        tables = self._ddl_tables(op)
        if not tables:
            self._diag(
                "ddl_operation_without_table",
                "info",
                "DDL operation has no identifiable target table; no schema dependency emitted",
                operation_id=op_id,
                migration_id=op.get("migration_id"),
                stream=self._op_stream(op),
            )
            return
        sides: dict[tuple[str, str], _Access] = {}
        for db, table in tables:
            side = self._side(op, action, ())
            sides[(db, table)] = side
            self._consume_pending_trigger((db, table), side, op_id)
            previous_dml = self.last_dml.get((db, table))
            if previous_dml is not None and previous_dml.op_id != op_id:
                self._add_edge(
                    "schema_dependency",
                    previous_dml,
                    side,
                    db,
                    table,
                    (),
                    "proven",
                    "dml_before_ddl",
                    "schema_dependency: later DDL on table follows earlier data operation",
                )
        for db, table in tables:
            side = sides[(db, table)]
            self.last_ddl[(db, table)] = side
            self.last_dml.pop((db, table), None)
            self.last_access[(db, table)] = side

    def _process_dml(self, op: dict, op_id: str) -> None:
        reads, writes = self._extract_accesses(op)
        affected: dict[tuple[str, str], _Access] = {}
        for access in reads + writes:
            key = (access.db, access.table)
            existing = affected.get(key)
            if existing is None or (access.is_write and not existing.is_write):
                affected[key] = access

        trigger_flag, dynamic_flag = self._dynamic_flags(op)
        if (trigger_flag or dynamic_flag) and op.get("table"):
            raw_table = op.get("table")
            qdb, table = _split_qualified(raw_table)
            db = qdb or self._op_target_db(op)
            if db and table and (db, table) not in affected:
                affected[(db, table)] = self._side(
                    op, "trigger" if trigger_flag else "dynamic", ()
                )

        # Any operation touching a table consumes pending bounded unresolved
        # dynamic effects and FK "next relevant operation" expectations.
        for key in sorted(affected):
            side = affected[key]
            self._consume_pending_trigger(key, side, op_id)
            self._consume_pending_foreign_keys(key, side, op_id)

        # DDL -> DML schema dependencies.
        for key in sorted(affected):
            side = affected[key]
            ddl_side = self.last_ddl.get(key)
            if ddl_side is not None and ddl_side.op_id != op_id:
                self._add_edge(
                    "schema_dependency",
                    ddl_side,
                    side,
                    key[0],
                    key[1],
                    (),
                    "proven",
                    "ddl_before_dml",
                    "schema_dependency: data operation depends on earlier DDL on table",
                )

        # Data dependencies against previously recorded accesses.
        for read_access in reads:
            state = self._state_for_access(read_access)
            for writer, cols, provenance, match, key_info in self._query_writers(state, read_access):
                if writer.op_id == op_id:
                    continue
                if provenance == "proven":
                    reason = "read_after_write: proven read of record/column written earlier"
                else:
                    reason = "read_after_write: possible read of data written earlier via broad/overlapping selector"
                self._add_edge(
                    "read_after_write",
                    writer,
                    read_access,
                    read_access.db,
                    read_access.table,
                    cols,
                    provenance,
                    match,
                    reason,
                    from_key=key_info,
                    to_key=key_info,
                )
                if read_access.is_subquery:
                    self._add_edge(
                        "subquery_read",
                        writer,
                        read_access,
                        read_access.db,
                        read_access.table,
                        cols,
                        provenance,
                        match,
                        "subquery_read: subquery read may depend on earlier write to table",
                        from_key=key_info,
                        to_key=key_info,
                    )
        for write_access in writes:
            state = self._state_for_access(write_access)
            for previous_writer, cols, provenance, match, key_info in self._query_writers(
                state, write_access
            ):
                if previous_writer.op_id == op_id:
                    continue
                if provenance == "proven":
                    reason = "write_after_write: proven write to same record key/column written earlier"
                else:
                    reason = "write_after_write: possible overlap with earlier write via broad/overlapping selector"
                self._add_edge(
                    "write_after_write",
                    previous_writer,
                    write_access,
                    write_access.db,
                    write_access.table,
                    cols,
                    provenance,
                    match,
                    reason,
                    from_key=key_info,
                    to_key=key_info,
                )
            for previous_reader, cols, provenance, match, key_info in self._query_readers(
                state, write_access
            ):
                if previous_reader.op_id == op_id:
                    continue
                if provenance == "proven":
                    reason = "write_after_read: proven write after earlier read of same record key/column"
                else:
                    reason = "write_after_read: possible write after earlier read via broad/overlapping selector"
                self._add_edge(
                    "write_after_read",
                    previous_reader,
                    write_access,
                    write_access.db,
                    write_access.table,
                    cols,
                    provenance,
                    match,
                    reason,
                    from_key=key_info,
                    to_key=key_info,
                )

        # Possible foreign-key relationships for write operations.
        for write_access in writes:
            self._process_foreign_keys(write_access)

        # Dynamic/prepared SQL or explicitly trigger-flagged operations create
        # unresolved possible effects rather than invented data edges.
        trigger_tables = set(affected.keys())
        if trigger_flag or dynamic_flag:
            if trigger_tables:
                for key in sorted(trigger_tables):
                    side = affected[key]
                    previous = self.last_access.get(key)
                    if previous is not None and previous.op_id != op_id:
                        self._add_edge(
                            "trigger_possible",
                            previous,
                            side,
                            key[0],
                            key[1],
                            (),
                            "unresolved",
                            "trigger_or_dynamic_effect",
                            "trigger_possible: dynamic/prepared SQL or trigger-flagged operation may depend on earlier table access; unresolved",
                        )
                    self.pending_trigger[key] = side
            else:
                self.dynamic_without_table += 1
                self._diag(
                    "dynamic_operation_without_table",
                    "info",
                    "dynamic/trigger-flagged operation has no identifiable table; no dependency edge emitted",
                    operation_id=op_id,
                    migration_id=op.get("migration_id"),
                    stream=self._op_stream(op),
                )

        # Update indexes only after all queries for the current operation, so
        # an operation never produces self-edges or sees its own writes.
        for read_access in reads:
            self._update_read_maps(self._state_for_access(read_access), read_access)
        for write_access in writes:
            self._update_write_maps(self._state_for_access(write_access), write_access)
        for key, side in affected.items():
            self.last_dml[key] = side
            self.last_access[key] = side

    def process_operation(self, op: dict) -> None:
        self._op_counter += 1
        self._current_seq = self._op_counter
        self.operations_considered += 1
        op_id = self._op_id_for(op)
        self._current_op_id = op_id
        if self._is_ddl(op):
            self._process_ddl(op, op_id)
        else:
            self._process_dml(op, op_id)
        self._flush_edges()

    # -- stats --------------------------------------------------------------

    def build_stats(self, dependencies: list[dict[str, Any]]) -> dict[str, Any]:
        by_type: dict[str, int] = {}
        by_provenance = {"proven": 0, "possible": 0, "unresolved": 0}
        operations_with_dependencies: set[str] = set()
        for edge in dependencies:
            dep_type = edge["type"]
            by_type[dep_type] = by_type.get(dep_type, 0) + 1
            provenance = edge["provenance"]
            by_provenance[provenance] = by_provenance.get(provenance, 0) + 1
            operations_with_dependencies.add(edge["from_operation"])
            operations_with_dependencies.add(edge["to_operation"])
        return {
            "operation_count": self.operations_considered,
            "skipped_operations": self.operations_skipped,
            "dependency_count": len(dependencies),
            "by_type": {key: by_type[key] for key in sorted(by_type)},
            "by_provenance": {key: by_provenance.get(key, 0) for key in sorted(by_provenance)},
            "operations_with_dependencies": len(operations_with_dependencies),
            "read_accesses": self.read_accesses,
            "write_accesses": self.write_accesses,
            "tables_tracked": len(self.states),
            "foreign_key_tables": len(self.fk_children),
            "record_keys_tracked": self.record_key_total,
            "record_key_cap_hits": self.record_key_cap_hits,
            "key_set_cap_hits": self.key_set_cap_hits,
            "dynamic_operations_without_table": self.dynamic_without_table,
            "diagnostic_count": self.diagnostic_total,
            "limits": {
                "max_keys_per_access": self.key_cap,
                "max_record_keys_per_table": MAX_RECORD_KEYS_PER_TABLE,
                "max_record_keys_total": MAX_RECORD_KEYS_GLOBAL,
                "max_diagnostics": MAX_DIAGNOSTICS,
            },
        }


# ---------------------------------------------------------------------------
# Ordering and public entry point
# ---------------------------------------------------------------------------


def _ordered_operations(operations: list[Any], builder: _Builder) -> list[dict]:
    entries: list[tuple[Any, ...]] = []
    migration_first_index: dict[str, int] = {}
    migration_runner_order: dict[str, int] = {}
    for index, op in enumerate(operations):
        if not isinstance(op, dict):
            builder.operations_skipped += 1
            builder._diag(
                "invalid_operation_skipped",
                "warning",
                "skipped non-object operation entry",
                input_index=index,
            )
            continue
        migration_id = str(op.get("migration_id") or "")
        if migration_id not in migration_first_index:
            migration_first_index[migration_id] = index
        if migration_id not in migration_runner_order:
            for key in ("runner_order", "migration_order", "order_index", "migration_runner_order"):
                value = op.get(key)
                if isinstance(value, bool) or value is None:
                    continue
                if isinstance(value, int):
                    migration_runner_order[migration_id] = value
                    break
                if isinstance(value, str) and value.strip().isdigit():
                    migration_runner_order[migration_id] = int(value.strip())
                    break
        stream = _norm(op.get("stream") or op.get("database") or "")
        stream_rank = _STREAM_RANK.get(stream, len(STREAM_ORDER))
        stream_tiebreak = "" if stream in _STREAM_RANK else stream
        migration_order = migration_runner_order.get(migration_id, migration_first_index[migration_id])
        statement = _int_or_zero(op.get("statement_ordinal"))
        operation = _int_or_zero(op.get("operation_ordinal"))
        entries.append(
            (
                stream_rank,
                stream_tiebreak,
                migration_order,
                migration_id,
                statement,
                operation,
                index,
                op,
            )
        )
    entries.sort(key=lambda item: item[:7])
    return [entry[7] for entry in entries]


def build_dependencies(
    operations: list[dict],
    schema_catalog: dict | None = None,
    cfg: Any = None,
) -> dict:
    """Build deterministic static dependency edges between operations.

    Returns ``{"dependencies": [...], "diagnostics": [...], "stats": {...}}``.
    The function is read-only, uses only the standard library, and never
    reads migration files; ``schema_catalog`` only supplies foreign-key data.
    """
    ops = list(operations or [])
    builder = _Builder(schema_catalog, cfg)
    ordered = _ordered_operations(ops, builder)

    op_order: dict[str, int] = {}
    for index, op in enumerate(ordered):
        op_order.setdefault(builder._op_id_for(op), index)

    for op in ordered:
        builder.process_operation(op)

    # Deterministic human-meaningful ordering: earlier operation first, then
    # target operation, edge type, database, table, columns and stable id.
    dependencies = sorted(
        builder.dependencies,
        key=lambda edge: (
            op_order.get(edge["from_operation"], len(ordered) + 1),
            op_order.get(edge["to_operation"], len(ordered) + 1),
            edge["type"],
            edge["database"],
            edge["table"],
            tuple(edge["columns"]),
            edge["id"],
        ),
    )

    if builder.diagnostic_total > MAX_DIAGNOSTICS:
        builder.diagnostics.append(
            {
                "code": "diagnostics_truncated",
                "severity": "info",
                "message": "diagnostic list truncated to the configured bound",
                "omitted_count": builder.diagnostic_total - MAX_DIAGNOSTICS,
            }
        )

    stats = builder.build_stats(dependencies)
    return {
        "dependencies": dependencies,
        "diagnostics": builder.diagnostics,
        "stats": stats,
    }
