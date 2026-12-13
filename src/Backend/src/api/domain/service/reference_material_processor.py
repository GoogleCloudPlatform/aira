"""Hybrid synchronous and asynchronous extraction service for Reference Materials."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import datetime
import logging
import math
import os
import pathlib
import re
import uuid

import ffmpeg

from api import dependencies, errors, models, ports, typings
from api.domain import reference_materials as rm_domain
from api.domain.pedagogical_rubrics import SupportedLanguage

logger = logging.getLogger(__name__)

STALE_PROCESSING_RETRY_SECONDS = 270
_FFMPEG_MAX_OUTPUT_BYTES = 64 * 1024 * 1024
_FFMPEG_TIMEOUT_SECONDS = 120.0
_MAX_WAV_BYTES = rm_domain.MAX_MEDIA_DURATION_SECONDS * 32_000 + 4096


@dataclasses.dataclass
class ReferenceMaterialProcessingMessage(typings.Message):
    """Pub/Sub payload routed via kb_processing_topic with job discriminator."""

    job_type: str
    material_id: str


class ReferenceMaterialProcessorService:
    """Coordinates upload confirmation, sync extraction, and async OCR/media jobs."""

    def __init__(
        self,
        uow_builder: ports.UnitOfWorkBuilder,
        settings: typings.Settings,
        storage_factory: ports.StorageFactory,
        gen_ai: ports.GenAI,
        publisher: ports.MessagePublisher,
        get_platform_language: ports.GetPlatformLanguage,
    ) -> None:
        self._uow_builder = uow_builder
        self._settings = settings
        self._storage_factory = storage_factory
        self._gen_ai = gen_ai
        self._publisher = publisher
        self._get_platform_language = get_platform_language
        self._background_tasks: set[asyncio.Task[None]] = set()
        self._local_semaphore = asyncio.Semaphore(2)

    def _should_process_locally(self) -> bool:
        """Return True when async jobs run in-process (local dev, never Cloud Run)."""
        if os.environ.get("K_SERVICE"):
            return False
        explicit = (
            str(self._settings.get("inline_reference_material_processing", ""))
            .strip()
            .lower()
        )
        if explicit in {"1", "true", "yes"}:
            return True
        if explicit in {"0", "false", "no"}:
            return False
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return False
        has_pubsub_oidc = bool(
            str(self._settings.get("pubsub_service_account_email", "")).strip()
        )
        base_url = str(self._settings.get("base_url", "")).strip().lower()
        is_local_host = (
            not base_url
            or "localhost" in base_url
            or "127.0.0.1" in base_url
            or "0.0.0.0" in base_url
        )
        return (not has_pubsub_oidc) or is_local_host

    async def drain_background_tasks(self) -> None:
        """Await all currently scheduled local background extraction tasks."""
        if not self._background_tasks:
            return
        tasks = list(self._background_tasks)
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _run_local_background_job(self, material_id: uuid.UUID) -> None:
        try:
            async with self._local_semaphore:
                await self.process_material(material_id)
        except Exception as exc:
            logger.exception(
                "Local background extraction failed for reference material %s (%s).",
                material_id,
                type(exc).__name__,
            )
            await self._mark_failed(
                material_id,
                "Processing failed. Please retry or replace the file.",
            )

    async def _resolve_language(self) -> SupportedLanguage:
        try:
            return await self._get_platform_language()
        except Exception:
            logger.warning(
                "Failed to resolve platform language; falling back to pt-BR."
            )
            return SupportedLanguage.PT_BR

    async def _verify_blob_integrity(
        self, storage: ports.Storage, file_path: str, content_type: str
    ) -> int:
        actual_size = await storage.get_blob_size(file_path)
        if actual_size is None:
            raise errors.ReferenceMaterialExtractionError(
                "Uploaded file was not found in storage."
            )
        rm_domain.validate_upload_size(content_type, actual_size)
        prefix = await storage.read_blob_prefix(file_path, max_bytes=8192)
        rm_domain.validate_magic_bytes(content_type, prefix)
        return actual_size

    async def _dispatch_async_or_fail(self, material_id: uuid.UUID) -> None:
        try:
            await self._publish_async_job(material_id)
        except Exception:
            await self._mark_failed(
                material_id, "Failed to schedule processing. Please retry."
            )
            raise

    async def _publish_async_job(self, material_id: uuid.UUID) -> None:
        if self._should_process_locally():
            logger.info(
                "Scheduling ReferenceMaterial %s extraction in local background task.",
                material_id,
            )
            task = asyncio.create_task(self._run_local_background_job(material_id))
            self._background_tasks.add(task)
            task.add_done_callback(self._background_tasks.discard)
            return
        topic_name = self._settings.get("kb_processing_topic", "kb_processing_topic")
        message = ReferenceMaterialProcessingMessage(
            job_type="reference_material",
            material_id=str(material_id),
        )
        await self._publisher.publish(message=message, topic=topic_name)

    async def _mark_failed(
        self, material_id: uuid.UUID, message: str
    ) -> models.ReferenceMaterial | None:
        async with self._uow_builder() as uow:
            mat = await uow.reference_material_repository.get_with_text(material_id)
            if mat is None:
                return None
            mat.status = models.ReferenceMaterialStatus.FAILED.value
            mat.error_message = message[:500]
            await uow.commit()
            return mat

    async def confirm_upload(
        self, material_id: uuid.UUID
    ) -> tuple[models.ReferenceMaterial, int, bool]:
        """Verify uploaded blob and run sync extraction or dispatch async processing."""
        async with self._uow_builder() as uow:
            material = await uow.reference_material_repository.get_with_text(
                material_id
            )
            if material is None:
                raise errors.ReferenceMaterialNotFound()
            if material.status != models.ReferenceMaterialStatus.REGISTERING.value:
                raise errors.ReferenceMaterialInvalidState(
                    f"Cannot confirm upload in status '{material.status}'."
                )
            if (
                not material.bucket_name
                or not material.file_path
                or not material.content_type
            ):
                raise errors.ReferenceMaterialExtractionError(
                    "Upload metadata is incomplete."
                )
            bucket_name = material.bucket_name
            file_path = material.file_path
            content_type = material.content_type

        storage = self._storage_factory(bucket_name)
        try:
            actual_size = await self._verify_blob_integrity(
                storage, file_path, content_type
            )
        except errors.BaseError as exc:
            with contextlib.suppress(Exception):
                await storage.delete_blob(file_path)
            await self._mark_failed(material_id, str(exc.output.get("message", "")))
            raise

        is_fast_sync = content_type in rm_domain.SYNC_EXTRACTION_MIMES or (
            content_type == "application/pdf"
            and actual_size <= rm_domain.SYNC_TEXT_PDF_MAX_BYTES
        )
        if is_fast_sync:
            return await self._confirm_sync_file(
                material_id=material_id,
                bucket_name=bucket_name,
                file_path=file_path,
                content_type=content_type,
                actual_size=actual_size,
            )

        async with self._uow_builder() as uow:
            mat = await uow.reference_material_repository.get_with_text(material_id)
            if mat is None:
                raise errors.ReferenceMaterialNotFound()
            if mat.status != models.ReferenceMaterialStatus.REGISTERING.value:
                raise errors.ReferenceMaterialInvalidState(
                    f"Cannot confirm upload in status '{mat.status}'."
                )
            mat.size_bytes = actual_size
            mat.status = models.ReferenceMaterialStatus.PROCESSING.value
            mat.error_message = None
            await uow.commit()
            ref_count = (
                await uow.reference_material_repository.count_question_references(
                    material_id
                )
            )
            is_locked = (
                await uow.reference_material_repository.has_started_referencing_exam(
                    material_id
                )
            )
        await self._dispatch_async_or_fail(material_id)
        return mat, ref_count, is_locked

    async def _confirm_sync_file(
        self,
        *,
        material_id: uuid.UUID,
        bucket_name: str,
        file_path: str,
        content_type: str,
        actual_size: int,
    ) -> tuple[models.ReferenceMaterial, int, bool]:
        storage = self._storage_factory(bucket_name)
        local_path: str | None = None
        run_id = uuid.uuid4().hex[:8]
        try:
            local_path = await storage.download(
                f"gs://{bucket_name}/{file_path}",
                f"rm_sync_{material_id}_{run_id}",
            )
            raw_bytes = await asyncio.to_thread(pathlib.Path(local_path).read_bytes)

            if content_type == "application/pdf":
                extracted_text, page_count = await asyncio.to_thread(
                    rm_domain.inspect_and_extract_pdf_text, raw_bytes
                )
                if rm_domain.needs_pdf_ocr(extracted_text):
                    if page_count > rm_domain.OCR_PDF_MAX_PAGES:
                        raise errors.ReferenceMaterialExtractionError(
                            f"Scanned PDF exceeds the OCR limit of "
                            f"{rm_domain.OCR_PDF_MAX_PAGES} pages."
                        )
                    async with self._uow_builder() as uow:
                        mat = await uow.reference_material_repository.get_with_text(
                            material_id
                        )
                        if mat is None:
                            raise errors.ReferenceMaterialNotFound()
                        if (
                            mat.status
                            != models.ReferenceMaterialStatus.REGISTERING.value
                        ):
                            raise errors.ReferenceMaterialInvalidState(
                                f"Cannot confirm upload in status '{mat.status}'."
                            )
                        mat.size_bytes = actual_size
                        mat.status = models.ReferenceMaterialStatus.PROCESSING.value
                        mat.error_message = None
                        await uow.commit()
                        repo = uow.reference_material_repository
                        ref_count = await repo.count_question_references(material_id)
                        is_locked = await repo.has_started_referencing_exam(material_id)
                    await self._dispatch_async_or_fail(material_id)
                    return mat, ref_count, is_locked
            else:
                extracted_text = await asyncio.to_thread(
                    rm_domain.extract_sync_document_text, content_type, raw_bytes
                )

            non_ws_len = len(re.sub(r"\s+", "", extracted_text))
            if non_ws_len < rm_domain.MIN_NON_WS_TEXT_CHARS:
                raise errors.ReferenceMaterialExtractionError(
                    "No readable text could be extracted from the uploaded file."
                )

            async with self._uow_builder() as uow:
                mat = await uow.reference_material_repository.get_with_text(material_id)
                if mat is None:
                    raise errors.ReferenceMaterialNotFound()
                mat.size_bytes = actual_size
                mat.extracted_text = extracted_text
                mat.status = models.ReferenceMaterialStatus.READY.value
                mat.error_message = None
                await uow.commit()
                repo = uow.reference_material_repository
                ref_count = await repo.count_question_references(material_id)
                is_locked = await repo.has_started_referencing_exam(material_id)
            return mat, ref_count, is_locked
        except errors.BaseError as exc:
            await self._mark_failed(material_id, str(exc.output.get("message", "")))
            raise
        finally:
            if local_path:
                with contextlib.suppress(OSError):
                    os.remove(local_path)

    async def process_material(self, material_id: uuid.UUID) -> None:
        """Process async OCR or audio/video transcription directly."""
        async with self._uow_builder() as uow:
            mat = await uow.reference_material_repository.get_with_text(material_id)
            if mat is None:
                logger.warning("ReferenceMaterial %s not found; skipping.", material_id)
                return
            if mat.status == models.ReferenceMaterialStatus.READY.value:
                logger.info(
                    "ReferenceMaterial %s already ready; skipping duplicate delivery.",
                    material_id,
                )
                return
            if not mat.bucket_name or not mat.file_path or not mat.content_type:
                mat.status = models.ReferenceMaterialStatus.FAILED.value
                mat.error_message = "Missing file storage metadata."
                await uow.commit()
                return
            bucket_name = mat.bucket_name
            file_path = mat.file_path
            content_type = mat.content_type

        storage = self._storage_factory(bucket_name)
        local_path: str | None = None
        run_id = uuid.uuid4().hex[:8]
        try:
            await self._verify_blob_integrity(storage, file_path, content_type)
            local_path = await storage.download(
                f"gs://{bucket_name}/{file_path}",
                f"rm_async_{material_id}_{run_id}",
            )
            language = await self._resolve_language()
            extracted_text = await self._extract_async_payload(
                material_id=material_id,
                local_path=local_path,
                bucket_name=bucket_name,
                content_type=content_type,
                storage=storage,
                language=language,
                run_id=run_id,
            )

            cleaned = rm_domain.sanitize_extracted_text(extracted_text)
            if len(re.sub(r"\s+", "", cleaned)) < rm_domain.MIN_NON_WS_TEXT_CHARS:
                raise errors.ReferenceMaterialExtractionError(
                    "No readable text or speech could be extracted from the file."
                )

            async with self._uow_builder() as uow:
                mat = await uow.reference_material_repository.get_with_text(material_id)
                if mat is None:
                    return
                mat.extracted_text = cleaned
                mat.status = models.ReferenceMaterialStatus.READY.value
                mat.error_message = None
                await uow.commit()
        except errors.BaseError as exc:
            # Permanent extraction failure: persist failed status and ACK.
            await self._mark_failed(
                material_id,
                str(exc.output.get("message", "Extraction failed.")),
            )
            return
        finally:
            if local_path:
                with contextlib.suppress(OSError):
                    os.remove(local_path)

    async def _extract_async_payload(
        self,
        *,
        material_id: uuid.UUID,
        local_path: str,
        bucket_name: str,
        content_type: str,
        storage: ports.Storage,
        language: SupportedLanguage,
        run_id: str,
    ) -> str:
        if content_type in rm_domain.SYNC_EXTRACTION_MIMES:
            raw_bytes = await asyncio.to_thread(pathlib.Path(local_path).read_bytes)
            return await asyncio.to_thread(
                rm_domain.extract_sync_document_text, content_type, raw_bytes
            )

        if content_type == "application/pdf":
            raw_bytes = await asyncio.to_thread(pathlib.Path(local_path).read_bytes)
            text_layer, _ = await asyncio.to_thread(
                rm_domain.inspect_and_extract_pdf_text, raw_bytes
            )
            if not rm_domain.needs_pdf_ocr(text_layer):
                return text_layer
            batches = await asyncio.to_thread(
                rm_domain.split_pdf_into_ocr_batches, raw_bytes
            )
            batch_texts: list[str] = []
            for batch in batches:
                batch_text = await self._gen_ai.extract_text_from_media(
                    mime_type="application/pdf",
                    file_bytes=batch,
                    language=language,
                )
                if batch_text:
                    batch_texts.append(batch_text)
            return "\n\n".join(batch_texts)

        if content_type in rm_domain.IMAGE_OCR_MIMES:
            raw_bytes = await asyncio.to_thread(pathlib.Path(local_path).read_bytes)
            return await self._gen_ai.extract_text_from_media(
                mime_type=content_type,
                file_bytes=raw_bytes,
                language=language,
            )

        if content_type.startswith(("audio/", "video/")):
            return await self._transcribe_audio_or_video(
                material_id=material_id,
                local_path=local_path,
                bucket_name=bucket_name,
                storage=storage,
                language=language,
                run_id=run_id,
            )

        raise errors.UnsupportedReferenceMaterialFormat()

    async def _transcribe_audio_or_video(
        self,
        *,
        material_id: uuid.UUID,
        local_path: str,
        bucket_name: str,
        storage: ports.Storage,
        language: SupportedLanguage,
        run_id: str,
    ) -> str:
        try:
            probe = await asyncio.to_thread(ffmpeg.probe, local_path)
        except Exception as exc:
            raise errors.ReferenceMaterialExtractionError(
                "Uploaded audio/video file could not be probed."
            ) from exc

        streams = probe.get("streams", []) if isinstance(probe, dict) else []
        audio_streams = [
            stream
            for stream in streams
            if isinstance(stream, dict) and stream.get("codec_type") == "audio"
        ]
        if not audio_streams:
            raise errors.ReferenceMaterialExtractionError(
                "Uploaded video has no audio track to transcribe."
            )

        duration_candidates = [
            probe.get("format", {}).get("duration")
            if isinstance(probe, dict)
            else None,
            *[s.get("duration") for s in audio_streams],
        ]
        for duration_raw in duration_candidates:
            if duration_raw is None or str(duration_raw).strip().upper() == "N/A":
                continue
            try:
                duration_sec = float(duration_raw)
            except (TypeError, ValueError):
                continue
            if (
                not math.isfinite(duration_sec)
                or duration_sec > rm_domain.MAX_MEDIA_DURATION_SECONDS
            ):
                raise errors.ReferenceMaterialExtractionError(
                    "Audio/video exceeds the maximum supported duration of 30 minutes."
                )

        local_wav_path = f"/tmp/rm_wav_{material_id}_{run_id}.wav"
        temp_gcs_path = f"reference-materials/{material_id}/temp_audio_{run_id}.wav"
        uploaded_temp = False
        try:
            try:
                await asyncio.wait_for(
                    asyncio.to_thread(
                        ffmpeg.input(local_path)
                        .output(
                            local_wav_path,
                            acodec="pcm_s16le",
                            ac=1,
                            ar=16000,
                            t=rm_domain.MAX_MEDIA_DURATION_SECONDS + 1,
                            fs=_FFMPEG_MAX_OUTPUT_BYTES,
                        )
                        .overwrite_output()
                        .run,
                        quiet=True,
                    ),
                    timeout=_FFMPEG_TIMEOUT_SECONDS,
                )
            except Exception as exc:
                raise errors.ReferenceMaterialExtractionError(
                    "Failed to convert media file to WAV audio for transcription."
                ) from exc

            if (
                os.path.exists(local_wav_path)
                and os.path.getsize(local_wav_path) > _MAX_WAV_BYTES
            ):
                raise errors.ReferenceMaterialExtractionError(
                    "Audio/video exceeds the maximum supported duration of 30 minutes."
                )

            await storage.upload_by_file(temp_gcs_path, local_wav_path)
            uploaded_temp = True
            speech = dependencies.get_speech_to_text(
                "v2", self._settings, storage, language=language.value
            )
            return await speech.transcribe_media(
                path=f"gs://{bucket_name}/{temp_gcs_path}",
                sample_rate=16000,
                channels=1,
                timeout_seconds=240.0,
            )
        finally:
            with contextlib.suppress(OSError):
                if os.path.exists(local_wav_path):
                    os.remove(local_wav_path)
            if uploaded_temp:
                with contextlib.suppress(Exception):
                    await storage.delete_blob(temp_gcs_path)

    async def retry_material(
        self, material_id: uuid.UUID
    ) -> tuple[models.ReferenceMaterial, int, bool]:
        """Reset a failed file-backed material to processing and re-dispatch."""
        async with self._uow_builder() as uow:
            mat = await uow.reference_material_repository.get_with_text(material_id)
            if mat is None:
                raise errors.ReferenceMaterialNotFound()
            if mat.source_type != models.ReferenceMaterialSourceType.FILE.value:
                raise errors.ReferenceMaterialInvalidState(
                    "Only file-backed materials can be retried."
                )
            is_stale_processing = False
            if mat.status == models.ReferenceMaterialStatus.PROCESSING.value:
                updated_at = mat.updated_at
                if updated_at.tzinfo is None:
                    updated_at = updated_at.replace(tzinfo=datetime.UTC)
                age_sec = (
                    datetime.datetime.now(tz=datetime.UTC) - updated_at
                ).total_seconds()
                is_stale_processing = age_sec >= STALE_PROCESSING_RETRY_SECONDS

            if (
                mat.status != models.ReferenceMaterialStatus.FAILED.value
                and not is_stale_processing
            ):
                raise errors.ReferenceMaterialInvalidState(
                    "Only failed or stale processing materials can be retried."
                )
            is_locked = (
                await uow.reference_material_repository.has_started_referencing_exam(
                    material_id
                )
            )
            if is_locked:
                raise errors.ReferenceMaterialLocked()

            mat.status = models.ReferenceMaterialStatus.PROCESSING.value
            mat.error_message = None
            await uow.commit()
            ref_count = (
                await uow.reference_material_repository.count_question_references(
                    material_id
                )
            )
        await self._dispatch_async_or_fail(material_id)
        return mat, ref_count, is_locked
