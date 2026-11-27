"""Unit tests for VerificationEngine (Master Prompt Section 18.3)."""

from __future__ import annotations

import httpx
import pytest
from discovery.models import RawJobPosting, VerificationStatus
from discovery.security import SSRFGuard
from discovery.verification import VerificationEngine, classify_content


def _public_dns(_host: str, _port: int) -> list[str]:
    return ["93.184.216.34"]


def _make_engine(handler) -> VerificationEngine:
    guard = SSRFGuard(allowed_schemes=frozenset({"https"}), dns_resolver=_public_dns)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return VerificationEngine(ssrf_guard=guard, client=client)


@pytest.mark.parametrize(
    "body_text,expected_marker",
    [
        (
            "<html><body><h1>Aviso</h1><p>Esta vaga encerrada não recebe mais currículos no momento.</p></body></html>",
            "vaga encerrada",
        ),
        (
            "<html><body><p>A posição preenchida foi removida do nosso portal de carreiras corporativo.</p></body></html>",
            "posicao preenchida",
        ),
        (
            "<html><body><p>Sorry, we are no longer accepting applications for this Senior PM role.</p></body></html>",
            "no longer accepting applications",
        ),
        (
            "<html><body><p>This position has been filled. Please explore our other open opportunities.</p></body></html>",
            "position has been filled",
        ),
        (
            "<html><body><p>Job not found on this career portal. Return to all open roles.</p></body></html>",
            "job not found",
        ),
    ],
)
async def test_http_200_with_closed_markers_is_classified_closed(
    body_text: str, expected_marker: str
) -> None:
    engine = _make_engine(
        lambda _req: httpx.Response(200, text=body_text, headers={"content-type": "text/html"})
    )
    res = await engine.verify_url("https://boards.greenhouse.io/acme/jobs/123")
    assert res.status == VerificationStatus.CLOSED
    assert res.http_status == 200
    assert res.matched_marker == expected_marker
    assert res.matched_snippet is not None
    assert expected_marker in res.matched_snippet
    assert res.verified_at.tzinfo is not None


@pytest.mark.parametrize("status_code", [404, 410])
async def test_http_404_and_410_classified_closed(status_code: int) -> None:
    engine = _make_engine(lambda _req: httpx.Response(status_code, text="Not found"))
    res = await engine.verify_url("https://boards.greenhouse.io/acme/jobs/999")
    assert res.status == VerificationStatus.CLOSED
    assert res.http_status == status_code


async def test_http_200_with_empty_or_tiny_body_is_unknown() -> None:
    status, _reason, _marker, _snippet = classify_content(
        http_status=200, body="<html><body>OK</body></html>"
    )
    assert status == VerificationStatus.UNKNOWN


async def test_js_rendered_empty_spa_shell_is_unknown() -> None:
    spa_shell = """
    <html>
      <head>
        <title>Careers</title>
        <style>body { margin: 0; font-family: sans-serif; background: #fff; color: #111; }</style>
        <script>
          window.__INITIAL_STATE__ = {"bundle": "react-spa-application-with-lots-of-javascript-code-that-should-not-count-as-visible-job-content"};
          function bootstrapApp() { console.log("hydrating client side routes and job details"); }
        </script>
      </head>
      <body>
        <div id="root"></div>
        <noscript>Please enable JavaScript to view this application.</noscript>
      </body>
    </html>
    """
    engine = _make_engine(
        lambda _req: httpx.Response(200, text=spa_shell, headers={"content-type": "text/html"})
    )
    res = await engine.verify_url("https://careers.example.com/spa-job/42")
    assert res.status == VerificationStatus.UNKNOWN
    assert res.http_status == 200


async def test_distant_closed_phrase_in_long_jd_does_not_falsely_close_active_job() -> None:
    filler = (
        "Lead enterprise IT program governance, stakeholder alignment, and cloud delivery milestones. "
        * 40
    )
    long_html = (
        "<html><head><title>Senior IT Project Manager - Acme</title></head><body>"
        "<h1>Senior IT Project Manager</h1>"
        f"<p>{filler}</p>"
        "<footer>FAQ: Note that internship applications are closed for Q1.</footer>"
        "</body></html>"
    )
    status, _reason, marker, _snippet = classify_content(
        http_status=200, body=long_html, content_type="text/html"
    )
    assert status == VerificationStatus.ACTIVE
    assert marker is None


async def test_http_200_with_antibot_challenge_is_unknown() -> None:
    engine = _make_engine(
        lambda _req: httpx.Response(
            200,
            text="<html><body><title>Just a moment...</title><p>Verify you are human before viewing this page.</p></body></html>",
            headers={"content-type": "text/html"},
        )
    )
    res = await engine.verify_url("https://careers.example.com/protected-job")
    assert res.status == VerificationStatus.UNKNOWN
    assert res.matched_marker == "verify you are human"


@pytest.mark.parametrize("status_code", [401, 403, 429, 500, 503])
async def test_transient_or_auth_errors_classified_unknown(status_code: int) -> None:
    engine = _make_engine(lambda _req: httpx.Response(status_code, text="error"))
    res = await engine.verify_url("https://careers.example.com/job/55")
    assert res.status == VerificationStatus.UNKNOWN
    assert res.http_status == status_code


async def test_http_200_with_real_active_job_html_is_active_and_never_invents_salary() -> None:
    active_html = """
    <html><body>
      <h1>Senior IT Project Manager</h1>
      <h2>Responsibilities</h2>
      <p>Lead strategic IT delivery programs across engineering, product, and PMO stakeholders.</p>
      <h2>Requirements</h2>
      <p>10+ years managing enterprise software delivery and Agile/Hybrid programs.</p>
      <a href="/apply">Apply now</a>
    </body></html>
    """
    engine = _make_engine(
        lambda _req: httpx.Response(200, text=active_html, headers={"content-type": "text/html"})
    )
    posting = RawJobPosting(
        source_id="gh_acme",
        external_id="777",
        title="Senior IT Project Manager",
        company="Acme",
        location="Remote - Brazil",
        url="https://boards.greenhouse.io/acme/jobs/777",
    )
    updated, res = await engine.verify_job(posting)
    assert res.status == VerificationStatus.ACTIVE
    assert res.http_status == 200
    assert updated.verification_status == VerificationStatus.ACTIVE
    assert updated.verified_at is not None
    # Never invents salary or posted_at
    assert updated.compensation is None
    assert updated.missing_compensation is True
    assert updated.posted_at is None


async def test_verification_blocks_ssrf_and_linkedin_urls() -> None:
    engine = _make_engine(lambda _req: httpx.Response(200, text="should never run"))

    ssrf_res = await engine.verify_url("https://169.254.169.254/latest/meta-data/")
    assert ssrf_res.status == VerificationStatus.UNKNOWN
    assert "security/compliance guard" in ssrf_res.reason

    li_res = await engine.verify_url("https://www.linkedin.com/jobs/view/12345")
    assert li_res.status == VerificationStatus.UNKNOWN
    assert "security/compliance guard" in li_res.reason


async def test_manual_url_classified_unknown_without_network() -> None:
    engine = _make_engine(lambda _req: httpx.Response(200, text="should never run"))
    res = await engine.verify_url("manual://user-paste-1")
    assert res.status == VerificationStatus.UNKNOWN
    assert res.http_status is None
