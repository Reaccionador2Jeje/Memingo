import unittest
from unittest.mock import patch

from memingo.mgoa_cli import main


class MgoaInstallCommandTests(unittest.TestCase):
    @patch("memingo.mgoa_cli.install_app")
    def test_install_with_package_installs_globally(self, install_app):
        install_app.return_value = {
            "name": "demo-tool",
            "version": "1.0.0",
            "commands": ["demo"],
            "wrappers": ["/home/test/.local/bin/demo"],
        }
        self.assertEqual(main(["install", "demo-tool"]), 0)
        install_app.assert_called_once_with("demo-tool", None, system=False)

    @patch("memingo.mgoa_cli.install_app")
    def test_install_system_flag_is_forwarded(self, install_app):
        install_app.return_value = {
            "name": "demo-tool",
            "version": "1.0.0",
            "commands": ["demo"],
            "wrappers": ["/usr/local/bin/demo"],
        }
        self.assertEqual(main(["install", "demo-tool", "--system"]), 0)
        install_app.assert_called_once_with("demo-tool", None, system=True)

    @patch("memingo.mgoa_cli.install_project")
    def test_install_without_package_keeps_project_dependency_behavior(self, install_project):
        install_project.return_value = []
        self.assertEqual(main(["install"]), 0)
        install_project.assert_called_once_with(".", None)


if __name__ == "__main__":
    unittest.main()
