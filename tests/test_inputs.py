import unittest
import sys
from tempfile import TemporaryDirectory
from pathlib import Path
from shutil import copyfile
from unittest.mock import Mock, patch

app = Path(__file__).resolve().parents[1]/'app'
sys.path.insert(0,str(app))
import worker
from launch import preferences

class TestInputs(unittest.TestCase):
    def test_catalog(self):
        self.assertEqual(set(worker.CATALOG),{'f5','f5-ja','seed-v1','seed-v2','qwen-0.6B','qwen-1.7B',
                                             'qwen-0.6B-custom','qwen-1.7B-custom','ace-q4','ace-q8','sheetsage2','moss','bandit','roformer',
                                             'denoise','isolate','restore','qwen-1.7B-design','groovamusic'})
        with self.assertRaises(worker.InputError):worker.validate({'model':'dots'})

    def test_preferences(self):
        saved = dict(edit='f5-ja', speak='f5', tts='dots')
        actual = preferences(dict(selected=saved, wait=800, auto=False, idle=0, text='private'))
        self.assertEqual(actual, dict(disabled=[], autoUpdates=True, aceTerms=False, language="zh", remember=True, idle=0, selected={'edit':'f5-ja'}))
        defaults = preferences(dict(remember=False, selected=saved, idle=-5, wait=999))
        self.assertEqual((defaults['selected'], defaults['idle']), ({}, 10))

        self.assertFalse(preferences({"autoUpdates": False})["autoUpdates"])
        legacy = preferences(dict(auto=True, wait=0, language="en"))
        self.assertEqual(legacy, preferences(dict(language="en")))

    def test_score_modes(self):
        base = dict(model="ace-q4", caption="Jazz")
        abc = "X:1\nK:C\nC D E F|"
        self.assertEqual(worker.validate(dict(base, music_mode="score", abc=abc))["abc"], abc)
        self.assertTrue(worker.validate(dict(base, music_mode="compose"))["compose"])
        for raw in ["", "C D E F", abc + "\n" + abc, abc + "</abc>"]:
            with self.assertRaises(worker.InputError):
                worker.validate(dict(base, music_mode="score", abc=raw))

    def test_form(self):
        self.assertEqual(worker.validate(dict(model='f5', after='好', seed='0'))['seed'],0)
        self.assertEqual(worker.validate(dict(model='qwen-1.7B', text='你好'))['ref_text'],'')
        for model,params in [('qwen-0.6B', {'text':'   '}), ('seed-v1',{'length':'nan'}),
                             ('seed-v2',{'style':'invalid'}),('f5',{'after':'你好','steps':'9.1'})]:
            with self.assertRaises(worker.InputError):worker.validate(dict(model=model,**params))

    def test_custom_voice(self):
        for size in ('0.6B', '1.7B'):
            model = 'qwen-' + size + '-custom'
            form = dict(model=model, text='你好', instruct='语气轻松')
            params = worker.validate(form)
            self.assertEqual(params['speaker'], 'Vivian')
            self.assertEqual(params.get('instruct'), '语气轻松' if size == '1.7B' else None)
            with TemporaryDirectory() as tmp:
                worker.prepare(Path(tmp), params)
            for invalid in (dict(speaker='invalid'), dict(text='  ')):
                with self.assertRaises(worker.InputError):
                    worker.validate({**form, **invalid})

    def test_voice_design(self):
        form = dict(model="qwen-1.7B-design", text="欢迎收听晚间节目。", instruct="温暖低沉的女声")
        p = worker.validate(form)
        self.assertTrue(0 <= p["seed"] <= 2147483647)
        self.assertEqual(worker.validate(dict(form, seed="0"))["seed"], 0)
        with TemporaryDirectory() as tmp:
            worker.prepare(Path(tmp), p)
        for invalid in (dict(text=" "), dict(text="字"*161), dict(instruct=" "), dict(seed="-1")):
            with self.assertRaises(worker.InputError):
                worker.validate({**form, **invalid})

    def test_design_uses_description_without_reference(self):
        import inference
        model, sf, transformers = Mock(), Mock(), Mock()
        model.generate_voice_design.return_value = (["wave"], 24000)
        params = worker.validate(dict(model="qwen-1.7B-design", text="你好", instruct="温暖的声音",
                                      language="Chinese", seed="12", temperature="0.8"))
        with patch.dict(sys.modules, soundfile=sf, transformers=transformers), \
                patch.object(inference, "load_qwen", return_value=model):
            inference.run_qwen(Path("job"), params)
        transformers.set_seed.assert_called_once_with(12)
        model.generate_voice_design.assert_called_once_with(text="你好", instruct="温暖的声音",
                                                            language="Chinese", temperature=0.8)
        sf.write.assert_called_once_with(Path("job/render.wav"), "wave", 24000)

    def test_groova_direct_evaluation(self):
        form = dict(model="groovamusic", caption="Jazz trio", seed="0")
        p = worker.validate(form)
        self.assertEqual((p["lyrics"], p["cot"], p["num_inference_steps"], p["seed"]), ("", "off", 40, 0))
        for invalid in (dict(music_mode="cover"), dict(abc="X:1"), dict(cot="invalid"),
                        dict(duration_sec="241"), dict(num_inference_steps="0")):
            with self.assertRaises(worker.InputError):
                worker.validate({**form, **invalid})

    def test_music(self):
        for name in ("ace-q4", "ace-q8"):
            p = worker.validate({"model":name,"caption":"Piano","lyrics":"","duration_sec":"15","seed":"0"})
            self.assertEqual((p["duration_sec"],p["seed"]), (15,0))
            for bad in [{"duration_sec": "1"}, {"lyrics": "a"*3001}, {"caption": " "}, {"seed":"1.3"}]:
                with self.assertRaises(worker.InputError):
                    worker.validate({"model":name, "caption":"jazz", **bad})

    def test_music_options(self):
        defaults = dict(language="auto", loop_depth="2", num_inference_steps=15, sampler_mode="ab3")
        for name in ("ace-q4", "ace-q8"):
            form = dict(model=name, caption="Acoustic pop")
            params = worker.validate(form)
            self.assertEqual({k: params[k] for k in defaults}, defaults)
            for mode in ("free", "compose", "score"):
                params = worker.validate(dict(form, music_mode=mode, abc="X:1\nK:C\nC D E F|",
                                              language="ja", loop_depth="3", num_inference_steps="21",
                                              sampler_mode="euler"))
                self.assertEqual([params[k] for k in defaults], ["ja", "3", 21, "euler"])
            for bad in (dict(language="invalid"), dict(loop_depth="4"), dict(sampler_mode="other"),
                        dict(num_inference_steps="0"), dict(num_inference_steps="65"),
                        dict(num_inference_steps="1.5"), dict(num_inference_steps="nan")):
                with self.assertRaises(worker.InputError):
                    worker.validate({**form, **bad})

    def test_inventory(self):
        import library
        from unittest.mock import patch
        import hashlib
        self.assertEqual(library.MODELS.keys(), worker.CATALOG.keys())
        with TemporaryDirectory() as tmp, patch.object(library, "ROOT", Path(tmp)):
            path=Path(tmp)/"models/ace/demo"
            path.parent.mkdir(parents=True)
            with patch.dict(library.MODELS["ace-q4"], files=["ace/demo"]), patch.dict(
                library.FILES, {"ace/demo": [3, hashlib.sha256(b'abc').hexdigest()]}):
                self.assertEqual(library.inspect_model("ace-q4")["state"],"missing")
                path.write_bytes(b"x")
                self.assertEqual(library.inspect_model("ace-q4")["state"],"broken")
                path.write_bytes(b"abc")
                self.assertEqual(library.inspect_model("ace-q4",True)["state"],"ready")
                self.assertFalse(library.available("ace-q4",preferences({})))
                self.assertTrue(library.available("ace-q4",preferences(dict(aceTerms=True))))
                self.assertFalse(library.available("ace-q4",preferences(dict(aceTerms=True,disabled=["ace-q4"]))))
                path.write_bytes(b"bad")
                self.assertEqual(library.inspect_model("ace-q4",True)["state"],"broken")
                path.unlink()
                self.assertEqual(library.inspect_model("ace-q4")["state"],"missing")

    def test_clip(self):
        for model,a,b in [('f5',1.1,1.11),('f5',5,4),('f5-ja',1,10)]:
            with TemporaryDirectory() as tmp:
                job=Path(tmp)
                copyfile(app/'web/basic_ref_zh.wav',job/'source.input')
                with self.assertRaisesRegex(worker.InputError,'选区'):
                    worker.prepare(job,dict(model=model,start=a,end=b))

    def test_audio(self):
        with TemporaryDirectory() as tmp:
            job=Path(tmp)
            (job/'source.input').write_bytes(b'not audio')
            with self.assertRaisesRegex(worker.InputError,'无法读取'):
                worker.prepare(job,dict(model='f5',start=1,end=2))

if __name__=='__main__':unittest.main()
