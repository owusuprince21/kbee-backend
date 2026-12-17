from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase


class FakeS3:
    """Tiny in-memory S3 client: just what fix_bucket_prefix uses."""

    def __init__(self, objects):
        self.objects = dict(objects)  # (bucket, key) -> body
        self.meta = mock.Mock()

    def get_paginator(self, _name):
        fake = self

        class P:
            def paginate(self, Bucket, Prefix):
                keys = sorted(k for (b, k) in fake.objects if b == Bucket and k.startswith(Prefix))
                yield {"Contents": [{"Key": k} for k in keys]}

        return P()

    def head_object(self, Bucket, Key):
        if (Bucket, Key) not in self.objects:
            raise Exception("404")

    def copy_object(self, Bucket, Key, CopySource, MetadataDirective):
        self.objects[(Bucket, Key)] = self.objects[(CopySource["Bucket"], CopySource["Key"])]

    def delete_object(self, Bucket, Key):
        del self.objects[(Bucket, Key)]


class FixBucketPrefixTests(SimpleTestCase):
    def _run(self, client, *args):
        public = mock.Mock(bucket_name="kbee-media")
        public.connection.meta.client = client
        private = mock.Mock(bucket_name="kbee-private")
        private.connection.meta.client = client
        fake_storages = {"default": public, "private": private}
        out = StringIO()
        with mock.patch("store.management.commands.fix_bucket_prefix.storages", fake_storages):
            call_command("fix_bucket_prefix", *args, stdout=out)
        return out.getvalue()

    def test_dry_run_changes_nothing_and_apply_moves_public_and_private(self):
        client = FakeS3({
            ("kbee-media", "kbee-media/media/categories/apple.png"): b"a",
            ("kbee-media", "kbee-private/private/receipts/r.pdf"): b"r",
            ("kbee-media", "media/products/ok.png"): b"ok",
        })
        before = dict(client.objects)
        out = self._run(client)
        self.assertIn("Would move 2 file(s)", out)
        self.assertEqual(client.objects, before)

        out = self._run(client, "--apply")
        self.assertIn("Moved 2 file(s)", out)
        self.assertEqual(client.objects, {
            ("kbee-media", "media/categories/apple.png"): b"a",
            ("kbee-private", "private/receipts/r.pdf"): b"r",
            ("kbee-media", "media/products/ok.png"): b"ok",
        })

    def test_existing_target_is_kept_unless_overwrite(self):
        client = FakeS3({
            ("kbee-media", "kbee-media/media/x.png"): b"new",
            ("kbee-media", "media/x.png"): b"old",
        })
        out = self._run(client, "--apply")
        self.assertIn("skip", out)
        self.assertEqual(client.objects[("kbee-media", "media/x.png")], b"old")
        self._run(client, "--apply", "--overwrite")
        self.assertEqual(client.objects, {("kbee-media", "media/x.png"): b"new"})
