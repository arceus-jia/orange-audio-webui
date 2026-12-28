"""Local, versioned inventory. Only files declared by the workbench are considered."""
from pathlib import Path
import hashlib
import json
import threading

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((ROOT / 'app/models.json').read_text(encoding='utf-8'))
FILES = MANIFEST['files']
MODELS = MANIFEST['models']
verified = {}
verify_lock = threading.Lock()


def inspect_model(key, verify=False):
    entry = MODELS[key]
    total = 0
    bad = False
    for filename in entry['files']:
        size, digest = FILES[filename]
        total += size
        path = ROOT / 'models' / filename
        try:
            stat = path.stat()
            if not path.is_file() or stat.st_size != size:
                bad = True
                continue
            stamp = (stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino)
            if verify:
                with path.open('rb') as f:
                    verified[filename] = stamp, hashlib.file_digest(f, 'sha256').hexdigest() == digest
            if verified.get(filename) == (stamp, False):
                bad = True
        except OSError:
            bad = True
    # Shared dependencies alone do not constitute a partially installed model.
    primary = {'seed-v1': 'Seed-VC/DiT_seed_v2_uvit_whisper_small_wavenet_bigvgan_pruned.pth',
               'seed-v2': 'Seed-VC/v2/cfm_small.pth'}.get(key, entry['files'][0])
    state = 'ready' if not bad else 'broken'
    if bad and not (ROOT / 'models' / primary).exists():
        state = 'missing'
    return dict(state=state, size=round(total / 1e9, 2), archive=entry['archive'],
                version=entry['version'], vram=entry['vram'])


def inventory():
    return {k: inspect_model(k) for k in MODELS}


def available(key, settings):
    return (key in MODELS and key not in settings.get('disabled', [])
            and (not key.startswith('ace-') or settings.get('aceTerms') is True)
            and inspect_model(key)['state'] == 'ready')


six_stem_lock = threading.Lock()


def install_six_stem():
    """Install the optional checkpoint on an explicit local request."""
    from http.client import HTTPException
    from tempfile import NamedTemporaryFile
    from urllib.request import urlopen

    name, = MODELS['roformer']['files']
    size, expected = FILES[name]
    target = ROOT / 'models' / name
    with six_stem_lock:
        if inspect_model('roformer', verify=True)['state'] == 'ready':
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        for url in MODELS['roformer']['sources']:
            with NamedTemporaryFile(dir=target.parent, suffix='.partial', delete=False) as stream:
                part = Path(stream.name)
            try:
                digest = hashlib.sha256()
                with urlopen(url, timeout=15) as response, part.open('wb') as out:
                    while buf := response.read(1024 * 1024):
                        if out.tell() + len(buf) > size:
                            break
                        out.write(buf)
                        digest.update(buf)
                if part.stat().st_size == size and digest.hexdigest() == expected:
                    part.replace(target)
                    return
            except (OSError, HTTPException):
                continue
            finally:
                part.unlink(missing_ok=True)
    raise OSError('Six-stem model download failed')
