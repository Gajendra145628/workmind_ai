import os
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.ai.llm import FakeLLM, GeminiClient, GeminiSettings, LLMRequest
from app.ai.prompts import NO_ANSWER
from app.ai.runtime import get_llm
from app.core.config import get_settings
from app.core.errors import LLMUnavailableError
from app.main import app
from app.models.project import Project
from app.models.user import User
from tests.conftest import Team

API = "/api/v1"
Headers = Callable[[User], dict[str, str]]

HANDBOOK = b"# Deployment\nWe deploy to Kubernetes every Friday using Helm charts.\n"


@pytest.fixture
def fake_llm() -> FakeLLM:
    llm = FakeLLM(responses=["We deploy every Friday [1]."])
    app.dependency_overrides[get_llm] = lambda: llm
    return llm


def _upload(
    client: TestClient, project_id: int, user: User, headers: Headers, name: str, body: bytes
):
    resp = client.post(
        f"{API}/projects/{project_id}/documents",
        files={"file": (name, body)},
        headers=headers(user),
    )
    assert resp.status_code == 202, resp.json()


def _ask(client: TestClient, user: User, headers: Headers, **body: object):
    return client.post(f"{API}/rag/ask", json=body, headers=headers(user))


def test_answer_cites_retrieved_sources(
    kb_client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM
) -> None:
    _upload(kb_client, team.project.id, team.manager, headers_for, "handbook.md", HANDBOOK)

    resp = _ask(kb_client, team.alice, headers_for, question="deploy Kubernetes Friday Helm")

    assert resp.status_code == 200, resp.json()
    body = resp.json()
    assert body["answer"] == "We deploy every Friday [1]."
    assert body["grounded"] is True
    first = body["sources"][0]
    assert (first["number"], first["cited"], first["document_name"]) == (1, True, "handbook.md")
    assert first["section"] == "Deployment"
    sent = fake_llm.requests[0]
    assert "[1] handbook.md (section 'Deployment')" in sent.prompt
    assert "Helm charts" in sent.prompt


def test_answer_without_citations_is_not_grounded(
    kb_client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM
) -> None:
    fake_llm.responses = [NO_ANSWER]
    _upload(kb_client, team.project.id, team.manager, headers_for, "handbook.md", HANDBOOK)

    body = _ask(kb_client, team.alice, headers_for, question="deploy Kubernetes Friday").json()

    assert body["grounded"] is False
    assert not any(source["cited"] for source in body["sources"])


def test_no_relevant_documents_skips_the_model(
    kb_client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM
) -> None:
    _upload(kb_client, team.project.id, team.manager, headers_for, "handbook.md", HANDBOOK)

    body = _ask(kb_client, team.alice, headers_for, question="zebra quantum pancake").json()

    assert body == {"answer": NO_ANSWER, "grounded": False, "sources": []}
    assert fake_llm.requests == []


def test_other_projects_text_never_reaches_the_model(
    kb_client: TestClient,
    team: Team,
    make_project: Callable[..., Project],
    headers_for: Headers,
    fake_llm: FakeLLM,
) -> None:
    secret = make_project(team.manager, name="Secret")
    _upload(kb_client, team.project.id, team.manager, headers_for, "open.md", b"launch plan alpha")
    _upload(
        kb_client, secret.id, team.manager, headers_for, "secret.md", b"launch plan alpha TOPSECRET"
    )

    body = _ask(kb_client, team.alice, headers_for, question="launch plan alpha").json()

    assert {source["document_name"] for source in body["sources"]} == {"open.md"}
    assert all("TOPSECRET" not in request.prompt for request in fake_llm.requests)


def test_asking_about_a_project_you_are_not_in_is_404(
    kb_client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM
) -> None:
    resp = _ask(
        kb_client, team.outsider, headers_for, question="deploy", project_id=team.project.id
    )
    assert resp.status_code == 404
    assert fake_llm.requests == []


def test_model_failure_is_503_with_a_clear_message(
    kb_client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM
) -> None:
    def _fail(_: LLMRequest) -> str:
        raise LLMUnavailableError("The AI service is unavailable right now; try again shortly")

    fake_llm.respond = _fail
    _upload(kb_client, team.project.id, team.manager, headers_for, "handbook.md", HANDBOOK)

    resp = _ask(kb_client, team.alice, headers_for, question="deploy Kubernetes Friday")

    assert resp.status_code == 503
    assert resp.json()["code"] == "llm_unavailable"


def test_ask_requires_login_and_a_question(
    kb_client: TestClient, team: Team, headers_for: Headers
) -> None:
    assert kb_client.post(f"{API}/rag/ask", json={"question": "hi"}).status_code == 401
    assert _ask(kb_client, team.alice, headers_for, question="").status_code == 422


@pytest.mark.live
@pytest.mark.skipif(not os.environ.get("GEMINI_API_KEY"), reason="needs GEMINI_API_KEY")
def test_real_gemini_answers_from_sources(
    kb_client: TestClient, team: Team, headers_for: Headers
) -> None:
    settings = get_settings()
    gemini = GeminiClient.from_settings(
        GeminiSettings(
            api_key=os.environ["GEMINI_API_KEY"],
            model=settings.gemini_model,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )
    )
    app.dependency_overrides[get_llm] = lambda: gemini
    _upload(kb_client, team.project.id, team.manager, headers_for, "handbook.md", HANDBOOK)

    body = _ask(kb_client, team.alice, headers_for, question="deploy Kubernetes Friday").json()

    assert body["grounded"] is True
    assert "friday" in body["answer"].lower()
