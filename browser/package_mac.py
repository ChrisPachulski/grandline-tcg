"""Assemble a private Apple Silicon bundle using a built Tauri shell and a relocatable CPython."""
import argparse
import json
import plistlib
import shutil
import subprocess
import tempfile
from pathlib import Path

if __package__:
    from . import check_bundle
else:
    import check_bundle

ROOT=check_bundle.ROOT
NATIVE=ROOT/'app/src-tauri'


def sign(file):
    subprocess.run(['codesign','--force','--sign','-','--timestamp=none',str(file)],
                   check=True,capture_output=True)


def assemble(destination, runtime, shell):
    destination=destination.resolve()
    if destination.exists() or destination.suffix!='.app':
        raise ValueError('Choose a new .app path, leaving existing builds intact')
    config=json.loads(check_bundle.CONFIG.read_text())
    exe=runtime/'bin/python3.11'
    lib=runtime/'lib/libpython3.11.dylib'
    for binary in (shell,exe,lib):
        if 'arm64' not in subprocess.check_output(['lipo','-archs',str(binary)],text=True).split():
            raise ValueError('Missing arm64 architecture')
    destination.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        app=Path(tmp)/destination.name
        contents=app/'Contents'
        resources=contents/'Resources'
        target=resources/'runtime'
        (contents/'MacOS').mkdir(parents=True)
        (target/'bin').mkdir(parents=True)
        version=config['version']
        info=dict(CFBundleExecutable='grandline',CFBundleIdentifier=config['identifier'],
                  CFBundleName=config['productName'],CFBundleDisplayName=config['productName'],
                  CFBundleShortVersionString=version,CFBundleVersion=version,CFBundleIconFile='icon.icns',
                  CFBundlePackageType='APPL',LSMinimumSystemVersion='13.0',NSHighResolutionCapable=True,
                  NSLocalNetworkUsageDescription='Play Grandline with people on your Wi-Fi network.')
        (contents/'Info.plist').write_bytes(plistlib.dumps(info))
        shutil.copyfile(NATIVE/'icons/icon.icns',resources/'icon.icns')
        shutil.copy2(shell,contents/'MacOS/grandline')
        for source,rel in check_bundle.runtime_files():
            (resources/rel).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(source,resources/rel)
        shutil.copy2(exe,target/'bin/python3.11')
        shutil.copytree(runtime/'lib/python3.11',target/'lib/python3.11',
                        ignore=shutil.ignore_patterns('site-packages','__pycache__','*.pyc','ensurepip',
                                                      'idlelib','tkinter','_tkinter*','test','tests','*.a'))
        shutil.copy2(lib,target/'lib'/lib.name)
        if not (target/'lib/python3.11/LICENSE.txt').exists():
            raise ValueError('Missing Python license')
        for path in sorted(target.rglob('*')):
            if path.suffix in ('.dylib','.so'):
                sign(path)
        sign(target/'bin/python3.11')
        sign(app)
        check_bundle.check(app,portable=True)
        app.rename(destination)
    return destination


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination',type=Path)
    parser.add_argument('--runtime',type=Path,required=True)
    parser.add_argument('--shell',type=Path,default=NATIVE/'target/release/grandline')
    args=parser.parse_args()
    print(assemble(args.destination,args.runtime,args.shell))
