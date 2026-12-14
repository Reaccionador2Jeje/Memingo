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

    @patch("memingo.mgoa_cli.atdev_login")
    def test_login_uses_atdev_accounts_and_displays_identity(self, atdev_login):
        atdev_login.return_value = {"sub": "42", "name": "Cris", "email": "dev@example.test"}
        self.assertEqual(main(["login"]), 0)
        atdev_login.assert_called_once_with(open_browser=True)

    @patch("memingo.mgoa_cli.atdev_login")
    def test_login_can_print_browser_url_manually(self, atdev_login):
        atdev_login.return_value = {"sub": "42", "name": "Cris", "email": "dev@example.test"}
        self.assertEqual(main(["login", "--no-browser"]), 0)
        atdev_login.assert_called_once_with(open_browser=False)

    @patch("memingo.mgoa_cli.atdev_logout")
    def test_logout_removes_local_session(self, atdev_logout):
        atdev_logout.return_value = True
        self.assertEqual(main(["logout"]), 0)
        atdev_logout.assert_called_once_with()

    @patch("memingo.mgoa_cli.user_info")
    def test_whoami_reads_atdev_identity(self, user_info):
        user_info.return_value = {"sub": "42", "name": "Cris", "email": "dev@example.test"}
        self.assertEqual(main(["whoami"]), 0)
        user_info.assert_called_once_with()



if __name__ == "__main__":
    unittest.main()
