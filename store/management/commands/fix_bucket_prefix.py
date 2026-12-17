"""
Move files that were uploaded under a wrong bucket-name prefix back to where Django expects them.

Background: when AWS_S3_ENDPOINT_URL ended in "/<bucket>" (the way Cloudflare displays the R2
S3 API URL), every upload was sent to the bucket named in that path, with the real bucket name
prefixed to the key:

  public files   ->  <public bucket>/<public bucket>/media/...   (should be  media/...)
  private files  ->  <public bucket>/<private bucket>/private/... (should be  <private bucket>: private/...)

settings.py now ignores any path on the endpoint. This command moves the files already stored
the wrong way. It is a dry run unless you pass --apply.

  python manage.py fix_bucket_prefix            # show what would move
  python manage.py fix_bucket_prefix --apply    # copy to the right place, then delete the old copy
"""
from django.core.files.storage import storages
from django.core.management.base import BaseCommand, CommandError


def _s3(storage):
    bucket = getattr(storage, "bucket_name", None)
    if not bucket or not hasattr(storage, "connection"):
        return None, None
    return storage.connection.meta.client, bucket


class Command(BaseCommand):
    help = "Move R2/S3 objects stored under a '<bucket-name>/' prefix to their correct keys (dry run by default)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Actually copy and delete. Without it, only lists.")
        parser.add_argument("--overwrite", action="store_true", help="Replace a file that already exists at the target key.")

    def handle(self, *args, apply=False, overwrite=False, **opts):
        client, public_bucket = _s3(storages["default"])
        if not client:
            raise CommandError("MEDIA_STORAGE is not s3; nothing to fix.")
        _, private_bucket = _s3(storages["private"])

        # prefix inside the public bucket -> (target bucket, label)
        moves = {f"{public_bucket}/": (public_bucket, "public")}
        if private_bucket and private_bucket != public_bucket:
            moves[f"{private_bucket}/"] = (private_bucket, "private")

        def exists(bucket, key):
            try:
                client.head_object(Bucket=bucket, Key=key)
                return True
            except Exception:
                return False

        moved = skipped = 0
        for prefix, (target_bucket, label) in moves.items():
            paginator = client.get_paginator("list_objects_v2")
            for page in paginator.paginate(Bucket=public_bucket, Prefix=prefix):
                for obj in page.get("Contents", []):
                    src = obj["Key"]
                    dst = src[len(prefix):]
                    if not dst:
                        continue
                    where = f"{target_bucket}:{dst}"
                    if exists(target_bucket, dst) and not overwrite:
                        self.stdout.write(f"skip   {public_bucket}:{src}  ({where} already exists; use --overwrite)")
                        skipped += 1
                        continue
                    self.stdout.write(f"{'move' if apply else 'would'} {public_bucket}:{src}  ->  {where}  [{label}]")
                    if apply:
                        client.copy_object(
                            Bucket=target_bucket,
                            Key=dst,
                            CopySource={"Bucket": public_bucket, "Key": src},
                            MetadataDirective="COPY",
                        )
                        client.delete_object(Bucket=public_bucket, Key=src)
                    moved += 1

        verb = "Moved" if apply else "Would move"
        self.stdout.write(self.style.SUCCESS(f"{verb} {moved} file(s); skipped {skipped}."))
        if not apply and moved:
            self.stdout.write("Run again with --apply to do it.")
