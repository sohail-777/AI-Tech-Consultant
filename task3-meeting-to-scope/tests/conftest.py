import json, pathlib
import httpx, pytest
from app.feasibility import KnowledgeBrainClient
from app.llm import Claude
from app.pipeline import Pipeline
from app.store import Store

T = pathlib.Path(__file__).resolve().parents[1] / "transcripts"


def read(name): return (T / name).read_text()
A, B, C = (read("meeting_A_website_improvements.txt"), read("meeting_B_ecommerce_workflow.txt"), read("meeting_C_followup_to_A.txt"))


def kb_handler(request: httpx.Request):
    q = json.loads(request.content)["question"].lower()
    if "filter" in q:
        return httpx.Response(200, json={"answer": "Enable the Category filter under Search Settings. Price range filter is not available.", "status": "answered", "sources": [{"title": "Filters", "url": "https://h/a/search"}], "confidence": .8, "needs_human": False})
    if "menu" in q:
        return httpx.Response(200, json={"answer": "Open Design Settings and choose the Mobile Menu style.", "status": "answered", "sources": [{"title": "Mobile", "url": "https://h/a/mobile"}], "confidence": .8, "needs_human": False})
    return httpx.Response(200, json={"answer": "", "status": "insufficient_evidence", "sources": [], "confidence": .1, "needs_human": True, "escalation_id": 7})


def make_pipeline(handler=kb_handler):
    store = Store()
    kb = KnowledgeBrainClient("http://kb", transport=httpx.MockTransport(handler))
    return Pipeline(store, kb, Claude(api_key=None))


@pytest.fixture
def pipe():
    return make_pipeline()
