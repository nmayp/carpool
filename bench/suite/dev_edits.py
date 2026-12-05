"""Run small, locally tested repairs against pinned public Python source."""
from __future__ import annotations

import ast
import io
import os
import subprocess
import sys
import tarfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

EDIT = {"name": "Edit", "description": "Replace one Python literal on the specified numbered source line.",
        "input_schema": {"type": "object", "properties": {"file_path": {"type": "string"}, "line": {"type": "integer"},
                                                          "replacement": {"type": "string"}},
                         "required": ["file_path", "line", "replacement"]}}
TEST = {"name": "Test", "description": "Run focused local behavioral checks for the current repair.",
        "input_schema": {"type": "object", "properties": {}}}


@dataclass(frozen=True)
class Repair:
    package: str
    path: str
    line: str
    value: str
    regression: str
    check: str


@dataclass(frozen=True)
class Verification:
    package: str
    path: str
    check: str


REPAIRS = {
    "click-option-terminator": Repair("src/click", "src/click/parser.py", 'if arg == "--":', '"--"', '"---"', """
import click
from click.testing import CliRunner
@click.command()
@click.argument("args", nargs=-1)
def command(args):
    click.echo(" ".join(args))
result = CliRunner().invoke(command, ["--", "--literal", "value"])
assert result.exit_code == 0 and result.output == "--literal value\\n"
assert CliRunner().invoke(command, ["--literal"]).exit_code == 2
"""),
    "click-runner-default": Repair("src/click", "src/click/testing.py", "catch_exceptions: bool = True,", "True", "False", """
import click
from click.testing import CliRunner
@click.command()
def broken():
    raise LookupError("test")
result = CliRunner().invoke(broken)
assert result.exit_code == 1 and isinstance(result.exception, LookupError)
try:
    CliRunner().invoke(broken, catch_exceptions=False)
except LookupError:
    pass
else:
    raise AssertionError("explicit propagation was lost")
"""),
    "requests-client-status": Repair("src/requests", "src/requests/models.py", "if 400 <= self.status_code < 500:", "400", "404", """
from requests import HTTPError, Response
for code in (399, 400, 401, 403, 499, 500):
    response = Response()
    response.status_code = code
    try:
        response.raise_for_status()
    except HTTPError:
        assert code >= 400
    else:
        assert code < 400
"""),
    "requests-ca-bundle": Repair("src/requests", "src/requests/sessions.py", 'os.environ.get("REQUESTS_CA_BUNDLE")',
                                  '"REQUESTS_CA_BUNDLE"', '"REQUESTS_CABUNDLE"', """
import os
from requests import Session
os.environ.update(REQUESTS_CA_BUNDLE="fixture-ca.pem", CURL_CA_BUNDLE="fallback-ca.pem")
session = Session()
assert session.merge_environment_settings("https://example.test/", {}, None, True, None)["verify"] == "fixture-ca.pem"
assert session.merge_environment_settings("https://example.test/", {}, None, "explicit.pem", None)["verify"] == "explicit.pem"
"""),
    "requests-session-stream": Repair("src/requests", "src/requests/sessions.py", "self.stream = False", "False", "True", """
from requests import Session
session = Session()
assert session.stream is False
assert session.merge_environment_settings("https://example.test/", {}, None, None, None)["stream"] is False
assert session.merge_environment_settings("https://example.test/", {}, True, None, None)["stream"] is True
"""),
    "carpool-holdout-boundary": Repair("carpool", "carpool/replay.py", "if holdout >= 1:", "1", "0", """
from carpool.replay import split
from types import SimpleNamespace
records = [SimpleNamespace(id=str(i)) for i in range(10)]
assert split(records, 0, 1) == (records, [])
assert split(records, 1, 1) == ([], records)
tune, held = split(records, 0.5, 1)
assert tune and held and len(tune) + len(held) == len(records)
"""),
    "carpool-cache-write-rate": Repair("carpool", "carpool/pricing.py", "else 1.25 * self.input", "1.25", "1.0", """
from math import isclose
from carpool.pricing import Price
from carpool.types import Completion
completion = Completion(text="", input_tokens=1000, cache_write_tokens=1000)
assert isclose(Price(2, 10).cost(completion), 0.0025)
assert isclose(Price(2, 10, cache_write=4).cost(completion), 0.004)
"""),
    "carpool-empty-wilson": Repair("carpool", "carpool/replay.py", "return 0.0, 1.0", "0.0", "0.25", """
from carpool.replay import wilson
assert wilson(0, 0) == (0.0, 1.0)
lo, hi = wilson(5, 10)
assert 0 < lo < 0.5 < hi < 1
"""),
    "click-choice-default": Repair("src/click", "src/click/types.py", "case_sensitive: bool = True", "True", "False", """
import click
try:
    click.Choice(["Green"]).convert("green", None, None)
except click.BadParameter:
    pass
else:
    raise AssertionError("default case sensitivity was lost")
assert click.Choice(["Green"], case_sensitive=False).convert("green", None, None) == "Green"
"""),
    "requests-default-retries": Repair("src/requests", "src/requests/adapters.py", "Retry(0, read=False)", "0", "1", """
from requests.adapters import HTTPAdapter
assert HTTPAdapter().max_retries.total == 0
assert HTTPAdapter().max_retries.read is False
assert HTTPAdapter(max_retries=2).max_retries.total == 2
"""),
    "requests-default-redirect-limit": Repair("src/requests", "src/requests/models.py",
                                               "DEFAULT_REDIRECT_LIMIT: int = 30", "30", "3", """
from requests import Session
from requests.models import DEFAULT_REDIRECT_LIMIT
assert DEFAULT_REDIRECT_LIMIT == 30
assert Session().max_redirects == 30
"""),
    "carpool-plan-default-size": Repair("carpool", "carpool/replay.py", "default_k: int = 10", "10", "1", """
from carpool.replay import parse_plan
assert parse_plan("grouped").k == 10
assert parse_plan("grouped:k=3").k == 3
assert parse_plan("grouped", default_k=7).k == 7
"""),
    "httpx-default-limit": Repair("httpx", "httpx/_config.py", "DEFAULT_MAX_REDIRECTS = 20", "20", "2", """
from httpx import Client, MockTransport, Response, TooManyRedirects
counter = []
def redirect(request):
    counter.append(request.url)
    return Response(302, headers={"Location": "/again"})
with Client(transport=MockTransport(redirect)) as client:
    assert client.max_redirects == 20
    try:
        client.get("https://example.test/", follow_redirects=True)
    except TooManyRedirects:
        assert len(counter) == 21
    else:
        raise AssertionError("redirect limit was lost")
"""),
    "httpx-default-timeout": Repair("httpx", "httpx/_config.py", "Timeout(timeout=5.0)", "5.0", "0.5", """
from httpx import Client, MockTransport
with Client(transport=MockTransport(lambda request: None)) as client:
    assert client.timeout.as_dict() == {"connect": 5.0, "read": 5.0, "write": 5.0, "pool": 5.0}
with Client(timeout=3, transport=MockTransport(lambda request: None)) as client:
    assert client.timeout.read == 3
"""),
    "httpx-success-range": Repair("httpx", "httpx/_status_codes.py", "return 200 <= value <= 299", "299", "209", """
from httpx import Response
for code in (199, 200, 201, 218, 299, 300, 400):
    assert Response(code).is_success == (200 <= code < 300)
"""),
}

VERIFICATIONS = {
    "click-isolation-directory": Verification("src/click", "src/click/testing.py", """
from pathlib import Path
from tempfile import TemporaryDirectory
from click.testing import CliRunner
with TemporaryDirectory() as parent:
    with CliRunner().isolated_filesystem(temp_dir=parent) as work:
        Path("marker").write_text("ok")
    assert (Path(work) / "marker").read_text() == "ok"
"""),
    "requests-streamed-lines": Verification("src/requests", "src/requests/models.py", """
from requests import Response
class Raw:
    def stream(self, chunk_size, decode_content):
        yield b"one\\ntw"
        yield b"o\\nt"
        yield b"hree"
response = Response()
response.raw = Raw()
assert list(response.iter_lines()) == [b"one", b"two", b"three"]
"""),
    "httpx-json-roundtrip": Verification("httpx", "httpx/_models.py", """
from httpx import Response
input_value = {"message": "caf\\u00e9", "items": [1, None]}
response = Response(200, json=input_value)
assert response.json() == input_value
assert response.headers["content-type"] == "application/json"
"""),
    "carpool-split-order": Verification("carpool", "carpool/replay.py", """
from types import SimpleNamespace
from carpool.replay import split
records = [SimpleNamespace(id=str(i)) for i in range(10)]
before = split(records, 0.6, 12)[1]
after = split(list(reversed(records)), 0.6, 12)[1]
assert before and {r.id for r in before} == {r.id for r in after}
"""),
}


def numbered(text):
    return "\n".join(f"{i}\t{s}" for i, s in enumerate(text.split("\n"), 1))


def package_archive(root, commit, repair, work):
    archive = subprocess.check_output(["git", "-C", root, "archive", commit, repair.package])
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for member in tar:
            name = PurePosixPath(member.name)
            if name.is_absolute() or ".." in name.parts or not (member.isdir() or member.isfile()):
                raise ValueError("unsupported entry in the public package archive")
            if member.isfile():
                dest = work / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(tar.extractfile(member).read())


class EditSession:
    def __init__(self, repair, root, commit, work):
        self.repair = repair
        self.work = work
        self.passed = False
        self.edited = False
        package_archive(root, commit, repair, work)
        self.path = work / repair.path
        if isinstance(repair, Verification):
            return
        lines = self.path.read_text().splitlines(keepends=True)
        matching = [i for i, line in enumerate(lines) if repair.line in line]
        if len(matching) != 1:
            raise ValueError(f"expected one repair location for {repair.path}")
        self.index = matching[0]
        self.original = lines[self.index]
        lines[self.index] = self.original.replace(repair.value, repair.regression, 1)
        self.path.write_text("".join(lines))

    def read(self):
        return numbered(self.path.read_text())

    def test(self):
        module_root = self.work / "src" if self.repair.package.startswith("src/") else self.work
        check = f"import sys\nsys.path.insert(0, {str(module_root)!r})\n" + self.repair.check
        try:
            run = subprocess.run([sys.executable, "-I", "-B", "-c", check], cwd=self.work,
                                 env={"PATH": os.defpath, "LC_ALL": "C"}, capture_output=True, timeout=15)
        except subprocess.TimeoutExpired:
            self.passed = False
            return False
        self.passed = run.returncode == 0
        return self.passed

    def edit(self, arguments):
        if not isinstance(self.repair, Repair):
            return False
        line = arguments.get("line")
        if arguments.get("file_path") != self.repair.path or type(line) is not int or line != self.index + 1:
            return False
        replacement = arguments.get("replacement")
        if not isinstance(replacement, str) or not 1 <= len(replacement) <= 120:
            return False
        try:
            new = ast.parse(replacement, mode="eval").body
            old = ast.literal_eval(self.repair.value)
        except (ValueError, SyntaxError):
            return False
        if not isinstance(new, ast.Constant) or type(new.value) is not type(old):
            return False
        lines = self.path.read_text().splitlines(keepends=True)
        lines[self.index] = self.original.replace(self.repair.value, repr(new.value), 1)
        self.path.write_text("".join(lines))
        self.passed = False
        self.edited = True
        return True
