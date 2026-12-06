#!/usr/bin/env python3
"""UmeFrame installer (release build). Installs everything hand tracking needs on the Steam Frame, over SSH: the
tracker (a service that starts with the headset), the camera tap, the Frame's SteamVR driver and hand model, and their
settings. This PC only builds the hand tracking models and copies them over: UmeTrack's, built here from Meta's public
UmeTrack release (always, as the default and the fallback), and optionally Meta's Quest models (with the desk
keyboard's), built here from Quest firmware you provide.

Started by install.bat / install.sh (which run it with the bundled uv), or directly with Python 3.8+:

  install.bat                                     asks everything
  install.sh --target steamos@192.168.1.50 --models meta --firmware https://<your firmware archive>/
  install.sh --target steamos@frame.local --yes   no questions: UmeTrack's models, or keeps Meta's if the Frame has them
  install.sh --target steamos@frame.local --uninstall
  uninstall.bat / uninstall.sh                    the same as --uninstall (asks whether to keep your settings)

Options (anything not given is asked, unless --yes):
  --target USER@HOST     the Frame's SSH address (default: steamos@frame.local)
  --models M             umetrack (default; keep if the Frame already has Meta's), meta (Meta's, built here from
                         firmware; UmeTrack comes too, as the fallback), or keep (leave
                         the Frame's setting as it is).
                         UmeTrack's models are installed whichever you pick.
  --firmware URL         for meta: the BASE URL of your firmware archive (its main address), not a
                         link to one firmware file. It selects the build and fetches only the required parts.
  --firmware-zip Z       for meta, instead of --firmware (advanced): a Quest 3 OTA zip, such as build
                         53145330025800520 (local path or direct URL).
  --rebuild              build the models again even if an earlier build is there
  --camtap / --no-camtap turn the Frame's camera tap on (default) / leave it as it is
  --no-restart           don't restart SteamVR on the Frame afterwards
  --uninstall            remove UmeFrame from the Frame (settings files are kept unless --purge)
  --purge                with --uninstall: also delete the Frame's settings (driver.txt, handtracking.conf, your
                         hand model files) and this PC's model builds and downloads (DATA below)
  --yes                  don't ask; use the defaults for anything not given

The Frame's password is asked for when ssh connects (no SSH key is made or installed).
Meta's models hold Meta's weights: they're built and kept on this PC (see DATA below) and copied only to your Frame.
UmeTrack's are CC BY-NC 4.0 (non-commercial use): fetched from Meta's GitHub by this PC, never shipped with this release.
"""
import argparse
import datetime
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile

APP = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(APP)
WIN = os.name == 'nt'
BUNDLE = os.path.join(APP, 'frame', 'fht-frame.tar.gz')
FRAME_SCRIPT = os.path.join(APP, 'frame', 'frame_install.sh')
TOOLS = os.path.join(APP, 'model_tools')
UME_TOOLS = os.path.join(APP, 'umetrack_tools')
REQS = os.path.join(APP, 'requirements.txt')
UV = os.environ.get('FHT_UV') or os.path.join(ROOT, 'bin', 'uv.exe' if WIN else 'uv')
if WIN:
    DATA = os.path.join((os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')), 'frame-hand-tracking')
else:
    DATA = os.path.join((os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share')), 'frame-hand-tracking-installer')
META_STAGE = os.path.join(DATA, 'meta-models')
META_WORK = os.path.join(DATA, 'meta-build')
VENV = os.path.join(DATA, 'python')
UME_STAGE = os.path.join(DATA, 'umetrack-models')
UME_WORK = os.path.join(DATA, 'umetrack-build')
REMOTE_DIR = '.cache/fht-install'
PYTHON_VERSION = '3.12'
DEFAULT_TARGET = 'steamos@frame.local'


def say(msg=''):
    print(('[fht] ' + msg) if msg else '', flush=True)


def fail(msg):
    print(f'\n[fht] {msg}', file=sys.stderr, flush=True)
    sys.exit(1)


def version():
    try:
        return open(os.path.join(APP, 'VERSION')).read().strip()
    except OSError:
        return '?'


# ------------------------------------------------------------------ prompts
class Ask:
    def __init__(self, enabled):
        self.enabled = enabled and sys.stdin is not None and sys.stdin.isatty()

    def text(self, question, default=''):
        if not self.enabled: return default
        ans = input(f'[fht] {question}' + (f' [{default}]' if default else '') + ': ').strip().strip('"')
        return ans or default

    def choice(self, question, options, default):
        """options: list of (key, label). Returns a key."""
        if not self.enabled: return default
        say(question)
        for i, (k, label) in enumerate(options, 1):
            print(f'       {i}) {label}' + ('   (default)' if k == default else ''))
        while True:
            ans = input('[fht] Choose a number: ').strip()
            if not ans: return default
            if ans.isdigit() and 1 <= int(ans) <= len(options): return options[int(ans) - 1][0]

    def yes(self, question, default=True):
        if not self.enabled: return default
        ans = input(f'[fht] {question} [{"Y/n" if default else "y/N"}]: ').strip().lower()
        return default if not ans else ans.startswith('y')


# ------------------------------------------------------------------ SSH
def ssh_tools():
    ssh, scp = shutil.which('ssh'), shutil.which('scp')
    if WIN:  # prefer Windows' OpenSSH: other copies on PATH (Git, MSYS2, devkitPro) mishandle C:\ paths
        sysdir = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'OpenSSH')
        if os.path.isfile(os.path.join(sysdir, 'ssh.exe')): ssh = os.path.join(sysdir, 'ssh.exe')
        if os.path.isfile(os.path.join(sysdir, 'scp.exe')): scp = os.path.join(sysdir, 'scp.exe')
    if not (ssh and scp):
        if WIN:
            fail('ssh/scp not found. Turn on Windows\' "OpenSSH Client": Settings > System > Optional features > '
                 'Add a feature > OpenSSH Client, then run this again.')
        fail('ssh/scp not found: install your distribution\'s OpenSSH client (e.g. openssh-client), then run this again.')
    return ssh, scp


_config_opts = None


def config_opts():
    """Leaves out ~/.ssh/config when ssh refuses it: Windows' OpenSSH stops with "Bad owner or permissions" if another
    account may change the file, which Git's own ssh doesn't mind (UmeFrame #37). Nothing here needs it. -G only reads
    the config, it doesn't connect."""
    global _config_opts
    if _config_opts is None:
        r = subprocess.run([ssh_tools()[0], '-G', 'frame'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE, text=True, errors='replace')
        bad = [l.strip() for l in (r.stderr or '').splitlines() if 'Bad owner or permissions' in l]
        _config_opts = ['-F', 'none'] if r.returncode != 0 and bad else []
        if _config_opts:
            say(f'ssh won\'t use your SSH config ({bad[0]}), so this installer goes on without it. The file isn\'t changed.')
    return _config_opts


def ssh_opts():
    opts = [*config_opts(), '-o', 'ConnectTimeout=15']
    if not WIN:  # one password prompt for the copy and the remote run (Windows' OpenSSH has no connection sharing)
        cp = os.path.join(tempfile.gettempdir(), f'fht-ssh-{os.getuid()}-%r@%h:%p')
        opts += ['-o', 'ControlMaster=auto', '-o', f'ControlPath={cp}', '-o', 'ControlPersist=120']
    return opts


def check_frame(target):
    """Exits with why it can't connect, unless the Frame answers (with or without asking for a password)."""
    ssh, _ = ssh_tools()
    say(f'Checking {target}')
    r = subprocess.run([ssh, *ssh_opts(), '-o', 'BatchMode=yes', target, 'true'],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                       errors='replace')
    if r.returncode == 0: return
    err = (r.stderr or '').strip()
    if 'REMOTE HOST IDENTIFICATION HAS CHANGED' in err:
        fail(f'The Frame\'s SSH identity has changed since you last connected (normal after a factory reset). If that\'s '
             f'expected, remove the old entry with: ssh-keygen -R {target.split("@")[-1]}  and run this again.')
    # Asks for a password, or it's the first connection (ssh asks to trust the Frame's identity when it logs in)
    if any(m in err for m in ('Permission denied', 'Too many authentication failures', 'Host key verification failed')):
        return
    fail(f'Couldn\'t reach {target}: {err.splitlines()[-1] if err else "no answer"}\n'
         f'[fht] Is the Frame on and on the same network, SSH enabled on it, and the address right?')


def copy_to_frame(target, files):
    ssh, scp = ssh_tools()
    say(f'Copying to {target} (enter the Frame\'s password if asked)')
    r = subprocess.run([ssh, *ssh_opts(), target, f'mkdir -p {REMOTE_DIR}'])
    if r.returncode != 0:
        fail(f'Couldn\'t connect to {target}. Is the Frame on, SSH enabled on it, and the address right?')
    r = subprocess.run([scp, *ssh_opts(), *files, f'{target}:{REMOTE_DIR}/'])
    if r.returncode != 0: fail('Copying to the Frame failed (see above)')


def run_on_frame(target, command):
    ssh, _ = ssh_tools()
    return subprocess.run([ssh, *ssh_opts(), '-t', target, command]).returncode


# ------------------------------------------------------------------ Meta's models
def frame_meta_state(target):
    """Meta's models on the Frame, and whether the desk keyboard's (new in 1.3.0) are with them: 'ncnn' (split for
    ncnn), 'onnx' (installed before ncnn: the slower way), 'none' or 'unknown'; True / False."""
    ssh, _ = ssh_tools()
    d = '~/.local/share/frame-hand-tracking/models/umetrack'
    probe = (f'if ls {d}/fwdpe_*.onnx >/dev/null 2>&1; then '
             f'[ -f {d}/fwdpe_backbone.table ] && echo ncnn || echo onnx; else echo none; fi; '
             f'ls {d}/skb_v*.onnx >/dev/null 2>&1 && echo keyboard || echo no-keyboard')
    r = subprocess.run([ssh, *ssh_opts(), target, probe], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                       errors='replace')
    out = (r.stdout or '').strip().splitlines()
    if r.returncode != 0 or len(out) < 2 or out[-2] not in ('ncnn', 'onnx', 'none'): return 'unknown', False
    return out[-2], out[-1] == 'keyboard'


def have_meta_build():
    return os.path.isfile(os.path.join(META_STAGE, 'fwdpe_1view_int8.onnx'))


def meta_build_has_keyboard():
    return have_meta_build() and any(f.startswith('skb_v') for f in os.listdir(META_STAGE))


def last_archive():
    """The firmware archive Meta's models were built from on this PC the last time, or ''."""
    try:
        with open(os.path.join(META_STAGE, 'BUILT'), encoding='utf-8', errors='replace') as f: last = f.read().split()[-1]
    except (OSError, IndexError):
        return ''
    return last if last.startswith(('http://', 'https://')) and not is_single_file(last) else ''


def python_runs(py, code='pass'):
    try:
        return subprocess.run([py, '-c', code], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0
    except OSError:  # not there, or a link to a Python that's gone
        return False


def build_python():
    """A private Python with the model-build packages (requirements.txt: torch CPU, onnx, onnxruntime, ...), made by
    uv on first use."""
    if os.environ.get('FHT_BUILD_PYTHON'):  # developers: use this Python as is
        return os.environ['FHT_BUILD_PYTHON']
    py = os.path.join(VENV, 'Scripts', 'python.exe') if WIN else os.path.join(VENV, 'bin', 'python')
    if not os.path.isfile(UV):
        fail(f'uv not found at {UV} (it comes with the release, in bin/)')
    if not python_runs(py):
        # It's a thin layer over a Python elsewhere on this PC, and stops working when that one is removed or updated
        # (UmeFrame #38). --clear: replaces what's there.
        say(f'Setting up Python {PYTHON_VERSION} for building the models ' +
            ('again (the one from last time no longer works)' if os.path.isdir(VENV) else '(first time only)'))
        if subprocess.run([UV, 'venv', '--clear', '--python', PYTHON_VERSION, VENV]).returncode != 0:
            fail('Couldn\'t set up Python (uv venv failed; see above)')
    # Every run: puts the exact tested versions in place (uv does nothing when they already are, in under a second).
    if not python_runs(py, 'import torch'):
        say('Installing the model-build packages: torch (CPU), onnx, onnxruntime and a few more (a few hundred MB, '
            'first time only)')
    r = subprocess.run([UV, 'pip', 'install', '--quiet', '--python', py, '--require-hashes', '--torch-backend', 'cpu',
                        '-r', REQS])
    if r.returncode != 0: fail('Installing the Python packages failed (see above)')
    return py


def is_single_file(f):
    """A firmware zip (a path, or a URL to one file) rather than an archive's base URL."""
    return not f.startswith(('http://', 'https://')) or f.lower().split('?')[0].endswith('.zip')


def build_meta(firmware, optional=False):
    """Builds Meta's models into META_STAGE. An earlier build there stays until the new one is done; optional: a failure
    is only reported (returns False), as the Frame has working models already."""
    py = build_python()
    args = []
    archive = None
    for f in firmware:
        if f.startswith('zip:'):  # --firmware-zip
            z = f[4:]
            if z.startswith(('http://', 'https://')): args += ['--zip', z]
            else:
                if not os.path.isfile(z): fail(f'Firmware zip not found: {z}')
                args += ['--zip', os.path.abspath(z)]
        else:
            if archive: fail(f'Only one archive URL at a time (got {archive} and {f})')
            archive = f; args += ['--archive', f]
    new = META_STAGE + '-new'
    if os.path.isdir(new): shutil.rmtree(new)
    say('Building Meta\'s models from your firmware (a few minutes)')
    r = subprocess.run([py, os.path.join(TOOLS, 'fetch_and_build.py'), *args, '--out', META_WORK, '--stage', new],
                       env={**os.environ, 'PYTHONWARNINGS': os.environ.get('PYTHONWARNINGS', 'ignore')})  # torch's export notes
    if r.returncode != 0 or not os.path.isfile(os.path.join(new, 'fwdpe_1view_int8.onnx')):
        (say if optional else fail)(f'Building Meta\'s models failed (see above). Downloads are kept in {META_WORK}, so a retry is quicker.')
        return False
    with open(os.path.join(new, 'BUILT'), 'w', encoding='utf-8') as f:
        f.write(datetime.datetime.now().strftime('%Y-%m-%d %H:%M') + ' ' + ' '.join(firmware) + '\n')
    if os.path.isdir(META_STAGE): shutil.rmtree(META_STAGE)
    os.rename(new, META_STAGE)
    return True


def umetrack_recipe():
    """Changes when the build script does, so an update to it rebuilds."""
    import hashlib
    return hashlib.sha256(open(os.path.join(UME_TOOLS, 'build_umetrack.py'), 'rb').read()).hexdigest()[:16]


def have_umetrack_build():
    built = os.path.join(UME_STAGE, 'BUILT')
    return (os.path.isfile(os.path.join(UME_STAGE, 'umetrack_1view_int8.onnx')) and os.path.isfile(built)
            and umetrack_recipe() in open(built).read())


def build_umetrack():
    """UmeTrack's models from Meta's public release (tools/umetrack/build_umetrack.py). True if they're ready."""
    py = build_python()
    say('Building UmeTrack\'s models from Meta\'s public UmeTrack release (downloads ~105 MB the first time; a few '
        'minutes)')
    r = subprocess.run([py, os.path.join(UME_TOOLS, 'build_umetrack.py'), '--work', UME_WORK, '--stage', UME_STAGE])
    if r.returncode != 0 or not os.path.isfile(os.path.join(UME_STAGE, 'umetrack_1view_int8.onnx')):
        return False
    with open(os.path.join(UME_STAGE, 'BUILT'), 'w') as f:
        f.write(datetime.datetime.now().strftime('%Y-%m-%d %H:%M') + ' ' + umetrack_recipe() + '\n')
    return True


def split_backbone(stage):
    """The models' image backbones, split off for ncnn (tools/umetrack/split_backbone.py); the Frame makes their 8-bit
    copies. Without them the tracker runs the whole networks in ONNX Runtime, so a failure only costs speed."""
    r = subprocess.run([build_python(), os.path.join(UME_TOOLS, 'split_backbone.py'), stage])
    if r.returncode != 0:
        say(f'Couldn\'t split off the image backbones of the models in {stage} (see above): the Frame will run them in '
            'ONNX Runtime alone (slower)')


def pack_umetrack():
    split_backbone(UME_STAGE)
    tmp = os.path.join(tempfile.gettempdir(), 'fht-umetrack-models.tar.gz')
    with tarfile.open(tmp, 'w:gz') as t:
        for f in sorted(os.listdir(UME_STAGE)):
            if f != 'BUILT': t.add(os.path.join(UME_STAGE, f), arcname=f)
    return tmp


def ask_firmware(ask, optional=False):
    """optional: Enter with no address to offer backs out (returns [])."""
    say('Meta\'s models are built from Quest 3 firmware you provide (nothing of Meta\'s comes with this release).')
    say("Give the BASE URL of your firmware archive (its main address). The installer selects the build and "
        "fetches only the required parts.")
    for _ in range(3):
        ans = ask.text('Firmware archive base URL' + (' (Enter: the one from last time)' if last_archive() else
                                                      ' (Enter: skip)' if optional else ''), last_archive()).strip().strip('"')
        if not ans and optional: return []
        if not ans: fail('No firmware archive given')
        if not is_single_file(ans): return [ans]
        say("That looks like a single firmware file. Use --firmware-zip for OTA zips, or enter the archive's base URL.")
    if optional: return []
    fail('No firmware archive base URL given')


def pack_meta():
    split_backbone(META_STAGE)
    tmp = os.path.join(tempfile.gettempdir(), 'fht-meta-models.tar.gz')
    with tarfile.open(tmp, 'w:gz') as t:
        for f in sorted(os.listdir(META_STAGE)):
            if f != 'BUILT' and not f.startswith('emm_'):
                t.add(os.path.join(META_STAGE, f), arcname=f)
    return tmp


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description='UmeFrame installer', formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__.split('\n\n', 1)[1])
    ap.add_argument('--target')
    ap.add_argument('--models', choices=['meta', 'umetrack', 'keep'])
    ap.add_argument('--firmware', action='append', default=[])
    ap.add_argument('--firmware-zip', action='append', default=[])
    ap.add_argument('--rebuild', action='store_true')
    ap.add_argument('--camtap', dest='camtap', action='store_true', default=None)
    ap.add_argument('--no-camtap', dest='camtap', action='store_false')
    ap.add_argument('--no-restart', action='store_true')
    ap.add_argument('--uninstall', action='store_true')
    ap.add_argument('--purge', action='store_true')
    ap.add_argument('--yes', action='store_true')
    a = ap.parse_args()
    rebuild_ume = a.rebuild  # (a.rebuild can be turned on below for Meta's models alone)
    ask = Ask(not a.yes)
    report = []

    say(f'UmeFrame {version()} installer ({platform.system()})')
    if not os.path.isfile(BUNDLE) or not os.path.isfile(FRAME_SCRIPT):
        fail(f'This release is incomplete: {BUNDLE} or {FRAME_SCRIPT} is missing')

    if a.uninstall: action = 'uninstall'
    elif a.target or a.models or a.firmware or a.firmware_zip or a.yes: action = 'install'
    else:
        action = ask.choice('What do you want to do?',
                            [('install', 'Install or update UmeFrame on the Frame'),
                             ('uninstall', 'Uninstall it from the Frame')], 'install')

    target = a.target or ask.text('Steam Frame address (user@host, or just the IP)', DEFAULT_TARGET)
    if '@' not in target: target = 'steamos@' + target
    restart = '' if a.no_restart else '--restart-steamvr'
    check_frame(target)

    if action == 'uninstall':
        purge = a.purge or ask.yes('Also delete your settings (driver.txt, handtracking.conf, your hand model files) and '
                                   'the models built on this PC? No keeps them for a reinstall', default=False)
        if not ask.yes(f'Remove UmeFrame from {target}' + (', settings included' if purge else ' (settings are kept)') + '?'):
            return
        copy_to_frame(target, [FRAME_SCRIPT])
        code = run_on_frame(target, f'bash {REMOTE_DIR}/frame_install.sh uninstall {restart}' + (' --purge' if purge else ''))
        report.append(('Frame: removed' + (', settings included' if purge else ' (settings kept)')) if code == 0
                      else f'Frame: uninstall failed (exit {code}; see above)')
        if purge and code == 0 and os.path.isdir(DATA):  # the models built here, the Python, the downloads
            shutil.rmtree(DATA, ignore_errors=True)
            report.append(f'This PC: deleted {DATA}' if not os.path.isdir(DATA) else f'This PC: couldn\'t fully delete {DATA}')
        finish(report, code); return

    # ---- questions first, so the rest can run on its own
    # An update on a Frame that already runs Meta's models keeps them by default (Enter / --yes used to switch it
    # back to UmeTrack on every update, Minty 2026-12-11).
    frame_state, frame_keyboard = 'unknown', False
    if not (a.firmware or a.firmware_zip): frame_state, frame_keyboard = frame_meta_state(target)
    has_meta = frame_state in ('ncnn', 'onnx')
    models = a.models or ask.choice(
        'Which hand tracking models?',
        [('umetrack', 'UmeTrack (Meta\'s public model, built here from their GitHub release; non-commercial license)'),
         ('meta', 'Meta\'s Quest 3 models (built here from Quest firmware you provide; best tracking, microgestures). '
                  'UmeTrack comes too, as the fallback'),
         ('keep', 'Keep what the Frame uses now (UmeTrack\'s models are still installed or updated)')],
        'meta' if a.firmware or a.firmware_zip else 'keep' if has_meta else 'umetrack')
    firmware = [p.strip().strip('"') for f in a.firmware for p in f.split(',') if p.strip()]
    for f in firmware:
        if is_single_file(f):
            fail(f'--firmware takes your firmware archive\'s BASE URL (its main address), not one firmware '
                 f'file ({f}). Use --firmware-zip for an OTA zip.')
    firmware += ['zip:' + p.strip().strip('"') for f in a.firmware_zip for p in f.split(',') if p.strip()]
    # Meta's models from before 1.3.0 have no desk keyboard, and an update keeps or reuses them: offer it once here. The
    # Frame's choice of models stays as it is ('keep'); no, or a failed build, and it keeps the models it has.
    add_keyboard = no_keyboard = False
    keeps_old = models == 'keep' and has_meta and not frame_keyboard
    if keeps_old and meta_build_has_keyboard():
        add_keyboard = True  # built here before, just never copied to this Frame
    elif keeps_old or (models == 'meta' and have_meta_build() and not meta_build_has_keyboard() and not firmware and not a.rebuild):
        no_keyboard = True
        if ask.enabled and ask.yes('New: a keyboard and touchpad on your desk. Your Meta models are from before it came '
                                   'in. Build them again from your firmware to add it? (a few minutes)'):
            firmware = ask_firmware(ask, optional=True)
            add_keyboard = bool(firmware)
    if models == 'meta' and not add_keyboard:
        if not firmware and not a.rebuild and not no_keyboard and have_meta_build() and ask.enabled:
            a.rebuild = not ask.yes('Use Meta\'s models built on an earlier run? (No = build them again from firmware)')
        if (a.rebuild or not have_meta_build()) and not firmware:
            firmware = ask_firmware(ask) if ask.enabled else []
            if not firmware: fail('--models meta needs --firmware <your firmware archive\'s base URL> the first time')

    camtap = a.camtap
    if camtap is None:
        camtap = ask.yes('Hand tracking reads the cameras through a small hook (camtap) in SteamVR\'s camera service on '
                         'the Frame.\n       It only watches the camera frames and changes nothing (docs/CAMTAP.md). '
                         'Turn it on if it isn\'t already?')

    # ---- the models, built on this PC for the Frame
    files = [FRAME_SCRIPT, BUNDLE]
    meta_tar = ume_tar = None
    if not rebuild_ume and have_umetrack_build():
        say(f'Using UmeTrack\'s models built {open(os.path.join(UME_STAGE, "BUILT")).read().split(" ")[0]} '
            f'({UME_STAGE}; --rebuild to build again)')
        ume_ok = True
    else:
        ume_ok = build_umetrack()
    if ume_ok:
        ume_tar = pack_umetrack(); files.append(ume_tar)
    elif models == 'umetrack':
        fail(f'Building UmeTrack\'s models failed (see above). Downloads are kept in {UME_WORK}, so a retry is quicker.')
    else:
        report.append('UmeTrack: building its models failed (see above), so the Frame has no UmeTrack fallback; run '
                      'this again to retry')
    if models == 'keep':
        # Keeping the models, but Meta's on the Frame may predate ncnn (they then run ~3x slower to find hands, and
        # nothing in this run would fix it): offer the split from the copy built here, without changing the models.
        state = 'none' if add_keyboard else frame_state  # (new ones on their way)
        if state == 'onnx' and have_meta_build():
            if ask.yes('Meta\'s models on the Frame run the slower way (no ncnn copy; installed before it came in). '
                       'Make the faster copy from the models built on this PC? (a few seconds; nothing is rebuilt and '
                       'the Frame keeps the same models)'):
                meta_tar = pack_meta(); files.append(meta_tar)
                report.append('Meta\'s models: ncnn copy added (faster hand finding and tracking)')
            else:
                report.append('Meta\'s models: still the slower way (no ncnn copy); say yes next time, or pick Meta\'s '
                              'models to add it')
        elif state == 'onnx':
            report.append('Meta\'s models on the Frame run the slower way (no ncnn copy) and this PC has no build of '
                          'them: run this again and pick Meta\'s models (with your firmware) to add it')
    if add_keyboard and firmware and not build_meta(firmware, optional=True):
        report.append('Desk keyboard: not added, building Meta\'s models again failed (see above). Everything else works '
                      'as before; run this again to retry')
        no_keyboard = add_keyboard = False
        firmware = []  # Meta's models chosen: the ones built before
    if models == 'meta' or add_keyboard:
        if add_keyboard: pass
        elif firmware or a.rebuild or not have_meta_build():
            build_meta(firmware)
        else:
            built = open(os.path.join(META_STAGE, 'BUILT'), encoding='utf-8', errors='replace').read().split(' ', 2)[:2] if os.path.isfile(
                os.path.join(META_STAGE, 'BUILT')) else ['earlier']
            say(f'Using Meta\'s models built {" ".join(built)} ({META_STAGE}; --rebuild to build again)')
        meta_tar = pack_meta(); files.append(meta_tar)
        if meta_build_has_keyboard():
            no_keyboard = False
            if add_keyboard: report.append('Desk keyboard: added. Rest both hands flat on your desk and it appears under them')
        elif firmware or a.rebuild:
            no_keyboard = False
            report.append('Desk keyboard: not there, the firmware you gave doesn\'t have its models')
    if no_keyboard:
        report.append('Desk keyboard: not there, your Meta models are from before it came in. To add it, run this again '
                      'and say yes to building them again')

    # ---- the Frame
    say(f'Installing {version()} on {target}: models = {models}')
    try:
        copy_to_frame(target, files)
    finally:
        if meta_tar and os.path.exists(meta_tar): os.remove(meta_tar)  # Meta's weights: no copy left in TEMP
        if ume_tar and os.path.exists(ume_tar): os.remove(ume_tar)
    cmd = f'bash {REMOTE_DIR}/frame_install.sh install-prebuilt {REMOTE_DIR}/fht-frame.tar.gz {restart}'
    cmd += ' --camtap' if camtap else ' --no-camtap'
    if models != 'keep': cmd += f' --models {models}'
    if meta_tar: cmd += f' --meta-models {REMOTE_DIR}/fht-meta-models.tar.gz'
    if ume_tar: cmd += f' --umetrack-models {REMOTE_DIR}/fht-umetrack-models.tar.gz'
    code = run_on_frame(target, cmd + f'; rc=$?; rm -f {REMOTE_DIR}/fht-frame.tar.gz; exit $rc')
    if code == 0:
        report.insert(0, f'Frame: {version()} installed on {target} (models: {models})')
        if not camtap: report.insert(1, 'Frame: camera tap not turned on by this run (if it was off, hands get no '
                                        'camera frames: run this again and say yes)')
    else:
        report.insert(0, f'Frame: the install failed (exit {code}; see above)')
    finish(report, code)


def finish(report, code):
    if report:
        say(); say('Summary:')
        for line in report: print('       - ' + line, flush=True)
    say('Done.' if code == 0 else 'Finished with errors (see above).')
    sys.exit(code)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        fail('Stopped.')
