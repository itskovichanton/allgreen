"""Admin API uses the shared S3 client. Importing this module registers the bean."""

from src.allgreen.object_storage import ObjectStorage, ObjectStorageImpl

__all__ = ["ObjectStorage", "ObjectStorageImpl"]
