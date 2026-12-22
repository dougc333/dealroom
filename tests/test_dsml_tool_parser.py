"""Unit tests for DeepSeek DSML closing-tag compatibility in parse_response ($0, deterministic)."""

from __future__ import annotations

import unittest

from dealroom_harness.agent.tools import parse_response


class TestDsmlToolParser(unittest.TestCase):
    def test_accepts_deepseek_dsml_closing_tag_after_valid_json(self) -> None:
        raw = (
            'I will inspect the manifest.\n'
            '<TOOL_CALL>{"name": "get_room_manifest", "args": {"max_tokens": 4000}}'
            '</\uff5cDSML\uff5c parameter> </\uff5cDSML\uff5c invoke> </\uff5cDSML\uff5c calls>'
        )
        parsed = parse_response(raw)
        self.assertIsNone(parsed.error)
        self.assertIsNotNone(parsed.tool_call)
        self.assertEqual(parsed.tool_call.name, "get_room_manifest")
        self.assertEqual(parsed.tool_call.args, {"max_tokens": 4000})

    def test_still_rejects_missing_closing_tag(self) -> None:
        raw = '<TOOL_CALL>{"name": "get_room_manifest", "args": {}} trailing prose'
        parsed = parse_response(raw)
        self.assertIsNotNone(parsed.error)
        self.assertIsNone(parsed.tool_call)


if __name__ == "__main__":
    unittest.main()
