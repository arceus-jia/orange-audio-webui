"""Local, versioned inventory. Only files declared by the workbench are considered."""
from pathlib import Path
import hashlib
import json
import threading
from model_sources import JAPANESE, JAPANESE_SHA, JAPANESE_SIZE, convert_japanese, source_url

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


def sources():
    return {key: {name: source_url(name) for name in model['files']} for key, model in MODELS.items()}


def matches(path, size, digest):
    if not path.is_file() or path.stat().st_size != size:
        return False
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest() == digest


def download_file(name, target, progress):
    from http.client import HTTPException
    from tempfile import TemporaryDirectory
    from urllib.request import urlopen

    size, expected = FILES[name]
    if name == JAPANESE:
        size, expected = JAPANESE_SIZE, JAPANESE_SHA
    original = source_url(name)
    urls = [original]
    if original.startswith('https://huggingface.co/'):
        urls.append(original.replace('https://huggingface.co/', 'https://hf-mirror.com/'))
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as temp:
        part = Path(temp) / 'download.partial'
        for url in urls:
            try:
                digest = hashlib.sha256()
                with urlopen(url, timeout=30) as response, part.open('wb') as out:
                    while buf := response.read(1024 * 1024):
                        if out.tell() + len(buf) > size:
                            raise OSError('Oversized file')
                        out.write(buf)
                        digest.update(buf)
                        progress(out.tell())
                if part.stat().st_size == size and digest.hexdigest() == expected:
                    break
            except (OSError, HTTPException):
                continue
        else:
            raise OSError('Model download or verification failed')
        if name == JAPANESE:
            converted = Path(temp) / 'model.safetensors'
            convert_japanese(part, converted)
            if not matches(converted, *FILES[name]):
                raise OSError('F5 Japanese conversion failed verification')
            part = converted
        part.replace(target)


def install_model(key, progress=lambda done, total: None):
    """Resolve only bundled manifest entries. Keep verified dependencies on retries."""
    names = MODELS[key]['files']
    sizes = {name: JAPANESE_SIZE if name == JAPANESE else FILES[name][0] for name in names}
    total = sum(sizes.values())
    done = 0
    progress(done, total)
    for name in names:
        target = ROOT / 'models' / name
        if not matches(target, *FILES[name]):
            download_file(name, target, lambda received: progress(done + received, total))
        done += sizes[name]
        progress(done, total)


install_lock = threading.Lock()
installation = {}


def start_install(key):
    """One background transfer at a time, independent of the GPU worker."""
    if not install_lock.acquire(blocking=False):
        return False
    installation.update(model=key, state='running', done=0, total=0)

    def report(done, total):
        installation.update(done=done, total=total)

    def run():
        try:
            install_model(key, report)
            installation['state'] = 'done'
        except Exception:
            installation['state'] = 'error'
        finally:
            install_lock.release()

    threading.Thread(target=run, daemon=True).start()
    return True
