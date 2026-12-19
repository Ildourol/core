---
name: plan-verification
description: Verify a saved consolidation, manual-edit, semantic-change or rollback plan against a profile and bind evidence to the exact plan digest, config and active corpus.
---

# Skill: Plan verification

Run and review plan verification evidence. Verification does not approve or
apply a plan. Docs:
[usage.md](../../../../docs/database/migration-index/usage.md#verification-commands),
[editing.md](../../../../docs/database/migration-index/editing.md),
[limitations.md](../../../../docs/database/migration-index/limitations.md).

## Safety gates

- Never inspect/list/open/execute `sql/old_migrations`; never edit active SQL,
  plans, evidence, eligibility, history or ledger; no runtime SQL except the
  disposable verification harness.
- Real repository: verification profile must be `kind = "mariadb-disposable"`,
  localhost only, `disposable = true`, `mi_verify_` DB prefix, `password_env`
  (never inline), `mariadb` client and MariaDB server. Never production-like DB
  names or remote hosts.
- `kind = "fixture"` is only for disposable fixture repos (`fixture_mode = true`
  with `.migration-index-fixture`, refused in Git checkout); produces
  `verification_kind: "fixture-synthetic"`, `runtime_verified: false`; never
  label it MariaDB runtime evidence.
- No approval authority; owner exact plan digest is separate.

## Workflow and commands

```sh
MI="python -B tools/migration_index/mi.py"
$MI check                                                   # expect 0
$MI plan show <plan_id>                                     # confirm plan_digest, files, expected differences
$MI plan verify <plan_id> --profile <profile.toml>          # expect 0 verified
# or general forms:
$MI verify --profile <profile.toml> --plan <plan_id>
$MI rollback verify <rollback_plan_id> --profile <profile.toml>
$MI verify --profile <profile.toml>                         # active corpus verification
```

1. Confirm index fresh and plan identity/digest; read plan files/patches/
   expected differences/verification requirements.
2. Confirm profile prerequisites and local disposable MariaDB availability;
   never print secrets.
3. Run verification. Evidence is stored at
   `state/verifications/<plan_digest>.json` bound to `plan_digest`,
   `verification_digest`, config fingerprint, active corpus digest and profile/
   environment fingerprint.
4. Interpret result: `0` `verified: true`; `1` mismatch/failed comparison
   (inspect `mismatches`, expected differences, environment); `2` invalid
   args/profile; `3` stale/missing artifacts; `4` blocked; `5` infrastructure
   unavailable (no verified evidence written).
5. Confirm `verification_kind`/`runtime_verified` honestly: real repo apply needs
   MariaDB disposable runtime evidence. Any post-verification change to plan/SQL/
   config/eligibility invalidates digest binding and requires re-verification.
6. Report result, evidence path, digests/fingerprints, baseline/server version/
   SQL mode/observation granularity when available, and remaining uncertainty.

## Expected exit codes

`0` verified; `1` mismatch/check failure; `2` invalid argument/profile; `3`
stale/missing index/artifact; `4` blocked; `5` verification infrastructure
unavailable.

## Escalation

Unavailable infrastructure, unexplained mismatches, stale evidence/fingerprint
mismatch, fixture attempt on real checkout, missing baseline dumps, or any request
to treat fixture/synthetic verification as runtime evidence.

## Human-readable catalogue

Consult the generated catalogue (`docs/database/migration-index/catalogue/README.md`)
and canonical index before changes. Refresh with `mi.py build` or `mi.py docs generate`
and check with `mi.py docs verify`; never hand-edit generated catalogue files or delete
unowned files. See [catalogue runbook](../../../../docs/database/migration-index/catalogue-runbook.md).
