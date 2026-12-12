"""
Module containing storage abstract.
"""

import abc


class Storage(abc.ABC):
    """
    Storage abstract
    """

    @abc.abstractmethod
    async def upload_by_file(self, path: str, audio_path: str) -> str:
        """
        Method that uploads a file by name.
        """

    @abc.abstractmethod
    async def upload_by_text(
        self, path: str, text: bytes, content_type: str | None = None
    ) -> str:
        """
        Method that uploads a file by bytes.
        """

    @abc.abstractmethod
    async def download(self, uri: str, file_name: str) -> str:
        """
        Method that downloads a file.
        """

    @abc.abstractmethod
    async def generate_signed_url(
        self,
        path: str,
        mimetype: str,
        method: str = "PUT",
        response_disposition: str | None = None,
        response_type: str | None = None,
    ) -> str:
        """
        Method to generate a signed url
        """

    @abc.abstractmethod
    async def get_blob_content_type(self, path: str) -> str | None:
        """
        Method to get blob metadata.
        """

    @abc.abstractmethod
    async def get_blob_size(self, path: str) -> int | None:
        """
        Method to get blob size.
        """

    @abc.abstractmethod
    async def delete_blob(self, path: str) -> None:
        """
        Method to delete an object from the bucket.
        """

    @abc.abstractmethod
    async def read_blob_prefix(self, path: str, max_bytes: int = 8192) -> bytes:
        """
        Method to read the first `max_bytes` of a blob without downloading the whole file.
        """


class StorageFactory(abc.ABC):
    """
    Factory port to construct Storage adapters with dynamic paths/buckets.
    """

    @abc.abstractmethod
    def __call__(self, bucket_name: str) -> Storage:
        """
        Create a Storage port instance for the specified bucket.
        """

