# Temporary Legacy Directory Audit

## Directory and contents

The `agrifm-legacy-*` directories were inspected read-only. `agrifm-legacy-test-d97_93j0/` is a temporary SQLite directory associated with legacy database/migration testing. It contains:

- `legacy.sqlite3` — 122,880 bytes.
- `legacy.sqlite3-journal` — 41,552 bytes.

The directories `agrifm-legacy-test-iiv9mjov/` and `agrifm-legacy-test-jy4ml60c/` are empty. Nothing was deleted, and none of these directories contains project source files. There is no evidence that source code was lost.

## Git and ignore status

The current worktree confirms only the two SQLite files under `agrifm-legacy-test-d97_93j0/` are untracked. The two empty directories have no Git entries. No matching ignore rule was found for the SQLite paths or `*.sqlite3` / `*.sqlite3-journal`. These files are not included in the Phase 3 commit or any reported dataset/model artifact.

No cleanup has been performed. The SQLite database and journal are retained intact.
