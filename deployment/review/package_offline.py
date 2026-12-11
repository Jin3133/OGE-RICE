"""Bundle current source and verified Docker archives for a single release download."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from package_source import ROOT, make_zip


def docker_image(reference: str, archive: Path) -> dict:
    inspection = json.loads(subprocess.check_output(
        ['docker', 'image', 'inspect', reference, '--format', '{{json .}}'], text=True
    ))
    image_id = inspection['Id']
    labels = inspection.get('Config', {}).get('Labels') or {}
    with archive.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    return {'reference': reference, 'id': image_id, 'sha256': digest,
            'source_revision': labels.get('org.opencontainers.image.revision')}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--app-archive', type=Path, required=True)
    parser.add_argument('--db-archive', type=Path, required=True)
    parser.add_argument('--app-image', default='oge-rice-review:0.2.0-workspace')
    parser.add_argument('--db-image', default='oge-rice-review-db:16-3.7-amd64-843518fb')
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    app = docker_image(args.app_image, args.app_archive)
    db = docker_image(args.db_image, args.db_archive)
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    if app['source_revision'] != commit:
        raise SystemExit('Application image revision differs from source HEAD; rebuild with OGE_SOURCE_REVISION.')
    app['archive'] = 'images/app.tar'
    db['archive'] = 'images/postgis.tar'
    metadata = {
        'repository': 'https://github.com/Jin3133/OGE-RICE',
        'commit': commit,
        'platform': 'linux/amd64', 'app': app, 'db': db,
    }
    prefix = 'oge-rice-review/'
    args.destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as temp:
        source = Path(temp) / 'source.zip'
        make_zip(source)
        with ZipFile(args.destination, 'w', ZIP_DEFLATED, compresslevel=6) as bundle:
            with ZipFile(source) as archive:
                for entry in archive.infolist():
                    bundle.writestr(entry, archive.read(entry))
            bundle.write(args.app_archive, prefix + app['archive'])
            bundle.write(args.db_archive, prefix + db['archive'])
            bundle.writestr(prefix + 'release-info.json', json.dumps(metadata, ensure_ascii=False, indent=2) + '\n')
            bundle.writestr(prefix + 'compose.bundle.yml', f"services:\n  db:\n    image: {db['reference']}\n    pull_policy: never\n")
            bundle.writestr(prefix + 'images/SHA256SUMS.txt', ''.join(
                f"{image['sha256']}  {image['archive']}\n" for image in (app, db)
            ))
            for name in ('start-review.cmd', 'start-review.ps1', 'start-review.sh'):
                text = (ROOT / 'deployment/review' / name).read_text(encoding='utf-8')
                for key, value in {'APP_IMAGE': app['reference'], 'APP_ID': app['id'], 'DB_IMAGE': db['reference'], 'DB_ID': db['id']}.items():
                    text = text.replace(f'@{key}@', value)
                bundle.writestr(prefix + name, text)
    print(args.destination)


if __name__ == '__main__':
    main()
