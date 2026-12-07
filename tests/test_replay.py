"""Verify the installed replay command with archived and historical inputs."""

import hashlib
import json
import subprocess
import tempfile
import unittest
import zipapp
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ReplayTests(unittest.TestCase):
    """Exercise comparison and input failures through the installed command."""

    def setUp(self):
        """Install the command and copy the fixtures outside the checkout."""
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.work = Path(workspace.name)
        self.command = self.work / "sensor-reading-replay"
        zipapp.create_archive(ROOT / "src", self.command, interpreter="/usr/bin/env python3.12")
        for name in ("archive.json", "previous.json"):
            (self.work / name).write_bytes((ROOT / "examples" / name).read_bytes())

    def run_replay(self):
        """Invoke the installed command against the current input files."""
        return subprocess.run(
            [self.command, "archive.json", "previous.json"], cwd=self.work,
            capture_output=True, timeout=5,
        )

    def save_inputs(self, archive, previous_readings):
        """Replace both fixtures with an archive and a matching historical snapshot."""
        raw = json.dumps(archive).encode()
        (self.work / "archive.json").write_bytes(raw)
        snapshot = {
            "parser_version": "legacy-v1", "archive_sha256": hashlib.sha256(raw).hexdigest(),
            "readings": previous_readings,
        }
        (self.work / "previous.json").write_text(json.dumps(snapshot))

    def test_replay_preserves_both_inputs_and_matches_by_id(self):
        """Compare paired outcomes in archive order and leave both files byte-identical."""
        before = [(self.work / name).read_bytes() for name in ("archive.json", "previous.json")]
        first = self.run_replay()
        second = self.run_replay()
        self.assertEqual((first.returncode, second.returncode), (0, 0), first.stderr)
        self.assertEqual(first.stdout, (ROOT / "examples" / "expected.json").read_bytes())
        self.assertEqual(second.stdout, first.stdout)
        self.assertEqual(before, [(self.work / name).read_bytes() for name in ("archive.json", "previous.json")])

    def test_second_archive_covers_signed_tenths_and_invalid_payloads(self):
        """Keep negative tenths exact and isolate boolean and unknown encoding errors."""
        self.save_inputs(
            [
                {"id": "T-01", "encoding": "tenths_celsius", "value": -1},
                {"id": "T-02", "encoding": "celsius", "value": True},
                {"id": "T-03", "encoding": "kelvin", "value": 9},
                {"id": "T-04", "encoding": "tenths_celsius", "value": 0},
            ],
            [
                {"id": "T-04", "temperature_c": "0.0"},
                {"id": "T-03", "temperature_c": "9.0"},
                {"id": "T-01", "temperature_c": "-1.0"},
                {"id": "T-02", "temperature_c": "1.0"},
            ],
        )
        result = self.run_replay()
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = json.loads(result.stdout)["readings"]
        self.assertEqual(
            [(row["id"], row["status"], row["replayed"]) for row in rows],
            [
                ("T-01", "changed", {"temperature_c": "-0.1"}),
                ("T-02", "error", {"error": "value_must_be_an_integer"}),
                ("T-03", "error", {"error": "unknown_temperature_encoding"}),
                ("T-04", "unchanged", {"temperature_c": "0.0"}),
            ],
        )

    def test_same_ids_do_not_make_a_modified_archive_match(self):
        """Reject a changed archive even when all message IDs are preserved."""
        path = self.work / "archive.json"
        path.write_bytes(path.read_bytes().replace(b"42", b"43"))
        result = self.run_replay()
        self.assertEqual((result.returncode, result.stdout), (2, b""))
        self.assertIn(b"different archive", result.stderr)

    def test_rejects_duplicate_and_unmatched_ids(self):
        """Reject ambiguous IDs and incomplete snapshots before printing a report."""
        reading = {"id": "T-01", "encoding": "celsius", "value": 4}
        previous = {"id": "T-01", "temperature_c": "4.0"}
        cases = [
            ([reading, reading], [previous], b"duplicate message ID"),
            ([reading], [previous, previous], b"duplicate message ID"),
            ([reading], [], b"different message IDs"),
        ]
        for archive, snapshot, message in cases:
            with self.subTest(message=message):
                self.save_inputs(archive, snapshot)
                result = self.run_replay()
                self.assertEqual((result.returncode, result.stdout), (2, b""))
                self.assertIn(message, result.stderr)

    def test_rejects_ambiguous_historical_outcome(self):
        """Reject conflicting outcome fields or duplicate JSON keys in the snapshot."""
        snapshot = self.work / "previous.json"
        original = snapshot.read_text()
        for outcome, message in (
            ('"temperature_c": "42.0", "error": "failed"', b"invalid previous result"),
            ('"temperature_c": "42.0", "temperature_c": "43.0"', b"duplicate JSON field"),
        ):
            with self.subTest(message=message):
                snapshot.write_text(original.replace('"temperature_c": "42.0"', outcome))
                result = self.run_replay()
                self.assertEqual((result.returncode, result.stdout), (2, b""))
                self.assertIn(message, result.stderr)
