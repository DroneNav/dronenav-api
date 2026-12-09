"""Regression tests for SITL endpoint allocation."""

import os
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from app.services import flight_execution_service as service


class SITLEndpointAllocationTests(unittest.TestCase):

    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)

        root = Path(temporary_directory.name)

        (root / "tmp").mkdir()

        self.state_path = (
            root / "tmp" / "dronenav_sitl_sequence"
        )

        service_path = (
            root
            / "app"
            / "services"
            / "flight_execution_service.py"
        )

        path_patcher = patch.object(
            service,
            "__file__",
            str(service_path),
        )

        path_patcher.start()
        self.addCleanup(path_patcher.stop)

        environment_patcher = patch.dict(os.environ)

        environment_patcher.start()
        self.addCleanup(environment_patcher.stop)

        os.environ.pop(
            "DRONENAV_PERIPHERAL_ENDPOINTS",
            None,
        )

    def configure(self, primary, peripheral=None):
        os.environ["DRONENAV_SITL_ENDPOINTS"] = primary

        if peripheral is None:
            os.environ.pop(
                "DRONENAV_PERIPHERAL_ENDPOINTS",
                None,
            )
        else:
            os.environ["DRONENAV_PERIPHERAL_ENDPOINTS"] = (
                peripheral
            )

    def test_single_aircraft(self):
        self.configure(
            "tcp:127.0.0.1:15762",
            "tcp:127.0.0.1:15763",
        )

        expected = (
            "tcp:127.0.0.1:15762",
            "tcp:127.0.0.1:15763",
        )

        self.assertEqual(
            service.next_sitl_connection(),
            expected,
        )

        self.assertEqual(
            service.next_sitl_connection(),
            expected,
        )

        self.assertEqual(
            self.state_path.read_text(),
            "2",
        )

    def test_multiple_aircraft_wraparound(self):
        self.configure(
            "tcp:127.0.0.1:15762,"
            "tcp:127.0.0.1:15772",
            "tcp:127.0.0.1:15763,"
            "tcp:127.0.0.1:15773",
        )

        first = (
            "tcp:127.0.0.1:15762",
            "tcp:127.0.0.1:15763",
        )

        second = (
            "tcp:127.0.0.1:15772",
            "tcp:127.0.0.1:15773",
        )

        actual = [
            service.next_sitl_connection()
            for _ in range(4)
        ]

        self.assertEqual(
            actual,
            [first, second, first, second],
        )

        self.assertEqual(
            self.state_path.read_text(),
            "4",
        )

    def test_primary_only(self):
        self.configure(
            "tcp:127.0.0.1:15762,"
            "tcp:127.0.0.1:15772",
        )

        self.assertEqual(
            service.next_sitl_connection(),
            ("tcp:127.0.0.1:15762", None),
        )

        self.assertEqual(
            service.next_sitl_connection(),
            ("tcp:127.0.0.1:15772", None),
        )

        self.assertEqual(
            service.next_sitl_connection(),
            ("tcp:127.0.0.1:15762", None),
        )

    def test_mismatched_endpoint_counts(self):
        self.configure(
            "tcp:127.0.0.1:15762,"
            "tcp:127.0.0.1:15772",
            "tcp:127.0.0.1:15763",
        )

        with self.assertRaisesRegex(
            ValueError,
            "endpoint counts must match",
        ):
            service.next_sitl_connection()

        self.assertFalse(self.state_path.exists())

    def test_duplicate_primary_endpoints(self):
        self.configure(
            "tcp:127.0.0.1:15762,"
            "tcp:127.0.0.1:15762",
            "tcp:127.0.0.1:15763,"
            "tcp:127.0.0.1:15773",
        )

        with self.assertRaisesRegex(
            ValueError,
            "endpoints must be unique",
        ):
            service.next_sitl_connection()

        self.assertFalse(self.state_path.exists())

    def test_duplicate_peripheral_endpoints(self):
        self.configure(
            "tcp:127.0.0.1:15762,"
            "tcp:127.0.0.1:15772",
            "tcp:127.0.0.1:15763,"
            "tcp:127.0.0.1:15763",
        )

        with self.assertRaisesRegex(
            ValueError,
            "endpoints must be unique",
        ):
            service.next_sitl_connection()

        self.assertFalse(self.state_path.exists())

    def test_overlapping_endpoints(self):
        self.configure(
            "tcp:127.0.0.1:15762",
            "tcp:127.0.0.1:15762",
        )

        with self.assertRaisesRegex(
            ValueError,
            "endpoints must be unique",
        ):
            service.next_sitl_connection()

        self.assertFalse(self.state_path.exists())

    def test_empty_primary_endpoint(self):
        self.configure(
            "tcp:127.0.0.1:15762,",
        )

        with self.assertRaisesRegex(
            ValueError,
            "Invalid SITL endpoint configuration",
        ):
            service.next_sitl_connection()

        self.assertFalse(self.state_path.exists())

    def test_empty_peripheral_endpoint(self):
        self.configure(
            "tcp:127.0.0.1:15762",
            "",
        )

        with self.assertRaisesRegex(
            ValueError,
            "Invalid peripheral endpoint configuration",
        ):
            service.next_sitl_connection()

        self.assertFalse(self.state_path.exists())


if __name__ == "__main__":
    unittest.main()

