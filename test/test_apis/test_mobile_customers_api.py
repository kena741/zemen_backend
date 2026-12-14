"""Integration tests for Mobile Customer profile endpoints."""

from __future__ import annotations

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.api.v1.routers.customer.deps import (
    get_customer_profile_service,
    get_customer_saved_services_service,
)
from app.core.security.deps import AuthContext
from app.domain.customer import CustomerDomain
from app.domain.exceptions import (
    CustomerEmailConflictError,
    CustomerNotFoundError,
    CustomerPhoneConflictError,
    ValidationError,
)


@pytest.fixture
def mock_customer_service():
    return AsyncMock()


def test_get_customer_me(api_client, mock_customer_service):
    user_id = uuid4()
    cust_id = uuid4()
    mock_customer_service.get_profile.return_value = CustomerDomain(
        id=cust_id,
        user_id=user_id,
        first_name="Hana",
        last_name="Mekonnen",
        phone="+251911223344",
        email="hana@example.com",
    )

    ctx = AuthContext(
        user_id=user_id,
        email="hana@example.com",
        roles=["customer"],
        customer_id=cust_id,
    )
    client = api_client(auth_context=ctx)
    client.app.dependency_overrides[get_customer_profile_service] = lambda: mock_customer_service

    res = client.get("/api/v1/customers/me")
    assert res.status_code == 200
    data = res.json()
    assert data["firstName"] == "Hana" or data["first_name"] == "Hana"
    assert data["phone"] == "+251911223344"


def test_update_customer_me(api_client, mock_customer_service):
    user_id = uuid4()
    cust_id = uuid4()
    mock_customer_service.update_profile.return_value = CustomerDomain(
        id=cust_id,
        user_id=user_id,
        first_name="Hana",
        last_name="Updated",
        phone="+251911223344",
    )

    ctx = AuthContext(
        user_id=user_id,
        email="hana@example.com",
        roles=["customer"],
        customer_id=cust_id,
    )
    client = api_client(auth_context=ctx)
    client.app.dependency_overrides[get_customer_profile_service] = lambda: mock_customer_service

    res = client.patch("/api/v1/customers/me", json={"lastName": "Updated"})
    assert res.status_code == 200
    mock_customer_service.update_profile.assert_called_once()

    res_snake = client.patch("/api/v1/customers/me", json={"first_name": "Hana"})
    assert res_snake.status_code == 200

    res_blank_fcm = client.patch("/api/v1/customers/me", json={"fcmToken": "   "})
    assert res_blank_fcm.status_code == 422

    assert client.patch("/api/v1/customers/me", json={"phone": "   "}).status_code == 422
    assert client.patch("/api/v1/customers/me", json={"email": "   "}).status_code == 422
    assert client.patch("/api/v1/customers/me", json={"walletAmount": 9999}).status_code == 422
    assert client.patch("/api/v1/customers/me", json={"active": False}).status_code == 422
    assert client.patch("/api/v1/customers/me", json={"unknownField": "x"}).status_code == 422

    mock_customer_service.update_profile.side_effect = CustomerPhoneConflictError("0911223344")
    assert client.patch("/api/v1/customers/me", json={"phone": "0911223344"}).status_code == 409

    mock_customer_service.update_profile.side_effect = CustomerEmailConflictError("dup@example.com")
    assert client.patch("/api/v1/customers/me", json={"email": "dup@example.com"}).status_code == 409


def test_archive_customer_me(api_client, mock_customer_service):
    user_id = uuid4()
    cust_id = uuid4()
    mock_customer_service.archive_profile.return_value = CustomerDomain(
        id=cust_id,
        user_id=user_id,
        first_name="Hana",
        last_name="Mekonnen",
        phone="+251911223344",
    )

    ctx = AuthContext(
        user_id=user_id,
        email="hana@example.com",
        roles=["customer"],
        customer_id=cust_id,
    )
    client = api_client(auth_context=ctx)
    client.app.dependency_overrides[get_customer_profile_service] = lambda: mock_customer_service

    res = client.delete("/api/v1/customers/me")
    assert res.status_code == 200
    assert res.json()["id"] == str(cust_id)
    mock_customer_service.archive_profile.assert_awaited_once_with(cust_id)

    mock_customer_service.archive_profile.side_effect = CustomerNotFoundError(cust_id)
    assert client.delete("/api/v1/customers/me").status_code == 404


def test_lookup_customer_filters(api_client, mock_customer_service):
    cust_id = uuid4()
    mock_customer_service.lookup_profile.return_value = CustomerDomain(
        id=cust_id,
        first_name="Hana",
        last_name="Mekonnen",
        phone="+251911223344",
        email="hana@example.com",
    )

    client = api_client()
    client.app.dependency_overrides[get_customer_profile_service] = lambda: mock_customer_service

    res_phone = client.get("/api/v1/customers?phone=0911223344")
    assert res_phone.status_code == 200
    assert res_phone.json()["id"] == str(cust_id)

    res_email = client.get("/api/v1/customers?email=hana@example.com")
    assert res_email.status_code == 200

    res_id = client.get(f"/api/v1/customers?customerId={cust_id}")
    assert res_id.status_code == 200

    mock_customer_service.lookup_profile.side_effect = ValidationError(
        "Provide 'customerId', 'phone', or 'email' query parameter."
    )
    assert client.get("/api/v1/customers").status_code == 422

    mock_customer_service.lookup_profile.side_effect = CustomerNotFoundError(cust_id)
    assert client.get(f"/api/v1/customers?customerId={cust_id}").status_code == 404


def test_customer_profile_openapi_tag(api_client):
    client = api_client()
    schema = client.get("/openapi.json").json()

    tag_names = [t["name"] for t in schema.get("tags", [])]
    assert "Customer Profile" in tag_names

    me_ops = schema["paths"]["/api/v1/customers/me"]
    for method in ("get", "patch", "delete"):
        assert me_ops[method]["tags"] == ["Customer Profile"]

    lookup_op = schema["paths"]["/api/v1/customers"]["get"]
    assert lookup_op["tags"] == ["Customer Profile"]


def test_list_saved_service_details(api_client):
    user_id = uuid4()
    cust_id = uuid4()
    detail_id = uuid4()
    mock_saved_service = AsyncMock()
    mock_saved_service.list_for_customer.return_value = [
        {
            "id": detail_id,
            "service_name": "Saved Painting",
            "description": "Wall painting",
            "price": 1500.0,
            "service_image": ["https://example.com/p.jpg"],
            "category_id": None,
            "sub_category_id": None,
            "category_model": {"id": None, "categoryName": None, "image": None, "active": None},
            "sub_category_model": None,
        }
    ]

    ctx = AuthContext(
        user_id=user_id,
        email="hana@example.com",
        roles=["customer"],
        customer_id=cust_id,
    )
    client = api_client(auth_context=ctx)
    client.app.dependency_overrides[get_customer_saved_services_service] = lambda: mock_saved_service

    res = client.get("/api/v1/customers/me/service-details")
    assert res.status_code == 200
    body = res.json()
    assert body["customerId"] == str(cust_id)
    assert len(body["serviceDetailsList"]) == 1
    assert body["serviceDetailsList"][0]["serviceName"] == "Saved Painting"


def test_delete_saved_service_detail(api_client):
    user_id = uuid4()
    cust_id = uuid4()
    detail_id = uuid4()
    mock_saved_service = AsyncMock()
    mock_saved_service.delete_detail.return_value = None

    ctx = AuthContext(
        user_id=user_id,
        email="hana@example.com",
        roles=["customer"],
        customer_id=cust_id,
    )
    client = api_client(auth_context=ctx)
    client.app.dependency_overrides[get_customer_saved_services_service] = lambda: mock_saved_service

    res = client.delete(f"/api/v1/customers/me/service-details/{detail_id}")
    assert res.status_code == 204
    mock_saved_service.delete_detail.assert_awaited_once_with(cust_id, detail_id)

