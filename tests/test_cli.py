import contextlib
import http.server
import io
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import looplane_cli as cli  # noqa: E402

SESSION = "good-token"


class FakeSite(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Cookie") != f"challenge_session={SESSION}":
            return self.reply(401, "Unauthorized\n")
        if self.path == "/api/challenges/f1-001/input":
            return self.reply(200, "3\n5 2 9\n")
        if self.path == "/api/challenges/f1-002/input":
            return self.reply(403, "Challenge is not available\n")
        self.reply(404, "Challenge not found\n")

    def reply(self, code, body):
        self.send_response(code)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *args):
        pass


PY_SOLUTION = "n = int(input())\nprint(min(map(int, input().split())))\n"
JAVA_SOLUTION = """import java.util.Scanner;
public class Solution {
    public static void main(String[] args) {
        Scanner in = new Scanner(System.in);
        int n = in.nextInt(), best = Integer.MAX_VALUE;
        for (int i = 0; i < n; i++) best = Math.min(best, in.nextInt());
        System.out.println(best);
    }
}
"""


class CliTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.HTTPServer(("127.0.0.1", 0), FakeSite)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.folder = self.tmp / "f1-001"
        self.folder.mkdir()
        self.old_cwd = os.getcwd()
        os.chdir(self.folder)
        self.env = dict(os.environ)
        os.environ["XDG_CONFIG_HOME"] = str(self.tmp / "config")
        os.environ.pop("LOOPLANE_SESSION", None)
        os.environ["LOOPLANE_URL"] = self.url
        os.environ.pop("NO_PROXY", None)
        os.environ["no_proxy"] = "127.0.0.1"

    def tearDown(self):
        os.chdir(self.old_cwd)
        os.environ.clear()
        os.environ.update(self.env)
        shutil.rmtree(self.tmp)

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def login(self):
        self.run_cli("login", "--url", self.url, "--session", f"challenge_session={SESSION}; Path=/")

    def test_login_strips_cookie_name_and_saves_privately(self):
        self.login()
        config = cli.read_config()
        self.assertEqual(config["session"], SESSION)
        if os.name != "nt":
            self.assertEqual(cli.config_path().stat().st_mode & 0o777, 0o600)

    def test_load_uses_folder_name(self):
        self.login()
        code, out, _ = self.run_cli("load")
        self.assertEqual(code, 0, out)
        self.assertEqual((self.folder / "in.txt").read_text(), "3\n5 2 9\n")

    def test_load_with_explicit_id_remembers_it(self):
        self.login()
        other = self.tmp / "work"
        other.mkdir()
        os.chdir(other)
        self.assertEqual(self.run_cli("load", "--chall", "F1-001")[0], 0)
        self.assertEqual((other / ".looplane").read_text().strip(), "f1-001")
        (other / "in.txt").unlink()
        self.assertEqual(self.run_cli("load")[0], 0)
        self.assertTrue((other / "in.txt").exists())

    def test_load_errors(self):
        code, _, err = self.run_cli("load")
        self.assertIn("login", err)
        self.login()
        code, _, err = self.run_cli("load", "-c", "f1-002")
        self.assertEqual(code, 1)
        self.assertIn("locked", err)
        code, _, err = self.run_cli("load", "--chall", "zz-999")
        self.assertIn("no challenge", err)
        os.environ["LOOPLANE_SESSION"] = "wrong"
        code, _, err = self.run_cli("load")
        self.assertIn("not signed in", err)

    def test_python_test_and_run(self):
        (self.folder / "solution.py").write_text(PY_SOLUTION)
        (self.folder / "test.txt").write_text("2\n4 3\n")
        (self.folder / "test.ans").write_text("3\n")
        code, out, err = self.run_cli("test")
        self.assertEqual(code, 0, err)
        self.assertIn("3", out)
        self.assertIn("PASS", err)
        code, _, err = self.run_cli("test", "--expect", "4")
        self.assertEqual(code, 1)
        self.assertIn("FAIL", err)
        code, _, err = self.run_cli("run")
        self.assertIn("in.txt not found", err)

    @unittest.skipUnless(shutil.which("javac"), "no JDK")
    def test_java(self):
        (self.folder / "Solution.java").write_text(JAVA_SOLUTION)
        (self.folder / "test.txt").write_text("3\n7 1 8\n")
        code, out, err = self.run_cli("test", "--expect", "1")
        self.assertEqual(code, 0, err)
        self.assertIn("PASS", err)

    @unittest.skipUnless(shutil.which("javac"), "no JDK")
    def test_java_compile_error(self):
        (self.folder / "Solution.java").write_text("class Solution { nope }")
        (self.folder / "test.txt").write_text("1\n1\n")
        code, _, err = self.run_cli("test")
        self.assertEqual(code, 1)
        self.assertIn("compilation failed", err)

    def test_both_languages_need_lang(self):
        (self.folder / "solution.py").write_text(PY_SOLUTION)
        (self.folder / "Solution.java").write_text(JAVA_SOLUTION)
        (self.folder / "test.txt").write_text("1\n6\n")
        code, _, err = self.run_cli("test")
        self.assertIn("--lang", err)
        code, _, err = self.run_cli("test", "--lang", "py", "--expect", "6")
        self.assertEqual(code, 0, err)


if __name__ == "__main__":
    unittest.main()
