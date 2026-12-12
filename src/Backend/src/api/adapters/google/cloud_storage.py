"""
Module with the implementation of cloud storage
"""

import asyncio
import datetime
import functools
import os
import re

from google.cloud import storage  # type: ignore[attr-defined]
from google.oauth2 import service_account

from api import errors, ports

_SAFE_MIMETYPE_RE = re.compile(
    r"^[a-z0-9][a-z0-9.+-]*/[a-z0-9][a-z0-9.+-]*$",
    re.ASCII,
)


def _is_safe_mimetype(value: str) -> bool:
    return bool(
        value
        and ".." not in value
        and "\\" not in value
        and _SAFE_MIMETYPE_RE.fullmatch(value)
    )


class CloudStorage(ports.Storage):
    """
    Implementation of google's cloud storage.
    """

    def __init__(self, project_id: str, storage_path: str, creds_path: str):
        credentials = None
        if creds_path:
            credentials = service_account.Credentials.from_service_account_file(
                creds_path
            )
        self.client = storage.Client(project=project_id, credentials=credentials)
        self.storage_path = storage_path
        self.audio_path = "/tmp"

    async def download(self, uri: str, file_name: str) -> str:
        """
        Download audio from GCS.
        """
        expected_bucket = self.storage_path.strip()
        expected_prefix = f"gs://{expected_bucket}/"
        if (
            not expected_bucket
            or "/" in expected_bucket
            or "\\" in expected_bucket
            or not uri.startswith(expected_prefix)
            or "\\" in uri
            or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in uri)
        ):
            raise errors.InvalidField("audio")

        object_path = uri[len(expected_prefix) :]
        if not object_path or any(
            seg in {"", ".", ".."} for seg in object_path.split("/")
        ):
            raise errors.InvalidField("audio")

        if (
            not file_name
            or "/" in file_name
            or "\\" in file_name
            or file_name in {".", ".."}
            or os.path.basename(file_name) != file_name
        ):
            raise errors.InvalidField("audio")

        base_dir = os.path.realpath(self.audio_path)
        audio_temp = os.path.realpath(os.path.join(base_dir, file_name))
        if not audio_temp.startswith(base_dir + os.sep):
            raise errors.InvalidField("audio")

        await asyncio.to_thread(
            functools.partial(
                self._download_sync, expected_bucket, object_path, audio_temp
            )
        )
        return audio_temp

    def _download_sync(
        self, bucket_name: str, object_path: str, audio_temp: str
    ) -> None:
        """
        Download object from the pinned GCS bucket without reparsing a URI string.
        """
        blob = self.client.bucket(bucket_name).blob(object_path)
        with open(audio_temp, "wb") as file:
            blob.download_to_file(file)

    async def upload_by_text(
        self, path: str, text: bytes, content_type: str | None = None
    ) -> str:
        """
        Upload audio to GCS by text.
        """
        blob = self.client.bucket(self.storage_path).blob(path)
        if content_type:
            blob.content_type = content_type
        await asyncio.to_thread(
            functools.partial(blob.upload_from_string, text, content_type=content_type)
        )
        return str(blob.id.rsplit("/", 1)[0])

    async def upload_by_file(self, path: str, audio_path: str) -> str:
        """
        Upload audio to GCS by file.
        """
        blob = self.client.bucket(self.storage_path).blob(path)
        await asyncio.to_thread(
            functools.partial(blob.upload_from_filename, audio_path)
        )
        blob_id: str = blob.id
        end_path: str = blob_id.rsplit("/", 1)[0]
        os.remove(audio_path)
        return end_path

    async def generate_signed_url(
        self,
        path: str,
        mimetype: str,
        method: str = "PUT",
        response_disposition: str | None = None,
        response_type: str | None = None,
    ) -> str:
        if (
            not path
            or path.startswith("/")
            or path.endswith("/")
            or "\\" in path
            or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in path)
            or any(seg in {"", ".", ".."} for seg in path.split("/"))
        ):
            raise errors.InvalidField("path")

        if method != "GET":
            if not _is_safe_mimetype(mimetype):
                raise errors.InvalidField("mimetype")
        elif mimetype and not _is_safe_mimetype(mimetype):
            raise errors.InvalidField("mimetype")

        if response_disposition is not None and any(
            ord(ch) < 0x20 or ord(ch) == 0x7F for ch in response_disposition
        ):
            raise errors.InvalidField("response_disposition")

        if response_type is not None and not _is_safe_mimetype(response_type):
            raise errors.InvalidField("response_type")

        blob = self.client.bucket(self.storage_path).blob(path)
        kwargs: dict[str, object] = {
            "method": method,
            "expiration": datetime.timedelta(hours=1),
            "version": "v4",
            "content_type": mimetype if method != "GET" else None,
        }
        if method == "GET":
            if response_disposition is not None:
                kwargs["response_disposition"] = response_disposition
            if response_type is not None:
                kwargs["response_type"] = response_type
        response: str = await asyncio.to_thread(
            functools.partial(blob.generate_signed_url, **kwargs)
        )
        return response

    async def get_blob_content_type(self, path: str) -> str | None:
        blob = await asyncio.to_thread(
            self.client.bucket(self.storage_path).get_blob, path
        )
        if blob is None:
            return None
        content_type: str | None = blob.content_type
        return content_type

    async def get_blob_size(self, path: str) -> int | None:
        blob = await asyncio.to_thread(
            self.client.bucket(self.storage_path).get_blob, path
        )
        if blob is None:
            return None
        size: int | None = blob.size
        return size

    async def delete_blob(self, path: str) -> None:
        def _delete() -> None:
            blob = self.client.bucket(self.storage_path).blob(path)
            blob.delete()

        await asyncio.to_thread(_delete)

    async def read_blob_prefix(self, path: str, max_bytes: int = 8192) -> bytes:
        safe_end = max(0, int(max_bytes) - 1)

        def _read_range() -> bytes:
            blob = self.client.bucket(self.storage_path).blob(path)
            data: bytes = blob.download_as_bytes(start=0, end=safe_end)
            return data

        return await asyncio.to_thread(_read_range)
