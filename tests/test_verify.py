"""Regression tests for verification command status handling."""
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts import verify


class VerifyCommandTests(unittest.TestCase):
    def test_run_check_returns_false_for_nonzero_command(self):
        with patch.object(verify.subprocess, "run") as run:
            run.return_value.returncode = 3
            self.assertFalse(verify.run_check("expected failure", ["tool", "--check"], cwd=Path.cwd()))
        run.assert_called_once()

    def test_quick_mode_propagates_failed_check(self):
        with patch.object(verify, "run_check", return_value=False):
            self.assertEqual(verify.main(["--quick"]), 1)

    def test_live_preflight_block_is_nonzero(self):
        with patch.object(verify, "preflight_live", return_value=False):
            self.assertEqual(verify.main(["--preflight-live"]), 2)


if __name__ == "__main__":
    unittest.main()
