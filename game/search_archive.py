"""Read a Windows Phase 2 export without writing to the original training directory."""

from contextlib import contextmanager
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from zipfile import ZipFile

_LIMITS = {"policy.npz": 64 << 20, "best.npz": 64 << 20,
           "progress.jsonl": 2 << 30, "status.json": 2 << 20}


def source_archive(args):
    if args.archive is not None:
        return args.archive
    if args.pilot or args.run or args.checkpoint:
        return None
    if any((Path("runs/phase2")/f).exists() for f in ("policy.npz", "previous.npz")):
        return None
    archives = [f for f in (Path("TrainingMetrics.zip"), Path("training-metrics.zip")) if f.is_file()]
    if len(archives) > 1:
        raise ValueError("Two training exports found. Choose one explicitly with --archive.")
    return archives[0] if archives else None


@contextmanager
def read_export(path):
    """Only copy allowlisted files to fixed names. Never use a member as a destination."""
    with TemporaryDirectory(prefix="laneforge-") as temp:
        root = Path(temp)
        with ZipFile(path) as z:
            entries = {}
            for info in z.infolist():
                name = info.filename
                if name not in _LIMITS or name in entries or info.file_size > _LIMITS[name]:
                    raise ValueError("Expected unique Phase 2 files at the ZIP root within size limits")
                entries[name] = info
            if "policy.npz" not in entries:
                raise ValueError("Training archive requires policy.npz")
            for name, info in entries.items():
                with z.open(info) as src, (root/name).open("xb") as dst:
                    copyfileobj(src, dst, length=1024*1024)
                if name.endswith(".npz"):
                    with ZipFile(root/name) as checkpoint:
                        if sum(m.file_size for m in checkpoint.infolist()) > 128 << 20:
                            raise ValueError("Oversize model in training archive")
        yield root
