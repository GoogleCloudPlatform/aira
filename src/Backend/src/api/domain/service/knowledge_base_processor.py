import asyncio
import logging
import os
import uuid

import ffmpeg
import pypdf

from api import dependencies, models, ports, typings
from api.domain import intervention_plans as intervention_domain

logger = logging.getLogger(__name__)


_PDF_MAX_PAGES = 1_000
_PDF_MAX_CHARS = 500_000
_MAX_CONSECUTIVE_EMBED_FAILURES = 3


def _extract_pdf_pages_sync(local_path: str) -> tuple[str, list[tuple[int, str]]]:
    """Extract 1-based page text from PDF via pypdf (runs inside threadpool)."""
    reader = pypdf.PdfReader(local_path)
    if reader.is_encrypted:
        try:
            if not reader.decrypt(""):
                return "", []
        except Exception:
            return "", []
    pages: list[tuple[int, str]] = []
    text_pages: list[str] = []
    total_chars = 0
    for page_num, page in enumerate(reader.pages[:_PDF_MAX_PAGES], start=1):
        try:
            raw = (page.extract_text() or "").replace("\x00", "")
        except Exception:
            continue
        remaining = _PDF_MAX_CHARS - total_chars
        if remaining <= 0:
            break
        raw = raw[:remaining]
        total_chars += len(raw)
        text_pages.append(raw)
        if raw.strip():
            pages.append((page_num, raw))
    return "\n".join(text_pages), pages


class KBProcessorService:

    def __init__(
        self,
        uow_builder: ports.UnitOfWorkBuilder,
        settings: typings.Settings,
        storage_factory: ports.StorageFactory,
        gen_ai: ports.GenAI,
        get_platform_language: ports.GetPlatformLanguage | None = None,
    ):
        self.uow_builder = uow_builder
        self.settings = settings
        self.storage_factory = storage_factory
        self.gen_ai = gen_ai
        self.get_platform_language = get_platform_language

    async def process_file(self, file_id: uuid.UUID) -> None:
        bucket_name = None
        file_path = None
        content_type = None
        filename = None

        async with self.uow_builder() as uow:
            kb_file = await uow.knowledge_base_repository.get(file_id)
            if not kb_file:
                logger.error(f"KnowledgeBaseFile {file_id} not found")
                return

            kb_file.status = "processing"
            bucket_name = kb_file.bucket_name
            file_path = kb_file.file_path
            content_type = kb_file.content_type
            filename = kb_file.filename
            await uow.commit()

        local_path = None
        local_wav_path = None
        temp_gcs_path = None

        try:
            storage = self.storage_factory(bucket_name)

            # 1. Download file from GCS
            local_file_name = f"kb_{file_id}"
            local_path = await storage.download(f"gs://{bucket_name}/{file_path}", local_file_name)


            # 2. Extract Text / Transcribe
            extracted_text = ""
            extracted_pages: list[tuple[int, str]] = []

            if content_type == "application/pdf":
                # Page-aware PDF text extraction offloaded from event loop
                extracted_text, extracted_pages = await asyncio.to_thread(
                    _extract_pdf_pages_sync, local_path
                )

            elif content_type.startswith(
                ("audio/", "video/")
            ):
                # Audio / Video Transcription
                local_wav_path = f"/tmp/kb_{file_id}.wav"

                # Extract/Convert to 16kHz mono WAV using ffmpeg
                await asyncio.to_thread(
                    ffmpeg.input(local_path)
                    .output(local_wav_path, acodec="pcm_s16le", ac=1, ar=16000)
                    .overwrite_output()
                    .run
                )

                # Upload WAV to GCS for Batch Transcription
                temp_gcs_path = f"kb-files/{file_id}/temp_audio.wav"
                await storage.upload_by_file(temp_gcs_path, local_wav_path)

                # Get audio duration using ffmpeg probe
                try:
                    probe = await asyncio.to_thread(ffmpeg.probe, local_path)
                    duration = float(probe["format"]["duration"])
                except Exception:
                    duration = 3600  # 1 hour fallback

                # Call Google Speech-to-Text v2 using active platform language
                stt_language = "pt-BR"
                if self.get_platform_language is not None:
                    try:
                        stt_language = (await self.get_platform_language()).value
                    except Exception:
                        logger.warning(
                            "Failed to resolve platform language for KB STT; using pt-BR."
                        )
                speech = dependencies.get_speech_to_text(
                    "v2", self.settings, storage, language=stt_language
                )
                gcs_uri = f"gs://{bucket_name}/{temp_gcs_path}"

                extracted_text = await speech.process(
                    phrases_id="",
                    path=gcs_uri,
                    desired=f"kb_{kb_file.id}.wav",
                    words=[],
                    duration=int(duration) + 10,
                    sample_rate=16000,
                    channels=1,
                    model_type="latest_long",
                )

            # Clean text of NUL characters to prevent database insert/update errors
            extracted_text = extracted_text.replace("\x00", "")

            # Generate description using AI
            try:
                description = await self.gen_ai.generate_description(extracted_text)
            except Exception as e:
                logger.warning(f"Failed to generate description for {file_id}: {e}")
                description = "Failed to generate AI description."

            # 3. Update DB record with transcript and description
            async with self.uow_builder() as uow:
                kb_file = await uow.knowledge_base_repository.get(file_id)
                if not kb_file:
                    logger.warning(f"KnowledgeBaseFile {file_id} was deleted concurrently. Stopping.")
                    return
                kb_file.transcription = extracted_text
                kb_file.description = description
                await uow.commit()

            # 4. Auto index in Vertex AI Datastore (if configured)
            datastore_id = self.settings.get("vertex_datastore_id")
            project_id = self.settings.get("project_id")

            if datastore_id and project_id:
                try:
                    from google.cloud import discoveryengine_v1 as discoveryengine

                    client = discoveryengine.DocumentServiceClient()
                    parent = client.branch_path(
                        project=project_id,
                        location="global",
                        data_store=datastore_id,
                        branch="default_branch",
                    )
                    request = discoveryengine.ImportDocumentsRequest(
                        parent=parent,
                        gcs_source=discoveryengine.GcsSource(
                            input_uris=[
                                f"gs://{bucket_name}/{file_path}"
                            ],
                            data_schema="custom",
                        ),
                        reconciliation_mode=discoveryengine.ImportDocumentsRequest.ReconciliationMode.INCREMENTAL,
                    )
                    await asyncio.to_thread(
                        client.import_documents, request=request
                    )

                    async with self.uow_builder() as uow:
                        kb_file = await uow.knowledge_base_repository.get(file_id)
                        if not kb_file:
                            logger.warning(f"KnowledgeBaseFile {file_id} was deleted concurrently. Stopping.")
                            return
                        kb_file.indexing_status = "completed"
                        await uow.commit()
                except Exception as e:
                    logger.error(f"Failed indexing in Vertex AI Datastore: {str(e)}")
                    async with self.uow_builder() as uow:
                        kb_file = await uow.knowledge_base_repository.get(file_id)
                        if kb_file:
                            kb_file.indexing_status = "failed"
                            await uow.commit()
            else:
                logger.info("Skipping Vertex AI Datastore indexing (no datastore_id / project_id configured)")
                async with self.uow_builder() as uow:
                    kb_file = await uow.knowledge_base_repository.get(file_id)
                    if not kb_file:
                        logger.warning(f"KnowledgeBaseFile {file_id} was deleted concurrently. Stopping.")
                        return
                    kb_file.indexing_status = "completed"  # set to complete since not configured
                    await uow.commit()

            # 5. Persist durable PostgreSQL chunks (+ bounded embeddings) and Vector Search
            chunk_drafts = (
                intervention_domain.chunk_kb_pages(
                    extracted_pages,
                    max_chunks=intervention_domain.MAX_CHUNKS_PER_KB_FILE,
                )
                if extracted_pages
                else intervention_domain.chunk_kb_legacy_text(
                    extracted_text,
                    max_chunks=intervention_domain.MAX_CHUNKS_PER_KB_FILE,
                )
            )
            chunk_models: list[models.KnowledgeBaseChunk] = []
            consecutive_embed_failures = 0
            for draft in chunk_drafts:
                emb_vec: list[float] | None = None
                emb_model: str | None = None
                if (
                    draft.chunk_index < intervention_domain.MAX_EMBEDDED_CHUNKS_PER_KB_FILE
                    and consecutive_embed_failures < _MAX_CONSECUTIVE_EMBED_FAILURES
                ):
                    try:
                        emb_vec, emb_model = await asyncio.to_thread(
                            self.gen_ai.embed_text,
                            draft.content,
                            task_type="RETRIEVAL_DOCUMENT",
                            timeout_seconds=15.0,
                            max_retries=1,
                        )
                        consecutive_embed_failures = 0
                    except Exception as emb_err:
                        consecutive_embed_failures += 1
                        logger.warning(
                            "KB chunk embedding failed for %s#%d (%s); storing lexical chunk.",
                            file_id,
                            draft.chunk_index,
                            type(emb_err).__name__,
                        )
                chunk_models.append(
                    models.KnowledgeBaseChunk(
                        kb_file_id=file_id,
                        chunk_index=draft.chunk_index,
                        excerpt_locator=draft.excerpt_locator,
                        content=draft.content,
                        page_number=draft.page_number,
                        embedding=emb_vec,
                        embedding_model=emb_model,
                    )
                )

            if extracted_text:
                await self.gen_ai.index_document(
                    doc_id=str(file_id),
                    text=extracted_text,
                    metadata={
                        "filename": filename,
                        "content_type": content_type,
                    },
                )

            async with self.uow_builder() as uow:
                kb_file = await uow.knowledge_base_repository.get(file_id)
                if not kb_file:
                    logger.warning(
                        f"KnowledgeBaseFile {file_id} was deleted concurrently. Stopping."
                    )
                    return
                kb_chunk_repo = getattr(uow, "kb_chunk_repository", None)
                if kb_chunk_repo is not None:
                    await kb_chunk_repo.delete_by_file_id(file_id)
                    if chunk_models:
                        await kb_chunk_repo.create_many(chunk_models)
                kb_file.vector_status = "completed"
                kb_file.status = "completed"
                await uow.commit()

        except Exception as err:
            logger.exception(f"Error processing knowledge base file {file_id}: {err}")
            async with self.uow_builder() as uow:
                kb_file = await uow.knowledge_base_repository.get(file_id)
                if kb_file:
                    kb_file.status = "failed"
                    kb_file.indexing_status = "failed"
                    kb_file.vector_status = "failed"
                    await uow.commit()

        finally:
            # 6. Clean up GCS temp files
            if temp_gcs_path and local_wav_path and bucket_name:
                try:
                    blob = storage.client.bucket(bucket_name).blob(
                        temp_gcs_path
                    )
                    await asyncio.to_thread(blob.delete)
                except Exception:
                    pass

            # Clean up local filesystem
            for path in [local_path, local_wav_path]:
                if path and os.path.exists(path):
                    try:
                        os.remove(path)
                    except Exception:
                        pass
