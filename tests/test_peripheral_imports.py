"""Regression tests for peripheral module import dependencies."""

import subprocess
import sys
import unittest


class PeripheralImportTests(unittest.TestCase):

    def test_api_service_import_first(self):
        self.verify_imports(
            "app.services.aircraft_peripheral_service",
            "app.navproxy.peripheral.manager",
        )

    def test_peripheral_manager_import_first(self):
        self.verify_imports(
            "app.navproxy.peripheral.manager",
            "app.services.aircraft_peripheral_service",
        )

    def verify_imports(self, first, second):
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                f"import {first}; import {second}",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )

        self.assertEqual(
            result.returncode,
            0,
            result.stderr,
        )


if __name__ == "__main__":
    unittest.main()

