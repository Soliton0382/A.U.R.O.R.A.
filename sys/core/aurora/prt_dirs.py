"""The printers' shared folders: rwx for the owner and the «aurora» group whatever the umask (CI: 022 made them
0o750 and two tests failed on the v0.3.98 install). Never setgid (C1024: the service's RestrictSUIDSGID refuses it;
the bit is inherited from usr/<user>): a chmod that the sandbox refuses leaves the folder as mkdir made it."""
from __future__ import annotations

import os
from pathlib import Path

MODE = 0o770


def shared(d: Path, parents: bool = False) -> Path:
    d.mkdir(parents=parents, exist_ok=True, mode=MODE)
    m = d.stat().st_mode & 0o7777
    if m & MODE != MODE:
        try:
            os.chmod(d, m | MODE)               # keeps an inherited setgid bit: only the missing rwx are added
        except OSError:                         # not ours, or refused by the sandbox
            pass
    return d
