"""Shared test setup. Every test runs with a fake API key, a fake Anthropic client and the
network blocked, so no test can reach the network or see a real key, and with a fake
keyboard, so no test waits for a reviewer.
"""

import io
import socket
from dataclasses import dataclass, field
from types import SimpleNamespace

import pytest

from impact_check import ai_client

FAKE_KEY = "sk-test-fake-key-0123456789abcdef"
EMPTY_REPLY = '{"affected_tests": [], "uncovered": []}'


@dataclass
class FakeAI:
    """Controls what the fake client returns, and records how it was built and what was sent."""

    reply_text: str = EMPTY_REPLY
    stop_reason: str = "end_turn"
    error: BaseException | None = None  # raised by create(); KeyboardInterrupt simulates Ctrl+C during the wait
    clients: list[dict] = field(default_factory=list)  # keyword arguments of each anthropic.Anthropic(...)
    requests: list[dict] = field(default_factory=list)  # keyword arguments of each messages.create(...)


@pytest.fixture(autouse=True)
def fake_ai(monkeypatch):
    """Replace anthropic.Anthropic with a fake for every test, and set a fake IMPACT_API_KEY."""
    fake = FakeAI()

    class FakeClient:
        def __init__(self, **kwargs):
            fake.clients.append(kwargs)
            self.messages = self

        def create(self, **kwargs):
            fake.requests.append(kwargs)
            if fake.error is not None:
                raise fake.error
            content = [
                SimpleNamespace(type="thinking", thinking=""),  # adaptive thinking comes first
                SimpleNamespace(type="text", text=fake.reply_text),
            ]
            return SimpleNamespace(stop_reason=fake.stop_reason, content=content)

    monkeypatch.setenv(ai_client.API_KEY_VARIABLE, FAKE_KEY)
    monkeypatch.setattr(ai_client.anthropic, "Anthropic", FakeClient)
    return fake


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """No test may use the network. Every socket connection and address lookup is refused and
    recorded, and a test that tried one fails, even if the code under test caught the error
    (a failed connection becomes an AI error the tool handles, so the test itself could pass).
    """
    tried = []  # every address this test tried to reach

    def refuse_connect(sock, address):
        tried.append(address)
        raise OSError(f"network blocked in tests: tried to connect to {address}")

    def refuse_lookup(host, port, *args, **kwargs):
        tried.append((host, port))
        raise OSError(f"network blocked in tests: tried to look up {host}")

    monkeypatch.setattr(socket.socket, "connect", refuse_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse_connect)
    monkeypatch.setattr(socket, "getaddrinfo", refuse_lookup)
    yield
    if tried:
        pytest.fail(f"the test tried the network: {tried}", pytrace=False)


@pytest.fixture(autouse=True)
def run_in_temporary_folder(monkeypatch, tmp_path):
    """Every test runs in its own temporary folder, so a relative path typed at an export prompt
    can never write into the repository. Tests use absolute paths for their fixtures."""
    monkeypatch.chdir(tmp_path)


@pytest.fixture(autouse=True)
def no_reviewer(monkeypatch):
    """Review reads from sys.stdin through input(). By default nothing is typed: the first review
    prompt gets end of input, so a run that reaches review stops there (exit 3). A test that
    scripts a reviewer replaces sys.stdin itself.
    """
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
