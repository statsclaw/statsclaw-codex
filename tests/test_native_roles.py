"""Validate the native role definitions and the setup role list."""

from pathlib import Path
import re
import tomllib
import unittest


ROOT = Path(__file__).resolve().parents[1]
ROLES = {"leader", "planner", "builder", "tester", "simulator", "scriber",
         "reviewer", "distiller", "shipper"}


class NativeRoleTests(unittest.TestCase):
    def test_native_roles_reference_the_original_instructions(self):
        definitions = ROOT / "agents" / "native"
        self.assertEqual({path.stem for path in definitions.glob("*.toml")}, ROLES)
        for role in sorted(ROLES):
            with self.subTest(role=role):
                source = f"agents/{role}.md"
                with (definitions / f"{role}.toml").open("rb") as file:
                    definition = tomllib.load(file)
                self.assertEqual(definition["name"], f"statsclaw-{role}")
                self.assertTrue(definition["description"].strip())
                self.assertIn(source, definition["developer_instructions"])
                self.assertTrue((ROOT / source).is_file())

    def test_setup_installs_each_native_role(self):
        launcher = (ROOT / "setup.cmd").read_text(encoding="utf-8")
        match = re.search(r'^set "ROLES=([^"]+)"$', launcher, re.MULTILINE)
        self.assertIsNotNone(match)
        self.assertCountEqual(match.group(1).split(), ROLES)


if __name__ == "__main__":
    unittest.main()
