---
name: mariadb-verification
description: Run disposable local MariaDB verification for a saved plan or active corpus with a fail-closed profile and report bound evidence without approving plans.
---

# Skill: MariaDB verification

Run opt-in disposable MariaDB verification. Uses only isolated `mi_verify_`
databases on localhost; no production/real realm data, no approval/apply, no
SQL against active SQL files. Docs:
[usage.md](../../../../docs/database/migration-index/usage.md#verification-commands),
[owner-runbook.md](../../../../docs/database/migration-index/owner-runbook.md),
[limitations.md](../../../../docs/database/migration-index/limitations.md).

## Safety gates

- Profile must be `kind = "mariadb-disposable"`, `disposable = true`, host
  `127.0.0.1`/`localhost`/`::1`, enforced database prefix `mi_verify_`, client
  `mariadb`, `password_env` (never inline password). Reject non-local hosts,
  production-like DB names, missing credential env, missing client, non-MariaDB
  server.
- Never inspect/list/open/execute `sql/old_migrations`; never modify active SQL,
  plans, generated artifacts, history or `migrations` ledger rows.
- `kind = "fixture"` is synthetic-only, allowed only in disposable fixture repos
  (`fixture_mode = true` + `.migration-index-fixture`); records
  `runtime_verified: false` and is never MariaDB evidence. Never use on real
  checkout.
- No plan approval; owner exact digest approval is separate.

## Workflow and commands

```sh
MI="python -B tools/migration_index/mi.py"
# Prerequisites: local MariaDB server + mariadb client; export password env var.
$MI check                                                   # expect 0
$MI plan show <plan_id>                                     # confirm plan id/kind/digest
$MI plan verify <plan_id> --profile <profile.toml>          # expect 0 verified
# or:
$MI verify --profile <profile.toml> --plan <plan_id>
$MI verify --profile <profile.toml>                         # active-corpus verification
$MI rollback verify <rollback_plan_id> --profile <profile.toml>
```

1. Prepare a local disposable MariaDB profile/config per owner runbook; keep
   password only in the named env var.
2. Run the applicable verification command; harness fails closed on preflight.
3. Inspect exit code: `0` verified evidence written to
   `state/verifications/<plan_digest>.json`; `1` comparison/mismatch failure; `2`
   invalid arg/profile; `3` stale/missing artifact; `4` blocked; `5`
   infrastructure unavailable (no verified evidence written).
4. On failure, review `mismatches`/expected differences and evidence details;
   report exact differences without altering plan/evidence.
5. Report bound digests (plan/config/active corpus/profile), server version/SQL
   mode/collation/observation granularity, and result. Never claim gameplay
   correctness or acceptance.

## Expected exit codes

`0` verified; `1` failed comparison/verification; `2` invalid argument/profile;
`3` stale/missing index/artifact; `4` blocked; `5` unavailable infrastructure.

## Escalation

Infrastructure unavailable (`5`), preflight rejection, non-MariaDB server,
unexplained mismatches, digest/fingerprint binding mismatch, missing baseline
dumps, or need to touch any non-disposable/shared database.

## Human-readable catalogue

Consult the generated catalogue (`docs/database/migration-index/catalogue/README.md`)
and canonical index before changes. Refresh with `mi.py build` or `mi.py docs generate`
and check with `mi.py docs verify`; never hand-edit generated catalogue files or delete
unowned files. See [catalogue runbook](../../../../docs/database/migration-index/catalogue-runbook.md).
