"""Write a source-only review ZIP from the explicit deployment allowlist."""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
FIXED = (
    ".gitignore", ".gitattributes", "Dockerfile", "Dockerfile.dockerignore", "alembic.ini",
    "compose.review.yml", "pyproject.toml",
    "web/index.html", "web/package.json", "web/package-lock.json",
    "web/tsconfig.app.json", "web/tsconfig.json", "web/tsconfig.node.json",
    "web/vite.config.ts",
    "docs/04-development/jiangxia-oge-assessment-workflow.md",
    "docs/04-development/irrigation-quota-catalog.md",
    "docs/04-development/review-workbench-2026-12-01.md",
    "docs/04-development/task-scope-and-calendar.md",
    "docs/04-development/yuelai-oge-service-workflow.md",
    "docs/04-development/yuelai-service-publication-reference.md",
    "docs/04-development/业务闭环验收与双人分工.md",
    "docs/04-development/merged-progress-and-next-steps-2026-12-03.md",
    "docs/04-development/web-oge-saved-task-execution.md",
    "docs/04-development/oge-task-restart-recovery.md",
    "docs/04-development/release-review6.md",
    "docs/04-development/release-review7.md",
    "docs/04-development/oge-server-authentication.md",
    "deployment/oge/native_stats/jiangxia_candidate_stats_geojson_v6.py",
    "docs/04-development/team-release-2026-12-11.md",
    "docs/04-development/workspace-completion-2026-12-10.md",
    "docs/04-development/frontend-spatial-workspace-2026-12-10.md",
    "docs/04-development/spatial-workspace-backend-2026-12-10.md",
    "docs/04-development/yuelai-spatial-workspace-2026-12-10.md",
    "docs/04-development/oge-irrigation-recovery-2026-12-10.md",
    "data/catalog/workspace_completion_2026-12-10.json",
    "data/catalog/deployment_workspace_validation_2026-12-11.json",
    "data/catalog/yuelai_boundary_registry.json",
    "data/catalog/yuelai_spatial_workspace_manifest.json",
    "data/catalog/spatial_workspace_business_execution_2026-12-10.json",
    "data/catalog/spatial_workspace_fresh_install_2026-12-10.json",
    "tools/seed_yuelai_reference_area.py",
    "tools/build_yuelai_spatial_workspace.py",
    "tools/build_yuelai_spatial_workspace_v2.py",
    "tools/build_yuelai_stats_normalizer.py",
    "tools/finalize_yuelai_spatial_workspace.py",
    "tools/run_yuelai_spatial_workspace.py",
    "tools/build_submission_docs.py",
)
DIRECTORIES = {
    "src": {".py"},
    "migrations": {".py", ".mako"},
    "web/src": {".vue", ".ts", ".css", ".svg", ".png", ".json"},
    "deployment/review": {".py", ".sh", ".ps1", ".cmd", ".md", ".lock", ".in", ".json", ".example"},
    "data/reference/agronomy": {".json"},
    "data/boundaries/yuelai/v1": {".geojson", ".json", ".md"},
    "deployment/oge/yuelai_native": {".py", ".json", ".md"},
    "deployment/oge/irrigation_business": {".py", ".json", ".md"},
    "deployment/oge/spatial_workspace": {".py", ".json", ".md", ".geojson"},
    "data/derived/spatial-workspace/yuelai-v1": {".json", ".geojson", ".tif"},
    "docs/06-submission": {".md", ".json", ".pdf", ".svg", ".png"},
    "data/quality/yuelai_spatial_workspace_2026-12-10": {".json", ".geojson", ".md"},
    "data/quality/spatial_workspace_business_2026-12-10": {".json", ".geojson", ".md"},
}
CREDENTIAL = re.compile(rb"(?:apk\.[A-Za-z0-9]{20,}|eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{15,})")


def make_zip(destination: Path) -> None:
    files = {name: ROOT / name for name in FIXED}
    for directory, extensions in DIRECTORIES.items():
        for path in (ROOT / directory).rglob("*"):
            if (path.is_file() and not path.is_symlink() and path.suffix in extensions
                    and all(not part.startswith(".") for part in path.relative_to(ROOT).parts)):
                files[path.relative_to(ROOT).as_posix()] = path
    # First README in the archive is the deployment guide, not the training guide.
    files["README.md"] = ROOT / "deployment/review/README.md"
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".zip.tmp")
    try:
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED, compresslevel=6) as archive:
            for relative, path in sorted(files.items()):
                data = path.read_bytes()
                if path.suffix == ".sh":
                    data = data.replace(b"\r\n", b"\n")
                if CREDENTIAL.search(data):
                    raise SystemExit(f"possible embedded credential, skipped export: {relative}")
                entry = ZipInfo(f"oge-rice-review/{relative}", date_time=(2020, 1, 1, 0, 0, 0))
                entry.compress_type = ZIP_DEFLATED
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, data)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("destination", type=Path)
    make_zip(cli.parse_args().destination)
