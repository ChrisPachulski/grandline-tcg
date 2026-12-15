"""Compare an assembled private Mac build with the checked-out runtime, without starting the app."""
import argparse
import hashlib
import json
import plistlib
import subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
CONFIG=ROOT/'app/src-tauri/tauri.conf.json'


def runtime_files():
    mapping=json.loads(CONFIG.read_text())['bundle']['resources']
    for source,target in mapping.items():
        if not target.startswith(('browser/','engine/')):
            continue
        source=CONFIG.parent/source
        if source.is_dir():
            for path in source.rglob('*'):
                if path.is_file() and path.suffix not in ('.pyc',) and path.name!='.DS_Store':
                    yield path,Path(target)/path.relative_to(source)
        else:
            yield source,Path(target)


def compare(resources):
    checked=0
    problems=[]
    for source,rel in runtime_files():
        checked+=1
        dest=resources/rel
        if not dest.is_file() or source.read_bytes()!=dest.read_bytes():
            problems.append(str(rel))
    if not checked or problems:
        raise ValueError(f'{checked} files checked. Missing or stale: {problems}')
    return checked


def check(app):
    contents=app/'Contents'
    info=plistlib.loads((contents/'Info.plist').read_bytes())
    if info['CFBundleShortVersionString']!=json.loads(CONFIG.read_text())['version']:
        raise ValueError('Wrong application version')
    binary=contents/'MacOS'/info['CFBundleExecutable']
    subprocess.run(['codesign','--verify','--deep',str(app)],check=True)
    archs=subprocess.check_output(['lipo','-archs',str(binary)],text=True).split()
    if not {'x86_64','arm64'}.issubset(archs):
        raise ValueError('Expected both Mac architectures')
    resources=contents/'Resources'
    count=compare(resources)
    return dict(version=info['CFBundleShortVersionString'],files=count,
                executable=hashlib.sha256(binary.read_bytes()).hexdigest())


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle',type=Path)
    print(json.dumps(check(parser.parse_args().bundle)))
