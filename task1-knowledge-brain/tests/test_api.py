import httpx, pytest
from fastapi.testclient import TestClient
from kb.api import create_app
from kb.crawler import PoliteFetcher
from kb.config import Settings
from tests.conftest import BASE, FakeSite


@pytest.fixture
def client(tmp_path):
    site = FakeSite()
    s = Settings(sitemap_url=f"{BASE}/sitemap.xml", db_path=str(tmp_path / "t.db"), request_delay_s=0, max_attempts=2, api_key=None, service_token="tok")
    f = PoliteFetcher(s, httpx.AsyncClient(transport=httpx.MockTransport(site.handler)))
    async def ns(_): return None
    f.sleep = ns
    app = create_app(s, fetcher=f)
    with TestClient(app) as c:
        yield c


H = {"Authorization": "Bearer tok"}


def test_auth_required(client):
    assert client.post("/query", json={"question": "hello there"}).status_code == 401
    assert client.get("/health").status_code == 200


def test_validation_error(client):
    assert client.post("/query", json={"question": "x"}, headers=H).status_code == 422


def test_ingest_then_query_end_to_end(client):
    assert client.post("/ingestion/run", headers=H).status_code == 202
    st = client.get("/ingestion/status", headers=H).json()
    assert st["last_report"]["added"] == 4
    r = client.post("/query", json={"question": "How do I change my website logo?"}, headers={**H, "x-request-id": "abc"})
    assert r.status_code == 200 and r.headers["x-request-id"] == "abc"
    assert r.json()["status"] == "answered"


def test_escalation_roundtrip(client):
    e = client.post("/escalations", json={"question": "Why is invoice 42 wrong?"}, headers=H).json()["id"]
    assert client.get("/escalations", headers=H).json()[0]["id"] == e
    assert client.post(f"/escalations/{e}/resolve", json={"answer": "Invoice 42 had tax applied."}, headers=H).status_code == 200
    assert client.post("/escalations/999/resolve", json={"answer": "nope nope"}, headers=H).status_code == 404
