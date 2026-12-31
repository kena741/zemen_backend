from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas.chat import (
    ChatArchiveBody,
    ChatBulkResult,
    ChatEditBody,
    ChatInboxOut,
    ChatMessageOut,
    ChatMessageSend,
    ChatSendBody,
)
from app.api.v1.schemas.common import Page, PageMeta
from app.core.security.deps import RequireAuth
from app.core.services.chat_service import ChatService
from app.persistence.repositories.chat_repo import ChatRepository
from app.persistence.sqlalchemy.deps import get_db

router = APIRouter(prefix="/chats", tags=["Chats"])


def get_chat_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ChatService:
    return ChatService(ChatRepository(db))


@router.get(
    "/unread/count",
    summary="Get total unread incoming messages count",
)
async def get_unread_count(
    ctx: RequireAuth,
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> dict[str, int]:
    cnt = await service.get_unread_count(ctx.user_id)
    return {"unreadCount": cnt}


@router.post(
    "/send",
    response_model=ChatMessageOut,
    status_code=status.HTTP_201_CREATED,
    summary="Send a chat message to a recipient",
)
async def send_chat_message(
    body: ChatMessageSend,
    ctx: RequireAuth,
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> ChatMessageOut:
    msg = await service.send_message(
        sender_id=ctx.user_id,
        receiver_id=body.receiver_id,
        message=body.message,
        media_url=body.media_url,
        msg_type=body.type or "text",
        chat_id=body.chat_id,
        booking_id=body.booking_id,
    )
    return ChatMessageOut.model_validate(msg)


@router.get(
    "/inbox",
    response_model=Page[ChatInboxOut],
    operation_id="chats_list_inbox",
    summary="List chat conversations for the authenticated user",
)
async def list_inbox(
    ctx: RequireAuth,
    service: Annotated[ChatService, Depends(get_chat_service)],
    include_archived: bool = Query(False, alias="includeArchived"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page[ChatInboxOut]:
    rows = await service.list_inbox(
        user_id=ctx.user_id,
        include_archived=include_archived,
        limit=limit,
        offset=offset,
    )
    return Page(
        items=[ChatInboxOut.model_validate(r) for r in rows],
        meta=PageMeta(limit=limit, offset=offset),
    )


@router.get(
    "/{peer_id}/messages",
    response_model=Page[ChatMessageOut],
    operation_id="chats_list_messages",
    summary="List messages between the caller and peer",
)
async def list_messages(
    peer_id: str,
    ctx: RequireAuth,
    service: Annotated[ChatService, Depends(get_chat_service)],
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page[ChatMessageOut]:
    rows = await service.list_conversation(
        user_id=ctx.user_id,
        peer_id=peer_id,
        limit=limit,
        offset=offset,
    )
    return Page(
        items=[ChatMessageOut.model_validate(r) for r in rows],
        meta=PageMeta(limit=limit, offset=offset),
    )


@router.post(
    "/{peer_id}/messages",
    response_model=ChatMessageOut,
    status_code=status.HTTP_201_CREATED,
    operation_id="chats_send_message",
    summary="Send a message in the conversation with peer",
)
async def send_message(
    peer_id: str,
    body: ChatSendBody,
    ctx: RequireAuth,
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> ChatMessageOut:
    row = await service.send_message(
        sender_id=ctx.user_id,
        receiver_id=peer_id,
        message=body.message,
        media_url=body.media_url,
        msg_type=body.type,
        chat_id=body.chat_id,
        booking_id=body.booking_id,
    )
    return ChatMessageOut.model_validate(row)


@router.post(
    "/{peer_id}/seen",
    response_model=ChatBulkResult,
    operation_id="chats_mark_seen",
    summary="Mark inbound messages from peer as seen",
)
async def mark_seen(
    peer_id: str,
    ctx: RequireAuth,
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> ChatBulkResult:
    count = await service.mark_seen(user_id=ctx.user_id, peer_id=peer_id)
    return ChatBulkResult(count=count)


@router.post(
    "/{peer_id}/archive",
    response_model=ChatBulkResult,
    operation_id="chats_archive_conversation",
    summary="Archive or unarchive a conversation for the caller only",
)
async def archive_conversation(
    peer_id: str,
    body: ChatArchiveBody,
    ctx: RequireAuth,
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> ChatBulkResult:
    updated = await service.set_archived(
        user_id=ctx.user_id,
        peer_id=peer_id,
        archived=body.archive,
    )
    return ChatBulkResult(count=1 if updated else 0)


@router.patch(
    "/{peer_id}/messages/{chat_id}",
    response_model=ChatMessageOut,
    operation_id="chats_edit_message",
    summary="Edit one message sent by the caller and sync conversation preview",
)
async def edit_message(
    peer_id: str,
    chat_id: str,
    body: ChatEditBody,
    ctx: RequireAuth,
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> ChatMessageOut:
    new_text = body.message if body.message is not None else body.body
    row = await service.edit_message(
        user_id=ctx.user_id,
        peer_id=peer_id,
        chat_id=chat_id,
        message=new_text,
    )
    return ChatMessageOut.model_validate(row)


@router.delete(
    "/{peer_id}/messages/{chat_id}",
    response_model=ChatBulkResult,
    operation_id="chats_delete_message",
    summary="Delete one message sent by the caller and sync conversation preview",
)
async def delete_message(
    peer_id: str,
    chat_id: str,
    ctx: RequireAuth,
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> ChatBulkResult:
    await service.delete_message(user_id=ctx.user_id, peer_id=peer_id, chat_id=chat_id)
    return ChatBulkResult(count=1)


@router.delete(
    "/{peer_id}",
    response_model=ChatBulkResult,
    operation_id="chats_clear_conversation",
    summary="Clear conversation history for the caller only",
)
async def clear_conversation(
    peer_id: str,
    ctx: RequireAuth,
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> ChatBulkResult:
    count = await service.clear_conversation(user_id=ctx.user_id, peer_id=peer_id)
    return ChatBulkResult(count=count)
