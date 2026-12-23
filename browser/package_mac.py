"""Assemble a private single-architecture Mac bundle (arm64 or x86_64) using a built Tauri shell and a relocatable CPython."""
import argparse
import json
import platform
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


def assemble(destination, runtime, shell, arch=None):
    destination=destination.resolve()
    if destination.exists() or destination.suffix!='.app':
        raise ValueError('Choose a new .app path, leaving existing builds intact')
    arch=arch or platform.machine()
    if arch not in check_bundle.ARCHS:
        raise ValueError(f'Unknown architecture {arch}; choose one of {check_bundle.ARCHS}')
    config=json.loads(check_bundle.CONFIG.read_text())
    exe=runtime/'bin/python3.11'
    lib=runtime/'lib/libpython3.11.dylib'
    for binary in (shell,exe,lib,check_bundle.ADMIRAL):
        if arch not in subprocess.check_output(['lipo','-archs',str(binary)],text=True).split():
            raise ValueError(f'Missing {arch} architecture in {binary}')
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
        shutil.copy2(check_bundle.ADMIRAL,contents/'MacOS/grandline-engine')  # already signed by tools/build_admiral.sh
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
        check_bundle.check(app,portable=True,arch=arch)
        app.rename(destination)
    return destination


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination',type=Path)
    parser.add_argument('--runtime',type=Path,required=True)
    parser.add_argument('--shell',type=Path,default=NATIVE/'target/release/grandline')
    parser.add_argument('--arch',choices=check_bundle.ARCHS,default=None,
                        help="The architecture to package (default: this Mac's own)")
    args=parser.parse_args()
    print(assemble(args.destination,args.runtime,args.shell,args.arch))
