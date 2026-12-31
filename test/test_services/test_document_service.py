"""Unit tests for DocumentAdminService."""

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.core.security.admin_deps import AdminContext
from app.core.services.admin.audit_service import AdminAuditService
from app.core.services.admin.document_service import DocumentAdminService
from app.domain.document import AdminInternalDocumentDomain, DocumentTypeDomain
from app.persistence.repositories.activity_log_repo import ActivityLogRepository
from app.persistence.repositories.document_repo import DocumentTypeRepository
from app.persistence.repositories.internal_document_repo import AdminInternalDocumentRepository
from app.persistence.sqlalchemy.models.document import AdminDocument, Document
from .conftest import ServiceMockSession


@pytest.fixture
def mock_context() -> AdminContext:
    return AdminContext(
        admin_id=uuid4(),
        user_id=uuid4(),
        email="superadmin@lolelink.com",
        full_name="Super Admin",
        role="super_admin",
        permissions=["*"],
    )


@pytest.fixture
def viewer_context() -> AdminContext:
    return AdminContext(
        admin_id=uuid4(),
        user_id=uuid4(),
        email="viewer@lolelink.com",
        full_name="Viewer",
        role="viewer",
        permissions=["documents:read"],
    )


@pytest.fixture
def document_service():
    session = ServiceMockSession()
    doc_repo = DocumentTypeRepository(session)  # type: ignore[arg-type]
    internal_repo = AdminInternalDocumentRepository(session)  # type: ignore[arg-type]
    audit_repo = ActivityLogRepository(session)  # type: ignore[arg-type]
    audit_service = AdminAuditService(audit_repo)
    storage = MagicMock()
    storage.generate_signed_url_async = AsyncMock(
        return_value="https://storage.googleapis.com/admin-documents/library/signed.pdf"
    )
    storage.delete_file_async = AsyncMock(return_value=True)
    storage.delete_by_public_url_async = AsyncMock(return_value=True)

    service = DocumentAdminService(
        document_repo=doc_repo,
        internal_repo=internal_repo,
        audit_service=audit_service,
        storage=storage,
    )
    return service, doc_repo, internal_repo, audit_service, storage, session


@pytest.mark.asyncio
async def test_create_document_type(document_service, mock_context):
    service, doc_repo, _, _, _, _ = document_service
    doc_id = uuid4()
    mock_domain = DocumentTypeDomain(
        id=doc_id,
        name="Kebele ID",
        active=True,
        description="Kebele resident identification card",
    )
    doc_repo.create = AsyncMock(return_value=mock_domain)

    res = await service.create_document_type(
        name="Kebele ID",
        active=True,
        description="Kebele resident identification card",
        ctx=mock_context,
    )

    assert res.id == doc_id
    assert res.name == "Kebele ID"
    assert res.active is True
    created_arg = doc_repo.create.call_args.args[0]
    assert isinstance(created_arg, Document)
    assert created_arg.name == "Kebele ID"


@pytest.mark.asyncio
async def test_update_document_type(document_service, mock_context):
    service, doc_repo, _, _, _, _ = document_service
    doc_id = uuid4()
    existing_domain = DocumentTypeDomain(id=doc_id, name="Old ID", active=True)
    updated_domain = DocumentTypeDomain(id=doc_id, name="National ID", active=False)
    doc_repo.get_by_id = AsyncMock(return_value=existing_domain)
    doc_repo.update = AsyncMock(return_value=updated_domain)

    res = await service.update_document_type(
        doc_id=doc_id,
        updates={"name": "National ID", "active": False},
        ctx=mock_context,
    )

    assert res.id == doc_id
    assert res.name == "National ID"
    assert res.active is False


@pytest.mark.asyncio
async def test_create_internal_document(document_service, mock_context):
    service, _, internal_repo, _, storage, _ = document_service
    doc_id = uuid4()
    mock_internal = AdminInternalDocumentDomain(
        id=doc_id,
        title="Privacy Policy",
        category="policy",
        file_name="privacy.pdf",
        storage_path="library/privacy.pdf",
    )
    internal_repo.create = AsyncMock(return_value=mock_internal)

    res = await service.create_internal_document(
        title="Privacy Policy",
        file_name="privacy.pdf",
        storage_path="library/privacy.pdf",
        category="policy",
        ctx=mock_context,
    )

    assert res.id == doc_id
    assert res.title == "Privacy Policy"
    assert res.category == "policy"
    assert res.preview_url == "https://storage.googleapis.com/admin-documents/library/signed.pdf"
    created_arg = internal_repo.create.call_args.args[0]
    assert isinstance(created_arg, AdminDocument)
    assert created_arg.storage_path == "library/privacy.pdf"
    storage.generate_signed_url_async.assert_awaited_once()


@pytest.mark.asyncio
async def test_list_internal_documents_gates_preview_by_role(document_service, mock_context, viewer_context):
    service, _, internal_repo, _, storage, _ = document_service
    doc = AdminInternalDocumentDomain(
        id=uuid4(),
        title="Safety Policy",
        category="policy",
        file_name="safety.pdf",
        storage_path="library/safety.pdf",
    )
    internal_repo.list_all_internal = AsyncMock(return_value=[doc])

    viewer_res = await service.list_internal_documents(ctx=viewer_context)
    assert viewer_res[0].preview_url is None
    storage.generate_signed_url_async.assert_not_awaited()

    admin_res = await service.list_internal_documents(ctx=mock_context)
    assert admin_res[0].preview_url == "https://storage.googleapis.com/admin-documents/library/signed.pdf"
    storage.generate_signed_url_async.assert_awaited_once()


@pytest.mark.asyncio
async def test_delete_internal_document(document_service, mock_context):
    service, _, internal_repo, _, storage, _ = document_service
    doc_id = uuid4()
    existing = AdminInternalDocumentDomain(
        id=doc_id,
        title="Privacy Policy",
        category="policy",
        file_name="privacy.pdf",
        storage_path="library/privacy.pdf",
    )
    internal_repo.get_by_id = AsyncMock(return_value=existing)
    internal_repo.delete = AsyncMock(return_value=True)

    await service.delete_internal_document(doc_id=doc_id, ctx=mock_context)
    internal_repo.delete.assert_called_once_with(doc_id)
    storage.delete_file_async.assert_awaited_once_with(
        destination_path="library/privacy.pdf",
        bucket_name="admin-documents",
    )

