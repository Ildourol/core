"""Unit tests for migration_index.sqlsplit (native-compatible splitter)."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

_TESTS_DIR = Path(__file__).resolve().parents[1]
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

import support  # noqa: E402

support.ensure_tool_path()
from migration_index import sqlsplit  # noqa: E402
from migration_index.sqlsplit import (  # noqa: E402
    LineIndex,
    Statement,
    mask_sql_comments,
    split_inner_statements,
    split_native,
)


class SplitNativeQuotingTests(unittest.TestCase):
    def test_quoted_semicolons_single_double_backtick(self) -> None:
        text = "SELECT 'a;b', \"c;d\", `e;f`; SELECT 2;"
        statements = split_native(text)
        self.assertEqual([s.text for s in statements], ["SELECT 'a;b', \"c;d\", `e;f`", "SELECT 2"])
        self.assertEqual((statements[0].start_offset, statements[0].end_offset), (0, 26))
        self.assertEqual(text[statements[0].start_offset : statements[0].end_offset], statements[0].text)
        self.assertEqual((statements[1].start_offset, statements[1].end_offset), (28, 36))
        self.assertEqual([s.ordinal for s in statements], [1, 2])

    def test_escaped_quotes_and_backslashes(self) -> None:
        text = "SELECT 'it\\'s;ok', 'a\\\\'; SELECT 2;"
        statements = split_native(text)
        self.assertEqual(len(statements), 2)
        self.assertEqual(statements[0].text, "SELECT 'it\\'s;ok', 'a\\\\'")
        self.assertEqual(statements[1].text, "SELECT 2")
        self.assertEqual(text[statements[0].start_offset : statements[0].end_offset], statements[0].text)

    def test_doubled_quotes(self) -> None:
        text = "SELECT 'it''s;ok'; SELECT \"x\"\"y;\";"
        statements = split_native(text)
        self.assertEqual([s.text for s in statements], ["SELECT 'it''s;ok'", 'SELECT "x""y;"'])
        self.assertEqual(statements[1].start_line, 1)
        self.assertEqual(statements[1].end_line, 1)

    def test_backtick_identifier_escapes(self) -> None:
        text = "SELECT `semi;colon`, `tick``name`;"
        statements = split_native(text)
        self.assertEqual(len(statements), 1)
        self.assertEqual(statements[0].text, "SELECT `semi;colon`, `tick``name`")


class SplitNativeCommentTests(unittest.TestCase):
    def test_dash_comment_requires_whitespace_after_dashes(self) -> None:
        text = "-- lead; comment\nSELECT 1; # hash; comment\nSELECT 2; /* block; comment */ SELECT 3;"
        statements = split_native(text)
        self.assertEqual([s.text for s in statements], ["SELECT 1", "SELECT 2", "SELECT 3"])
        # Leading comments are skipped; the statement span starts at the SQL token.
        self.assertEqual((statements[0].start_offset, statements[0].end_offset), (17, 25))
        self.assertEqual((statements[0].start_line, statements[0].end_line), (2, 2))
        self.assertEqual((statements[1].start_line, statements[1].end_line), (3, 3))
        self.assertEqual((statements[2].start_line, statements[2].end_line), (3, 3))

    def test_double_dash_without_whitespace_is_not_comment(self) -> None:
        text = "SELECT 1--2; SELECT 3;"
        statements = split_native(text)
        self.assertEqual([s.text for s in statements], ["SELECT 1--2", "SELECT 3"])

    def test_double_dash_at_end_of_input_is_comment(self) -> None:
        # At EOF there is no following non-whitespace token to keep.
        statements = split_native("SELECT 1;\n-- trailing comment no newline")
        self.assertEqual([s.text for s in statements], ["SELECT 1"])

    def test_hash_comment_runs_to_newline(self) -> None:
        text = "SELECT 1; # a;b;c\nSELECT 2;\nSELECT 3; # trailing"
        statements = split_native(text)
        self.assertEqual([s.text for s in statements], ["SELECT 1", "SELECT 2", "SELECT 3"])

    def test_block_comment_is_replaced_by_space_and_does_not_split(self) -> None:
        text = "SELECT/*x;y*/1; SELECT 2 /* multi\nline; */ ;"
        statements = split_native(text)
        self.assertEqual([s.text for s in statements], ["SELECT 1", "SELECT 2"])
        # Original span still encloses the source bytes including the interior comment.
        self.assertEqual(text[statements[0].start_offset : statements[0].end_offset], "SELECT/*x;y*/1")
        # The second statement's span ends at its last SQL token on line 1.
        self.assertEqual((statements[1].start_line, statements[1].end_line), (1, 1))
        # A comment spanning lines before SQL maps the SQL token to its real line.
        multiline = split_native("/* multi\nline; */ SELECT 3;")
        self.assertEqual([s.text for s in multiline], ["SELECT 3"])
        self.assertEqual((multiline[0].start_line, multiline[0].end_line), (2, 2))

    def test_executable_conditional_comment_preserved(self) -> None:
        text = "/*!40101 SET @x=1 */; SELECT 2;"
        statements = split_native(text)
        self.assertEqual([s.text for s in statements], ["/*!40101 SET @x=1 */", "SELECT 2"])
        self.assertEqual(text[statements[0].start_offset : statements[0].end_offset], statements[0].text)

    def test_conditional_comment_semicolon_does_not_split(self) -> None:
        text = "/*! SELECT 1; SELECT 2 */; SELECT 3;"
        statements = split_native(text)
        self.assertEqual([s.text for s in statements], ["/*! SELECT 1; SELECT 2 */", "SELECT 3"])

    def test_line_comment_markers_inside_strings_preserved(self) -> None:
        text = "SELECT '-- not; comment', '# nope', '/* no */'; SELECT 2;"
        statements = split_native(text)
        self.assertEqual(
            [s.text for s in statements],
            ["SELECT '-- not; comment', '# nope', '/* no */'", "SELECT 2"],
        )


class SplitNativeDelimiterTests(unittest.TestCase):
    def test_delimiter_at_line_start_and_leading_whitespace(self) -> None:
        text = (
            "DELIMITER ??\n"
            "CREATE PROCEDURE p() BEGIN SELECT 1; SELECT 2; END??\n"
            "DELIMITER ;\n"
            "CALL p();\n"
        )
        statements = split_native(text)
        self.assertEqual(
            [s.text for s in statements],
            ["CREATE PROCEDURE p() BEGIN SELECT 1; SELECT 2; END", "CALL p()"],
        )
        self.assertEqual((statements[0].start_line, statements[0].end_line), (2, 2))
        self.assertEqual((statements[1].start_line, statements[1].end_line), (4, 4))

    def test_delimiter_with_leading_indentation_and_custom_token(self) -> None:
        text = "   DELIMITER $$\nSELECT 'a$$b'; SELECT 2$$\nDELIMITER ;\nSELECT 3;\n"
        statements = split_native(text)
        self.assertEqual(
            [s.text for s in statements],
            ["SELECT 'a$$b'; SELECT 2", "SELECT 3"],
        )

    def test_delimiter_mid_statement_is_not_a_directive(self) -> None:
        text = "SELECT 1 DELIMITER ??; SELECT 2;"
        statements = split_native(text)
        self.assertEqual([s.text for s in statements], ["SELECT 1 DELIMITER ??", "SELECT 2"])

    def test_delimiter_keyword_requires_whitespace_after(self) -> None:
        text = "DELIMITER;??\nSELECT 1;"
        statements = split_native(text)
        # Not a valid DELIMITER directive; remains ordinary SQL tokens and
        # nothing is silently dropped.
        self.assertTrue(statements)
        self.assertEqual(statements[0].text, "DELIMITER")
        self.assertEqual(statements[-1].text, "??\nSELECT 1")

    def test_case_insensitive_delimiter_and_crlf(self) -> None:
        text = "delimiter ??\r\nSELECT 1??\r\nDELIMITER ;\r\nSELECT 2;\r\n"
        statements = split_native(text)
        self.assertEqual([s.text for s in statements], ["SELECT 1", "SELECT 2"])
        # CRLF lines still map correctly via '\n'.
        self.assertEqual(statements[0].start_line, 2)
        self.assertEqual(statements[1].start_line, 4)


class SplitNativeGeneralTests(unittest.TestCase):
    def test_bom_is_skipped_and_offsets_reference_original_text(self) -> None:
        text = "\ufeffSELECT 1;"
        statements = split_native(text)
        self.assertEqual(len(statements), 1)
        self.assertEqual(statements[0].text, "SELECT 1")
        self.assertEqual((statements[0].start_offset, statements[0].end_offset), (1, 9))
        self.assertEqual(text[statements[0].start_offset : statements[0].end_offset], "SELECT 1")

    def test_trailing_statement_without_delimiter(self) -> None:
        statements = split_native("SELECT 1;\n  SELECT 2  \n")
        self.assertEqual([s.text for s in statements], ["SELECT 1", "SELECT 2"])
        self.assertEqual((statements[1].start_offset, statements[1].end_offset), (12, 20))
        self.assertEqual((statements[1].start_line, statements[1].end_line), (2, 2))

    def test_empty_and_whitespace_only_inputs(self) -> None:
        self.assertEqual(split_native(""), [])
        self.assertEqual(split_native("   \n\t ; ; "), [])
        self.assertEqual(split_native("-- only comment\n# another\n"), [])

    def test_multiline_statement_line_numbers_and_exact_offsets(self) -> None:
        text = "SELECT 1,\n  2\nFROM t;\nSELECT 3;"
        statements = split_native(text)
        self.assertEqual(len(statements), 2)
        first = statements[0]
        self.assertEqual(first.text, "SELECT 1,\n  2\nFROM t")
        self.assertEqual((first.start_line, first.end_line), (1, 3))
        self.assertEqual((first.start_offset, first.end_offset), (0, 20))
        self.assertEqual(text[first.start_offset : first.end_offset], first.text)
        second = statements[1]
        self.assertEqual((second.start_line, second.end_line), (4, 4))
        self.assertEqual((second.start_offset, second.end_offset), (22, 30))

    def test_statement_dataclass_is_frozen(self) -> None:
        stmt = split_native("SELECT 1;")[0]
        self.assertIsInstance(stmt, Statement)
        with self.assertRaises(Exception):
            stmt.text = "x"  # type: ignore[misc]

    def test_offsets_with_start_offset_and_base_line_index(self) -> None:
        statements = split_native("SELECT 1;\nSELECT 2;", start_offset=100, base_line_index=LineIndex("SELECT 1;\nSELECT 2;"))
        self.assertEqual([s.text for s in statements], ["SELECT 1", "SELECT 2"])
        self.assertEqual((statements[0].start_offset, statements[0].end_offset), (100, 108))
        self.assertEqual((statements[1].start_offset, statements[1].end_offset), (110, 118))
        self.assertEqual((statements[0].start_line, statements[0].end_line), (1, 1))
        self.assertEqual((statements[1].start_line, statements[1].end_line), (2, 2))
        # Full-text offsets/lines are also directly mapped without start_offset.
        text = "SELECT 0;\nSELECT 1;\nSELECT 2;"
        full = split_native(text)
        self.assertEqual((full[0].start_line, full[1].start_line, full[2].start_line), (1, 2, 3))
        self.assertEqual(text[full[1].start_offset : full[1].end_offset], "SELECT 1")

    def test_xml_and_extra_semicolons(self) -> None:
        self.assertEqual(split_native(";;\nSELECT 1;;SELECT 2;;")[0].ordinal, 1)
        statements = split_native(";;\nSELECT 1;;SELECT 2;;")
        self.assertEqual([s.text for s in statements], ["SELECT 1", "SELECT 2"])

    def test_line_index_edges(self) -> None:
        idx = LineIndex("a\nb\n")
        self.assertEqual(idx.line_at(-1), 1)
        self.assertEqual(idx.line_at(0), 1)
        self.assertEqual(idx.line_at(2), 2)
        self.assertEqual(idx.line_at(4), 3)


class SplitInnerTests(unittest.TestCase):
    def test_split_inner_preserves_comments_offsets_and_lines(self) -> None:
        text = "BEGIN\nSELECT 1;\n-- c;\nSELECT 'a;b';\nEND"
        start = text.index("SELECT 1")
        end = text.rindex("END")
        statements = split_inner_statements(text, start, end)
        self.assertEqual(
            [s.text for s in statements],
            ["SELECT 1", "-- c;\nSELECT 'a;b'"],
        )
        self.assertEqual((statements[0].start_offset, statements[0].end_offset), (start, start + 8))
        self.assertEqual((statements[0].start_line, statements[0].end_line), (2, 2))
        self.assertEqual((statements[1].start_line, statements[1].end_line), (3, 4))
        self.assertEqual(text[statements[1].start_offset : statements[1].end_offset], statements[1].text)

    def test_split_inner_quotes_and_comments_do_not_split(self) -> None:
        text = (
            "BEGIN\n"
            "INSERT INTO `migrations` VALUES ('1');\n"
            "/* block; comment */ SET @x = 'a;b';\n"
            "PREPARE s FROM \"x;y\";\n"
            "END"
        )
        statements = split_inner_statements(text, 0, len(text))
        self.assertEqual(len(statements), 4)  # BEGIN+INSERT, /*comment*/ SET, PREPARE, END
        self.assertIn("INSERT INTO `migrations` VALUES ('1')", statements[0].text)
        self.assertTrue(statements[1].text.startswith("/* block; comment */"))
        self.assertIn("SET @x = 'a;b'", statements[1].text)
        self.assertEqual(statements[2].text, 'PREPARE s FROM "x;y"')
        self.assertEqual(statements[3].text, "END")

    def test_split_inner_escaped_and_doubled_quotes(self) -> None:
        text = "BEGIN SELECT 'it\\'s;ok'; SELECT 'a''b;c'; END"
        statements = split_inner_statements(text, 0, len(text))
        self.assertEqual(len(statements), 3)
        self.assertIn("SELECT 'it\\'s;ok'", statements[0].text)
        self.assertEqual(statements[1].text, "SELECT 'a''b;c'")
        self.assertEqual(statements[2].text, "END")

    def test_split_inner_drops_empty_chunks_and_trims(self) -> None:
        text = "  ;  SELECT 1 ;  ; SELECT 2  ; "
        statements = split_inner_statements(text, 0, len(text))
        self.assertEqual([s.text for s in statements], ["SELECT 1", "SELECT 2"])
        self.assertEqual(text[statements[0].start_offset : statements[0].end_offset], "SELECT 1")

    def test_split_inner_conditional_comment_not_split(self) -> None:
        text = "BEGIN /*! SELECT 1; */; SELECT 2; END"
        statements = split_inner_statements(text, 0, len(text))
        self.assertEqual([s.text for s in statements], ["BEGIN /*! SELECT 1; */", "SELECT 2", "END"])


class MaskSqlCommentsTests(unittest.TestCase):
    def test_mask_preserves_length_offsets_strings_and_executable_comments(self) -> None:
        text = "SELECT '--'; -- c\n/* b\n x */ SELECT 2; /*!X*/ # tail"
        masked = mask_sql_comments(text)
        self.assertEqual(len(masked), len(text))
        self.assertTrue(masked.startswith("SELECT '--';"))
        self.assertIn("'--'", masked)
        self.assertNotIn("-- c", masked)
        self.assertNotIn("/* b", masked)
        self.assertNotIn(" x ", masked)
        self.assertNotIn("# tail", masked)
        self.assertIn("/*!X*/", masked)
        self.assertIn("SELECT 2;", masked)
        # Newlines preserved exactly so line mapping stays valid.
        self.assertEqual([i for i, c in enumerate(masked) if c == "\n"], [i for i, c in enumerate(text) if c == "\n"])

    def test_mask_strings_with_comment_markers_and_escapes(self) -> None:
        text = "SELECT 'a -- b', \"c /* d */\", 'e\\'--f', `g--h`;"
        masked = mask_sql_comments(text)
        self.assertEqual(masked, text)

    def test_mask_conditional_comment_preserved_verbatim(self) -> None:
        text = "SELECT 1; /*!40101 SET @x=1 */; SELECT 2;"
        self.assertEqual(mask_sql_comments(text), text)

    def test_mask_unterminated_block_comment_to_eof(self) -> None:
        text = "SELECT 1; /* never closed\nstill comment"
        masked = mask_sql_comments(text)
        self.assertEqual(len(masked), len(text))
        self.assertTrue(masked.startswith("SELECT 1;"))
        self.assertEqual(masked[-1], " ")

    def test_mask_dash_comment_requires_whitespace(self) -> None:
        text = "SELECT 1--2; -- real comment"
        masked = mask_sql_comments(text)
        self.assertIn("SELECT 1--2;", masked)
        self.assertNotIn("real comment", masked)

    def test_mask_comment_only_input(self) -> None:
        text = "-- abc\n# def\n/* ghi */"
        masked = mask_sql_comments(text)
        self.assertEqual(len(masked), len(text))
        self.assertTrue(all(ch in " \n\t\r" for ch in masked))


if __name__ == "__main__":
    unittest.main()
