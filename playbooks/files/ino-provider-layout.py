"""Move the ino gate in place. Leave both paths usable by open and future clients."""
import argparse
import ctypes
import os
from pathlib import Path


def migrate(home, apply=False):
    old = home / "qwen4"
    new = home / "ino-llm-provider"
    if new.is_symlink() or (new.exists() and not new.is_dir()):
        raise SystemExit(f"Unexpected path at {new}")
    if old.is_symlink():
        if not new.is_dir() or not old.samefile(new):
            raise SystemExit(f"Unexpected compatibility link at {old}")
        return "ready"
    if not old.exists():
        return "ready"
    if new.exists():
        raise SystemExit("Both provider directories exist. Refusing to merge or overwrite.")
    if not all((old / name).is_file() for name in ("gate/qwen4_gate.py", "gate.env")):
        raise SystemExit(f"Unrecognized legacy directory: {old}")
    if not apply:
        return "migrate"

    # RENAME_EXCHANGE swaps directory entries in a single filesystem operation.
    # The relative link resolves from the old name after the swap. Even existing
    # processes using ~/qwen4 can continue opening the same files throughout.
    exchange = ctypes.CDLL(None, use_errno=True).renameat2
    at_fdcwd, rename_exchange = -100, 2
    before = old.stat()
    new.symlink_to(new.name, target_is_directory=True)
    if exchange(at_fdcwd, os.fsencode(old), at_fdcwd, os.fsencode(new), rename_exchange):
        err = ctypes.get_errno()
        if new.is_symlink() and os.readlink(new) == new.name:
            new.unlink()
        raise OSError(err, os.strerror(err))
    if not old.is_symlink() or not os.path.samestat(before, new.stat()) or not old.samefile(new):
        raise SystemExit("Provider path verification failed")
    return "migrated"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    print(migrate(Path.home(), parser.parse_args().apply))
