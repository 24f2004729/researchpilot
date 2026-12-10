import os
import uuid
import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from services.api.src.main import app, rate_limiter
from services.api.src.database import Base, get_db
from services.api.src.services.ingestion_worker import process_document

E2E_DB_FILE = "./test_api_e2e.db"
E2E_DB_URL = f"sqlite:///{E2E_DB_FILE}"
e2e_engine = create_engine(E2E_DB_URL, connect_args={"check_same_thread": False})
E2ESession = sessionmaker(autocommit=False, autoflush=False, bind=e2e_engine)


def _override_get_db():
    db = E2ESession()
    try:
        yield db
    finally:
        db.close()


def _make_pdf_bytes() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text(
        pymupdf.Point(50, 72),
        "Vector Indexing Overview\n"
        "HNSW graphs achieve O(log N) approximate nearest neighbor search complexity.\n"
        "The efSearch hyperparameter controls the dynamic candidate queue during query routing.\n",
        fontsize=11,
    )
    data = doc.tobytes()
    doc.close()
    return data


def test_http_api_full_lifecycle_sse_and_cleanup(monkeypatch):
    """
    End-to-end HTTP integration test:
    register -> create workspace -> upload PDF -> process -> create conversation ->
    SSE stream factual query + verified citations -> unanswerable abstention -> delete cleanup.
    """
    if os.path.exists(E2E_DB_FILE):
        try:
            os.remove(E2E_DB_FILE)
        except Exception:
            pass

    Base.metadata.create_all(bind=e2e_engine)
    app.dependency_overrides[get_db] = _override_get_db
    rate_limiter.reset()
    monkeypatch.setattr(
        "services.api.src.services.document_service.DocumentService.enqueue_ingestion",
        lambda doc_id: None,
    )

    try:
        # Patch SessionLocal inside conversations SSE router to use E2E test DB
        import services.api.src.database as db_mod
        monkeypatch.setattr(db_mod, "SessionLocal", E2ESession)

        client = TestClient(app)

        # 1. Health checks
        assert client.get("/health/live").json()["status"] == "ok"
        assert client.get("/health/ready").json()["status"] == "ready"

        # 2. Register unique user
        email = f"e2e_{uuid.uuid4().hex[:8]}@researchpilot.dev"
        reg = client.post("/api/v1/auth/register", json={"email": email, "password": "strongpassword123"})
        assert reg.status_code == 201
        token = reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 3. Create Workspace
        ws_res = client.post("/api/v1/workspaces", json={"name": "E2E Systems Lab"}, headers=headers)
        assert ws_res.status_code == 201
        ws_id = ws_res.json()["id"]

        # 4. Upload PDF Document
        pdf_bytes = _make_pdf_bytes()
        up_res = client.post(
            f"/api/v1/workspaces/{ws_id}/documents",
            files={"file": ("hnsw_overview.pdf", pdf_bytes, "application/pdf")},
            headers=headers,
        )
        assert up_res.status_code == 202
        doc_id = up_res.json()["document_id"]

        # Run deterministic ingestion synchronously in same test DB
        db = E2ESession()
        try:
            assert process_document(doc_id, db=db) is True
        finally:
            db.close()

        # Verify status is ready via REST
        doc_detail = client.get(f"/api/v1/documents/{doc_id}", headers=headers)
        assert doc_detail.status_code == 200
        assert doc_detail.json()["status"] == "ready"

        # 5. Create Conversation
        conv_res = client.post(
            "/api/v1/conversations",
            json={"workspace_id": ws_id, "title": "HNSW E2E Check"},
            headers=headers,
        )
        assert conv_res.status_code == 201
        conv_id = conv_res.json()["id"]

        # 6. Ask Factual Question over SSE stream
        with client.stream(
            "POST",
            f"/api/v1/conversations/{conv_id}/messages",
            json={
                "question": "What hyperparameter controls the dynamic candidate queue during HNSW query routing?",
                "document_ids": [doc_id],
                "stream": True,
            },
            headers=headers,
        ) as stream_res:
            assert stream_res.status_code == 200
            body = "".join(chunk for chunk in stream_res.iter_text())

        assert "event: token" in body
        assert "event: citations" in body
        assert "event: done" in body
        assert "efSearch" in body

        # 6b. Summarize Document Overview Request -> Must Synthesize With Citations (Not False-Abstain)
        summary_res = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={
                "question": "SUMMARISE IT",
                "document_ids": [doc_id],
                "stream": False,
            },
            headers=headers,
        )
        assert summary_res.status_code == 200
        summary_payload = summary_res.json()
        assert "sufficient evidence" not in summary_payload["content"].lower()
        assert summary_payload["model_name"] == "mock-grounded-v1"
        assert len(summary_payload["citations"]) >= 1
        assert all(c["is_valid"] and c["is_supported"] for c in summary_payload["citations"])

        # 7. Ask Unanswerable Question (JSON mode) -> Must Abstain Honestly
        abstain_res = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={
                "question": "What is the exact price of gold in Tokyo according to HNSW?",
                "document_ids": [doc_id],
                "stream": False,
            },
            headers=headers,
        )
        assert abstain_res.status_code == 200
        payload = abstain_res.json()
        assert "sufficient evidence" in payload["content"].lower()
        assert payload["citations"] == []

        # 8. Delete Document & Clean up Workspace
        del_res = client.delete(f"/api/v1/documents/{doc_id}", headers=headers)
        assert del_res.status_code == 204
        assert client.get(f"/api/v1/documents/{doc_id}", headers=headers).status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)
        e2e_engine.dispose()
        if os.path.exists(E2E_DB_FILE):
            try:
                os.remove(E2E_DB_FILE)
            except Exception:
                pass
