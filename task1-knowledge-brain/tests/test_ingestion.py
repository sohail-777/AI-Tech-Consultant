import pytest
from kb.crawler import parse_sitemap, PermanentFetchError, TemporaryFetchError


def test_sitemap_parse_dedupes_and_validates():
    xml = '''<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://a.com/x</loc><lastmod>2026-01-01</lastmod></url>
    <url><loc>https://a.com/x#frag</loc></url><url><loc>ftp://bad/x</loc></url><url><loc>notaurl</loc></url></urlset>'''
    entries, nested = parse_sitemap(xml)
    assert [e.url for e in entries] == ["https://a.com/x"] and nested == []


async def test_first_run_adds_all_and_deduplicates(env):
    rep = await env["ing"].run()
    assert rep.added == 4 and rep.failed == 0
    assert env["conn"].execute("SELECT COUNT(*) c FROM manifest").fetchone()["c"] == 4


async def test_boilerplate_removed_and_image_context_kept(env):
    await env["ing"].run()
    texts = " ".join(r["text"] for r in env["conn"].execute("SELECT text FROM chunks"))
    assert "MENU junk" not in texts and "footer junk" not in texts
    img = env["conn"].execute("SELECT * FROM chunks WHERE kind='image'").fetchall()
    assert img and "logo screenshot" in img[0]["text"] and "Click Save Changes" in img[0]["text"] and "unverified" in img[0]["text"]  # offline: alt text only, flagged


async def test_idempotent_rerun_creates_no_duplicates(env):
    await env["ing"].run()
    n1 = env["conn"].execute("SELECT COUNT(*) c FROM chunks").fetchone()["c"]
    rep = await env["ing"].run()
    n2 = env["conn"].execute("SELECT COUNT(*) c FROM chunks").fetchone()["c"]
    assert n1 == n2 and rep.added == 0 and rep.updated == 0 and rep.unchanged == 4


async def test_changed_page_reprocessed_only_that_page(env):
    await env["ing"].run()
    site = env["site"]
    before = dict(site.hits)
    site.pages["/a/stripe"] = site.pages["/a/stripe"].replace("30 days", "60 days")
    site.lastmod["/a/stripe"] = "2026-02-01"
    rep = await env["ing"].run()
    assert rep.updated == 1
    assert site.hits["/a/stripe"] == before["/a/stripe"] + 1 and site.hits["/a/logo"] == before["/a/logo"]
    txt = " ".join(r["text"] for r in env["conn"].execute("SELECT text FROM chunks WHERE url LIKE '%stripe'"))
    assert "60 days" in txt and "30 days" not in txt


async def test_removed_article_never_appears_in_answers(env):
    from kb.models import QueryRequest
    await env["ing"].run()
    r = await env["qa"].query(QueryRequest(question="How do I change my website logo?"))
    assert r.status == "answered" and any("/a/logo" in s.url for s in r.sources)
    del env["site"].pages["/a/logo"]
    rep = await env["ing"].run()
    assert rep.removed == 1
    r2 = await env["qa"].query(QueryRequest(question="How do I change my website logo?"))
    assert all("/a/logo" not in s.url for s in r2.sources)
    assert r2.status == "insufficient_evidence"


async def test_failure_isolated_and_resumed(env):
    env["site"].fail["/a/stripe"] = 500
    rep = await env["ing"].run()
    assert rep.failed == 1 and rep.added == 3
    assert env["site"].hits["/a/stripe"] == 3  # retried with backoff up to max_attempts
    del env["site"].fail["/a/stripe"]
    rep2 = await env["ing"].run()  # resume: only the failed page is retried
    assert rep2.added == 1 and rep2.failed == 0


async def test_permanent_error_not_retried(env):
    env["site"].fail["/a/email"] = 403
    rep = await env["ing"].run()
    assert rep.failed == 1 and env["site"].hits["/a/email"] == 1


async def test_robots_disallow_respected(env):
    f = env["fetcher"]
    with pytest.raises(PermanentFetchError):
        await f.get("https://help.example.com/private/x")
