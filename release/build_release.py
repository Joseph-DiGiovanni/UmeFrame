#!/usr/bin/env python3
"""Assemble the release downloads (Windows x64 zip, Linux x64 tar.gz) from a Frame bundle and uv binaries.

  python3 release/build_release.py --version v0.1.0 --frame-bundle dist/fht-frame.tar.gz \\
      --uv-windows uv.exe --uv-linux uv --out dist

Each download: install.bat / install.sh, uninstall.bat / uninstall.sh, README.txt, bin/uv(.exe), app/ (fht_install.py, VERSION, requirements.txt,
frame/fht-frame.tar.gz + frame_install.sh, model_tools/ = docs/meta_runtime/tools, umetrack_tools/ = the UmeTrack
build scripts). Everything installs on the Frame; the PC only builds the models and copies them over.
Nothing of Meta's or of any game is included: both sets of models are built on the user's PC.
The release workflow (.github/workflows/release.yml) runs this; it also works locally.
"""
import argparse
import os
import shutil
import stat
import tarfile
import tempfile
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UMETRACK_TOOLS = ['build_umetrack.py', 'export_onnx.py', 'onnx_run.py', 'quantize.py', 'export_hand_model.py',
                  'lib_patch.py', 'pytorch3d_shim_transforms.py', 'split_backbone.py']


def tree(stage, version, bundle, uv, win):
    top = os.path.join(stage, f'UmeFrame-{version}-{"windows-x64" if win else "linux-x64"}')
    app = os.path.join(top, 'app')
    os.makedirs(os.path.join(app, 'frame')); os.makedirs(os.path.join(top, 'bin'))
    rel = os.path.join(REPO, 'release')
    for n in (('install.bat', 'uninstall.bat') if win else ('install.sh', 'uninstall.sh')):
        shutil.copy(os.path.join(rel, n), top)
    shutil.copy(os.path.join(rel, 'README.txt'), top)
    shutil.copy(os.path.join(REPO, 'LICENSE'), top)
    shutil.copy(uv, os.path.join(top, 'bin', 'uv.exe' if win else 'uv'))
    shutil.copy(os.path.join(rel, 'fht_install.py'), app)
    shutil.copy(os.path.join(REPO, 'installer', 'conf_merge.py'), app)  # adds new settings to kept settings files
    shutil.copy(os.path.join(REPO, 'requirements.txt'), app)
    open(os.path.join(app, 'VERSION'), 'w').write(version + '\n')
    shutil.copy(bundle, os.path.join(app, 'frame', 'fht-frame.tar.gz'))
    shutil.copy(os.path.join(REPO, 'installer', 'frame_install.sh'), os.path.join(app, 'frame'))
    shutil.copytree(os.path.join(REPO, 'docs', 'meta_runtime', 'tools'), os.path.join(app, 'model_tools'),
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    os.makedirs(os.path.join(app, 'umetrack_tools'))
    for f in UMETRACK_TOOLS:
        shutil.copy(os.path.join(REPO, 'tools', 'umetrack', f), os.path.join(app, 'umetrack_tools'))
    return top


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--version', required=True)
    ap.add_argument('--frame-bundle', required=True)
    ap.add_argument('--uv-windows')
    ap.add_argument('--uv-linux')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    with tempfile.TemporaryDirectory() as stage:
        if a.uv_windows:
            top = tree(stage, a.version, a.frame_bundle, a.uv_windows, True)
            out = os.path.join(a.out, os.path.basename(top) + '.zip')
            with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
                for dp, _, fs in os.walk(top):
                    for f in fs:
                        p = os.path.join(dp, f); z.write(p, os.path.relpath(p, stage))
            print('wrote', out)
        if a.uv_linux:
            top = tree(stage, a.version, a.frame_bundle, a.uv_linux, False)
            for p in (os.path.join(top, 'install.sh'), os.path.join(top, 'uninstall.sh'), os.path.join(top, 'bin', 'uv')):
                os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            out = os.path.join(a.out, os.path.basename(top) + '.tar.gz')
            with tarfile.open(out, 'w:gz') as t:
                t.add(top, arcname=os.path.basename(top))
            print('wrote', out)


if __name__ == '__main__':
    main()
