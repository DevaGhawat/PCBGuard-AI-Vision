# PCBGuard — Codex-ready starter repository

**Status:** Starter only, NOT a finished annotation platform. Only original DeepPCB audit/preparation scripts and three synthetic tests are present. No dataset has been downloaded by this starter, no detector has been trained, and the final app/Docker configuration must still be implemented.

## Start here

1. Read `AGENTS.md` (agent rules), `TASKS.md` (implementation stages), and `docs/COURSE_REQUIREMENTS.md`.
2. Read `docs/PCBGuard_Complete_Implementation_Blueprint.md` (full design, **not** proof of implementation).
3. Paste `docs/FIRST_CODEX_PROMPT.md` into Codex.
4. Review actual changes, run tests, commit each verified milestone.

## Existing starter scripts

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v

# separately obtain source from https://github.com/tangsanli5201/DeepPCB
python scripts/audit_dataset.py --root DeepPCB --output reports/data_audit
python scripts/prepare_deeppcb.py --root DeepPCB --output data/processed/deeppcb --seed 42 --validation 150
```

The source license restricts DeepPCB images to research use. Keep images out of a public repository and verify what sharing is allowed for the required export. Never upload secrets or unrestricted real study logs.

## Planned stack

React + TypeScript + Konva / FastAPI + SQLite / YOLO11n fine-tuned for six DeepPCB categories / OpenCV reference differencing / COCO ZIP export / reproducible evaluation / CPU-default Docker Compose.

## Codex CLI

From this folder after installing Codex CLI:

```bash
codex
```

Tell Codex to read `docs/FIRST_CODEX_PROMPT.md` and execute only Task 1. Codex can also use this folder through the desktop app or GitHub-connected Codex Cloud environment.
