"""Assemble and check the private Windows and source archives after build.ps1."""
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile, ZIP_DEFLATED
from importlib.metadata import version
import json
import shutil
import sys

release = Path('dist/TimesGateStudio')
extras = [Path('README.md'), Path('docs/Five-panel-examples.png'), Path('requirements.txt'), *Path('docs').glob('*.md')]
extras.extend(Path('browser') / name for name in (
    'manifest.json','bridge.js','activity.js','creation.py','hooks.py','blender_events.py'
))
pictures = [Path('previews/Studio.png'), Path('previews/results.json')]
pictures.extend(Path(f'previews/Matrix-{i}.png') for i in range(1, 7))
pictures.extend(p for p in Path('previews/Familiars').glob('*') if p.suffix in ('.gif','.png','.json'))
pictures.extend(p for p in Path('previews').glob('*.json') if p.name in ('cadence.json','five-test.json','full-frames.json'))
source = [Path(name) for name in (
    'studio_app.py','gate.py','panels.py','setup.ps1','build.ps1','assets/studio.ico'
)]
source.extend(Path('studio').glob('*.py'))
source.extend(Path('checks').glob('*.cjs'))
source.extend(p for p in Path('assets/familiars').rglob('*') if p.is_file() and p.suffix in ('.png','.json'))
source.extend(p for p in Path('artwork').rglob('*') if p.is_file() and p.suffix in ('.png','.gif','.json','.cjs') and 'node_modules' not in p.parts)
source.extend(Path('checks').glob('*.py'))
source.extend(Path('notices').glob('*.txt'))

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def archive(label, files, base, root=Path('.')):
    target = Path(f'TimesGateStudio-{label}.zip')
    with ZipFile(target, 'w', ZIP_DEFLATED, compresslevel=5) as out:
        for path in sorted(files):
            out.write(path, str(base / path.relative_to(root)))
    with ZipFile(target) as bundle:
        assert bundle.testzip() is None
        assert len(bundle.namelist()) == len(set(bundle.namelist())) == len(files)
        for path in files:
            assert sha256(bundle.read((base / path.relative_to(root)).as_posix())).hexdigest() == digest(path)
    print(target, len(files), 'files verified', digest(target))

if __name__ == '__main__':
    exe = release / 'TimesGateStudio.exe'
    assert exe.is_file() and (release / '_internal/setup.ps1').is_file()
    assert (release / 'notices/LGPL3.txt').is_file()
    from importlib.metadata import distribution
    package=distribution('websockets')
    license_file=next(f for f in package.files if f.name=='LICENSE')
    shutil.copyfile(package.locate_file(license_file),release/'notices/websockets.txt')
    for path in extras + pictures:
        dest = release / path
        dest.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(path, dest)
    manifest = dict(version='0.11.0', python=sys.version.split()[0], exe_sha256=digest(exe),
                    packages={name:version(name) for name in ['PySide6','shiboken6','Pillow','psutil','pywin32','pyinstaller','websockets']})
    (release / 'manifest.json').write_text(json.dumps(manifest, indent=2))
    files = [exe, release / 'manifest.json', *(release / p for p in extras + pictures)]
    for folder in ('_internal','notices'):
        files.extend(p for p in (release / folder).rglob('*') if p.is_file())
    for path in files + source:
        assert not path.is_symlink() and path.suffix.lower() not in {'.key','.env','.log','.pfx','.pem','.db'}
        if path.suffix.lower() == '.json':
            json.loads(path.read_text(encoding='utf-8-sig'))
    archive('Source', source + extras + pictures, Path('TimesGateStudio-Source'))
    archive('Windows-x64', files, Path('.'), release.parent)

