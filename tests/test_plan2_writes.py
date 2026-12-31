import asyncio
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient

from app.api import create_app
from app.core.security.deps import AuthContext, get_auth_context
from app.core.services.profile_service import filter_customer_patch, filter_provider_patch
from app.core.services.provider import ProviderDocumentService
from app.core.services.service_likes import set_like
from app.domain.verification import VerifyDocumentDomain
from app.persistence.sqlalchemy.deps import get_db


class _Rows:
    def __init__(self, rows=None, scalar=None):
        self._rows = rows or []
        self._scalar = scalar

    def all(self):
        return self._rows

    def scalars(self):
        return self

    def scalar_one_or_none(self):
        if self._scalar is not None:
            return self._scalar
        return self._rows[0] if self._rows else None


class _Db:
    def __init__(self, results):
        self.results = list(results)
        self.added = []
        self.deleted = []
        self.flushed = 0

    async def execute(self, stmt, _params=None):
        return self.results.pop(0) if self.results else _Rows()

    def add(self, row):
        self.added.append(row)

    async def delete(self, row):
        self.deleted.append(row)

    async def flush(self):
        self.flushed += 1

    async def refresh(self, row):
        return row


def _ctx(*, customer=False, provider=False) -> AuthContext:
    uid = uuid4()
    return AuthContext(
        user_id=uid,
        email="a@b.com",
        roles=(["customer"] if customer else []) + (["provider"] if provider else []) or ["authenticated"],
        customer_id=uid if customer else None,
        provider_id=uid if provider else None,
    )


def _client(ctx: AuthContext, db: _Db | None = None) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_auth_context] = lambda: ctx

    async def _db():
        yield db or _Db([])

    app.dependency_overrides[get_db] = _db
    return TestClient(app)


def test_create_endpoints_do_not_accept_wallet_fields():
    assert "wallet_amount" not in filter_customer_patch({"wallet_amount": 99, "first_name": "A"})
    assert "wallet_amount" not in filter_provider_patch({"wallet_amount": "99", "activation_paid": True})


def test_like_and_unlike_are_auth_only():
    app = create_app()
    client = TestClient(app)
    sid = uuid4()
    assert client.put(f"/api/v1/catalog/services/{sid}/like").status_code == 401
    assert client.delete(f"/api/v1/catalog/services/{sid}/like").status_code == 401


def test_like_toggles_only_the_caller():
    caller = uuid4()
    service = SimpleNamespace(id=uuid4())
    stmts: list[str] = []

    class _LikeDb(_Db):
        async def execute(self, stmt, _params=None):
            stmts.append(str(stmt))
            return _Rows(scalar=service)

    db = _LikeDb([])
    out = asyncio.run(set_like(db, service.id, caller, liked=True))
    assert out is service
    assert any("INSERT INTO service_likes" in s for s in stmts)
    out = asyncio.run(set_like(db, service.id, caller, liked=False))
    assert out is service
    assert any("DELETE FROM service_likes" in s for s in stmts)


def test_document_submit_sets_pending_verification():
    from datetime import datetime, timezone

    provider_id = uuid4()
    doc_id = uuid4()

    class _FakeVerifyRepo:
        async def replace_document_for_provider(
            self, *, provider_id, document_id, document_image, provider_name=None, provider_email=None
        ):
            return VerifyDocumentDomain(
                id=uuid4(),
                provider_id=provider_id,
                created_at=datetime.now(timezone.utc),
                provider_name=provider_name,
                provider_email=provider_email,
                document_id=document_id,
                document_image=document_image,
                is_verify=None,
            )

    class _FakeDocTypeRepo:
        async def get_active_by_id(self, doc_id):
            return SimpleNamespace(id=doc_id, name="National ID", active=True)

    svc = ProviderDocumentService(
        verify_repo=_FakeVerifyRepo(),
        doc_type_repo=_FakeDocTypeRepo(),  # type: ignore[arg-type]
    )
    rows = asyncio.run(
        svc.submit_documents(
            provider_id=provider_id,
            provider_name="P",
            provider_email="p@x.com",
            documents=[(doc_id, "path/a.jpg")],
        )
    )
    assert len(rows) == 1
    assert rows[0].is_verify is None
    assert rows[0].provider_id == provider_id


def test_payment_methods_and_documents_require_provider():
    client = _client(_ctx(customer=True))
    assert client.get("/api/v1/providers/me/payment-methods").status_code == 403
    assert client.get("/api/v1/providers/me/documents").status_code == 403
    assert _client(_ctx()).get("/api/v1/customers/me/service-details").status_code == 403
