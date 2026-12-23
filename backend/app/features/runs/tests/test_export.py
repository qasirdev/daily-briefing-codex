"""Sending spans to a collector (spec 019). The collector is a small server on this computer."""

import socket
import subprocess
import sys
import textwrap
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from opentelemetry import trace

from backend.app.features.runs.export import close, exported_spans, provider_for
from backend.app.features.runs.tracing import app_span, set_attrs


@pytest.fixture
def collector() -> Iterator[tuple[str, list[bytes]]]:
    got: list[bytes] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            got.append(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *_: object) -> None: ...

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1/traces", got
    server.shutdown()
    server.server_close()


def test_steps_arrive_without_private_text(collector: tuple[str, list[bytes]]) -> None:
    url, got = collector
    provider = provider_for(url)
    with pytest.raises(ValueError), app_span("briefing.plan", tracer=provider.get_tracer("t")) as s:
        set_attrs(s, llm_model="openai/x", title="PRIVATE TITLE")
        raise ValueError("PRIVATE ERROR")
    close(provider)
    sent = b"".join(got)
    assert b"briefing.plan" in sent and b"openai/x" in sent and b"daily-briefing-codex" in sent
    assert b"PRIVATE" not in sent


# A process of its own, because the tracer can be set only once in each.
RUN = """
    import sys
    from backend.app.features.runs.export import exported_spans
    from backend.app.features.runs.tracing import app_span

    with exported_spans(sys.argv[1]), app_span("briefing.plan"):
        pass
    print("done")
"""


def run_with(url: str) -> float:
    """How long a whole process with one span takes, from start to exit."""
    start = time.monotonic()
    command = [sys.executable, "-c", textwrap.dedent(RUN), url]
    done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=True)
    assert done.stdout == "done\n"
    return time.monotonic() - start


def test_a_run_sends_its_steps(collector: tuple[str, list[bytes]]) -> None:
    url, got = collector
    run_with(url)
    assert b"briefing.plan" in b"".join(got)


def test_a_collector_that_answers_drop_by_drop_holds_nothing_up() -> None:
    """Each byte restarts the client's own time limit, so only a limit on the whole helps."""
    with socket.create_server(("127.0.0.1", 0)) as server:

        def drip() -> None:
            connection, _ = server.accept()
            with connection:
                try:
                    while True:
                        connection.sendall(b"H")
                        time.sleep(0.5)
                except OSError:
                    return

        threading.Thread(target=drip, daemon=True).start()
        assert run_with(f"http://127.0.0.1:{server.getsockname()[1]}/v1/traces") < 10


@pytest.mark.parametrize("url", [None, ""])
def test_without_an_address_nothing_is_set_up(
    monkeypatch: pytest.MonkeyPatch, url: str | None
) -> None:
    def unwanted(*_: object) -> None:
        raise AssertionError("a tracer was set up")

    monkeypatch.setattr(trace, "set_tracer_provider", unwanted)
    monkeypatch.setattr("backend.app.features.runs.export.provider_for", unwanted)
    with exported_spans(url):
        pass


def test_a_missing_collector_holds_nothing_up() -> None:
    provider = provider_for("http://127.0.0.1:9/v1/traces")
    with app_span("briefing.plan", tracer=provider.get_tracer("t")):
        pass
    start = time.monotonic()
    close(provider)
    assert time.monotonic() - start < 8
