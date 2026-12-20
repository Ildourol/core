# Tortoise WoW Core

[![Client target](https://img.shields.io/badge/Turtle_WoW-1.18.1-228B22)](https://github.com/Ildourol/core)
[![C++](https://img.shields.io/badge/C%2B%2B-14-blue)](CMakeLists.txt)
[![Database](https://img.shields.io/badge/Database-MariaDB-003545)](sql)
[![License](https://img.shields.io/badge/License-GPL--2.0-blue)](LICENSE)

A standalone, modular VMaNGOS-based server emulator targeting Turtle WoW 1.18.1 (Vanilla+). This project combines the VMaNGOS server architecture with ported TortoiseWoW content and systems, a matching world database, and an extensible C++ module framework.

The goal is to preserve Turtle WoW gameplay and progression while maintaining a clean, independently buildable core, with optional gameplay extensions and playerbots maintained separately.

## Features and project direction

- Native C++14 world and authentication servers (`mangosd` and `realmd`).
- Turtle-specific world data converted to the VMaNGOS schema, with incremental SQL migrations.
- Vanilla gameplay systems, quests, spells, creature AI, instances, raids, battlegrounds, and server-side scripting.
- C++ modules with script hooks, configuration templates, and static or supported dynamic linkage.
- Optional TortoiseBots integration for AI-controlled player characters.
- Client data extraction tools for DBCs, terrain maps, collision and navigation data.
- Continued work on content fidelity, compatibility, stability, and database correctness.

This is an independently maintained development project, not the official Turtle WoW service. The presence of ported content does not imply complete feature parity; some data is deliberately held back until the corresponding core functionality is available.

## Repository layout

| Path | Purpose |
| --- | --- |
| [src/game/](src/game/) | Gameplay, AI, spells, maps, networking and world systems |
| [src/scripts/](src/scripts/) | Native gameplay and encounter scripts |
| [src/mangosd/](src/mangosd/) | World server and configuration |
| [src/realmd/](src/realmd/) | Authentication and realm server |
| [src/shared/](src/shared/), [src/framework/](src/framework/) | Shared infrastructure |
| [modules/](modules/) | Module loader, templates and optional module sources |
| [sql/](sql/) | Database schemas, migrations and world snapshot |
| [contrib/](contrib/) | Extractors, navigation tools and realm utilities |
| [cmake/](cmake/), [dep/](dep/) | Build configuration and dependencies |

## Related projects

| Repository | Purpose |
| --- | --- |
| [TortoiseBots-extended](https://github.com/Ildourol/TortoiseBots-extended) | Separately maintained playerbot extension |
| [Twow_data-1.18.1](https://github.com/Ildourol/Twow_data-1.18.1) | Companion Turtle WoW 1.18.1 server data project |
| [Ildourol repositories](https://github.com/Ildourol?tab=repositories) | Additional optional gameplay modules and related tools |

The core can be built without external modules. Companion repositories should be checked for compatible revisions and their own installation requirements.

## Building the server

### Requirements

- Git and a C++14-capable compiler.
- Modern CMake (3.20 or newer recommended).
- Windows: Visual Studio 2022 with Desktop development with C++ and the Windows SDK.
- Linux: GCC or Clang, database client development libraries compatible with MariaDB, OpenSSL and zlib.
- MariaDB server for the realm databases.
- Matching client-derived runtime data and 7-Zip for the bundled world archive.

The database server used by this project is MariaDB. Existing build variables and some bundled Windows client libraries retain the historical MySQL naming; these do not require running a MySQL database server.

### Windows (PowerShell)

```powershell
git clone https://github.com/Ildourol/core.git
cd core
cmake -S . -B build -G "Visual Studio 17 2022" -A x64 -DCMAKE_INSTALL_PREFIX="$PWD/server" -DMODULES=disabled -DBUILD_PLAYERBOTS=OFF
cmake --build build --config Release --parallel
cmake --install build --config Release
```

### Linux

Install the compiler and required development libraries for your distribution, then run:

```bash
git clone https://github.com/Ildourol/core.git
cd core
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$PWD/server" -DMODULES=disabled -DBUILD_PLAYERBOTS=OFF
cmake --build build --parallel
cmake --install build
```

These are baseline core-only build examples. Review dependency discovery and CMake's configuration summary for your environment. Build outside the source directory.

### Important CMake options

| Option | Default | Description |
| --- | --- | --- |
| `MODULES` | `disabled` | Global module linkage; use `static` for Windows modules |
| `BUILD_PLAYERBOTS` | `OFF` | Legacy VMaNGOS PlayerBots, not TortoiseBots |
| `USE_SCRIPTS` | `ON` | Compile native scripts |
| `BUILD_EXTRACTORS` | `OFF` | Build client data extraction utilities |
| `BUILD_REALMMERGE` | `OFF` | Build character database merge utility |
| `BUILD_FOR_HOST_CPU` | `ON` | Optimize for the build machine; disable for portable builds |
| `SUPPORTED_CLIENT_BUILD` | `CLIENT_BUILD_1_12_1` | Underlying VMaNGOS protocol/progression selector |

The Turtle WoW content target is 1.18.1; the inherited protocol selector uses Vanilla client build constants. Do not invent a `CLIENT_BUILD_1_18_1` option or assume every client revision is interchangeable.

## Database setup (MariaDB)

The SQL payload is kept inside the standalone core checkout. Use the bundled Turtle world snapshot rather than an unrelated stock VMaNGOS world dump.

| Database | Initial source |
| --- | --- |
| World | [sql/turtle/](sql/turtle/) — extract the bundled world archive |
| Characters | [sql/characters.sql](sql/characters.sql) |
| Authentication | [sql/logon.sql](sql/logon.sql) |
| Logs | [sql/logs.sql](sql/logs.sql) |

1. Create dedicated databases and a restricted MariaDB account for the server.
2. Extract and import the world snapshot, and initialize the other three databases from their corresponding schemas.
3. Inspect the migration history in each database and apply only pending migrations from [sql/migrations/](sql/migrations/) to the correct database, in native migration order.
4. Apply compatible module SQL according to the module's documentation and the realm's migration procedure.
5. Verify the migration records and database contents before starting the server.

The current tree includes `sql/turtle/world_full_11_december_2026.7z`. See [world database notes](sql/turtle/README.md) for snapshot semantics, conversion tools and held-back data. The build generates its expected migration list from `sql/migrations/`; preserve native migration identifiers and history.

Do not blindly replay migrations already included in the world snapshot, import archived migrations into an initialized realm, or load held-back and optional custom SQL indiscriminately. Back up existing databases before upgrades, especially accounts and characters. Test changes on a disposable database first.

Workspace-only engineering guidance, migration indexes and AI playbooks are maintained separately and are not required to compile this repository.

## Modules and TortoiseBots

Place compatible module repositories directly under `modules/<module-name>/`. CMake discovers modules containing a `src/` directory. For example, from the core root:

```bash
git clone https://github.com/Ildourol/TortoiseBots-extended.git modules/TortoiseBots
cmake -S . -B build -DMODULES=static -DBUILD_PLAYERBOTS=OFF
```

Use the same generator, architecture and install prefix as your original configuration; rebuild and install afterward. Keep the module directory name consistent with the module's loader requirements.

- Static linkage is supported on Windows; dynamic module linkage is explicitly rejected there.
- Individual module modes can be selected using the cache variables printed by CMake.
- Legacy VMaNGOS PlayerBots must remain disabled when TortoiseBots is enabled.
- Review module configuration templates and SQL before first startup. Do not assume donor auto-updater settings are implemented identically in this port.

See [module authoring documentation](modules/README.md) for the module layout, registration hooks and generator.

## Running the server

1. Prepare compatible `dbc`, `maps`, `vmaps` and `mmaps` runtime data. Use matching extracted data or the companion data repository after checking compatibility.
2. Copy the installed `realmd.conf.dist` and `mangosd.conf.dist` templates to their active configuration filenames and review the settings.
3. Configure database connections, `DataDir`, realm ID, advertised realm address and any enabled modules.
4. Start `realmd` followed by `mangosd` and check startup logs for database, script and data-loading errors.
5. Create a test account through the world server console and configure a compatible client to connect to your realm.

Default service ports are 3724 (authentication) and 8085 (world). For local development, restrict network exposure and never publish database credentials.

## Development and contributions

Use [Issues](https://github.com/Ildourol/core/issues) for reproducible bugs and improvement proposals. Include the core commit, client revision, relevant module revisions, database migration state, and steps to reproduce.

Keep core and module changes separate where practical. Validate C++ changes by compiling, test SQL against a disposable MariaDB instance, and verify gameplay changes in-game. Prefer evidence from the target Turtle WoW version when changing custom content.

## Credits and license

Built on the work of [VMaNGOS](https://github.com/vmangos/core), [TortoiseWoW](https://github.com/tortoise-wow/tortoise-wow), MaNGOS, and their contributors, together with the maintainers of the related modules.

The core is distributed under the GNU General Public License; see [LICENSE](LICENSE) for the GPL version 2 text and individual source headers for applicable notices. World of Warcraft and its associated assets belong to their respective rights holders. This repository is an independent server development project and is not affiliated with Blizzard Entertainment or the official Turtle WoW service.
