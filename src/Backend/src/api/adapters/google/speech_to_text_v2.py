"""
Module with the implementation of speech to text
"""

import contextlib
import datetime
import logging
import os
import re
import threading
import typing
import uuid

import ffmpeg
import google.cloud.speech_v2 as speech
from google.api_core import client_options
from google.cloud.speech_v2.types import cloud_speech
from google.oauth2 import service_account

from api import ports
from api.domain.pedagogical_rubrics import SupportedLanguage
from api.helpers import util

TOTAL_TIME = datetime.timedelta(seconds=61)
_VALID_STT_REGION_RE = re.compile(r"^[a-z][a-z0-9-]{0,61}[a-z0-9]$")
_VALID_STT_PROJECT_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}$")
_VALID_STT_MODEL_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_ALLOWED_STT_LANGUAGES: frozenset[str] = frozenset(
    lang.value for lang in SupportedLanguage
)
_MAX_STT_RERUNS = 5


def _validate_stt_language(language: str) -> str:
    normalized = (language or "").strip()
    if normalized not in _ALLOWED_STT_LANGUAGES:
        raise ValueError(f"Unsupported Speech-to-Text language: {language!r}")
    return normalized


logger = logging.getLogger(__name__)


# pylint: disable=too-many-instance-attributes
class SpeechToTextV2(ports.SpeechToText):
    """
    Implementation of google's speech to text.
    """

    _RECOGNIZER_CACHE: typing.ClassVar[dict[tuple[str, str, str, str], str]] = {}
    _CACHE_LOCK: typing.ClassVar[threading.Lock] = threading.Lock()

    def __init__(
        self,
        project_id: str,
        creds_path: str,
        storage: ports.Storage,
        language: str = "pt-BR",
    ):
        self.credentials = None
        if creds_path:
            self.credentials = service_account.Credentials.from_service_account_file(
                creds_path
            )
        normalized_project = (project_id or "").strip()
        if not normalized_project or not _VALID_STT_PROJECT_RE.fullmatch(
            normalized_project
        ):
            raise ValueError(f"Invalid Speech-to-Text project_id: {project_id!r}")
        normalized_language = _validate_stt_language(language)
        # latest_long / latest_short recognizers live in locations/global, so the
        # async client must target the default global endpoint (speech.googleapis.com).
        self.region = "global"
        self.client = speech.SpeechAsyncClient(credentials=self.credentials)
        self.storage: ports.Storage = storage
        self.language = normalized_language
        self.project_id = normalized_project
        self.audio_tmp = "/tmp"
        self.recognizer_name = {
            "latest_long": self._get_recognizer(
                self.credentials, normalized_language, model_type="latest_long"
            ),
            "latest_short": self._get_recognizer(
                self.credentials, normalized_language, model_type="latest_short"
            ),
        }

    def _get_recognizer(
        self,
        credentials: service_account.Credentials | None,
        language: str,
        model_type: str = "latest_long",
    ) -> str:
        cache_key = (self.project_id, self.region, language, model_type)
        if cached := self._RECOGNIZER_CACHE.get(cache_key):
            return cached

        with self._CACHE_LOCK:
            if cached := self._RECOGNIZER_CACHE.get(cache_key):
                return cached

            sync_client = speech.SpeechClient(credentials=credentials)
            list_request = speech.ListRecognizersRequest(
                parent=f"projects/{self.project_id}/locations/{self.region}"
            )
            recognizers = sync_client.list_recognizers(request=list_request)
            found_name: str | None = None
            recognizer: speech.Recognizer
            for recognizer in recognizers:
                lang_codes = getattr(recognizer, "language_codes", None) or ()
                if recognizer.model in {"latest_long", "latest_short"}:
                    for rec_lang in lang_codes:
                        self._RECOGNIZER_CACHE[
                            (self.project_id, self.region, rec_lang, recognizer.model)
                        ] = recognizer.name
                if (
                    recognizer.model == model_type
                    and language in lang_codes
                    and found_name is None
                ):
                    found_name = recognizer.name
            if found_name is not None:
                return found_name

            features = cloud_speech.RecognitionFeatures(
                enable_word_confidence=True,
                enable_word_time_offsets=True,
                max_alternatives=0,
            )
            created_name = self._create_recognizer(
                sync_client, self.region, model_type, language, features
            )
            self._RECOGNIZER_CACHE[cache_key] = created_name
            return created_name

    def _create_recognizer(
        self,
        sync_client: speech.SpeechClient,
        region: str,
        model_type: str,
        language: str,
        features: cloud_speech.RecognitionFeatures,
    ) -> str:
        recognizer_data = speech.Recognizer(
            display_name="LIA Recognizer",
            model=model_type,
            language_codes=[language],
            default_recognition_config=cloud_speech.RecognitionConfig(
                features=features,
            ),
        )

        create_request = speech.CreateRecognizerRequest(
            parent=f"projects/{self.project_id}/locations/{region}",
            recognizer=recognizer_data,
            recognizer_id=f"a{uuid.uuid4()}",
        )
        operation = sync_client.create_recognizer(request=create_request)
        recognizer: speech.Recognizer = operation.result()  # type: ignore[no-untyped-call]
        return recognizer.name

    # pylint: disable=too-many-arguments,too-many-locals,too-complex,too-many-nested-blocks
    async def process(
        self,
        phrases_id: str,
        path: str,
        desired: str,
        words: list[str],
        duration: int,
        depth: int = 0,
        sample_rate: int | None = None,
        channels: int | None = None,
        model_type: str = "latest_long",
    ) -> str:
        """
        Run speech to text.
        """
        client = self.client
        recognizer = self.recognizer_name[model_type]
        total_time = datetime.timedelta(seconds=duration)
        config_boosted = cloud_speech.RecognitionConfig(
            explicit_decoding_config=cloud_speech.ExplicitDecodingConfig(
                encoding=cloud_speech.ExplicitDecodingConfig.AudioEncoding.LINEAR16,
                sample_rate_hertz=sample_rate if sample_rate else 48000,
                audio_channel_count=channels if channels else 1,
            ),
        )
        request = cloud_speech.BatchRecognizeRequest(
            recognizer=recognizer,
            config=config_boosted,
            files=[cloud_speech.BatchRecognizeFileMetadata(uri=path)],
            recognition_output_config=cloud_speech.RecognitionOutputConfig(
                inline_response_config=cloud_speech.InlineOutputConfig()
            ),
        )
        operation = await client.batch_recognize(request=request)
        response: cloud_speech.BatchRecognizeResponse = (
            await operation.result()  # type: ignore[no-untyped-call]
        )
        try:
            transcript_arr: list[str] = []
            last_time = datetime.timedelta(seconds=0)
            i = 1
            if file_result := response.results.get(path):
                transcript_stt = file_result.transcript
                for result in transcript_stt.results:
                    if result.alternatives and (alternative := result.alternatives[0]):
                        for word_obj in alternative.words:
                            start_time = word_obj.start_offset
                            last_time = word_obj.end_offset
                            if (
                                depth < 2
                                and (last_time - start_time).total_seconds() >= 5.0
                            ):
                                new_transcript = await self._rerun_audio(
                                    path=path,
                                    desired=desired,
                                    start_time=start_time,
                                    last_time=last_time,
                                    phrases=phrases_id,
                                    words=words,
                                    duration=duration,
                                    i=i,
                                    depth=depth + 1,
                                    sample_rate=sample_rate,
                                    channels=channels,
                                )
                                transcript_arr.extend(new_transcript.split(" "))
                                i += 1
                            else:
                                word_data = word_obj.word
                                transcript_arr.extend(
                                    util.convert_number_to_written_text(
                                        word_data, self.language
                                    )
                                    if word_data.isdecimal()
                                    else [word_data]
                                )
                    if depth < 2 and (total_time - last_time).total_seconds() >= 5.0:
                        new_transcript = await self._rerun_audio(
                            path,
                            desired,
                            start_time=last_time,
                            last_time=total_time,
                            phrases=phrases_id,
                            words=words,
                            duration=duration,
                            i=i,
                            depth=depth + 1,
                            sample_rate=sample_rate,
                            channels=channels,
                        )
                        transcript_arr.extend(new_transcript.split(" "))
            result_transc = " ".join(transcript_arr)
        except IndexError:
            return ""
        return result_transc

    async def create_phrase_set(self, phrases: list[dict[str, typing.Any]]) -> str:
        """
        Method to build phrase set that will be used as context.
        """
        return ""

    async def delete_phrase_set(self, phrase_set_id: str) -> None:
        return

    async def transcribe_media(
        self,
        *,
        path: str,
        sample_rate: int = 16000,
        channels: int = 1,
        timeout_seconds: float = 240.0,
    ) -> str:
        """Transcribe instructional audio/video cleanly without reading-fluency postprocessing."""
        recognizer = self.recognizer_name["latest_long"]
        config = cloud_speech.RecognitionConfig(
            explicit_decoding_config=cloud_speech.ExplicitDecodingConfig(
                encoding=cloud_speech.ExplicitDecodingConfig.AudioEncoding.LINEAR16,
                sample_rate_hertz=sample_rate,
                audio_channel_count=channels,
            ),
        )
        request = cloud_speech.BatchRecognizeRequest(
            recognizer=recognizer,
            config=config,
            files=[cloud_speech.BatchRecognizeFileMetadata(uri=path)],
            recognition_output_config=cloud_speech.RecognitionOutputConfig(
                inline_response_config=cloud_speech.InlineOutputConfig()
            ),
        )
        operation = await self.client.batch_recognize(request=request)
        response: cloud_speech.BatchRecognizeResponse = await operation.result(  # type: ignore[no-untyped-call]
            timeout=timeout_seconds
        )
        file_result = response.results.get(path)
        if file_result is None:
            raise RuntimeError("Speech-to-Text v2 returned no transcript for file.")
        if getattr(file_result, "error", None) and getattr(
            file_result.error, "code", 0
        ):
            raise RuntimeError(
                f"Speech-to-Text v2 batch error code {file_result.error.code}."
            )
        segments: list[str] = []
        transcript_stt = file_result.transcript
        for result in transcript_stt.results:
            if result.alternatives and result.alternatives[0].transcript:
                segments.append(result.alternatives[0].transcript.strip())
        return " ".join(seg for seg in segments if seg)

    # pylint: disable=too-many-arguments
    async def _rerun_audio(
        self,
        path: str,
        desired: str,
        start_time: datetime.timedelta,
        last_time: datetime.timedelta,
        phrases: str,
        words: list[str],
        duration: int,
        i: int,
        depth: int,
        sample_rate: int | None = None,
        channels: int | None = None,
    ) -> str:
        """
        Method to rerun portion of audio.
        """
        temp_path = await self.storage.download(path, desired)
        temp_path = await self._cut_audio(
            temp_path, desired, start_time.total_seconds(), last_time.total_seconds()
        )
        desired_name = f"{desired.replace('.wav', '')}-{i}.wav"

        new_uri = await self.storage.upload_by_file(f"cutted/{desired_name}", temp_path)
        process_result = await self.process(
            phrases_id=phrases,
            path=f"gs://{new_uri}",
            desired=desired,
            words=words,
            duration=duration,
            depth=depth,
            sample_rate=sample_rate,
            channels=channels,
            model_type="latest_short",
        )
        return process_result

    async def _cut_audio(
        self, audio_path: str, file_name: str, start_time: float, end_time: float
    ) -> str:
        """
        Cut portion of the audio.
        """
        audio_cutted = f"/{self.audio_tmp}/cutted_{file_name}"
        ffmpeg.input(audio_path).output(
            audio_cutted, **{"ss": start_time, "to": end_time}
        ).run(overwrite_output=True, quiet=True)
        os.remove(audio_path)
        return audio_cutted


class SpeechToTextV2Chirp(ports.SpeechToText):
    """
    Implementation of google's speech to text.
    """

    _RECOGNIZER_CACHE: typing.ClassVar[dict[tuple[str, str, str, str], str]] = {}
    _CACHE_LOCK: typing.ClassVar[threading.Lock] = threading.Lock()

    def __init__(
        self,
        project_id: str,
        creds_path: str,
        storage: ports.Storage,
        language: str = "pt-BR",
        region: str = "us",
        model_type: str = "chirp_3",
    ):
        self.credentials = None
        if creds_path:
            self.credentials = service_account.Credentials.from_service_account_file(
                creds_path
            )
        normalized_project = (project_id or "").strip()
        if not normalized_project or not _VALID_STT_PROJECT_RE.fullmatch(
            normalized_project
        ):
            raise ValueError(f"Invalid Speech-to-Text project_id: {project_id!r}")
        normalized_region = (region or "").strip().lower()
        if not normalized_region or not _VALID_STT_REGION_RE.fullmatch(
            normalized_region
        ):
            raise ValueError(f"Invalid Speech-to-Text region: {region!r}")
        normalized_model = (model_type or "").strip() or "chirp_3"
        if not _VALID_STT_MODEL_RE.fullmatch(normalized_model):
            raise ValueError(f"Invalid Speech-to-Text model_type: {model_type!r}")
        self.region = normalized_region
        self.model_type = normalized_model
        self.options: client_options.ClientOptions | None
        if self.region == "global":
            self.options = None
            self.client = speech.SpeechAsyncClient(credentials=self.credentials)
        else:
            self.options = client_options.ClientOptions(
                api_endpoint=f"{self.region}-speech.googleapis.com"
            )
            self.client = speech.SpeechAsyncClient(
                credentials=self.credentials, client_options=self.options
            )
        normalized_language = _validate_stt_language(language)
        self.storage: ports.Storage = storage
        self.language = normalized_language
        self.project_id = normalized_project
        self.audio_tmp = "/tmp"
        self.recognizer_name = self._get_recognizer(
            self.credentials, normalized_language
        )

    def _get_recognizer(
        self, credentials: service_account.Credentials | None, language: str
    ) -> str:
        cache_key = (self.project_id, self.region, language, self.model_type)
        if cached := self._RECOGNIZER_CACHE.get(cache_key):
            return cached

        with self._CACHE_LOCK:
            if cached := self._RECOGNIZER_CACHE.get(cache_key):
                return cached

            if self.options is None:
                sync_client = speech.SpeechClient(credentials=credentials)
            else:
                sync_client = speech.SpeechClient(
                    credentials=credentials, client_options=self.options
                )
            list_request = speech.ListRecognizersRequest(
                parent=f"projects/{self.project_id}/locations/{self.region}"
            )
            recognizers = sync_client.list_recognizers(request=list_request)
            recognizer: speech.Recognizer
            for recognizer in recognizers:
                lang_codes = getattr(recognizer, "language_codes", None) or ()
                if recognizer.model == self.model_type and language in lang_codes:
                    self._RECOGNIZER_CACHE[cache_key] = recognizer.name
                    return recognizer.name

            features = cloud_speech.RecognitionFeatures(
                enable_word_time_offsets=True,
                max_alternatives=0,
            )
            created_name = self._create_recognizer(
                sync_client, self.region, self.model_type, language, features
            )
            self._RECOGNIZER_CACHE[cache_key] = created_name
            return created_name

    def _create_recognizer(
        self,
        sync_client: speech.SpeechClient,
        region: str,
        model_type: str,
        language: str,
        features: cloud_speech.RecognitionFeatures,
    ) -> str:
        recognizer_data = speech.Recognizer(
            display_name="LIA Recognizer",
            model=model_type,
            language_codes=[language],
            default_recognition_config=cloud_speech.RecognitionConfig(
                features=features,
            ),
        )

        create_request = speech.CreateRecognizerRequest(
            parent=f"projects/{self.project_id}/locations/{region}",
            recognizer=recognizer_data,
            recognizer_id=f"a{uuid.uuid4()}",
        )
        operation = sync_client.create_recognizer(request=create_request)
        recognizer: speech.Recognizer = operation.result(timeout=60)  # type: ignore[no-untyped-call]
        return recognizer.name

    async def process(
        self,
        phrases_id: str,
        path: str,
        desired: str,
        words: list[str],
        duration: int,
        depth: int = 0,
        sample_rate: int | None = None,
        channels: int | None = None,
        model_type: str = "chirp_3",
    ) -> str:
        """
        Run speech to text.
        """
        client = self.client
        recognizer = self.recognizer_name
        total_time = datetime.timedelta(seconds=duration)
        config_boosted = cloud_speech.RecognitionConfig(
            explicit_decoding_config=cloud_speech.ExplicitDecodingConfig(
                encoding=cloud_speech.ExplicitDecodingConfig.AudioEncoding.LINEAR16,
                sample_rate_hertz=sample_rate if sample_rate else 48000,
                audio_channel_count=channels if channels else 1,
            ),
        )
        request = cloud_speech.BatchRecognizeRequest(
            recognizer=recognizer,
            config=config_boosted,
            files=[cloud_speech.BatchRecognizeFileMetadata(uri=path)],
            recognition_output_config=cloud_speech.RecognitionOutputConfig(
                inline_response_config=cloud_speech.InlineOutputConfig()
            ),
        )
        operation = await client.batch_recognize(request=request)
        response: cloud_speech.BatchRecognizeResponse = (
            await operation.result(timeout=300)  # type: ignore[no-untyped-call]
        )
        try:
            transcript_arr: list[str] = []
            last_time = datetime.timedelta(seconds=0)
            i = 1
            if file_result := response.results.get(path):
                file_error = getattr(file_result, "error", None)
                if file_error and getattr(file_error, "code", 0):
                    raise RuntimeError(
                        f"STT batch_recognize failed with code {file_error.code}."
                    )
                transcript_stt = file_result.transcript
                for result in transcript_stt.results:
                    if result.alternatives and (alternative := result.alternatives[0]):
                        for word_obj in alternative.words:
                            start_time = word_obj.start_offset
                            last_time = word_obj.end_offset
                            if (
                                depth < 2
                                and i <= _MAX_STT_RERUNS
                                and (last_time - start_time).total_seconds() >= 5.0
                            ):
                                new_transcript = await self._rerun_audio(
                                    path=path,
                                    desired=desired,
                                    start_time=start_time,
                                    last_time=last_time,
                                    phrases=phrases_id,
                                    words=words,
                                    duration=duration,
                                    i=i,
                                    depth=depth + 1,
                                    sample_rate=sample_rate,
                                    channels=channels,
                                )
                                transcript_arr.extend(new_transcript.split(" "))
                                i += 1
                            else:
                                word_data = word_obj.word
                                transcript_arr.extend(
                                    util.convert_number_to_written_text(
                                        word_data, self.language
                                    )
                                    if word_data.isdecimal()
                                    else [word_data]
                                )
                if (
                    transcript_stt.results
                    and depth < 2
                    and i <= _MAX_STT_RERUNS
                    and (total_time - last_time).total_seconds() >= 5.0
                ):
                    new_transcript = await self._rerun_audio(
                        path,
                        desired,
                        start_time=last_time,
                        last_time=total_time,
                        phrases=phrases_id,
                        words=words,
                        duration=duration,
                        i=i,
                        depth=depth + 1,
                        sample_rate=sample_rate,
                        channels=channels,
                    )
                    transcript_arr.extend(new_transcript.split(" "))
            result_transc = " ".join(transcript_arr)
        except IndexError:
            return ""
        return result_transc

    async def create_phrase_set(self, phrases: list[dict[str, typing.Any]]) -> str:
        """
        Method to build phrase set that will be used as context.
        """
        return ""

    async def delete_phrase_set(self, phrase_set_id: str) -> None:
        return

    # pylint: disable=too-many-arguments
    async def _rerun_audio(
        self,
        path: str,
        desired: str,
        start_time: datetime.timedelta,
        last_time: datetime.timedelta,
        phrases: str,
        words: list[str],
        duration: int,
        i: int,
        depth: int,
        sample_rate: int | None = None,
        channels: int | None = None,
    ) -> str:
        """
        Method to rerun portion of audio.
        """
        temp_path = await self.storage.download(path, desired)
        temp_path = await self._cut_audio(
            temp_path, desired, start_time.total_seconds(), last_time.total_seconds()
        )
        desired_name = f"{desired.replace('.wav', '')}-{i}.wav"
        try:
            new_uri = await self.storage.upload_by_file(
                f"cutted/{desired_name}", temp_path
            )
        finally:
            with contextlib.suppress(OSError):
                os.remove(temp_path)
        segment_duration = max(1, int((last_time - start_time).total_seconds()))
        process_result = await self.process(
            phrases_id=phrases,
            path=f"gs://{new_uri}",
            desired=desired,
            words=words,
            duration=segment_duration,
            depth=depth,
            sample_rate=sample_rate,
            channels=channels,
            model_type=self.model_type,
        )
        return process_result

    async def _cut_audio(
        self, audio_path: str, file_name: str, start_time: float, end_time: float
    ) -> str:
        """
        Cut portion of the audio.
        """
        audio_cutted = f"/{self.audio_tmp}/cutted_{file_name}"
        ffmpeg.input(audio_path).output(
            audio_cutted, **{"ss": start_time, "to": end_time}
        ).run(overwrite_output=True, quiet=True)
        os.remove(audio_path)
        return audio_cutted

    async def transcribe_media(
        self,
        *,
        path: str,
        sample_rate: int = 16000,
        channels: int = 1,
        timeout_seconds: float = 240.0,
    ) -> str:
        raise NotImplementedError(
            "Reference material media transcription uses SpeechToTextV2 latest_long."
        )
