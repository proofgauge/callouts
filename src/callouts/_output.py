"""Keep the previous export readable until its replacement is ready."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


def check_destination(destination: Path, protect: Callable[[Path], None] | None = None) -> Path:
    # Follow directory links and missing/.. components, but never follow
    # a symlink at the output filename.
    target = destination.parent.resolve() / destination.name
    if protect is not None:
        protect(target)
    if target.is_symlink() or (target.exists() and not target.is_file()):
        raise ValueError(f"Choose a regular output file: {destination}")
    return target


@contextmanager
def staged_output(destination: Path, protect: Callable[[Path], None] | None = None) -> Iterator[Path]:
    """Preserve the extension for encoders and keep rename on one filesystem."""
    destination.parent.mkdir(exist_ok=True, parents=True)
    target = check_destination(destination, protect)
    with TemporaryDirectory(prefix=".callouts-", dir=target.parent) as directory:
        staged = Path(directory) / destination.name
        yield staged
        if not staged.is_file() or not staged.stat().st_size:
            raise RuntimeError(f"No data produced for {destination.name}")
        if check_destination(destination, protect) != target:
            raise ValueError("Output directory changed during export")
        if target.is_file():
            staged.chmod(target.stat().st_mode & 0o777)
        staged.replace(target)
