#!/usr/bin/env python3
"""Contract tests for BUILD_PLAYERBOTS isolation and TortoiseBots host APIs."""

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


def unguarded_lines(path: pathlib.Path, pattern: re.Pattern) -> list[tuple[int, str]]:
    """Return (line_no, line) matching pattern outside `#ifdef BUILD_PLAYERBOTS`."""
    depth = 0
    bot_depths: list[int] = []
    hits: list[tuple[int, str]] = []
    for idx, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith("#if"):
            depth += 1
            if re.match(r"^#ifdef\s+BUILD_PLAYERBOTS\b", stripped):
                bot_depths.append(depth)
        elif stripped.startswith("#endif"):
            if bot_depths and bot_depths[-1] == depth:
                bot_depths.pop()
            depth = max(0, depth - 1)
        elif not bot_depths and pattern.search(line):
            hits.append((idx, line))
    return hits


class BotIsolationContracts(unittest.TestCase):
    def test_cmake_defines_public_build_playerbots_option(self) -> None:
        options = (ROOT / "cmake" / "options.cmake").read_text(encoding="utf-8-sig")
        self.assertRegex(
            options,
            r'option\(\s*BUILD_PLAYERBOTS\s+"[^"]+"\s+OFF\s*\)',
        )

        game_cmake = (ROOT / "src" / "game" / "CMakeLists.txt").read_text(
            encoding="utf-8-sig"
        )
        self.assertIn("if(BUILD_PLAYERBOTS)", game_cmake)
        self.assertIn("target_compile_definitions(game PUBLIC BUILD_PLAYERBOTS)", game_cmake)

        modules_cmake = (ROOT / "modules" / "CMakeLists.txt").read_text(
            encoding="utf-8-sig"
        )
        self.assertIn("/bigobj", modules_cmake)

    def test_legacy_playerbot_call_sites_are_guarded(self) -> None:
        legacy_pattern = re.compile(
            r'\b(?:PlayerBotMgr\.h|PlayerBotAI\.h|sPlayerBotMgr|m_bot|GetBot\(|SetBot\(|'
            r'PlayerBotEntry|PartyBotAI|BattleBotAI|CombatBotBaseAI|'
            r'HandleBot[A-Z]\w*|HandlePartyBot[A-Z]\w*|HandleBattleBot[A-Z]\w*|'
            r'botCommandTable|partyBotCommandTable|battleBotCommandTable)\b'
        )
        checked_files = [
            ROOT / "src" / "game" / "World.cpp",
            ROOT / "src" / "game" / "Server" / "WorldSession.h",
            ROOT / "src" / "game" / "Server" / "WorldSession.cpp",
            ROOT / "src" / "game" / "Handlers" / "CharacterHandler.cpp",
            ROOT / "src" / "game" / "Objects" / "Player.h",
            ROOT / "src" / "game" / "Objects" / "Player.cpp",
            ROOT / "src" / "game" / "Chat" / "Chat.h",
            ROOT / "src" / "game" / "Chat" / "Chat.cpp",
        ]
        for path in checked_files:
            hits = unguarded_lines(path, legacy_pattern)
            self.assertEqual(
                hits,
                [],
                f"Unguarded legacy PlayerBot reference(s) in {path.relative_to(ROOT)}: {hits}",
            )

    def test_headless_session_host_apis_remain_unguarded(self) -> None:
        headless_checks = {
            ROOT / "src" / "game" / "World.cpp": re.compile(r"\bm_headlessSessionMgr->Shutdown\("),
            ROOT / "src" / "game" / "Server" / "WorldSession.cpp": re.compile(r"\bIsHeadless\(\)"),
            ROOT / "src" / "game" / "Handlers" / "CharacterHandler.cpp": re.compile(r"\bReclaimHeadlessSession\("),
        }
        for path, pattern in headless_checks.items():
            hits = unguarded_lines(path, pattern)
            self.assertTrue(
                hits,
                f"Headless session API {pattern.pattern} must remain available when BUILD_PLAYERBOTS=OFF in {path.relative_to(ROOT)}",
            )


if __name__ == "__main__":
    unittest.main()
