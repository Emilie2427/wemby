"""Stockage des fichiers : disque local (développement) ou S3/MinIO (Docker)."""
import shutil
from pathlib import Path

from .settings import settings

CHUNK = 1024 * 1024


class LocalStorage:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _p(self, key):
        p = (self.root / key).resolve()
        if self.root.resolve() not in p.parents:
            raise ValueError("Clé invalide")
        return p

    def put_file(self, key, src_path, content_type=None):
        p = self._p(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src_path, p)

    def put_bytes(self, key, data: bytes, content_type=None):
        p = self._p(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def get_bytes(self, key) -> bytes:
        return self._p(key).read_bytes()

    def download(self, key, dest):
        shutil.copyfile(self._p(key), dest)

    def size(self, key) -> int:
        return self._p(key).stat().st_size

    def iter_range(self, key, start, end):
        with open(self._p(key), "rb") as f:
            f.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                chunk = f.read(min(CHUNK, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk

    def delete(self, key):
        p = self._p(key)
        if p.exists():
            p.unlink()

    def ping(self):
        return self.root.exists()


class S3Storage:
    def __init__(self):
        import boto3
        from botocore.config import Config
        self.bucket = settings.s3_bucket
        self.s3 = boto3.client("s3", endpoint_url=settings.s3_endpoint, aws_access_key_id=settings.s3_access_key,
                               aws_secret_access_key=settings.s3_secret_key, region_name="us-east-1",
                               config=Config(signature_version="s3v4", s3={"addressing_style": "path"}))
        try:
            self.s3.head_bucket(Bucket=self.bucket)
        except Exception:
            self.s3.create_bucket(Bucket=self.bucket)

    def put_file(self, key, src_path, content_type=None):
        extra = {"ContentType": content_type} if content_type else {}
        self.s3.upload_file(str(src_path), self.bucket, key, ExtraArgs=extra)

    def put_bytes(self, key, data, content_type=None):
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=data, **({"ContentType": content_type} if content_type else {}))

    def get_bytes(self, key):
        return self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def download(self, key, dest):
        self.s3.download_file(self.bucket, key, str(dest))

    def size(self, key):
        return self.s3.head_object(Bucket=self.bucket, Key=key)["ContentLength"]

    def iter_range(self, key, start, end):
        body = self.s3.get_object(Bucket=self.bucket, Key=key, Range=f"bytes={start}-{end}")["Body"]
        yield from body.iter_chunks(CHUNK)

    def delete(self, key):
        self.s3.delete_object(Bucket=self.bucket, Key=key)

    def ping(self):
        self.s3.head_bucket(Bucket=self.bucket)
        return True


_storage = None


def get_storage():
    global _storage
    if _storage is None:
        _storage = S3Storage() if settings.storage_backend == "s3" else LocalStorage(settings.storage_dir)
    return _storage
