"""Storage helpers for model fields.

Public media (product/category images) uses the "default" storage.
Order receipts use the "private" storage (signed, expiring URLs on S3).
A callable keeps migrations independent of the configured backend.
"""
from django.core.files.storage import storages


def private_storage():
    return storages["private"]
