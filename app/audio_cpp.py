"""Audio generation, transcription, separation and repair via the in-process audio.cpp 0.9.9 library."""
from ctypes import (CDLL, POINTER, Structure, byref, c_char_p, c_float, c_int,
                    c_int64, c_size_t, c_void_p, string_at)
from functools import cache
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Backend(Structure):
    _fields_ = [('name', c_char_p), ('device', c_int), ('threads', c_int)]


class Config(Structure):
    _fields_ = [(key, c_char_p) for key in ('family', 'config', 'weight', 'spec')]


def bind(lib, name, result, *args):
    fn = getattr(lib, 'audiocpp_' + name)
    fn.argtypes, fn.restype = args, result
    return fn


class AudioModel:
    def __init__(self, library, weight, name, backend=b'cuda'):
        lib = self.lib = CDLL(str(library))
        handle, string = c_void_p, c_char_p
        ref = POINTER(handle)
        self.error = bind(lib, 'last_error', string)
        create = bind(lib, 'registry_create', c_int, string, ref)
        load = bind(lib, 'model_load', c_int, handle, string, POINTER(Config), handle, ref)
        options_new = bind(lib, 'options_create', handle)
        set_option = bind(lib, 'options_set', c_int, handle, string, string)
        session = bind(lib, 'session_create', c_int, handle, string, string, POINTER(Backend), handle, ref)
        self.turn_count = bind(lib, 'result_speaker_turn_count', c_size_t, handle)
        self.turn = bind(lib, 'result_speaker_turn', c_int, handle, c_size_t, POINTER(c_int64),
                         POINTER(c_int64), POINTER(string), POINTER(c_float), POINTER(string))
        self.stream_count = bind(lib, 'result_named_audio_count', c_size_t, handle)
        self.stream = bind(lib, 'result_named_audio', c_int, handle, c_size_t, POINTER(string),
                           POINTER(POINTER(c_float)), POINTER(c_size_t), POINTER(c_int), POINTER(c_int))
        self.request = bind(lib, 'request_create', handle)
        self.set_text = bind(lib, 'request_set_text', c_int, handle, string, string)
        self.set_option = bind(lib, 'request_set_option', c_int, handle, string, string)
        self.set_audio = bind(lib, 'request_set_audio', c_int, handle, POINTER(c_float), c_size_t, c_int, c_int)
        self.count = bind(lib, 'result_artifact_count', c_size_t, handle)
        self.artifact = bind(lib, 'result_artifact', c_int, handle, c_size_t, POINTER(c_int),
                             POINTER(string), ref, POINTER(c_size_t))
        self.run = bind(lib, 'session_run', c_int, handle, handle, ref)
        self.audio = bind(lib, 'result_audio', c_int, handle, POINTER(POINTER(c_float)),
                          POINTER(c_size_t), POINTER(c_int), POINTER(c_int))
        for kind in ('model', 'registry', 'session', 'options', 'request', 'result'):
            bind(lib, kind + '_free', None, handle)
        reg, model, opts = handle(), handle(), options_new()
        self.session = handle()
        try:
            self.check(create(None, byref(reg)))
            if name == 'moss':
                family, task = b'moss_transcribe_diarize', b'asr'
            elif name in ('denoise', 'restore', 'isolate'):
                family, task = (b'voice_isolator' if name == 'isolate' else b'mossformer2'), b's2s'
            elif name == 'roformer':
                family, task = b'bs_roformer', b'sep'
            elif name == 'sheetsage2':
                family, task = b'sheetsage2', b'midi'
                self.check(set_option(opts, b'attention_tile_rows', b'256'))
            else:
                family, task = b'ace_music', b'gen'
                self.check(set_option(opts, b'mem_saver_level', b'1'))
            self.check(load(reg, str(weight).encode(), byref(Config(family)), None, byref(model)))
            self.check(session(model, task, b'offline', byref(Backend(backend, 0, 6)), opts, byref(self.session)))
        finally:
            lib.audiocpp_options_free(opts)
            lib.audiocpp_model_free(model)
            lib.audiocpp_registry_free(reg)

    def check(self, code):
        if code:
            raise RuntimeError(self.error().decode('utf-8', errors='replace'))

    def close(self):
        if self.session:
            self.lib.audiocpp_session_free(self.session)
            self.session = None

    def score(self, result):
        for i in range(self.count(result)):
            kind, name, data, size = c_int(), c_char_p(), c_void_p(), c_size_t()
            self.check(self.artifact(result, i, byref(kind), byref(name), byref(data), byref(size)))
            if data and 0 < size.value <= 256 * 1024:
                value = string_at(data, size.value)
                if b'K:' in value:
                    return value.decode('utf-8-sig').strip()
        raise ValueError('No ABC score returned')

    def speech(self, result, rate, frames):
        turns = []
        for i in range(self.turn_count(result)):
            start, end = c_int64(), c_int64()
            speaker, confidence, words = c_char_p(), c_float(), c_char_p()
            self.check(self.turn(result, i, byref(start), byref(end), byref(speaker),
                                 byref(confidence), byref(words)))
            begin = max(0, round(start.value * 1000 / rate))
            finish = round(min(end.value, frames) * 1000 / rate)
            text = (words.value or b'').decode().strip()
            if text and finish > begin:
                turns.append(dict(start=begin, end=finish, speaker=(speaker.value or b'').decode(), text=text))
        return turns

    def separate(self, path):
        import numpy as np
        import soundfile as sf
        pcm, rate = sf.read(path, dtype='float32', always_2d=True)
        req, result = self.request(), c_void_p()
        try:
            self.check(self.set_audio(req, pcm.ctypes.data_as(POINTER(c_float)), len(pcm), rate, pcm.shape[1]))
            self.check(self.run(self.session, req, byref(result)))
            tracks = {}
            for i in range(self.stream_count(result)):
                key, samples = c_char_p(), POINTER(c_float)()
                frames, hz, channels = c_size_t(), c_int(), c_int()
                self.check(self.stream(result, i, byref(key), byref(samples), byref(frames), byref(hz), byref(channels)))
                if not samples or (frames.value, hz.value, channels.value) != (len(pcm), rate, 2):
                    raise ValueError('Invalid RoFormer output')
                tracks[key.value.decode()] = np.ctypeslib.as_array(samples, shape=pcm.shape).copy()
            return tracks
        finally:
            self.lib.audiocpp_result_free(result)
            self.lib.audiocpp_request_free(req)

    def repair(self, source, target):
        import numpy as np
        import soundfile as sf
        pcm, rate = sf.read(source, dtype='float32')
        if rate != 48000 or pcm.ndim != 1:
            raise ValueError('Expected 48 kHz mono speech')
        req, result = self.request(), c_void_p()
        try:
            self.check(self.set_audio(req, pcm.ctypes.data_as(POINTER(c_float)), len(pcm), rate, 1))
            self.check(self.run(self.session, req, byref(result)))
            samples, frames, hz, channels = POINTER(c_float)(), c_size_t(), c_int(), c_int()
            self.check(self.audio(result, byref(samples), byref(frames), byref(hz), byref(channels)))
            if (not samples or not frames.value or channels.value != 1 or hz.value != rate
                    or abs(frames.value - len(pcm)) > 256):
                raise ValueError('Invalid speech repair output')
            out = np.ctypeslib.as_array(samples, shape=(frames.value,))
            if not np.isfinite(out).all():
                raise ValueError('Non-finite speech repair output')
            # SR may omit the last partial hop. Keep the original timeline for A/B playback.
            if len(out) < len(pcm):
                out = np.pad(out, (0, len(pcm) - len(out)))
            sf.write(target, out[:len(pcm)] / max(1., np.max(np.abs(out))), rate, subtype='PCM_16')
        finally:
            self.lib.audiocpp_result_free(result)
            self.lib.audiocpp_request_free(req)

    def transcribe(self, path, *, speech=False):
        import soundfile as sf
        pcm, rate = sf.read(path, dtype='float32', always_2d=True)
        req, result = self.request(), c_void_p()
        try:
            self.check(self.set_audio(req, pcm.ctypes.data_as(POINTER(c_float)), len(pcm), rate, pcm.shape[1]))
            self.check(self.run(self.session, req, byref(result)))
            if speech:
                return self.speech(result, rate, len(pcm))
            return self.score(result)
        finally:
            self.lib.audiocpp_result_free(result)
            self.lib.audiocpp_request_free(req)

    def generate(self, path, params):
        import numpy as np
        import soundfile as sf
        req, result = self.request(), c_void_p()
        try:
            self.check(self.set_text(req, params['caption'].encode(), None))
            for key in ('duration_sec', 'seed', 'lyrics', 'language', 'loop_depth',
                        'num_inference_steps', 'sampler_mode'):
                if params[key] != '':
                    self.check(self.set_option(req, key.encode(), str(params[key]).encode()))
            if params.get('compose'):
                self.check(self.set_option(req, b'stop_after', b'abc'))
            elif params.get('abc'):
                self.check(self.set_option(req, b'abc', params['abc'].encode()))
            self.check(self.run(self.session, req, byref(result)))
            if params.get('compose'):
                return self.score(result)
            samples, frames, rate, channels = POINTER(c_float)(), c_size_t(), c_int(), c_int()
            self.check(self.audio(result, byref(samples), byref(frames), byref(rate), byref(channels)))
            if not samples or not frames.value or channels.value != 2 or rate.value != 48000:
                raise ValueError('Invalid ACE audio')
            pcm = np.ctypeslib.as_array(samples, shape=(frames.value * 2,)).reshape(-1, 2)
            if not np.isfinite(pcm).all() or np.max(np.abs(pcm)) < 0.00001:
                raise ValueError('Empty or non-finite ACE audio')
            sf.write(path, pcm, rate.value, subtype='PCM_16')
        finally:
            self.lib.audiocpp_result_free(result)
            self.lib.audiocpp_request_free(req)


@cache
def load_audio_model(name):
    import atexit
    import json
    # The worker owns one model. Relative ASCII file names also work in CJK install paths.
    os.chdir(ROOT)
    engine = ROOT / 'runtime/ace'
    import torch
    if os.name == "nt":
        cuda = Path(torch.__file__).parent / "lib"
        os.environ["PATH"] = os.pathsep.join((str(engine), str(cuda), os.environ["PATH"]))
        for folder in (engine, cuda):
            atexit.register(os.add_dll_directory(str(folder)).close)
    library = engine / ("audiocpp.dll" if os.name == "nt" else "libaudiocpp.so")
    if not library.is_file():
        raise FileNotFoundError("Run install.py to install audio.cpp")
    models = json.loads((ROOT / 'app/models.json').read_text(encoding='utf-8'))['models']
    model = AudioModel(library, Path('models') / models[name]['files'][0], name)
    atexit.register(model.close)
    return model
