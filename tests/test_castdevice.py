"""Targeted tests for relay process-tree cleanup."""

import signal
import unittest
from unittest import mock

from cattqt.castdevice import _kill_relay_children


class ProcessCleanupTests(unittest.TestCase):
    @mock.patch("cattqt.castdevice.os.killpg")
    def test_timeout_fallback_kills_producer_process_groups(self, killpg):
        process = mock.Mock(pid=42)
        with mock.patch(
            "builtins.open", mock.mock_open(read_data="123 456\n")
        ):
            _kill_relay_children(process)
        self.assertEqual(
            killpg.call_args_list,
            [mock.call(123, signal.SIGKILL), mock.call(456, signal.SIGKILL)],
        )


if __name__ == "__main__":
    unittest.main()
