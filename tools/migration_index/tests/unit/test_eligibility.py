"""Unit tests for fail-closed deployment eligibility (owner A19)."""

from __future__ import annotations

from copy import deepcopy
import inspect
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from migration_index import eligibility
from migration_index.config import Config
from migration_index.eligibility import (
    EligibilityError,
    SUPPORTED_DEPLOYMENT_SCOPES,
    assess_file,
    assess_paths,
    default_manifest,
    load_eligibility,
    placement_dependencies_proven,
    validate_eligibility,
)

DEFAULT_SHA = "a" * 64
OTHER_SHA = "b" * 64
VALID_PATH = "sql/migrations/20260101000000_world.sql"
TODAY = "2026-12-19"
REPO_ROOT = Path(__file__).resolve().parents[4]


def make_valid_entry(sha: str = DEFAULT_SHA, **overrides: object) -> dict:
    entry = {
        "native_id": "20260101000000",
        "database": "world",
        "sha256": sha,
        "status": "unreleased-confirmed",
        "evidence": "Owner reviewed static SQL and dependency analysis; synthetic fixture.",
        "owner_attestation": {
            "actor": "fixture-owner-not-real",
            "date": "2026-12-18",
            "statement": "Synthetic fixture attestation; not a real migration approval.",
        },
        "supported_deployment_scope": "solo-gm-realm",
        "upgrade_compatibility": {
            "checked": True,
            "starting_points": ["fresh-install"],
            "contains_id": False,
            "placement_dependencies": "no supported starting point depends on original placement",
        },
        "assessed_at": "2026-12-18",
        "expires": "2027-01-01",
    }
    entry.update(overrides)
    return entry


def make_manifest(*entries: tuple[str, dict]) -> dict:
    return {
        "schema_version": 1,
        "migrations": {path: entry for path, entry in entries},
    }


class EligibilityTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        (self.tmp / ".migration-index-fixture").write_text("fixture\n", encoding="utf-8", newline="\n")
        self.cfg = Config(repo_root=self.tmp, fixture_mode=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write_manifest(self, data: object) -> None:
        path = self.cfg.eligibility_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(data, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    def write_raw(self, text: str) -> None:
        path = self.cfg.eligibility_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def write_bytes(self, data: bytes) -> None:
        path = self.cfg.eligibility_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def assert_blocked(
        self,
        result: dict,
        expected_reason: str,
        *,
        exact_status: bool = True,
    ) -> None:
        self.assertFalse(result["eligible"])
        self.assertIn(expected_reason, result["reasons"])
        if exact_status:
            self.assertEqual(result["status"], expected_reason)


class DefaultAndFixtureTests(EligibilityTestCase):
    def test_repo_default_manifest_is_empty_and_fail_closed(self) -> None:
        cfg = Config(repo_root=REPO_ROOT)
        self.assertEqual(cfg.eligibility_rel, "tools/migration_index/eligibility.json")
        data = load_eligibility(cfg)
        self.assertEqual(data, {"schema_version": 1, "migrations": {}})
        self.assertEqual(validate_eligibility(data, cfg), [])
        result = assess_file(VALID_PATH, DEFAULT_SHA, cfg, data=data, today=TODAY)
        self.assert_blocked(result, "missing_manifest_entry")
        self.assertIsNone(result["attested_sha256"])

    def test_fixture_temp_config_is_isolated(self) -> None:
        self.assertTrue(self.cfg.fixture_mode)
        self.assertEqual(self.cfg.repo_root, self.tmp.resolve())
        self.assertTrue((self.cfg.repo_root / ".migration-index-fixture").is_file())
        self.assertTrue(str(self.cfg.eligibility_path).startswith(str(self.cfg.repo_root)))
        self.assertFalse(str(self.cfg.eligibility_path).startswith(str(REPO_ROOT.resolve())) and self.cfg.repo_root == REPO_ROOT.resolve())

    def test_missing_manifest_returns_default_and_blocks(self) -> None:
        self.assertFalse(self.cfg.eligibility_path.exists())
        data = load_eligibility(self.cfg)
        self.assertEqual(data, default_manifest())
        self.assertEqual(validate_eligibility(data, self.cfg), [])
        result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
        self.assert_blocked(result, "missing_manifest_entry")
        self.assertEqual(result["evidence"]["today"], TODAY)
        self.assertEqual(result["evidence"]["requested_sha256"], DEFAULT_SHA)


class EligibleTests(EligibilityTestCase):
    def test_exact_valid_attestation_is_eligible(self) -> None:
        self.write_manifest(make_manifest((VALID_PATH, make_valid_entry())))
        data = load_eligibility(self.cfg)
        self.assertEqual(validate_eligibility(data, self.cfg), [])
        result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, data=data, today=TODAY)
        self.assertTrue(result["eligible"])
        self.assertEqual(result["status"], "eligible")
        self.assertEqual(result["reasons"], [])
        self.assertEqual(result["attested_sha256"], DEFAULT_SHA)
        self.assertEqual(result["evidence"]["path"], VALID_PATH)
        self.assertEqual(result["evidence"]["manifest_status"], "unreleased-confirmed")
        self.assertEqual(result["evidence"]["today"], TODAY)
        self.assertEqual(result["evidence"]["manifest_validation_errors"], [])

    def test_assess_file_without_data_loads_manifest(self) -> None:
        self.write_manifest(make_manifest((VALID_PATH, make_valid_entry())))
        result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
        self.assertTrue(result["eligible"])

    def test_assessment_timestamp_variants_accepted(self) -> None:
        for assessed_at in (
            "2026-12-18",
            "2026-12-18T23:59:59Z",
            "2026-12-18T10:00:00+02:00",
        ):
            with self.subTest(assessed_at=assessed_at):
                entry = make_valid_entry(assessed_at=assessed_at)
                self.write_manifest(make_manifest((VALID_PATH, entry)))
                result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
                self.assertTrue(result["eligible"], result["reasons"])

    def test_expires_equal_today_is_still_fresh(self) -> None:
        self.write_manifest(make_manifest((VALID_PATH, make_valid_entry(expires=TODAY))))
        result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
        self.assertTrue(result["eligible"], result["reasons"])

    def test_expires_null_or_absent_allowed(self) -> None:
        for entry in (
            make_valid_entry(expires=None),
            {k: v for k, v in make_valid_entry().items() if k != "expires"},
        ):
            with self.subTest(entry_keys=sorted(entry)):
                self.write_manifest(make_manifest((VALID_PATH, entry)))
                result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
                self.assertTrue(result["eligible"], result["reasons"])

    def test_empty_starting_points_allowed_when_compatibility_checked(self) -> None:
        entry = make_valid_entry()
        entry["upgrade_compatibility"]["starting_points"] = []
        self.write_manifest(make_manifest((VALID_PATH, entry)))
        result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
        self.assertTrue(result["eligible"], result["reasons"])

    def test_supported_scope_constant(self) -> None:
        self.assertIn("solo-gm-realm", SUPPORTED_DEPLOYMENT_SCOPES)


class BlockingStatusTests(EligibilityTestCase):
    def test_applied_distributed_unknown_blocked(self) -> None:
        for status in ("applied", "distributed", "unknown"):
            with self.subTest(status=status):
                entry = make_valid_entry(status=status)
                self.write_manifest(make_manifest((VALID_PATH, entry)))
                data = load_eligibility(self.cfg)
                self.assertEqual(validate_eligibility(data, self.cfg), [])
                result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, data=data, today=TODAY)
                self.assert_blocked(result, f"status_{status}")

    def test_invalid_status_blocked(self) -> None:
        entry = make_valid_entry(status="eligible-please")
        self.write_manifest(make_manifest((VALID_PATH, entry)))
        result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
        self.assert_blocked(result, "invalid_status")
        self.assertIn("manifest_invalid", result["reasons"])

    def test_missing_status_blocked(self) -> None:
        entry = make_valid_entry()
        del entry["status"]
        self.write_manifest(make_manifest((VALID_PATH, entry)))
        result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
        self.assert_blocked(result, "status_missing")
        self.assertIn("manifest_invalid", result["reasons"])


class AttestationEvidenceTests(EligibilityTestCase):
    def test_missing_or_empty_evidence_blocked(self) -> None:
        for value in (None, "", "   ", 42):
            with self.subTest(value=value):
                entry = make_valid_entry(evidence=value)
                self.write_manifest(make_manifest((VALID_PATH, entry)))
                result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
                self.assert_blocked(result, "evidence_missing")
        entry = make_valid_entry()
        del entry["evidence"]
        self.write_manifest(make_manifest((VALID_PATH, entry)))
        result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
        self.assert_blocked(result, "evidence_missing")

    def test_missing_attestation_blocked(self) -> None:
        entry = make_valid_entry()
        del entry["owner_attestation"]
        self.write_manifest(make_manifest((VALID_PATH, entry)))
        result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
        self.assert_blocked(result, "owner_attestation_missing")
        self.assertIn("manifest_invalid", result["reasons"])

    def test_empty_attestation_fields_blocked(self) -> None:
        cases = [
            ("actor", "", "owner_attestation_actor_missing"),
            ("actor", None, "owner_attestation_actor_missing"),
            ("date", "", "owner_attestation_date_missing"),
            ("date", None, "owner_attestation_date_missing"),
            ("date", "not-a-date", "owner_attestation_date_invalid"),
            ("date", "2026-02-30", "owner_attestation_date_invalid"),
            ("date", "2026-12-19T10:00:00Z", "owner_attestation_date_invalid"),
            ("statement", "   ", "owner_attestation_statement_missing"),
            ("statement", None, "owner_attestation_statement_missing"),
        ]
        for field, value, reason in cases:
            with self.subTest(field=field, value=value):
                entry = make_valid_entry()
                entry["owner_attestation"][field] = value
                self.write_manifest(make_manifest((VALID_PATH, entry)))
                result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
                self.assert_blocked(result, reason)

    def test_future_owner_attestation_date_blocked(self) -> None:
        entry = make_valid_entry()
        entry["owner_attestation"]["date"] = "2026-12-20"
        self.write_manifest(make_manifest((VALID_PATH, entry)))
        result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
        self.assert_blocked(result, "owner_attestation_date_in_future")


class HashBindingTests(EligibilityTestCase):
    def test_hash_mismatch_blocked(self) -> None:
        self.write_manifest(make_manifest((VALID_PATH, make_valid_entry(sha=DEFAULT_SHA))))
        result = assess_file(VALID_PATH, OTHER_SHA, self.cfg, today=TODAY)
        self.assert_blocked(result, "sha256_mismatch")
        self.assertEqual(result["attested_sha256"], DEFAULT_SHA)
        self.assertEqual(result["evidence"]["requested_sha256"], OTHER_SHA)

    def test_invalid_attested_hash_blocked(self) -> None:
        for bad in ("A" * 64, "a" * 63, "g" * 64, 123):
            with self.subTest(bad=bad):
                entry = make_valid_entry(sha=bad)
                self.write_manifest(make_manifest((VALID_PATH, entry)))
                result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
                self.assert_blocked(result, "invalid_attested_sha256")
        entry = make_valid_entry()
        del entry["sha256"]
        self.write_manifest(make_manifest((VALID_PATH, entry)))
        result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
        self.assert_blocked(result, "invalid_attested_sha256")

    def test_invalid_requested_hash_blocked(self) -> None:
        self.write_manifest(make_manifest((VALID_PATH, make_valid_entry())))
        for bad in ("A" * 64, "a" * 63, "z" * 64, ""):
            with self.subTest(bad=bad):
                result = assess_file(VALID_PATH, bad, self.cfg, today=TODAY)
                self.assert_blocked(result, "invalid_sha256")
                self.assertFalse(result["eligible"])


class UpgradeCompatibilityTests(EligibilityTestCase):
    def _assess_uc(self, **changes: object) -> dict:
        entry = make_valid_entry()
        for key, value in changes.items():
            if value is _MISSING:
                entry["upgrade_compatibility"].pop(key, None)
            else:
                entry["upgrade_compatibility"][key] = value
        self.write_manifest(make_manifest((VALID_PATH, entry)))
        return assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)

    def test_checked_required_true(self) -> None:
        for value in (False, None, "true", 1, _MISSING):
            with self.subTest(value=value):
                result = self._assess_uc(checked=_MISSING if value is _MISSING else value)
                self.assert_blocked(result, "upgrade_compatibility_not_checked")

    def test_contains_id_required_false(self) -> None:
        result = self._assess_uc(contains_id=True)
        self.assert_blocked(result, "upgrade_compatibility_contains_id")
        for value in (None, "false", 0, _MISSING):
            with self.subTest(value=value):
                result = self._assess_uc(contains_id=_MISSING if value is _MISSING else value)
                self.assert_blocked(result, "upgrade_compatibility_contains_id_invalid")

    def test_starting_points_shape(self) -> None:
        for value in (None, "fresh", ["fresh", ""], ["fresh", 3], 7, _MISSING):
            with self.subTest(value=value):
                result = self._assess_uc(starting_points=_MISSING if value is _MISSING else value)
                self.assert_blocked(result, "upgrade_compatibility_starting_points_invalid")

    def test_placement_dependencies_must_be_proven(self) -> None:
        for value in (
            "",
            "   ",
            None,
            "unknown",
            "none - actually unknown",
            "depends on original placement",
            "not proven: no supported starting point depends on original placement",
            "pending review",
            _MISSING,
        ):
            with self.subTest(value=value):
                result = self._assess_uc(
                    placement_dependencies=_MISSING if value is _MISSING else value
                )
                self.assert_blocked(result, "placement_dependencies_unproven")

    def test_proven_placement_values(self) -> None:
        accepted = [
            "none",
            "No supported starting point depends on original placement",
            "no supported starting points depend on original placement",
            "none: checked every supported starting point; independent",
            "proven: placement independent",
            "proven - no dependency on original placement",
        ]
        for value in accepted:
            with self.subTest(value=value):
                self.assertTrue(placement_dependencies_proven(value), value)
                result = self._assess_uc(placement_dependencies=value)
                self.assertTrue(result["eligible"], result["reasons"])

    def test_rejected_placement_values_helper(self) -> None:
        rejected = [
            None,
            3,
            "",
            "unknown",
            "no supported starting point depends on original placement, unknown",
            "not checked",
            "depends on original placement",
            "no placement proof yet",
        ]
        for value in rejected:
            with self.subTest(value=value):
                self.assertFalse(placement_dependencies_proven(value), value)

    def test_missing_upgrade_compatibility_blocked(self) -> None:
        entry = make_valid_entry()
        del entry["upgrade_compatibility"]
        self.write_manifest(make_manifest((VALID_PATH, entry)))
        result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
        self.assert_blocked(result, "upgrade_compatibility_missing")
        self.assertIn("manifest_invalid", result["reasons"])


_MISSING = object()


class FreshnessTests(EligibilityTestCase):
    def test_expired_assessment_blocked(self) -> None:
        self.write_manifest(make_manifest((VALID_PATH, make_valid_entry(expires="2026-12-18"))))
        result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
        self.assert_blocked(result, "eligibility_expired")
        self.assertIn("eligibility_expired", result["reasons"])

    def test_invalid_expires_blocked(self) -> None:
        for value in ("", "tomorrow", "2026-02-30", "2026-12-19T00:00:00Z", 20261219):
            with self.subTest(value=value):
                self.write_manifest(make_manifest((VALID_PATH, make_valid_entry(expires=value))))
                result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
                self.assert_blocked(result, "expires_invalid")
                self.assertIn("manifest_invalid", result["reasons"])

    def test_assessed_at_invalid_or_future_blocked(self) -> None:
        for value in ("", None, "2026-1-1", "not-a-date", "2026-12-18T10:00:00", 42):
            with self.subTest(value=value):
                self.write_manifest(make_manifest((VALID_PATH, make_valid_entry(assessed_at=value))))
                result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
                self.assert_blocked(result, "assessed_at_invalid")
        self.write_manifest(make_manifest((VALID_PATH, make_valid_entry(assessed_at="2026-12-20"))))
        result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
        self.assert_blocked(result, "assessed_at_in_future")

    def test_today_parameter_must_be_iso_date(self) -> None:
        self.write_manifest(make_manifest((VALID_PATH, make_valid_entry())))
        with self.assertRaises(ValueError):
            assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today="2026/12/19")


class ScopeAndPathTests(EligibilityTestCase):
    def test_unsupported_and_missing_scope_blocked(self) -> None:
        for scope, reason in (
            ("", "deployment_scope_missing"),
            (None, "deployment_scope_missing"),
            ("public-multi-realm", "deployment_scope_unsupported"),
            ("solo-gm-realm ", "deployment_scope_unsupported"),
            ("SOLO-GM-REALM", "deployment_scope_unsupported"),
        ):
            with self.subTest(scope=scope):
                self.write_manifest(make_manifest((VALID_PATH, make_valid_entry(supported_deployment_scope=scope))))
                result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
                self.assert_blocked(result, reason)
                self.assertIn("manifest_invalid", result["reasons"])

    def test_invalid_active_paths_blocked_in_assess_file(self) -> None:
        self.write_manifest(make_manifest((VALID_PATH, make_valid_entry())))
        bad_paths = [
            "sql/migrations/../escape_world.sql",
            "sql/migrations/nested/20260101000000_world.sql",
            "sql/migrations/old_migrations/20260101000000_world.sql",
            "/abs/20260101000000_world.sql",
            "C:/tmp/20260101000000_world.sql",
            "sql/migrations/20260101000000_world.txt",
            "sql/migrations/20260101000000_world_db_updates.sql",
            "other/20260101000000_world.sql",
            "",
        ]
        for path in bad_paths:
            with self.subTest(path=path):
                result = assess_file(path, DEFAULT_SHA, self.cfg, today=TODAY)
                self.assertFalse(result["eligible"])
                self.assertEqual(result["status"], "invalid_path")
                self.assertIn("invalid_path", result["reasons"])
                self.assertIn("path_error", result["evidence"])
                self.assertIsNone(result["attested_sha256"])


class ValidationTests(EligibilityTestCase):
    def test_validate_valid_manifest_returns_no_errors(self) -> None:
        data = make_manifest((VALID_PATH, make_valid_entry()))
        self.assertEqual(validate_eligibility(data, self.cfg), [])

    def test_validate_schema_version_and_shape(self) -> None:
        self.assertIn("root", validate_eligibility([], self.cfg)[0])  # type: ignore[arg-type]
        errs = validate_eligibility({"schema_version": 2, "migrations": {}}, self.cfg)
        self.assertTrue(any("schema_version" in e for e in errs), errs)
        errs = validate_eligibility({"schema_version": True, "migrations": {}}, self.cfg)
        self.assertTrue(any("schema_version" in e for e in errs), errs)
        errs = validate_eligibility({"schema_version": 1, "migrations": []}, self.cfg)
        self.assertTrue(any("migrations" in e for e in errs), errs)
        errs = validate_eligibility({"schema_version": 1, "migrations": {VALID_PATH: []}}, self.cfg)
        self.assertTrue(any("entry must be an object" in e for e in errs), errs)

    def test_validate_rejects_bad_paths_and_case_collisions(self) -> None:
        base_entry = make_valid_entry()
        bad_paths = [
            "sql/migrations/../x_world.sql",
            "sql/migrations/nested/20260101000000_world.sql",
            "sql/migrations/old_migrations/20260101000000_world.sql",
            "/sql/migrations/20260101000000_world.sql",
            "sql/migrations/20260101000000_world.txt",
            "sql/migrations/20260101000000_world_db_updates.sql",
            "./sql/migrations/20260101000000_world.sql",
            "sql\\migrations\\20260101000000_world.sql",
        ]
        for path in bad_paths:
            with self.subTest(path=path):
                data = {"schema_version": 1, "migrations": {path: deepcopy(base_entry)}}
                errs = validate_eligibility(data, self.cfg)
                self.assertTrue(errs, path)
                self.assertTrue(any("path" in e.lower() or "filename" in e for e in errs), errs)

        data = {
            "schema_version": 1,
            "migrations": {
                VALID_PATH: deepcopy(base_entry),
                "sql/migrations/20260101000000_WORLD.sql": deepcopy(base_entry),
            },
        }
        errs = validate_eligibility(data, self.cfg)
        self.assertTrue(any("collides case-insensitively" in e for e in errs), errs)

        data = {
            "schema_version": 1,
            "migrations": {
                VALID_PATH: deepcopy(base_entry),
                "sql\\migrations\\20260101000000_world.sql": deepcopy(base_entry),
            },
        }
        errs = validate_eligibility(data, self.cfg)
        self.assertTrue(any("normalization" in e or "not canonical" in e for e in errs), errs)

    def test_validate_rejects_filename_identity_mismatch(self) -> None:
        cases = [
            ("native_id", "20260101000001"),
            ("database", "characters"),
        ]
        for field, value in cases:
            with self.subTest(field=field):
                entry = make_valid_entry(**{field: value})
                data = make_manifest((VALID_PATH, entry))
                errs = validate_eligibility(data, self.cfg)
                self.assertTrue(any("does not match filename" in e for e in errs), errs)
        bad_name = "sql/migrations/not-a-native-migration.sql"
        data = make_manifest((bad_name, make_valid_entry()))
        errs = validate_eligibility(data, self.cfg)
        self.assertTrue(any("filename does not match" in e for e in errs), errs)

    def test_validate_rejects_bad_field_formats(self) -> None:
        cases = [
            ("sha256", "A" * 64, "sha256"),
            ("sha256", "short", "sha256"),
            ("status", "bogus", "status"),
            ("evidence", "", "evidence"),
            ("supported_deployment_scope", "", "supported_deployment_scope"),
            ("supported_deployment_scope", "public-realm", "supported_deployment_scope"),
            ("assessed_at", "bad", "assessed_at"),
            ("assessed_at", "2026-12-18T10:00:00", "assessed_at"),
            ("expires", "bad", "expires"),
            ("owner_attestation", {"actor": "", "date": "bad", "statement": ""}, "owner_attestation"),
            ("upgrade_compatibility", {"checked": "yes", "starting_points": "x", "contains_id": 1, "placement_dependencies": 5}, "upgrade_compatibility"),
        ]
        for field, value, needle in cases:
            with self.subTest(field=field, value=value):
                data = make_manifest((VALID_PATH, make_valid_entry(**{field: value})))
                errs = validate_eligibility(data, self.cfg)
                self.assertTrue(any(needle in e for e in errs), errs)

    def test_validate_checks_native_id_string_and_database_enum(self) -> None:
        data = make_manifest((VALID_PATH, make_valid_entry(database="realmd", native_id="")))
        errs = validate_eligibility(data, self.cfg)
        self.assertTrue(any("native_id" in e for e in errs), errs)
        self.assertTrue(any("database" in e for e in errs), errs)


class MalformedManifestTests(EligibilityTestCase):
    def test_missing_manifest_no_crash(self) -> None:
        self.assertEqual(load_eligibility(self.cfg), default_manifest())

    def test_malformed_json_raises_and_assessments_fail_closed(self) -> None:
        self.write_raw("{not valid json")
        with self.assertRaises(EligibilityError):
            load_eligibility(self.cfg)
        result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
        self.assert_blocked(result, "eligibility_manifest_invalid")
        self.assertIn("load_error", result["evidence"])
        aggregate = assess_paths([(VALID_PATH, DEFAULT_SHA)], self.cfg)
        self.assertFalse(aggregate["eligible"])
        self.assert_blocked(aggregate["files"][0], "eligibility_manifest_invalid")
        self.assertEqual(len(aggregate["blockers"]), 1)

    def test_non_object_root_raises(self) -> None:
        self.write_raw("[]\n")
        with self.assertRaises(EligibilityError):
            load_eligibility(self.cfg)
        result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, data=None, today=TODAY)
        self.assert_blocked(result, "eligibility_manifest_invalid")

    def test_duplicate_json_keys_raise(self) -> None:
        self.write_raw(
            '{"schema_version":1,"migrations":{"'
            + VALID_PATH
            + '":{},"'
            + VALID_PATH
            + '":{}}}\n'
        )
        with self.assertRaises(EligibilityError) as ctx:
            load_eligibility(self.cfg)
        self.assertIn("duplicate", str(ctx.exception))
        result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
        self.assert_blocked(result, "eligibility_manifest_invalid")

    def test_non_json_constant_and_invalid_utf8_raise(self) -> None:
        self.write_raw('{"schema_version":1,"migrations":{"x":NaN}}\n')
        with self.assertRaises(EligibilityError):
            load_eligibility(self.cfg)
        self.write_bytes(b"\xff\xfe\x00")
        with self.assertRaises(EligibilityError):
            load_eligibility(self.cfg)
        result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
        self.assert_blocked(result, "eligibility_manifest_invalid")

    def test_passed_malformed_data_blocks_not_crashes(self) -> None:
        for bad_data in (
            [],
            {"schema_version": 2, "migrations": {}},
            {"schema_version": 1, "migrations": []},
            {"schema_version": 1, "migrations": {VALID_PATH: "bad"}},
        ):
            with self.subTest(bad_data=bad_data):
                result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, data=bad_data, today=TODAY)  # type: ignore[arg-type]
                self.assertFalse(result["eligible"])
                self.assertIn("manifest_invalid", result["reasons"])

    def test_validate_does_not_crash_on_non_string_keys(self) -> None:
        data = {"schema_version": 1, "migrations": {1: make_valid_entry()}}
        errs = validate_eligibility(data, self.cfg)  # type: ignore[arg-type]
        self.assertTrue(any("strings" in e for e in errs), errs)


class NoForceOrOverrideTests(EligibilityTestCase):
    def test_assess_file_signature_has_no_bypass_parameters(self) -> None:
        params = set(inspect.signature(assess_file).parameters)
        self.assertEqual(params, {"relpath", "sha256", "cfg", "data", "today"})
        for forbidden in ("force", "override", "bypass", "skip", "allow_applied", "accept"):
            self.assertNotIn(forbidden, params)
        for kwargs in ({"force": True}, {"override": True}, {"bypass": True}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(TypeError):
                    assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY, **kwargs)

    def test_assess_paths_signature_has_no_bypass_parameters(self) -> None:
        params = set(inspect.signature(assess_paths).parameters)
        self.assertEqual(params, {"paths", "cfg"})
        with self.assertRaises(TypeError):
            assess_paths([(VALID_PATH, DEFAULT_SHA)], self.cfg, force=True)  # type: ignore[call-arg]

    def test_manifest_force_fields_and_environment_do_not_bypass(self) -> None:
        entry = make_valid_entry(status="applied", force=True, override=True, bypass=True)
        self.write_manifest(make_manifest((VALID_PATH, entry)))
        with mock.patch.dict(
            os.environ,
            {
                "MIGRATION_INDEX_FORCE": "1",
                "MIGRATION_INDEX_OVERRIDE": "1",
                "MIGRATION_INDEX_BYPASS": "1",
            },
        ):
            result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
        self.assert_blocked(result, "status_applied")

    def test_missing_entry_extra_force_fields_still_blocked(self) -> None:
        self.write_manifest(
            {
                "schema_version": 1,
                "migrations": {},
                "force": True,
                "override": True,
            }
        )
        result = assess_file(VALID_PATH, DEFAULT_SHA, self.cfg, today=TODAY)
        self.assert_blocked(result, "missing_manifest_entry")


class AggregateAssessmentTests(EligibilityTestCase):
    def test_assess_paths_all_eligible(self) -> None:
        self.write_manifest(make_manifest((VALID_PATH, make_valid_entry())))
        result = assess_paths([(VALID_PATH, DEFAULT_SHA)], self.cfg)
        self.assertTrue(result["eligible"])
        self.assertEqual(result["status"], "eligible")
        self.assertEqual(result["eligible_count"], 1)
        self.assertEqual(result["blocked_count"], 0)
        self.assertEqual(result["blockers"], [])
        self.assertEqual(result["files"][0]["path"], VALID_PATH)
        self.assertIn("evidence", result["files"][0])

    def test_assess_paths_mixed_and_missing(self) -> None:
        path_two = "sql/migrations/20260101000001_world.sql"
        sha_two = "c" * 64
        path_three = "sql/migrations/20260101000002_world.sql"
        sha_three = "d" * 64
        entry_two = make_valid_entry(sha=sha_two, native_id="20260101000001", status="distributed")
        self.write_manifest(
            make_manifest(
                (VALID_PATH, make_valid_entry()),
                (path_two, entry_two),
            )
        )
        result = assess_paths(
            [
                (VALID_PATH, DEFAULT_SHA),
                (path_two, sha_two),
                (path_three, sha_three),
            ],
            self.cfg,
        )
        self.assertFalse(result["eligible"])
        self.assertEqual(result["status"], "status_distributed")
        self.assertEqual(result["eligible_count"], 1)
        self.assertEqual(result["blocked_count"], 2)
        self.assertEqual([f["path"] for f in result["files"]], [VALID_PATH, path_two, path_three])
        self.assertTrue(result["files"][0]["eligible"])
        self.assert_blocked(result["files"][1], "status_distributed")
        self.assert_blocked(result["files"][2], "missing_manifest_entry")
        self.assertEqual([b["path"] for b in result["blockers"]], [path_two, path_three])
        self.assertEqual(result["blockers"][0]["reasons"], ["status_distributed"])
        self.assertIn("missing_manifest_entry", result["blockers"][1]["reasons"])

    def test_assess_paths_empty_fails_closed(self) -> None:
        self.write_manifest(make_manifest((VALID_PATH, make_valid_entry())))
        result = assess_paths([], self.cfg)
        self.assertFalse(result["eligible"])
        self.assertEqual(result["status"], "no_paths")
        self.assertEqual(result["files"], [])
        self.assertEqual(result["blockers"], [])

    def test_assess_paths_rejects_malformed_pairs(self) -> None:
        with self.assertRaises(ValueError):
            assess_paths([(VALID_PATH,)], self.cfg)  # type: ignore[list-item]
        with self.assertRaises(ValueError):
            assess_paths(["bad"], self.cfg)  # type: ignore[list-item]


if __name__ == "__main__":
    unittest.main()
