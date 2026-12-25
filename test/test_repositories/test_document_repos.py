"""Unit and mapping tests for Document repositories."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.persistence.repositories.document_repo import DocumentTypeRepository
from app.persistence.repositories.internal_document_repo import AdminInternalDocumentRepository
from app.persistence.sqlalchemy.models.document import AdminDocument, Document
from .conftest import RepoMockSession


@pytest.mark.asyncio
async def test_document_type_repo_to_domain():
    doc_id = uuid4()
    entity = Document(
        id=doc_id,
        name="Business License",
        active=True,
        description="Official government trade license",
    )

    session = RepoMockSession(scalar_one_or_none_value=entity)
    repo = DocumentTypeRepository(session)  # type: ignore[arg-type]

    domain = repo.to_domain(entity)
    assert domain.id == doc_id
    assert domain.name == "Business License"
    assert domain.active is True
    assert domain.description == "Official government trade license"


@pytest.mark.asyncio
async def test_document_type_repo_get_active_by_id():
    doc_id = uuid4()
    entity = Document(id=doc_id, name="National ID", active=True, description="ID")
    session = RepoMockSession(scalar_one_or_none_value=entity)
    repo = DocumentTypeRepository(session)  # type: ignore[arg-type]

    found = await repo.get_active_by_id(doc_id)
    assert found is not None
    assert found.id == doc_id

    missing_repo = DocumentTypeRepository(RepoMockSession(scalar_one_or_none_value=None))  # type: ignore[arg-type]
    assert await missing_repo.get_active_by_id(uuid4()) is None


@pytest.mark.asyncio
async def test_internal_document_repo_to_domain():
    doc_id = uuid4()
    user_id = uuid4()
    now = datetime.now(timezone.utc)
    entity = AdminDocument(
        id=doc_id,
        title="Terms of Service 2026",
        category="policy",
        file_name="tos_2026.pdf",
        storage_path="library/tos_2026.pdf",
        mime_type="application/pdf",
        uploaded_by=user_id,
        created_at=now,
        updated_at=now,
    )

    session = RepoMockSession(scalar_one_or_none_value=entity)
    repo = AdminInternalDocumentRepository(session)  # type: ignore[arg-type]

    domain = repo.to_domain(entity, preview_url="https://cdn.example.com/tos.pdf")
    assert domain.id == doc_id
    assert domain.title == "Terms of Service 2026"
    assert domain.category == "policy"
    assert domain.file_name == "tos_2026.pdf"
    assert domain.storage_path == "library/tos_2026.pdf"
    assert domain.preview_url == "https://cdn.example.com/tos.pdf"


@pytest.mark.asyncio
async def test_internal_document_repo_to_domain_legacy_null_fallback():
    entity = AdminDocument(
        id=uuid4(),
        title=None,  # type: ignore[arg-type]
        category=None,  # type: ignore[arg-type]
        file_name=None,  # type: ignore[arg-type]
        storage_path="library/legacy-doc.pdf",
        mime_type=None,  # type: ignore[arg-type]
        uploaded_by=None,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    repo = AdminInternalDocumentRepository(RepoMockSession())  # type: ignore[arg-type]
    domain = repo.to_domain(entity)

    assert domain.file_name == "legacy-doc.pdf"
    assert domain.title == "legacy-doc.pdf"
    assert domain.category == "other"
    assert domain.mime_type == "application/pdf"

