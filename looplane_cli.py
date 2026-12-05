"""Looplane command-line helper.

Three everyday commands, modelled on the usual Advent of Code helpers:

    lll [--chall ID]   download your input into in.txt
    llt [file]         run your solution with test.txt as stdin
    llr [file]         run your solution with in.txt as stdin

They are also available as `looplane load|test|run`, plus `looplane login`
to save your session cookie. Works with solution.py or Solution.java / Main.java
in the current folder. Standard library only.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

__version__ = "0.1.0"

DEFAULT_URL = "https://looplane-staging.vercel.app"
COOKIE_NAME = "challenge_session"
ID_FILE = ".looplane"
BUILD_DIR = ".looplane-build"
CHALLENGE_ID = re.compile(r"^[a-z0-9]+-\d{3}$")


class CliError(Exception):
    """A problem worth a one-line message, not a traceback."""


# --------------------------------------------------------------------------
# Configuration


def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "looplane" / "config.json"


def read_config() -> dict:
    path = config_path()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise CliError(f"could not read {path}: {error}") from error


def write_config(config: dict) -> Path:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    try:
        path.chmod(0o600)  # the session cookie is a password in all but name
    except OSError:
        pass
    return path


def settings() -> tuple[str, str | None]:
    config = read_config()
    url = os.environ.get("LOOPLANE_URL") or config.get("url") or DEFAULT_URL
    session = os.environ.get("LOOPLANE_SESSION") or config.get("session")
    return url.rstrip("/"), session


def clean_cookie(value: str) -> str:
    """Accept the bare value or a pasted `challenge_session=...` pair."""
    value = value.strip().strip('"')
    if value.startswith(COOKIE_NAME + "="):
        value = value[len(COOKIE_NAME) + 1 :]
    return value.split(";")[0].strip()


# --------------------------------------------------------------------------
# Challenge id


def resolve_challenge(explicit: str | None, folder: Path) -> str:
    if explicit:
        return explicit.strip().lower()
    id_file = folder / ID_FILE
    if id_file.exists():
        saved = id_file.read_text(encoding="utf-8").strip()
        if saved:
            return saved
    if CHALLENGE_ID.match(folder.name.lower()):
        return folder.name.lower()
    raise CliError(
        "which challenge? Pass its id (e.g. `lll --chall f1-001`) "
        "or name this folder after it."
    )


# --------------------------------------------------------------------------
# Download


def fetch_input(url: str, session: str, challenge: str) -> str:
    request = urllib.request.Request(
        f"{url}/api/challenges/{challenge}/input",
        headers={
            "Cookie": f"{COOKIE_NAME}={session}",
            "User-Agent": f"looplane-cli/{__version__}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        messages = {
            401: "not signed in: your session expired or the cookie is wrong. "
            "Run `looplane login` again.",
            403: f"{challenge} is still locked. Finish the previous challenge first.",
            404: f"no challenge called {challenge}. Check the id on its page.",
        }
        raise CliError(messages.get(error.code, f"server answered {error.code}")) from error
    except urllib.error.URLError as error:
        raise CliError(f"could not reach {url}: {error.reason}") from error


def cmd_load(args: argparse.Namespace) -> int:
    url, session = settings()
    if not session:
        raise CliError("no session saved yet. Run `looplane login` first.")
    folder = Path.cwd()
    challenge = resolve_challenge(args.challenge, folder)
    text = fetch_input(url, session, challenge)
    out = folder / args.output
    out.write_text(text, encoding="utf-8")
    if args.challenge:
        (folder / ID_FILE).write_text(challenge + "\n", encoding="utf-8")
    lines = text.count("\n")
    print(f"Saved {challenge} input to {out.name} ({lines} lines, {len(text)} bytes).")
    return 0


def cmd_login(args: argparse.Namespace) -> int:
    config = read_config()
    url = args.url or config.get("url") or DEFAULT_URL
    print(f"Site: {url}")
    print(
        "Sign in on the site, open the browser dev tools "
        "(Application/Storage > Cookies), and copy the value of "
        f"`{COOKIE_NAME}`."
    )
    cookie = clean_cookie(args.session or getpass.getpass("Session cookie (hidden): "))
    if not cookie:
        raise CliError("no cookie given, nothing saved.")
    config.update(url=url.rstrip("/"), session=cookie)
    path = write_config(config)
    print(f"Saved to {path}.")
    return 0


# --------------------------------------------------------------------------
# Running solutions


def python_command() -> list[str]:
    for name in ("python3", "python"):
        found = shutil.which(name)
        if found:
            return [found]
    return [sys.executable]


def detect_language(folder: Path, forced: str | None) -> str:
    has_py = (folder / "solution.py").exists()
    java_main = java_main_class(folder)
    if forced:
        if forced == "py" and not has_py:
            raise CliError("no solution.py in this folder.")
        if forced == "java" and not java_main:
            raise CliError("no Solution.java or Main.java in this folder.")
        return forced
    if has_py and java_main:
        raise CliError("found both solution.py and Java code: add --lang py or --lang java.")
    if has_py:
        return "py"
    if java_main:
        return "java"
    raise CliError("no solution.py, Solution.java or Main.java in this folder.")


def java_main_class(folder: Path) -> str | None:
    for name in ("Solution", "Main"):
        if (folder / f"{name}.java").exists():
            return name
    return None


def build_command(folder: Path, language: str) -> list[str]:
    if language == "py":
        return python_command() + [str(folder / "solution.py")]
    javac, java = shutil.which("javac"), shutil.which("java")
    if not javac or not java:
        raise CliError("Java is not installed (need both javac and java on PATH).")
    build = folder / BUILD_DIR
    build.mkdir(exist_ok=True)
    sources = sorted(str(p) for p in folder.glob("*.java"))
    compiled = subprocess.run([javac, "-d", str(build), *sources])
    if compiled.returncode != 0:
        raise CliError("compilation failed (see the javac errors above).")
    return [java, "-cp", str(build), java_main_class(folder) or "Solution"]


def run_solution(args: argparse.Namespace, default_input: str) -> int:
    folder = Path.cwd()
    input_file = folder / (args.file or default_input)
    if not input_file.exists():
        hint = (
            " Run `lll` first."
            if input_file.name == "in.txt"
            else " Paste the example from the problem into it."
        )
        raise CliError(f"{input_file.name} not found.{hint}")
    language = detect_language(folder, args.lang)
    command = build_command(folder, language)
    label = "Python" if language == "py" else "Java"
    print(f"--- {label} < {input_file.name}", file=sys.stderr, flush=True)
    start = time.perf_counter()
    with input_file.open("rb") as stdin:
        result = subprocess.run(command, stdin=stdin, capture_output=args.check is not None)
    elapsed = time.perf_counter() - start
    if args.check is not None:
        sys.stdout.write(result.stdout.decode("utf-8", "replace"))
        sys.stderr.write(result.stderr.decode("utf-8", "replace"))
        sys.stdout.flush()
    status = "ok" if result.returncode == 0 else f"exit code {result.returncode}"
    print(f"--- {status} in {elapsed:.2f}s", file=sys.stderr)
    if result.returncode != 0:
        return result.returncode
    if args.check is not None:
        return compare(result.stdout.decode("utf-8", "replace"), args.check)
    return 0


def compare(output: str, expected: str) -> int:
    got, want = output.strip(), expected.strip()
    if got == want:
        print(f"PASS: matches {want!r}", file=sys.stderr)
        return 0
    print(f"FAIL: expected {want!r}, got {got!r}", file=sys.stderr)
    return 1


def expected_answer(folder: Path, given: str | None, input_name: str) -> str | None:
    """`--expect VALUE` wins; otherwise test.txt pairs with test.ans if present."""
    if given is not None:
        return given
    if input_name == "test.txt":
        answer = folder / "test.ans"
        if answer.exists():
            return answer.read_text(encoding="utf-8")
    return None


def cmd_test(args: argparse.Namespace) -> int:
    args.check = expected_answer(Path.cwd(), args.expect, args.file or "test.txt")
    return run_solution(args, "test.txt")


def cmd_run(args: argparse.Namespace) -> int:
    args.check = None
    return run_solution(args, "in.txt")


# --------------------------------------------------------------------------
# Argument parsing and entry points


def add_run_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("file", nargs="?", help="input file to use as stdin")
    parser.add_argument("--lang", choices=("py", "java"), help="pick a language if both exist")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="looplane", description=__doc__.split("\n\n")[0])
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    login = sub.add_parser("login", help="save the site URL and your session cookie")
    login.add_argument("--url", help=f"site address (default {DEFAULT_URL})")
    login.add_argument("--session", help="cookie value (otherwise asked for, hidden)")
    login.set_defaults(func=cmd_login)

    load = sub.add_parser("load", help="download your input into in.txt")
    load.add_argument("-c", "--chall", dest="challenge", help="challenge id, e.g. f1-001")
    load.add_argument("-o", "--output", default="in.txt", help="file to write (default in.txt)")
    load.set_defaults(func=cmd_load)

    test = sub.add_parser("test", help="run your solution on test.txt")
    add_run_options(test)
    test.add_argument("--expect", help="expected answer to compare against")
    test.set_defaults(func=cmd_test)

    run = sub.add_parser("run", help="run your solution on in.txt")
    add_run_options(run)
    run.set_defaults(func=cmd_run)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except CliError as error:
        print(f"looplane: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


def load_main() -> None:
    sys.exit(main(["load", *sys.argv[1:]]))


def test_main() -> None:
    sys.exit(main(["test", *sys.argv[1:]]))


def run_main() -> None:
    sys.exit(main(["run", *sys.argv[1:]]))


if __name__ == "__main__":
    sys.exit(main())
