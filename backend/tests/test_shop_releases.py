import sys
import threading
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "demo"))

from app.probes import assess  # noqa: E402
from shop import make_server  # noqa: E402

CARD = "/card?msg=%7B%7B1337*1001%7D%7D"
FILE = "/files?name=..%2Fconfig%2Fshop.env"
GO = "/go?next=https%3A%2F%2Fexample.invalid%2F"


@pytest.fixture
def shop():
    servers = []

    def start(release: int) -> str:
        server = make_server(0, release)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_port}"

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("release", [1, 2, 3, 4, 5])
def test_old_releases_do_not_serve_the_new_routes(shop, release):
    base = shop(release)
    assert [httpx.get(base + path).status_code for path in (CARD, FILE, GO)] == [404, 404, 404]


def test_release_6_is_vulnerable_in_all_three_places(shop):
    base = shop(6)
    assert "1338337" in httpx.get(base + CARD).text
    assert "para-shop internal config" in httpx.get(base + FILE).text
    redirect = httpx.get(base + GO)
    assert redirect.status_code == 302
    assert 'href="https://example.invalid/"' in redirect.text


def test_release_7_fixes_the_template_and_the_traversal_but_not_the_redirect(shop):
    base = shop(7)
    assert "1338337" not in httpx.get(base + CARD).text
    assert "{{1337*1001}}" in httpx.get(base + CARD).text
    assert httpx.get(base + FILE).status_code == 403
    assert httpx.get(base + GO).status_code == 302


def test_release_8_brings_the_template_injection_back(shop):
    base = shop(8)
    assert "1338337" in httpx.get(base + CARD).text
    assert httpx.get(base + FILE).status_code == 403


def test_traversal_never_reads_the_real_disk(shop):
    base = shop(6)
    assert httpx.get(base + "/files?name=..%2F..%2F..%2F..%2Fetc%2Fpasswd").status_code == 404


def _confirmed(base: str) -> set[str]:
    texts = [line["text"] for line in assess(base, None, extra=True)[0]]
    wanted = ("gift card", "file download", "Open redirect")
    return {w for w in wanted if any(t.startswith("Confirmed") and w in t for t in texts)}


def test_extra_probes_confirm_release_6_and_only_the_redirect_on_release_7(shop):
    assert _confirmed(shop(6)) == {"gift card", "file download", "Open redirect"}
    assert _confirmed(shop(7)) == {"Open redirect"}
    assert _confirmed(shop(8)) == {"gift card", "Open redirect"}


def test_assess_skips_the_extra_probes_by_default(shop):
    lines, _ = assess(shop(6), None)
    assert not any("/card" in line["text"] or "/go" in line["text"] for line in lines)
