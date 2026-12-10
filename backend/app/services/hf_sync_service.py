"""Optional persistence sync for SQLite DB and OAuth tokens using a private Hugging Face Dataset."""
import atexit
import hashlib
import logging
import shutil
import sqlite3
import tempfile
import threading
import time
from pathlib import Path
from typing import Dict, Optional

from app.config import settings

logger = logging.getLogger(__name__)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


class HFDatasetSyncService:
    def __init__(self):
        self._lock = threading.Lock()
        self._last_hashes: Dict[str, str] = {}
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._restored = False

    @property
    def configured(self) -> bool:
        return bool(settings.hf_persistence_repo and settings.hf_token)

    def _targets(self) -> Dict[str, Path]:
        return {
            "backup/movie_suggestion.db": settings.storage_path / "movie_suggestion.db",
            "backup/youtube_client_secret.json": settings.youtube_private_dir / "client_secret.json",
            "backup/youtube_token.json": settings.youtube_private_dir / "youtube_token.json",
            "backup/instagram_token.json": settings.instagram_private_dir / "token.json",
        }

    def restore_on_startup(self) -> Dict[str, str]:
        if not self.configured or self._restored:
            return {"status": "skipped"}
        self._restored = True
        try:
            from huggingface_hub import HfApi
            from huggingface_hub.utils import EntryNotFoundError, RepositoryNotFoundError
        except Exception as exc:
            logger.warning("huggingface_hub unavailable; skipping HF restore: %s", exc)
            return {"status": "unavailable"}

        api = HfApi(token=settings.hf_token)
        restored_files = []
        with tempfile.TemporaryDirectory(prefix="hf_restore_") as tmp_dir:
            for remote_path, local_path in self._targets().items():
                if local_path.is_file() and local_path.stat().st_size > 0:
                    self._last_hashes[remote_path] = _sha256(local_path)
                    continue
                try:
                    downloaded = Path(
                        api.hf_hub_download(
                            repo_id=settings.hf_persistence_repo,
                            filename=remote_path,
                            repo_type="dataset",
                            local_dir=tmp_dir,
                        )
                    )
                    if downloaded.is_file() and downloaded.stat().st_size > 0:
                        local_path.parent.mkdir(parents=True, exist_ok=True)
                        tmp_target = local_path.with_suffix(local_path.suffix + ".tmp")
                        shutil.copy2(downloaded, tmp_target)
                        tmp_target.replace(local_path)
                        self._last_hashes[remote_path] = _sha256(local_path)
                        restored_files.append(remote_path)
                except (EntryNotFoundError, RepositoryNotFoundError):
                    continue
                except Exception as exc:
                    logger.warning("Could not restore %s from HF Dataset: %s", remote_path, exc)

        if restored_files:
            logger.info("Restored from HF Dataset (%s): %s", settings.hf_persistence_repo, restored_files)
        return {"status": "ok", "restored": restored_files}

    def _snapshot_sqlite(self, db_path: Path, dest_path: Path) -> None:
        src = sqlite3.connect(str(db_path), timeout=20)
        dst = sqlite3.connect(str(dest_path))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()

    def sync_now(self) -> Dict[str, object]:
        if not self.configured:
            return {"synced": [], "reason": "not_configured"}
        try:
            from huggingface_hub import CommitOperationAdd, HfApi
        except Exception as exc:
            return {"synced": [], "reason": f"huggingface_hub_unavailable: {exc}"}

        with self._lock:
            operations = []
            pending_hashes: Dict[str, str] = {}
            with tempfile.TemporaryDirectory(prefix="hf_sync_") as tmp_dir:
                tmp_root = Path(tmp_dir)
                for remote_path, local_path in self._targets().items():
                    if not local_path.is_file() or local_path.stat().st_size == 0:
                        continue
                    staged = tmp_root / Path(remote_path).name
                    try:
                        if local_path.name == "movie_suggestion.db":
                            self._snapshot_sqlite(local_path, staged)
                        else:
                            shutil.copy2(local_path, staged)
                    except Exception as exc:
                        logger.warning("Failed staging %s for HF sync: %s", local_path, exc)
                        continue

                    digest = _sha256(staged)
                    if self._last_hashes.get(remote_path) == digest:
                        continue
                    pending_hashes[remote_path] = digest
                    operations.append(
                        CommitOperationAdd(path_in_repo=remote_path, path_or_fileobj=str(staged))
                    )

                if not operations:
                    return {"synced": [], "reason": "unchanged"}

                try:
                    api = HfApi(token=settings.hf_token)
                    api.create_commit(
                        repo_id=settings.hf_persistence_repo,
                        repo_type="dataset",
                        operations=operations,
                        commit_message=f"Sync {len(operations)} studio backup file(s)",
                    )
                    self._last_hashes.update(pending_hashes)
                    synced = list(pending_hashes.keys())
                    logger.info("Synced to HF Dataset (%s): %s", settings.hf_persistence_repo, synced)
                    return {"synced": synced}
                except Exception as exc:
                    logger.warning("HF Dataset sync failed: %s", exc)
                    return {"synced": [], "error": str(exc)}

    def start_worker(self):
        if not self.configured or self._thread is not None:
            return

        def loop():
            while not self._stop.wait(settings.hf_sync_interval):
                self.sync_now()

        self._thread = threading.Thread(target=loop, name="hf-dataset-sync", daemon=True)
        self._thread.start()
        atexit.register(self.sync_now)


hf_sync_service = HFDatasetSyncService()
