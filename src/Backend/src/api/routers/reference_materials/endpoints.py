"""Admin-only endpoints for Specific Knowledge Reference Materials."""

from __future__ import annotations

import datetime
import logging
import urllib.parse
import uuid

import fastapi
import fastapi_injector
import sqlalchemy as sa

from api import errors, models, ports, typings
from api.domain import reference_materials as rm_domain
from api.domain.service.reference_material_processor import (
    ReferenceMaterialProcessorService,
)
from api.helpers import auth, prompt_safety

from . import schemas

router = fastapi.APIRouter(tags=["reference-materials"])
logger = logging.getLogger(__name__)


@router.get(
    "",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
    response_model=schemas.ReferenceMaterialListResponse,
)
async def list_reference_materials(
    response: fastapi.Response,
    list_query: ports.ListReferenceMaterials = fastapi_injector.Injected(
        ports.ListReferenceMaterials
    ),
    page: int = fastapi.Query(1, ge=1, le=10000),
    page_size: int = fastapi.Query(10, ge=-1, le=100),
    q: str | None = fastapi.Query(default=None, max_length=200),
    status: models.ReferenceMaterialStatus | None = fastapi.Query(default=None),
    include_archived: bool = fastapi.Query(default=False),
) -> schemas.ReferenceMaterialListResponse:
    """List Reference Materials (metadata + usage counts, omitting extracted_text)."""
    response.headers["Cache-Control"] = "no-store"
    items, metadata = await list_query(
        page_size=page_size,
        page=page,
        query=q,
        status=status.value if status is not None else None,
        include_archived=include_archived,
    )
    return schemas.ReferenceMaterialListResponse(
        items=[
            schemas.to_list_item(
                entry.material,
                reference_count=entry.reference_count,
                is_content_locked=entry.is_content_locked,
            )
            for entry in items
        ],
        total=metadata.total_items,
        pages=metadata.total_pages,
        current_page=metadata.current_page,
    )


# Static routes (/text, /register-upload) MUST be declared before /{material_id}.
@router.post(
    "/text",
    status_code=fastapi.status.HTTP_201_CREATED,
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
    response_model=schemas.ReferenceMaterialDetail,
)
async def create_text_reference_material(
    body: schemas.ReferenceMaterialTextCreate = fastapi.Body(...),
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
) -> schemas.ReferenceMaterialDetail:
    """Create a Reference Material directly from pasted plain text."""
    material = models.ReferenceMaterial(
        title=body.title,
        description=body.description.strip() if body.description else None,
        source_type=models.ReferenceMaterialSourceType.TEXT.value,
        status=models.ReferenceMaterialStatus.READY.value,
        content_type="text/plain",
        size_bytes=len(body.extracted_text.encode("utf-8")),
        extracted_text=body.extracted_text,
    )
    async with uow_builder() as uow:
        created = await uow.reference_material_repository.create(material)
        await uow.commit()
    return schemas.to_detail(created, reference_count=0, is_content_locked=False)


@router.post(
    "/register-upload",
    status_code=fastapi.status.HTTP_201_CREATED,
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
    response_model=schemas.ReferenceMaterialRegisterUploadResponse,
)
async def register_upload(
    body: schemas.ReferenceMaterialRegisterUpload = fastapi.Body(...),
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
    settings: typings.Settings = fastapi_injector.Injected(typings.Settings),
    storage_factory: ports.StorageFactory = fastapi_injector.Injected(
        ports.StorageFactory
    ),
) -> schemas.ReferenceMaterialRegisterUploadResponse:
    """Validate upload metadata and return a V4 signed PUT URL."""
    ext, canonical_mime = rm_domain.normalize_upload_mime(
        body.filename, body.content_type
    )
    rm_domain.validate_upload_size(canonical_mime, body.size_bytes)

    safe_original_name = prompt_safety.strip_control_and_invisible(
        urllib.parse.unquote(body.filename).replace("/", "_").replace("\\", "_")
    ).strip()[:255]
    material_id = uuid.uuid4()
    bucket_name = settings.get(
        "kb_bucket_path", f"{settings.get('project_id')}-aira-kb-files"
    )
    file_path = f"reference-materials/{material_id}/{material_id}.{ext}"

    storage = storage_factory(bucket_name)
    signed_url = await storage.generate_signed_url(
        path=file_path,
        mimetype=canonical_mime,
        method="PUT",
    )

    material = models.ReferenceMaterial(
        title=body.title,
        description=body.description.strip() if body.description else None,
        source_type=models.ReferenceMaterialSourceType.FILE.value,
        status=models.ReferenceMaterialStatus.REGISTERING.value,
        bucket_name=bucket_name,
        file_path=file_path,
        original_filename=safe_original_name or f"{material_id}.{ext}",
        content_type=canonical_mime,
        size_bytes=body.size_bytes,
    )
    material.id = material_id
    async with uow_builder() as uow:
        await uow.reference_material_repository.create(material)
        await uow.commit()

    return schemas.ReferenceMaterialRegisterUploadResponse(
        id=material_id,
        title=material.title,
        content_type=canonical_mime,
        signed_url=signed_url,
        status=material.status,
    )


@router.get(
    "/{material_id}",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
    response_model=schemas.ReferenceMaterialDetail,
)
async def get_reference_material(
    response: fastapi.Response,
    material_id: uuid.UUID = fastapi.Path(...),
    get_query: ports.GetReferenceMaterial = fastapi_injector.Injected(
        ports.GetReferenceMaterial
    ),
) -> schemas.ReferenceMaterialDetail:
    """Return full Reference Material detail including extracted_text."""
    response.headers["Cache-Control"] = "no-store"
    entry = await get_query(material_id)
    if entry is None:
        raise errors.ReferenceMaterialNotFound()
    return schemas.to_detail(
        entry.material,
        reference_count=entry.reference_count,
        is_content_locked=entry.is_content_locked,
    )


@router.post(
    "/{material_id}/confirm-upload",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
    response_model=schemas.ReferenceMaterialDetail,
)
async def confirm_upload(
    material_id: uuid.UUID = fastapi.Path(...),
    processor: ReferenceMaterialProcessorService = fastapi_injector.Injected(
        ReferenceMaterialProcessorService
    ),
) -> schemas.ReferenceMaterialDetail:
    """Confirm GCS upload and run sync extraction or dispatch async OCR/media job."""
    material, ref_count, is_locked = await processor.confirm_upload(material_id)
    return schemas.to_detail(
        material, reference_count=ref_count, is_content_locked=is_locked
    )


@router.patch(
    "/{material_id}",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
    response_model=schemas.ReferenceMaterialDetail,
)
async def update_reference_material(
    material_id: uuid.UUID = fastapi.Path(...),
    body: schemas.ReferenceMaterialPatch = fastapi.Body(...),
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
) -> schemas.ReferenceMaterialDetail:
    """Update title/description or extracted_text (when ready and unlocked)."""
    async with uow_builder() as uow:
        material = await uow.reference_material_repository.get_with_text(material_id)
        if material is None:
            raise errors.ReferenceMaterialNotFound()
        ref_count = await uow.reference_material_repository.count_question_references(
            material_id
        )
        is_locked = (
            await uow.reference_material_repository.has_started_referencing_exam(
                material_id
            )
        )

        if body.extracted_text is not None:
            if material.status != models.ReferenceMaterialStatus.READY.value:
                raise errors.ReferenceMaterialInvalidState(
                    "Extracted text can only be edited when the material is ready."
                )
            if is_locked:
                raise errors.ReferenceMaterialLocked()
            material.extracted_text = body.extracted_text

        if body.title is not None:
            material.title = body.title
        if "description" in body.__fields_set__:
            material.description = (
                body.description.strip() if body.description else None
            )

        await uow.commit()
    return schemas.to_detail(
        material, reference_count=ref_count, is_content_locked=is_locked
    )


@router.post(
    "/{material_id}/archive",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
    response_model=schemas.ReferenceMaterialDetail,
)
async def archive_reference_material(
    material_id: uuid.UUID = fastapi.Path(...),
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
) -> schemas.ReferenceMaterialDetail:
    """Archive a Reference Material so it no longer appears in new-question pickers."""
    async with uow_builder() as uow:
        material = await uow.reference_material_repository.get_with_text(material_id)
        if material is None:
            raise errors.ReferenceMaterialNotFound()
        if material.archived_at is None:
            material.archived_at = datetime.datetime.now(tz=datetime.UTC)
        ref_count = await uow.reference_material_repository.count_question_references(
            material_id
        )
        is_locked = (
            await uow.reference_material_repository.has_started_referencing_exam(
                material_id
            )
        )
        await uow.commit()
    return schemas.to_detail(
        material, reference_count=ref_count, is_content_locked=is_locked
    )


@router.post(
    "/{material_id}/restore",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
    response_model=schemas.ReferenceMaterialDetail,
)
async def restore_reference_material(
    material_id: uuid.UUID = fastapi.Path(...),
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
) -> schemas.ReferenceMaterialDetail:
    """Restore an archived Reference Material."""
    async with uow_builder() as uow:
        material = await uow.reference_material_repository.get_with_text(material_id)
        if material is None:
            raise errors.ReferenceMaterialNotFound()
        material.archived_at = None
        ref_count = await uow.reference_material_repository.count_question_references(
            material_id
        )
        is_locked = (
            await uow.reference_material_repository.has_started_referencing_exam(
                material_id
            )
        )
        await uow.commit()
    return schemas.to_detail(
        material, reference_count=ref_count, is_content_locked=is_locked
    )


@router.post(
    "/{material_id}/retry",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
    response_model=schemas.ReferenceMaterialDetail,
)
async def retry_reference_material(
    material_id: uuid.UUID = fastapi.Path(...),
    processor: ReferenceMaterialProcessorService = fastapi_injector.Injected(
        ReferenceMaterialProcessorService
    ),
) -> schemas.ReferenceMaterialDetail:
    """Retry processing for a failed file-backed Reference Material."""
    material, ref_count, is_locked = await processor.retry_material(material_id)
    return schemas.to_detail(
        material, reference_count=ref_count, is_content_locked=is_locked
    )


@router.get(
    "/{material_id}/view",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
    response_model=schemas.ReferenceMaterialViewUrlResponse,
)
async def get_reference_material_view_url(
    response: fastapi.Response,
    material_id: uuid.UUID = fastapi.Path(...),
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
    storage_factory: ports.StorageFactory = fastapi_injector.Injected(
        ports.StorageFactory
    ),
) -> schemas.ReferenceMaterialViewUrlResponse:
    """Generate an admin-only XSS-safe signed GET URL for a file-backed material."""
    response.headers["Cache-Control"] = "no-store"
    async with uow_builder() as uow:
        material = await uow.reference_material_repository.get(material_id)
        if material is None:
            raise errors.ReferenceMaterialNotFound()
        if (
            material.source_type != models.ReferenceMaterialSourceType.FILE.value
            or not material.bucket_name
            or not material.file_path
        ):
            raise errors.UnsupportedReferenceMaterialFormat(
                "Text-only reference materials do not have an attached file."
            )
        if material.status == models.ReferenceMaterialStatus.REGISTERING.value:
            raise errors.ReferenceMaterialInvalidState(
                "File upload has not been confirmed yet."
            )
        bucket_name = material.bucket_name
        file_path = material.file_path
        content_type = material.content_type or ""
        material_status = material.status
        original_filename = material.original_filename or "reference_material"

    storage = storage_factory(bucket_name)
    safe_filename = rm_domain.sanitize_disposition_filename(original_filename)
    is_html = content_type == "text/html"
    is_ready = material_status == models.ReferenceMaterialStatus.READY.value
    disposition_kind = (
        "attachment"
        if (
            not is_ready
            or is_html
            or content_type in rm_domain.ATTACHMENT_ONLY_VIEW_MIMES
        )
        else "inline"
    )
    pinned_type = (
        "application/octet-stream"
        if not is_ready
        else (
            "text/plain" if is_html else (content_type or "application/octet-stream")
        )
    )
    signed_url = await storage.generate_signed_url(
        path=file_path,
        mimetype="",
        method="GET",
        response_disposition=f'{disposition_kind}; filename="{safe_filename}"',
        response_type=pinned_type,
    )
    return schemas.ReferenceMaterialViewUrlResponse(url=signed_url)


@router.delete(
    "/{material_id}",
    status_code=fastapi.status.HTTP_204_NO_CONTENT,
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
    response_class=fastapi.Response,
)
async def delete_reference_material(
    material_id: uuid.UUID = fastapi.Path(...),
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
    storage_factory: ports.StorageFactory = fastapi_injector.Injected(
        ports.StorageFactory
    ),
) -> fastapi.Response:
    """Hard-delete an unreferenced material (commits DB first, then cleans up GCS)."""
    bucket_name: str | None = None
    file_path: str | None = None
    async with uow_builder() as uow:
        material = await uow.reference_material_repository.get(material_id)
        if material is None:
            raise errors.ReferenceMaterialNotFound()
        ref_count = await uow.reference_material_repository.count_question_references(
            material_id
        )
        if ref_count > 0:
            raise errors.ReferenceMaterialInUse()
        bucket_name = material.bucket_name
        file_path = material.file_path
        await uow.reference_material_repository.delete(material)
        try:
            await uow.commit()
        except sa.exc.IntegrityError as exc:
            await uow.rollback()
            raise errors.ReferenceMaterialInUse() from exc

    if bucket_name and file_path:
        try:
            storage = storage_factory(bucket_name)
            await storage.delete_blob(file_path)
        except Exception as exc:
            logger.warning(
                "Failed to delete GCS blob %s (%s)", file_path, type(exc).__name__
            )

    return fastapi.Response(status_code=fastapi.status.HTTP_204_NO_CONTENT)
