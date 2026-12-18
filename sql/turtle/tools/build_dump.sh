#!/usr/bin/env bash
# Build TortoiseWoW's world dump for VMaNGOS (tortoise-1181) from its sources:
#   tw   Tortoise's world (tw_world), dumped read-only from its running database,
#        plus the world updates of TortoiseWoW commit TORTOISE_AHEAD that the
#        realm has not applied yet (sql/database_updates/world of that commit,
#        read from the Tortoise checkout; the realm itself is not touched)
#   v19  VMaNGOS's world at Turtle's fork point: world_full_05_october_2019 plus
#        the world migrations up to 2019-12-10 (sql/old_migrations)
#   vm   VMaNGOS's world the dump is for: world_full_14_june_2021 plus every
#        world migration of the checkout up to CONTAINED_UNTIL (default: the
#        newest one), as `control.sh init_db` would build it
# convert.py and cleanup.py turn them into `out` inside a throwaway MariaDB
# container (tmpfs); the result is written to sql/turtle as NAME.7z, with the
# held-back Turtle data in heldback/. Nothing outside the container and this
# folder is changed.
#
# Settings (environment): VMANGOS_DUMP, V19_DUMP (default: the maintainer's
# wrapper around this checkout), VMANGOS_DUMP_SHA256, V19_DUMP_SHA256 (expected
# input SHA-256, or "none" to skip), ALLOWED_BRANCHES (default: "main
# tortoise-1181") or CORE_BRANCH (one branch), TORTOISE_DB_CONTAINER,
# TORTOISE_WORLD_DB, TORTOISE_CHECKOUT, TORTOISE_AHEAD (a commit of the
# checkout; "none" for the realm's world as it is), CONTAINED_UNTIL, DUMP_NAME,
# BUILD_CONTAINER, KEEP_CONTAINER=1.
set -Eeuo pipefail
export PYTHONDONTWRITEBYTECODE=1   # no __pycache__ in the checkout

tools=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(dirname "$tools")
core=$(cd "$repo/../.." && pwd)     # this checkout: the dump is built for its migrations and sources
wrapper=$(cd "$core/../.." && pwd)
vm_dump=${VMANGOS_DUMP:-$wrapper/data/db/world_full_14_june_2021.7z}
v19_dump=${V19_DUMP:-$wrapper/../../1.12.1_1.14.2_Classic/vmangos/data/git_vmangos_db/world_full_05_october_2019.7z}
vm_dump_sha256=${VMANGOS_DUMP_SHA256:-56040a3edecd9a9dabe328ba368f609933a2501a3ecabe68080892266f8c4212}
v19_dump_sha256=${V19_DUMP_SHA256:-596d1d6e66d436c04376b82e701e2588c85f16781daf85fd00d832f3e31c3f47}
tortoise_container=${TORTOISE_DB_CONTAINER:-twow-1181-database-1}
tortoise_db=${TORTOISE_WORLD_DB:-tw_world}
tortoise_checkout=${TORTOISE_CHECKOUT:-$wrapper/../tortoise-wow/data/tortoise-wow}
# TortoiseWoW commit whose code this branch has ported beyond the source
# realm's: 1181dev as of 2026-11-09. Move it with every port from a Tortoise
# branch that is ahead of the realm, and set it to "none" once the realm has
# caught up.
tortoise_ahead=${TORTOISE_AHEAD:-a4972d9a8e4e6a6233cf7292becb6997e3335aa5}
container=${BUILD_CONTAINER:-turtle-db-build}
name=${DUMP_NAME:-world_full_$(LC_ALL=C date +%d_%B_%Y | tr '[:upper:]' '[:lower:]')}
password=build   # throwaway container on a private network namespace, not a secret

for f in "$vm_dump" "$v19_dump" "$core/sql/migrations" "$core/sql/old_migrations" "$core/src"; do
    [[ -e $f ]] || { echo "Missing $f (see the settings at the top of $0)." >&2; exit 1; }
done

check_sha256() {   # label, path, expected (or "none")
    local label=$1 path=$2 expected=$3 actual
    [[ $expected == none ]] && return 0
    actual=$(sha256sum "$path" | cut -d' ' -f1)
    if [[ $actual != "$expected" ]]; then
        echo "$label SHA-256 mismatch for $path: expected $expected, got $actual (set ${label}_SHA256=none to skip)." >&2
        exit 1
    fi
}
check_sha256 VMANGOS_DUMP "$vm_dump" "$vm_dump_sha256"
check_sha256 V19_DUMP "$v19_dump" "$v19_dump_sha256"

branch=$(git -C "$core" branch --show-current)
allowed_branches=${ALLOWED_BRANCHES:-"main tortoise-1181"}
[[ -n ${CORE_BRANCH:-} ]] && allowed_branches=$CORE_BRANCH
branch_allowed=0
for allowed in $allowed_branches; do
    [[ $branch == "$allowed" ]] && branch_allowed=1
done
if [[ $branch_allowed != 1 ]]; then
    echo "$core is on ${branch:-detached HEAD}, not $allowed_branches (allow it with ALLOWED_BRANCHES or CORE_BRANCH)." >&2
    exit 1
fi
contained_until=${CONTAINED_UNTIL:-$(cd "$core/sql/migrations" && ls | grep -E '^[0-9]{14}_world\.sql$' | tail -1 | cut -c1-14)}
if [[ $tortoise_ahead != none ]] && ! git -C "$tortoise_checkout" cat-file -e "$tortoise_ahead^{commit}" 2>/dev/null; then
    echo "TortoiseWoW commit $tortoise_ahead is not in $tortoise_checkout: fetch it, or set TORTOISE_AHEAD." >&2
    exit 1
fi
if docker container inspect "$container" >/dev/null 2>&1; then
    echo "Container $container exists; remove it or set BUILD_CONTAINER." >&2
    exit 1
fi

scratch=$(mktemp -d /tmp/turtle-db-build.XXXXXX)
cleanup() {
    rm -rf -- "$scratch"
    [[ ${KEEP_CONTAINER:-0} == 1 ]] || docker rm -f "$container" >/dev/null 2>&1 || true
}
trap cleanup EXIT
q() { docker exec -i "$container" mariadb --max-allowed-packet=256M -uroot "-p$password" "$@"; }

echo "Starting the scratch database $container..."
docker run -d --name "$container" --network none --tmpfs /var/lib/mysql:size=10g \
    -e MARIADB_ROOT_PASSWORD="$password" mariadb:10.6 --max-allowed-packet=256M \
    --innodb-buffer-pool-size=4G --innodb-flush-log-at-trx-commit=0 --skip-log-bin >/dev/null
for _ in $(seq 60); do
    q -e 'SELECT 1' >/dev/null 2>&1 && break
    sleep 2
done
q -e 'CREATE DATABASE tw; CREATE DATABASE v19; CREATE DATABASE vm;'

echo "Copying Tortoise's $tortoise_db (read-only dump)..."
docker exec "$tortoise_container" sh -c 'exec mariadb-dump --single-transaction --skip-triggers -uroot -p"$MYSQL_ROOT_PASSWORD" "$1"' sh "$tortoise_db" \
    | q tw

if [[ $tortoise_ahead != none ]]; then
    # Tortoise registers an applied update by its file name without ".sql".
    applied=$'\n'$(q -N -B tw -e 'SELECT Name FROM migrations')$'\n'
    n=0
    while IFS= read -r path; do
        update=$(basename "$path" .sql)
        [[ $path == *.sql && $applied != *$'\n'"$update"$'\n'* ]] || continue
        git -C "$tortoise_checkout" show "$tortoise_ahead:$path" | q tw
        # </dev/null: `docker exec -i` would swallow the rest of the file list
        q tw -e "INSERT INTO migrations (Name, Module, Hash, AppliedAt) VALUES ('$update', '', 'turtle-dump', NOW())" </dev/null
        echo "  tw: $update applied (TortoiseWoW ${tortoise_ahead:0:9})"
        n=$((n + 1))
    done < <(git -C "$tortoise_checkout" ls-tree -r --name-only "$tortoise_ahead" sql/database_updates/world/ | sort)
    echo "  tw: $n world update(s) ahead of the realm applied"
fi

apply_world_migrations() {   # database, directory, first id, last id (inclusive)
    local db=$1 dir=$2 from=$3 until=$4 file id applied n=0
    q "$db" -e 'CREATE TABLE IF NOT EXISTS `migrations` (`id` varchar(255) NOT NULL, PRIMARY KEY (`id`)) ENGINE=MyISAM DEFAULT CHARSET=utf8;'
    applied=$'\n'$(q -N -B "$db" -e 'SELECT id FROM migrations')$'\n'
    for file in "$dir"/*_world.sql; do
        id=$(basename "$file" _world.sql)
        [[ $id =~ ^[0-9]{14}$ && ! $id < $from && ! $id > $until ]] || continue
        [[ $applied != *$'\n'"$id"$'\n'* ]] || continue
        # A migration marked "turtle-dump: on top" is not part of the dump:
        # realms apply it after it (the maintainer's local-only features, and
        # fixes of Turtle's data that TortoiseWoW's world does not have). One
        # marked "turtle-dump: converter" changes Turtle's data the way
        # convert.py now does itself: never applied here either.
        ! grep -q 'turtle-dump: on top\|turtle-dump: converter' "$file" || continue
        q "$db" < "$file"
        n=$((n + 1))
    done
    echo "  $db: $n world migration(s) applied"
}

echo "Importing VMaNGOS's world at Turtle's fork (v19)..."
mkdir "$scratch/v19" "$scratch/vm"
7z e -y -bd -o"$scratch/v19" "$v19_dump" >/dev/null
q v19 < "$(find "$scratch/v19" -name '*.sql' | head -1)"
apply_world_migrations v19 "$core/sql/old_migrations" 20191005000000 20191210999999

echo "Importing VMaNGOS's current world (vm), migrations up to $contained_until..."
7z e -y -bd -o"$scratch/vm" "$vm_dump" >/dev/null
q vm < "$(find "$scratch/vm" -name '*.sql' | head -1)"
apply_world_migrations vm "$core/sql/migrations" 00000000000000 "$contained_until"
rm -rf -- "$scratch/v19" "$scratch/vm"

echo "Converting..."
python3 "$tools/convert.py" --container "$container" --password "$password" \
    --migrations "$core/sql/migrations" --contained-until "$contained_until" \
    --heldback-dir "$repo/heldback" --vmangos-src "$core/src" --report "$repo/build_report.txt"

echo "Writing $name.7z..."
docker exec "$container" mariadb-dump -uroot "-p$password" --single-transaction --skip-dump-date \
    --max-allowed-packet=256M out > "$scratch/$name.sql"
rm -f -- "$repo/$name.7z"
(cd "$scratch" && 7z a -bd -mx=9 "$repo/$name.7z" "$name.sql" >/dev/null)
echo "Built $repo/$name.7z"
echo "  sha256 $(sha256sum "$repo/$name.7z" | cut -d' ' -f1)"
echo "  branch $branch"
echo "  core $(git -C "$core" rev-parse HEAD)"
echo "  migrations contained until $contained_until"
