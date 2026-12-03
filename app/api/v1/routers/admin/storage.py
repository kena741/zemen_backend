"""Admin media upload/delete — GCS via existing storage service, admin JWT required."""

from __future__ import annotations

import os
import re
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import Field, field_validator

from app.api.v1.routers.storage import (
    BatchUploadResponse,
    DeleteFileResponse,
    FileUploadResponse,
    get_storage_service,
)
from app.api.v1.schemas.base import MobileApiSchema
from app.config import settings
from app.core.security.admin_deps import RequireAdmin
from app.core.storage.gcs import GCSStorageService

router = APIRouter(prefix="/admin/storage", tags=["admin-storage"])

Storage = Annotated[GCSStorageService, Depends(get_storage_service)]

_BUCKET_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,61}[a-z0-9]$")


class CreateBucketRequest(MobileApiSchema):
    bucket_name: str
    location: str = "US"
    public_read: bool = False
    uniform_bucket_level_access: bool = True

    @field_validator("bucket_name")
    @classmethod
    def _validate_bucket_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not _BUCKET_NAME_RE.match(cleaned):
            raise ValueError(
                "Bucket name must be 3-63 characters using lowercase letters, digits, '.', '_', or '-'."
            )
        return cleaned


class CreateBucketResponse(MobileApiSchema):
    name: str
    location: str
    public_read: bool = Field(serialization_alias="publicRead")
    uniform_bucket_level_access: bool = Field(serialization_alias="uniformBucketLevelAccess")


@router.post(
    "/upload",
    response_model=FileUploadResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="admin_storage_upload",
    summary="Upload a media file (admin)",
)
async def admin_upload_file(
    _: RequireAdmin,
    service: Storage,
    file: UploadFile = File(...),
    folder: str = Query("media"),
    bucket: str | None = Query(None),
) -> FileUploadResponse:
    ext = os.path.splitext(file.filename or "")[1] or ".png"
    unique_name = f"{uuid4().hex}{ext}"
    dest_path = f"{folder.strip('/')}/{unique_name}"
    target_bucket = bucket or settings.GCS_DEFAULT_BUCKET
    content = await file.read()
    public_url = await service.upload_bytes_async(
        data=content,
        destination_path=dest_path,
        bucket_name=target_bucket,
        content_type=file.content_type,
    )
    return FileUploadResponse(
        url=public_url,
        filename=unique_name,
        size=len(content),
        content_type=file.content_type,
        path=dest_path,
        bucket=target_bucket,
    )


@router.post(
    "/upload-batch",
    response_model=BatchUploadResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="admin_storage_upload_batch",
    summary="Batch upload media files (admin)",
)
async def admin_upload_batch(
    _: RequireAdmin,
    service: Storage,
    files: list[UploadFile] = File(...),
    folder: str = Query("media"),
    bucket: str | None = Query(None),
) -> BatchUploadResponse:
    target_bucket = bucket or settings.GCS_DEFAULT_BUCKET
    results: list[FileUploadResponse] = []
    urls: list[str] = []
    for file in files:
        ext = os.path.splitext(file.filename or "")[1] or ".png"
        unique_name = f"{uuid4().hex}{ext}"
        dest_path = f"{folder.strip('/')}/{unique_name}"
        content = await file.read()
        public_url = await service.upload_bytes_async(
            data=content,
            destination_path=dest_path,
            bucket_name=target_bucket,
            content_type=file.content_type,
        )
        item = FileUploadResponse(
            url=public_url,
            filename=unique_name,
            size=len(content),
            content_type=file.content_type,
            path=dest_path,
            bucket=target_bucket,
        )
        results.append(item)
        urls.append(public_url)
    return BatchUploadResponse(urls=urls, files=results)


@router.delete(
    "/delete",
    response_model=DeleteFileResponse,
    operation_id="admin_storage_delete",
    summary="Delete media by public URL or path (admin)",
)
async def admin_delete_file(
    _: RequireAdmin,
    service: Storage,
    url: str | None = Query(None),
    path: str | None = Query(None),
    bucket: str | None = Query(None),
) -> DeleteFileResponse:
    if not url and not path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either 'url' or 'path' must be provided",
        )
    if url:
        deleted = await service.delete_by_public_url_async(url)
        return DeleteFileResponse(deleted=deleted, path=url)
    assert path is not None
    target_bucket = bucket or settings.GCS_DEFAULT_BUCKET
    deleted = await service.delete_file_async(destination_path=path, bucket_name=target_bucket)
    return DeleteFileResponse(deleted=deleted, path=path)


@router.post(
    "/buckets",
    response_model=CreateBucketResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="admin_storage_create_bucket",
    summary="Create a Google Cloud Storage bucket (admin)",
)
async def admin_create_bucket(
    body: CreateBucketRequest,
    _: RequireAdmin,
    service: Storage,
) -> CreateBucketResponse:
    result = await service.create_bucket_async(
        bucket_name=body.bucket_name,
        location=body.location,
        public_read=body.public_read,
        uniform_bucket_level_access=body.uniform_bucket_level_access,
    )
    return CreateBucketResponse.model_validate(result)
