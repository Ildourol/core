"""End-to-end pipeline tests over synthetic fixture repositories.

These tests exercise `build`, `check`, query commands and the static analysis
contracts (golden lineage/override chain, conditional counterexample,
intermediate read dependency, composite/NULL keys, dynamic/unresolved SQL).
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

_INTEGRATION_DIR = Path(__file__).resolve().parent
_TESTS_DIR = _INTEGRATION_DIR.parent
for _p in (_TESTS_DIR, _INTEGRATION_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import support  # noqa: E402
import common  # noqa: E402
from common import IntegrationCase, numbers_for_keys, read_json, read_jsonl  # noqa: E402

PIPELINE_READY = common.pipeline_ready()


def _op_values(op: dict) -> list[str]:
    values: list[str] = []
    for assignment in op.get("assignments") or []:
        value = assignment.get("value") if isinstance(assignment, dict) else None
        if isinstance(value, dict):
            for key in ("value", "raw"):
                candidate = value.get(key)
                if candidate is not None:
                    values.append(str(candidate))
    return values


def _find_ops_for(rows: list[dict], migration_id: str, *, table: str | None = None, kind: str | None = None):
    out = []
    for op in rows:
        if op.get("migration_id") != migration_id:
            continue
        if not op.get("effective"):
            continue
        if table is not None and op.get("table") != table:
            continue
        if kind is not None and op.get("kind") != kind:
            continue
        out.append(op)
    return out


@unittest.skipUnless(PIPELINE_READY, "pipeline modules (parser/schema/storage/cli) not available yet")
class GoldenPipelineTests(IntegrationCase):
    def _lineage_repo(self) -> support.FixtureRepo:
        repo = support.FixtureRepo("golden/lineage_variant", schema=True)
        self.addCleanup(repo.close)
        self.build(repo)
        return repo

    def test_build_manifest_counts_artifacts_and_check_read_only(self) -> None:
        repo = self._lineage_repo()
        manifest = self.manifest(repo)
        cfg = repo.config()
        active = repo.active_sql_paths()
        self.assertEqual(manifest["schema_version"], 1)
        self.assertEqual(manifest["counts"]["files"], len(active))
        self.assertEqual(manifest["counts"]["files"], 4)
        self.assertEqual(manifest["counts"]["bytes"], sum(p.stat().st_size for p in active))
        self.assertEqual(manifest["corpus_digest"], support.lazy_import("migration_index.discovery").discover(cfg).corpus_digest())
        for required in ("migrations.jsonl", "operations.jsonl", "dependencies.jsonl", "findings.jsonl", "coverage.json"):
            self.assertIn(required, manifest["artifacts"])
            artifact_path = repo.generated_dir / required
            self.assertTrue(artifact_path.is_file(), f"artifact missing: {required}")
            artifact_bytes = artifact_path.read_bytes()
            info = manifest["artifacts"][required]
            self.assertEqual(info["bytes"], len(artifact_bytes))
            self.assertEqual(info["sha256"], support.sha256_bytes(artifact_bytes))
        # Canonical artifacts contain no absolute fixture paths.
        root_text = str(repo.root).replace("\\", "/")
        root_native = str(repo.root)
        manifest_text = (repo.generated_dir / "manifest.json").read_text(encoding="utf-8")
        self.assertNotIn(root_text, manifest_text)
        self.assertNotIn(root_native, manifest_text)
        ops_rows = self.operations_rows(repo)
        self.assertEqual(manifest["counts"]["operations"], len(ops_rows))
        self.assertEqual(manifest["counts"]["effective_operations"], sum(1 for o in ops_rows if o.get("effective")))
        self.assertEqual(
            manifest["counts"]["unresolved_operations"],
            sum(1 for o in ops_rows if o.get("parse_status") == "unresolved"),
        )
        migrations_text = (repo.generated_dir / "migrations.jsonl").read_text(encoding="utf-8")
        operations_text = (repo.generated_dir / "operations.jsonl").read_text(encoding="utf-8")
        self.assertNotIn(root_text, migrations_text)
        self.assertNotIn(root_text, operations_text)

        # check succeeds and never modifies generated/state/history or active SQL.
        generated_before = self.snapshot_tree(repo.generated_dir)
        state_before = self.snapshot_tree(repo.state_dir)
        history_before = self.snapshot_tree(repo.history_dir)
        sql_before = repo.snapshot_migration_bytes()
        self.cli_json(repo, "check")
        self.assertEqual(self.snapshot_tree(repo.generated_dir), generated_before)
        self.assertEqual(self.snapshot_tree(repo.state_dir), state_before)
        self.assertEqual(self.snapshot_tree(repo.history_dir), history_before)
        self.assertEqual(repo.snapshot_migration_bytes(), sql_before)

    def test_stats_list_queries_and_explain(self) -> None:
        repo = self._lineage_repo()
        stats = self.cli_json(repo, "stats")
        self.assertTrue(
            any(v == 4 for v in numbers_for_keys(stats, "file") + numbers_for_keys(stats, "migration")),
            stats,
        )
        listed = self.cli_json(repo, "list", "--database", "world")
        listed_text = json.dumps(listed)
        for name in (
            "20260102000001_world.sql",
            "20260102000002_world.sql",
            "20260102000003_world.sql",
        ):
            self.assertIn(name, listed_text)
        table = self.cli_json(repo, "table", "--database", "world", "--table", "creature_template")
        table_text = json.dumps(table)
        self.assertIn("creature_template", table_text)
        self.assertIn("1001", table_text)
        record = self.cli_json(
            repo,
            "record",
            "--database",
            "world",
            "--table",
            "creature_template",
            "--key",
            "entry=1001",
            "--column",
            "level",
        )
        record_text = json.dumps(record)
        self.assertIn("4800", record_text)
        column = self.cli_json(
            repo,
            "column",
            "--database",
            "world",
            "--table",
            "creature_template",
            "--column",
            "level",
        )
        self.assertIn("4800", json.dumps(column))
        ops = self.operations_rows(repo)
        target_ops = [
            o
            for o in ops
            if o.get("effective")
            and o.get("kind") == "update"
            and o.get("migration_id") in {"20260102000001_world", "20260102000002_world", "20260102000003_world"}
        ]
        self.assertEqual(len(target_ops), 3, target_ops)
        op_id = target_ops[-1]["id"]
        explained = self.cli_json(repo, "explain", "--operation", op_id)
        explain_text = json.dumps(explained)
        self.assertIn(op_id, explain_text)
        self.assertIn("20260102000003_world", explain_text)
        overrides = self.cli_json(repo, "overrides", "--database", "world")
        self.assertIn("sequential_override", json.dumps(overrides))
        conflicts = self.cli_json(repo, "conflicts")
        self.assertIsInstance(conflicts, dict)
        deps = self.cli_json(repo, "dependencies", "--migration", "20260102000001_world")
        self.assertIsInstance(deps, dict)
        coverage = self.cli_json(repo, "coverage")
        self.assertIsInstance(coverage, dict)

    def test_golden_three_write_lineage_two_override_edges_and_final_4800(self) -> None:
        repo = self._lineage_repo()
        expected = read_json(support.FIXTURES_DIR / "golden" / "lineage_variant" / "expected.json")
        migrations = self.migrations_rows(repo)
        paths = {m.get("path") for m in migrations}
        for step in expected["chain"]:
            self.assertIn(f"sql/migrations/{step['file']}", paths)
        ops = self.operations_rows(repo)
        by_migration = {}
        for step in expected["chain"]:
            found = _find_ops_for(ops, step["migration_id"], table="creature_template", kind="update")
            self.assertEqual(len(found), 1, f"expected one update op for {step['migration_id']}: {found!r}")
            values = _op_values(found[0])
            self.assertIn(str(step["value"]), values)
            by_migration[step["migration_id"]] = found[0]
            self.assertTrue(found[0].get("source", {}).get("statement_sha256"))
        # Override artifact / CLI shows exactly the two adjacent chain edges
        # (entry 1001.level: A -> B and B -> C).
        override_rows = self.overrides_rows(repo)
        override_jsonl_text = json.dumps(override_rows)
        if override_rows:
            top_edges = [
                r
                for r in override_rows
                if (r.get("kind") or r.get("type")) == "sequential_override"
                and r.get("table") == "creature_template"
                and r.get("column") == "level"
                and "1001" in json.dumps(r.get("key_values"))
            ]
            self.assertEqual(len(top_edges), 2, override_rows)
            pairs = {
                (edge.get("earlier_migration_id"), edge.get("later_migration_id"))
                for edge in top_edges
            }
            self.assertEqual(
                pairs,
                {
                    ("20260102000001_world", "20260102000002_world"),
                    ("20260102000002_world", "20260102000003_world"),
                },
            )
            self.assertIn("sequential_override", override_jsonl_text)
        cli_overrides = self.cli_json(repo, "overrides", "--database", "world")
        cli_override_edges = [
            d
            for d in support.iter_dicts(cli_overrides)
            if (d.get("kind") or d.get("type")) == "sequential_override"
            and d.get("table") == "creature_template"
            and d.get("column") == "level"
            and "1001" in json.dumps(d.get("key_values"))
        ]
        self.assertEqual(len(cli_override_edges), 2, cli_overrides)
        record = self.cli_json(
            repo,
            "record",
            "--database",
            "world",
            "--table",
            "creature_template",
            "--key",
            "entry=1001",
            "--column",
            "level",
        )
        record_text = json.dumps(record)
        self.assertIn(str(expected["final_value"]), record_text)
        # All earlier writes remain in lineage (nothing collapsed away).
        for step in expected["chain"]:
            self.assertIn(str(step["value"]), json.dumps(cli_overrides) + record_text)

    def test_correction_chain_fixture_schema_and_values(self) -> None:
        with support.FixtureRepo("golden/correction_chain", schema=True) as repo:
            self.build(repo)
            ops = self.operations_rows(repo)
            expected = read_json(support.FIXTURES_DIR / "golden" / "correction_chain" / "expected.json")
            for step in expected["chain"]:
                found = _find_ops_for(ops, step["migration_id"], table="creature_template", kind="update")
                self.assertEqual(len(found), 1, found)
                self.assertIn(str(step["value"]), _op_values(found[0]))
                selector = found[0]["selector"]
                self.assertIn(selector.get("type"), ("exact_single_key", "predicate"))
                if selector.get("type") == "exact_single_key":
                    self.assertEqual(selector.get("key_columns"), ["entry"])
                    self.assertEqual(selector.get("evidence"), "schema")
            record = self.cli_json(
                repo,
                "record",
                "--database",
                "world",
                "--table",
                "creature_template",
                "--key",
                "entry=1001",
                "--column",
                "level",
            )
            self.assertIn(str(expected["final_value"]), json.dumps(record))


@unittest.skipUnless(PIPELINE_READY, "pipeline modules not available yet")
class CounterexampleAndDependencyTests(IntegrationCase):
    def test_conditional_counterexample_is_not_proven_override(self) -> None:
        with support.FixtureRepo("conditional_counterexample", schema=True) as repo:
            self.build(repo)
            ops = self.operations_rows(repo)
            second_ops = [
                o
                for o in ops
                if o.get("migration_id") == "20260301000002_world"
                and o.get("effective")
                and o.get("kind") == "update"
            ]
            self.assertEqual(len(second_ops), 1, second_ops)
            # The later conditional write (WHERE level = 20) must not be a
            # proven unconditional sequential_override of the first write.
            override_rows = [r for r in self.overrides_rows(repo) if "3001" in json.dumps(r)]
            for row in override_rows:
                kind = row.get("kind") or row.get("type") or row.get("override_kind")
                self.assertNotEqual(
                    kind,
                    "sequential_override",
                    f"conditional later write incorrectly classified as proven sequential_override: {row!r}",
                )
            cli_overrides = self.cli_json(repo, "overrides", "--database", "world")
            relevant_overrides = [
                d for d in support.iter_dicts(cli_overrides) if "3001" in json.dumps(d) and "level" in json.dumps(d)
            ]
            self.assertFalse(
                any((d.get("kind") or d.get("type")) == "sequential_override" for d in relevant_overrides),
                relevant_overrides,
            )
            # The final assignment carries conditional evidence, not static_exact proof.
            record = self.cli_json(
                repo,
                "record",
                "--database",
                "world",
                "--table",
                "creature_template",
                "--key",
                "entry=3001",
                "--column",
                "level",
            )
            record_text = json.dumps(record)
            self.assertIn("25", record_text)
            finals = [
                d
                for d in support.iter_dicts(record)
                if d.get("column") == "level"
                and d.get("migration_id") == "20260301000002_world"
                and "value" in d
            ]
            self.assertTrue(finals, f"final assignment for conditional write missing: {record!r}")
            self.assertEqual(finals[-1].get("evidence"), "static_conditional", finals[-1])
            # Removing migration 1 must not be offered as a proven safe candidate.
            audit_path = repo.root / "conditional_audit.json"
            self.cli_json(repo, "consolidation", "audit", "--output", str(audit_path))
            audit = read_json(audit_path)
            candidates = [
                d
                for d in support.iter_dicts(audit)
                if isinstance(d.get("files"), list) and d.get("id", "").startswith("cand_")
            ]
            for cand in candidates:
                files = cand.get("files") or []
                if any("20260301000001_world.sql" in str(f) for f in files):
                    self.assertFalse(
                        cand.get("proof_status") == "proven"
                        and cand.get("type") in ("fully_superseded_file", "correction_chain")
                        and not cand.get("blockers"),
                        f"conditional counterexample offered as proven removable: {cand!r}",
                    )

    def test_intermediate_read_creates_dependency_and_blocks_removal_candidate(self) -> None:
        with support.FixtureRepo("intermediate_read", schema=True) as repo:
            self.build(repo)
            deps = self.cli_json(repo, "dependencies", "--migration", "20260701000001_world")
            all_edges = [
                d
                for d in support.iter_dicts(deps)
                if d.get("type") == "read_after_write"
                or d.get("dependency_type") == "read_after_write"
            ]
            self.assertTrue(all_edges, f"read_after_write dependency missing: {deps!r}")
            matching = [
                e
                for e in all_edges
                if e.get("from_migration") == "20260701000001_world"
                and e.get("to_migration") == "20260701000002_world"
                and (e.get("table") in (None, "creature_template"))
            ]
            self.assertTrue(matching, f"expected A->B read_after_write edge, got {all_edges!r}")
            self.assertTrue(any(e.get("provenance") in ("proven", None) for e in matching))
            # Override edge for A->C records intervening read evidence.
            override_rows = [r for r in self.overrides_rows(repo) if "7001" in json.dumps(r)]
            text = json.dumps(override_rows)
            if override_rows:
                self.assertIn("intervening_read", text)
            # Consolidation must not report migration A as a proven removable file.
            audit_path = repo.root / "intermediate_audit.json"
            self.cli_json(repo, "consolidation", "audit", "--output", str(audit_path))
            audit = read_json(audit_path)
            candidates = [
                d
                for d in support.iter_dicts(audit)
                if isinstance(d.get("files"), list) and str(d.get("id", "")).startswith("cand_")
            ]
            for cand in candidates:
                files = cand.get("files") or []
                touches_a = any("20260701000001_world.sql" in str(f) for f in files)
                if not touches_a:
                    continue
                self.assertFalse(
                    cand.get("proof_status") == "proven"
                    and cand.get("type") == "fully_superseded_file"
                    and not cand.get("blockers"),
                    f"migration A offered as proven removable despite intervening read: {cand!r}",
                )

    def test_arithmetic_update_is_expression_not_static_literal_override(self) -> None:
        with support.FixtureRepo("arithmetic_update", schema=True) as repo:
            self.build(repo)
            ops = self.operations_rows(repo)
            found = _find_ops_for(ops, "20260401000002_world", table="creature_template", kind="update")
            self.assertEqual(len(found), 1, found)
            op = found[0]
            assignments = op.get("assignments") or []
            self.assertTrue(assignments, op)
            value = assignments[0].get("value") or {}
            self.assertEqual(value.get("kind"), "expression", value)
            raw_or_value = f"{value.get('raw')} {value.get('value')}"
            self.assertIn("+", raw_or_value)
            self.assertIn("level", raw_or_value)

    def test_insert_created_later_updated_and_composite_null_cases(self) -> None:
        with support.FixtureRepo("insert_created", schema=True) as repo:
            self.build(repo)
            ops = self.operations_rows(repo)
            insert_ops = [
                o
                for o in ops
                if o.get("migration_id") == "20260202000001_world" and o.get("effective") and o.get("kind") == "insert"
            ]
            self.assertEqual(len(insert_ops), 1, insert_ops)
            insert_info = insert_ops[0].get("insert")
            self.assertIsInstance(insert_info, dict)
            self.assertGreaterEqual(insert_info.get("row_count", 0), 2)
            record = self.cli_json(
                repo,
                "record",
                "--database",
                "world",
                "--table",
                "creature_custom",
                "--key",
                "guid=501",
                "--column",
                "level",
            )
            self.assertIn("15", json.dumps(record))
            # Insert precedes the later update in lineage ordering.
            rows = self.lineage_rows(repo)
            if rows:
                touches_501 = [r for r in rows if "501" in json.dumps(r) and "level" in json.dumps(r)]
                if touches_501:
                    ordered = json.dumps(touches_501)
                    self.assertIn("insert", ordered)
                    self.assertIn("update", ordered)

        with support.FixtureRepo("composite_null", schema=True) as repo:
            self.build(repo)
            ops = self.operations_rows(repo)
            exact = _find_ops_for(ops, "20260601000002_world", table="creature_loot_template", kind="update")
            self.assertEqual(len(exact), 1, exact)
            selector = exact[0]["selector"]
            self.assertEqual(selector.get("type"), "exact_composite_key", selector)
            self.assertEqual([str(c) for c in selector.get("key_columns") or []], ["item", "entry"] if selector.get("key_columns") == ["item", "entry"] else ["entry", "item"])
            key_values = [str((v.get("value") if isinstance(v, dict) else v)) for v in selector.get("key_values") or []]
            self.assertEqual(set(key_values), {"100", "200"})
            self.assertEqual(selector.get("evidence"), "schema")
            null_assign = _find_ops_for(ops, "20260601000003_world", table="creature_loot_template", kind="update")
            self.assertEqual(len(null_assign), 1, null_assign)
            value = null_assign[0]["assignments"][0]["value"]
            self.assertEqual(value.get("kind"), "null", value)
            null_pred = _find_ops_for(ops, "20260601000004_world", table="creature_loot_template", kind="update")
            self.assertEqual(len(null_pred), 1, null_pred)
            self.assertNotIn(
                null_pred[0]["selector"].get("type"),
                ("exact_single_key", "exact_composite_key"),
                null_pred[0]["selector"],
            )
            self.assertEqual(null_pred[0]["selector"].get("evidence"), "where")
            no_pk = _find_ops_for(ops, "20260601000004_world", table="no_pk_table", kind="update")
            self.assertEqual(len(no_pk), 1, no_pk)
            self.assertNotIn(
                no_pk[0]["selector"].get("type"),
                ("exact_single_key", "exact_composite_key"),
                no_pk[0]["selector"],
            )
            catalog_path = repo.generated_dir / "schema_catalog.json"
            if catalog_path.is_file():
                catalog = read_json(catalog_path)
                world_tables = catalog.get("world", {}).get("tables", catalog.get("world", {}))
                if isinstance(world_tables, dict) and "creature_loot_template" in world_tables:
                    self.assertEqual(world_tables["creature_loot_template"].get("primary_key"), ["entry", "item"])
                if isinstance(world_tables, dict) and "no_pk_table" in world_tables:
                    self.assertEqual(world_tables["no_pk_table"].get("primary_key"), [])

    def test_delete_reinsert_replace_and_upsert(self) -> None:
        with support.FixtureRepo("delete_reinsert", schema=True) as repo:
            self.build(repo)
            ops = self.operations_rows(repo)
            kinds = {o.get("kind") for o in ops if o.get("effective")}
            for required in ("insert", "delete", "replace"):
                self.assertIn(required, kinds)
            upsert = _find_ops_for(ops, "20260501000004_world", table="creature_custom")
            self.assertTrue(upsert, "upsert operation missing")
            self.assertTrue(any(o.get("kind") == "insert" for o in upsert), upsert)
            create = self.cli_json(
                repo,
                "record",
                "--database",
                "world",
                "--table",
                "creature_custom",
                "--key",
                "guid=601",
                "--column",
                "level",
            )
            self.assertIn("15", json.dumps(create))
            upsert_record = self.cli_json(
                repo,
                "record",
                "--database",
                "world",
                "--table",
                "creature_custom",
                "--key",
                "guid=602",
                "--column",
                "level",
            )
            self.assertIn("25", json.dumps(upsert_record))
            marker_text = json.dumps(self.overrides_rows(repo)) + json.dumps(self.findings_rows(repo)) + json.dumps(self.lineage_rows(repo))
            self.assertIn("delete_reinsert", marker_text)


@unittest.skipUnless(PIPELINE_READY, "pipeline modules not available yet")
class UnresolvedAndSchemaTests(IntegrationCase):
    def test_dynamic_unresolved_and_opaque_statements_preserve_operations_spans_and_coverage(self) -> None:
        with support.FixtureRepo(schema=True) as repo:
            repo.copy_fixture("dynamic_unresolved")
            repo.copy_fixture("unsupported_opaque")
            self.build(repo)
            migrations = self.migrations_rows(repo)
            operations = self.operations_rows(repo)
            migration_paths = {m.get("path") for m in migrations}
            self.assertEqual(len(migration_paths), 5)  # schema setup + 2 dynamic + 2 opaque
            for path in migration_paths:
                file_ops = [o for o in operations if o.get("path") == path]
                self.assertTrue(file_ops, f"migration file dropped without operations: {path}")
            # Every operation preserves a bounded excerpt and a source span.
            for op in operations:
                self.assertLessEqual(len(op.get("raw_excerpt") or ""), 240)
                source = op.get("source") or {}
                for key in ("start_line", "end_line", "start_offset", "end_offset", "statement_sha256"):
                    self.assertIn(key, source, f"missing source field {key} in {op.get('id')}")
            # Dynamic SQL constructs are indexed as separate operations.
            dynamic_path = "sql/migrations/20260801000001_world.sql"
            dynamic_kinds = {o.get("kind") for o in operations if o.get("path") == dynamic_path}
            self.assertTrue(
                {"set_variable", "prepare", "execute", "deallocate"} & dynamic_kinds,
                f"dynamic SQL operations missing: {dynamic_kinds}",
            )
            self.assertTrue({"prepare", "execute"} <= dynamic_kinds or "unresolved" in dynamic_kinds, dynamic_kinds)
            # Variable assignment is symbolic.
            variable_ops = [
                o
                for o in operations
                if o.get("path") == "sql/migrations/20260801000002_world.sql"
                and o.get("effective")
                and o.get("kind") == "update"
            ]
            self.assertEqual(len(variable_ops), 1, variable_ops)
            var_value = variable_ops[0]["assignments"][0]["value"]
            self.assertIn(var_value.get("kind"), ("variable", "expression"), var_value)
            self.assertIn("fixture_level", json.dumps(var_value))
            self.assertEqual(variable_ops[0].get("confidence"), "static_symbolic")
            # Opaque statement and malformed syntax still have operations.
            opaque_ops = [o for o in operations if o.get("path") == "sql/migrations/20260901000001_world.sql"]
            self.assertTrue(opaque_ops)
            self.assertTrue(any("OPTIMIZE" in (o.get("raw_excerpt") or "").upper() or "OPTIMIZE" in json.dumps(o).upper() for o in opaque_ops), opaque_ops)
            malformed_ops = [o for o in operations if o.get("path") == "sql/migrations/20260901000002_world.sql"]
            self.assertTrue(malformed_ops)
            self.assertTrue(
                any(o.get("parse_status") == "unresolved" for o in malformed_ops),
                malformed_ops,
            )
            self.assertTrue(any("FROBNICATE" in json.dumps(o).upper() for o in malformed_ops))
            # Manifest counts and coverage expose the incomplete coverage.
            manifest = self.manifest(repo)
            self.assertGreaterEqual(manifest["counts"]["unresolved_operations"], 1)
            coverage_json_path = repo.generated_dir / "coverage.json"
            self.assertTrue(coverage_json_path.is_file())
            coverage_doc = read_json(coverage_json_path)
            self.assertEqual(coverage_doc.get("schema_version"), 1)
            self.assertIn("limitations", coverage_doc)
            self.assertTrue(any(v > 0 for v in numbers_for_keys(coverage_doc, "unresolved")), coverage_doc)
            coverage_cli = self.cli_json(repo, "coverage")
            self.assertTrue(
                any(v > 0 for v in numbers_for_keys(coverage_cli, "unresolved")),
                coverage_cli,
            )
            findings = self.findings_rows(repo)
            if findings:
                categories = {f.get("category") for f in findings}
                self.assertTrue(
                    categories & {"unresolved_operation", "dynamic_sql_unresolved", "coverage_gap"},
                    f"unresolved fixture findings missing: {categories}",
                )
            conflicts = self.cli_json(repo, "conflicts")
            self.assertIsInstance(conflicts, dict)
            # Explain works for an unresolved operation without crashing.
            unresolved_op = next(o for o in malformed_ops if o.get("parse_status") == "unresolved")
            explained = self.cli_json(repo, "explain", "--operation", unresolved_op["id"])
            self.assertIn(unresolved_op["id"], json.dumps(explained))

    def test_baseline_schema_fixture_files_prove_keys(self) -> None:
        with support.FixtureRepo(schema=True) as repo:
            repo.write_migration(
                "20260201000001",
                "characters",
                "-- SYNTHETIC FIXTURE: baseline characters schema proves primary key.\n"
                "UPDATE `characters` SET `name` = 'FixtureName' WHERE `guid` = 1;",
            )
            repo.write_migration(
                "20260201000002",
                "logon",
                "-- SYNTHETIC FIXTURE: baseline logon unique key proves exact selector.\n"
                "UPDATE `account` SET `username` = 'fixture' WHERE `username` = 'old';",
            )
            self.build(repo)
            ops = self.operations_rows(repo)
            char_op = _find_ops_for(ops, "20260201000001_characters", table="characters", kind="update")
            self.assertEqual(len(char_op), 1, char_op)
            char_sel = char_op[0]["selector"]
            self.assertEqual(char_sel.get("type"), "exact_single_key", char_sel)
            self.assertEqual(char_sel.get("key_columns"), ["guid"])
            self.assertEqual(char_sel.get("key_kind"), "primary")
            self.assertEqual(char_sel.get("evidence"), "schema")
            logon_op = _find_ops_for(ops, "20260201000002_logon", table="account", kind="update")
            self.assertEqual(len(logon_op), 1, logon_op)
            logon_sel = logon_op[0]["selector"]
            self.assertEqual(logon_sel.get("type"), "exact_single_key", logon_sel)
            self.assertEqual(logon_sel.get("key_columns"), ["username"])
            self.assertEqual(logon_sel.get("key_kind"), "unique")
            self.assertEqual(logon_sel.get("evidence"), "schema")
            catalog_path = repo.generated_dir / "schema_catalog.json"
            if catalog_path.is_file():
                catalog = read_json(catalog_path)
                chars_tables = catalog.get("characters", {}).get("tables", catalog.get("characters", {}))
                self.assertIn("characters", chars_tables)
                self.assertEqual(chars_tables["characters"].get("source"), "baseline")


if __name__ == "__main__":
    unittest.main()
