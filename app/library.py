"""Local, versioned inventory. Only files declared by the workbench are considered."""
from pathlib import Path
import hashlib
import json
import threading
from model_sources import GROOVA_WHEELS, JAPANESE, JAPANESE_SHA, JAPANESE_SIZE, convert_japanese, source_url

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((ROOT / 'app/models.json').read_text(encoding='utf-8'))
FILES = MANIFEST['files']
MODELS = MANIFEST['models']
if (ROOT / "runtime/python/python.exe").is_file():
    MODELS["groovamusic"]["files"].extend(GROOVA_WHEELS)
    FILES.update({name: entry[:2] for name, entry in GROOVA_WHEELS.items()})
verified = {}
verify_lock = threading.Lock()


def has_own_files(key):
    # Shared dependencies alone do not constitute a partially installed model.
    own = set(MODELS[key]['files'])
    for other, entry in MODELS.items():
        if other != key:
            own.difference_update(entry['files'])
    return any((ROOT / 'models' / name).is_file() for name in own)


def remove_model(key):
    """Remove only manifest files no other installed model needs."""
    names = set(MODELS[key]['files'])
    for other, entry in MODELS.items():
        if other != key and not names.isdisjoint(entry['files']) and has_own_files(other):
            names.difference_update(entry['files'])
    root = ROOT / 'models'
    paths = [root / name for name in names]
    # Check every path before deleting anything. Never follow links or junctions.
    for path in paths:
        if (not path.is_relative_to(root) or '..' in path.parts or path.is_symlink()
                or path.resolve() != path.absolute() or (path.exists() and not path.is_file())):
            raise OSError('Invalid model file')
    for path in paths:
        path.unlink(missing_ok=True)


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
    state = 'ready' if not bad else 'broken'
    if bad and not has_own_files(key):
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


class DownloadError(OSError):
    """Only these short error codes are returned to the browser."""


def remote_chunks(url):
    from http.client import HTTPException
    from urllib.request import urlopen

    try:
        with urlopen(url, timeout=15) as response:
            while buf := response.read(1024 * 1024):
                yield buf
    except (OSError, HTTPException) as exc:
        raise DownloadError('network') from exc


def download_file(name, target, progress, prefer_mirror=False):
    from tempfile import TemporaryDirectory

    size, expected = FILES[name]
    if name == JAPANESE:
        size, expected = JAPANESE_SIZE, JAPANESE_SHA
    original = source_url(name)
    urls = [original]
    if original.startswith('https://huggingface.co/') and not name.startswith('groovamusic/'):
        urls.append(original.replace('https://huggingface.co/', 'https://hf-mirror.com/'))
        if prefer_mirror:
            urls.reverse()
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as temp:
        part = Path(temp) / 'download.partial'
        for url in urls:
            try:
                digest = hashlib.sha256()
                progress(0)
                with part.open('wb') as out:
                    for buf in remote_chunks(url):
                        if out.tell() + len(buf) > size:
                            raise DownloadError('verification')
                        out.write(buf)
                        digest.update(buf)
                        progress(out.tell())
                if part.stat().st_size != size or digest.hexdigest() != expected:
                    raise DownloadError('verification')
                break
            except DownloadError:
                if url == urls[-1]:
                    raise
        if name == JAPANESE:
            converted = Path(temp) / 'model.safetensors'
            convert_japanese(part, converted)
            if not matches(converted, *FILES[name]):
                raise DownloadError('verification')
            part = converted
        part.replace(target)
        return url != original


def install_model(key, progress=lambda done, total: None):
    """Resolve only bundled manifest entries. Keep verified dependencies on retries."""
    names = MODELS[key]['files']
    sizes = {name: JAPANESE_SIZE if name == JAPANESE else FILES[name][0] for name in names}
    total = sum(sizes.values())
    done = 0
    prefer_mirror = False
    progress(done, total)
    for name in names:
        target = ROOT / 'models' / name
        if not matches(target, *FILES[name]):
            # Reuse the working source for this model instead of timing out on every file.
            prefer_mirror = download_file(name, target, lambda received: progress(done + received, total),
                                          prefer_mirror=prefer_mirror)
        done += sizes[name]
        progress(done, total)


install_lock = threading.Lock()
installation = {}


def start_install(key):
    """One background transfer at a time, independent of the GPU worker."""
    if not install_lock.acquire(blocking=False):
        return False
    installation.update(model=key, state='running', done=0, total=0, reason=None)

    def report(done, total):
        installation.update(done=done, total=total)

    def run():
        try:
            install_model(key, report)
            installation['state'] = 'done'
        except DownloadError as exc:
            installation.update(state='error', reason=str(exc))
        except OSError:
            installation.update(state='error', reason='storage')
        except Exception:
            installation.update(state='error', reason='installation')
        finally:
            install_lock.release()

    threading.Thread(target=run, daemon=True).start()
    return True
