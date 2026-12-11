"""Unit tests for provider handyman schemas and ProviderHandymenService."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from pydantic import ValidationError as PydanticValidationError

from app.api.v1.schemas.provider.handymen import HandymanCreate, HandymanOut, HandymanPatch
from app.core.services.provider.handymen_service import ProviderHandymenService
from app.domain.exceptions import (
    HandymanConflictError,
    HandymanNotFoundError,
    HandymanValidationError,
)
from app.domain.provider import HandymanDomain


class TestHandymanSchemas:
    def test_handyman_create_accepts_camel_and_normalizes_phone_and_email(self):
        payload = HandymanCreate.model_validate(
            {
                "firstName": "  Abebe ",
                "lastName": " Kebede ",
                "phoneNumber": "0911223344",
                "email": "  ABEBE@Example.COM ",
                "handymanType": "staff",
            }
        )
        assert payload.first_name == "Abebe"
        assert payload.last_name == "Kebede"
        assert payload.phone_number == "+251911223344"
        assert payload.email == "abebe@example.com"
        assert payload.active is True
        assert payload.is_active is True

    def test_handyman_create_rejects_blank_phone_and_treats_blank_email_as_none(self):
        with pytest.raises(PydanticValidationError):
            HandymanCreate.model_validate({"phoneNumber": "   "})

        payload = HandymanCreate.model_validate({"firstName": "John", "email": "   "})
        assert payload.email is None

    def test_handyman_patch_validates_phone_and_allows_partial_updates(self):
        with pytest.raises(PydanticValidationError):
            HandymanPatch.model_validate({"phoneNumber": "  "})

        patch = HandymanPatch.model_validate(
            {"isActive": False, "phoneNumber": "0711223344", "unknownField": "ignored"}
        )
        assert patch.is_active is False
        assert patch.phone_number == "+251711223344"
        assert patch.model_dump(exclude_unset=True) == {
            "phone_number": "+251711223344",
            "is_active": False,
        }

    def test_handyman_out_serializes_to_camel_case(self):
        hm = HandymanDomain(
            id=uuid4(),
            provider_id=uuid4(),
            first_name="Abebe",
            last_name="Kebede",
            phone_number="+251911223344",
            active=True,
            is_active=True,
            created_at=datetime.now(timezone.utc),
        )
        dumped = HandymanOut.model_validate(hm).model_dump(by_alias=True)
        assert dumped["firstName"] == "Abebe"
        assert dumped["lastName"] == "Kebede"
        assert dumped["phoneNumber"] == "+251911223344"
        assert dumped["isActive"] is True


def _make_handyman(provider_id=None, handyman_id=None, active=True) -> HandymanDomain:
    return HandymanDomain(
        id=handyman_id or uuid4(),
        provider_id=provider_id or uuid4(),
        first_name="John",
        last_name="Plumber",
        phone_number="+251911223344",
        email="john@example.com",
        active=active,
        is_active=active,
        created_at=datetime.now(timezone.utc),
    )


class TestProviderHandymenService:
    @pytest.fixture
    def repo(self):
        handyman_repo = MagicMock()
        handyman_repo.list_by_provider = AsyncMock(return_value=[])
        handyman_repo.get_owned_by_id = AsyncMock(return_value=None)
        handyman_repo.exists_by_phone_for_provider = AsyncMock(return_value=False)
        handyman_repo.has_assigned_bookings = AsyncMock(return_value=False)
        handyman_repo.create_handyman = AsyncMock(side_effect=lambda d: d)
        handyman_repo.update_handyman = AsyncMock(return_value=None)
        handyman_repo.delete_handyman = AsyncMock(return_value=True)
        return handyman_repo

    @pytest.mark.asyncio
    async def test_list_handymen_forwards_filters_and_pagination(self, repo):
        pid = uuid4()
        svc = ProviderHandymenService(repo)
        await svc.list_handymen(pid, active=True, offset=10, limit=25)
        repo.list_by_provider.assert_awaited_once_with(
            pid, active=True, offset=10, limit=25
        )

    @pytest.mark.asyncio
    async def test_get_handyman_raises_not_found_when_missing_or_unowned(self, repo):
        svc = ProviderHandymenService(repo)
        with pytest.raises(HandymanNotFoundError):
            await svc.get_handyman(uuid4(), uuid4())

    @pytest.mark.asyncio
    async def test_create_handyman_normalizes_and_blocks_duplicate_phone(self, repo):
        pid = uuid4()
        svc = ProviderHandymenService(repo)

        created = await svc.create_handyman(
            pid,
            {
                "first_name": "Abebe",
                "phone_number": "0911223344",
                "email": "ABEBE@Example.COM",
                "is_active": False,
            },
        )
        assert created.provider_id == pid
        assert created.phone_number == "+251911223344"
        assert created.email == "abebe@example.com"
        assert created.active is False
        assert created.is_active is False

        repo.exists_by_phone_for_provider.return_value = True
        with pytest.raises(HandymanConflictError):
            await svc.create_handyman(pid, {"phone_number": "0911223344"})
        assert repo.create_handyman.await_count == 1

    @pytest.mark.asyncio
    async def test_update_handyman_validates_empty_patch_and_syncs_active(self, repo):
        pid, hid = uuid4(), uuid4()
        repo.get_owned_by_id.return_value = _make_handyman(pid, hid)
        repo.update_handyman.return_value = _make_handyman(pid, hid, active=False)
        svc = ProviderHandymenService(repo)

        with pytest.raises(HandymanValidationError):
            await svc.update_handyman(pid, hid, {})

        updated = await svc.update_handyman(
            pid,
            hid,
            {"is_active": False, "phone_number": "0911223355"},
        )
        assert updated.is_active is False
        patch_arg = repo.update_handyman.call_args.args[2]
        assert patch_arg["active"] is False
        assert patch_arg["is_active"] is False
        assert patch_arg["phone_number"] == "+251911223355"

    @pytest.mark.asyncio
    async def test_update_handyman_blocks_duplicate_phone(self, repo):
        pid, hid = uuid4(), uuid4()
        repo.get_owned_by_id.return_value = _make_handyman(pid, hid)
        repo.exists_by_phone_for_provider.return_value = True
        svc = ProviderHandymenService(repo)

        with pytest.raises(HandymanConflictError):
            await svc.update_handyman(pid, hid, {"phone_number": "0911223344"})
        repo.update_handyman.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_delete_handyman_blocks_when_assigned_to_bookings(self, repo):
        pid, hid = uuid4(), uuid4()
        repo.get_owned_by_id.return_value = _make_handyman(pid, hid)
        repo.has_assigned_bookings.return_value = True
        svc = ProviderHandymenService(repo)

        with pytest.raises(HandymanConflictError):
            await svc.delete_handyman(pid, hid)
        repo.delete_handyman.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_delete_handyman_succeeds_when_unassigned(self, repo):
        pid, hid = uuid4(), uuid4()
        repo.get_owned_by_id.return_value = _make_handyman(pid, hid)
        svc = ProviderHandymenService(repo)

        await svc.delete_handyman(pid, hid)
        repo.delete_handyman.assert_awaited_once_with(hid, pid)
