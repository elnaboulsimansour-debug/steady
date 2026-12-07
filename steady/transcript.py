"""Semantic cutting: transcript <-> timeline. Delete words -> the matching frames are ripple-deleted.

Transcription runs LOCALLY with faster-whisper (Whisper) when installed; the model downloads once, then works offline.
Dead air is found separately from the audio itself (ffmpeg silencedetect), so 'Purge fillers' works for pauses even
without a speech model."""
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass

from .core import ffmpeg_path

FILLERS = {"um", "umm", "ummm", "uh", "uhh", "uhm", "er", "err", "erm", "ah", "ahh", "eh", "hmm", "hm", "mm", "mmm", "mhm", "uh-huh"}
AGGRESSIVE = {"like", "basically", "literally", "actually", "so", "right"}
PROMPT = "Umm, uh, so, like, you know, ah, I mean, hmm, er, uh-huh."          # makes Whisper KEEP the ums and ahs


@dataclass
class Word:
    text: str
    start: float
    end: float
    deleted: bool = False
    kind: str = "word"          # word | filler | pause


class Transcript:
    def __init__(self, path, words):
        self.path, self.words = path, words

    def mark_fillers(self, aggressive=False):
        bad = FILLERS | (AGGRESSIVE if aggressive else set())
        n = 0
        for w in self.words:
            t = re.sub(r"[^a-z\-']", "", w.text.lower())
            if w.kind == "word" and t in bad:
                w.kind, w.deleted, n = "filler", True, n + 1
            elif w.kind == "filler":
                w.deleted, n = True, n + 1
        return n

    def add_pauses(self, min_gap=0.7, keep=0.25):
        """Insert [pause] tokens for dead air between words; marks the excess (gap - keep) deleted."""
        out, n = [], 0
        for i, w in enumerate(self.words):
            out.append(w)
            if i + 1 < len(self.words) and w.kind != "pause":
                nxt = self.words[i + 1]
                g = nxt.start - w.end
                if g >= min_gap:
                    out.append(Word(f"[pause {g:.1f}s]", w.end + keep / 2, nxt.start - keep / 2, True, "pause"))
                    n += 1
        self.words = out
        return n

    def purge(self, min_gap=0.7, keep=0.25, aggressive=False):
        return dict(fillers=self.mark_fillers(aggressive), pauses=self.add_pauses(min_gap, keep))

    def delete(self, i, j=None):
        for w in self.words[i:(j if j is not None else i) + 1]:
            w.deleted = True

    def restore(self, i, j=None):
        for w in self.words[i:(j if j is not None else i) + 1]:
            w.deleted = False

    def spans(self, pad=0.02):
        """Merged source-time spans to remove."""
        out = []
        for w in self.words:
            if w.deleted:
                a, b = w.start + (0 if w.kind == "pause" else -pad), w.end + (0 if w.kind == "pause" else pad)
                if out and a <= out[-1][1] + 0.01:
                    out[-1][1] = max(out[-1][1], b)
                else:
                    out.append([a, b])
        return [(a, b) for a, b in out]

    def words_in(self, lo, hi):
        return [w for w in self.words if lo <= (w.start + w.end) / 2 < hi]


def silence_spans(path, db=-35, min_dur=0.6):
    """Dead-air spans straight from the audio (works with no speech model)."""
    ff = ffmpeg_path()
    r = subprocess.run([ff, "-hide_banner", "-i", path, "-af", f"silencedetect=noise={db}dB:d={min_dur}", "-f", "null", "-"],
                       capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    return list(zip(starts, ends[:len(starts)] if len(ends) >= len(starts) else ends + [starts[-1] + min_dur] * (len(starts) - len(ends))))


def whisper_available():
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:
        return False


# ------------------------------------------------------------------------------------------ the speech models
# Caption language -> model: English speech uses the small English-only model, every other language (or
# "detect") the multilingual one. Sizes are what the download weighs, shown before it starts.
CAPTION_LANGS = [("app", "Same as Steady's language"), ("auto", "Detect automatically"), ("en", "English"),
                 ("ar", "Arabic"), ("fr", "French"), ("es", "Spanish"), ("de", "German"), ("it", "Italian"),
                 ("pt", "Portuguese"), ("tr", "Turkish"), ("ru", "Russian"), ("hi", "Hindi"), ("ur", "Urdu")]
MODEL_REPO = {"tiny.en": "Systran/faster-whisper-tiny.en", "base.en": "Systran/faster-whisper-base.en",
              "small.en": "Systran/faster-whisper-small.en", "tiny": "Systran/faster-whisper-tiny",
              "base": "Systran/faster-whisper-base", "small": "Systran/faster-whisper-small"}
MODEL_MB = {"tiny.en": 75, "tiny": 75, "base.en": 145, "base": 145, "small.en": 484, "small": 484}
MODEL_FILES = [("config.json", True), ("model.bin", True), ("tokenizer.json", True), ("vocabulary.txt", False),
               ("vocabulary.json", False), ("preprocessor_config.json", False)]
MODELS_HOME = os.path.join(os.path.expanduser("~"), ".steady", "models", "whisper")


def speech_lang(setting, ui_lang):
    """The language captions listen for: 'app' follows Steady's language; 'auto' means detect."""
    if not setting or setting == "app":
        return ui_lang or "en"
    return setting


def model_for(lang, model_setting="auto"):
    if model_setting and model_setting not in ("auto", ""):
        return model_setting
    return "base.en" if lang == "en" else "small"


def find_model(model):
    """A folder that holds this model, or None: Steady's own models folder, then a copy faster-whisper put in the
    Hugging Face cache earlier."""
    d = os.path.join(MODELS_HOME, model)
    if os.path.isfile(os.path.join(d, "model.bin")) and os.path.isfile(os.path.join(d, "config.json")):
        return d
    repo = MODEL_REPO.get(model, "")
    hub = os.path.join(os.environ.get("HF_HOME", os.path.join(os.path.expanduser("~"), ".cache", "huggingface")), "hub",
                       "models--" + repo.replace("/", "--"), "snapshots")
    if repo and os.path.isdir(hub):
        for snap in sorted(os.listdir(hub), reverse=True):
            q = os.path.join(hub, snap)
            if os.path.isfile(os.path.join(q, "model.bin")):
                return q
    return None


def download_model(model, progress=None, cancel=None, base="https://huggingface.co"):
    """Fetch the model files into ~/.steady/models/whisper/<model>, reporting progress 0..1 by bytes. Partial files
    are kept as .part and replaced only when complete, so a cancelled or failed download never leaves a broken
    model behind."""
    import urllib.error
    import urllib.request
    repo = MODEL_REPO[model]
    d = os.path.join(MODELS_HOME, model)
    os.makedirs(d, exist_ok=True)
    total = MODEL_MB.get(model, 200) * 1024 * 1024
    got = 0
    for name, required in MODEL_FILES:
        dest = os.path.join(d, name)
        if os.path.isfile(dest):
            got += os.path.getsize(dest)
            continue
        url = f"{base}/{repo}/resolve/main/{name}"
        req = urllib.request.Request(url, headers={"User-Agent": "Steady"})
        try:
            r = urllib.request.urlopen(req, timeout=30)
        except urllib.error.HTTPError as e:
            if e.code == 404 and not required:
                continue
            raise
        part = dest + ".part"
        with r, open(part, "wb") as f:
            while True:
                if cancel and cancel():
                    raise InterruptedError
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                got += len(chunk)
                if progress:
                    progress(min(0.99, got / total))
        os.replace(part, dest)
    if not find_model(model):
        raise IOError("The speech model download is incomplete")
    if progress:
        progress(1.0)
    return d


class NoSpeechTrack(ValueError):
    """The file has no sound to listen to."""


def speech_audio(path):
    """The file's sound as 16 kHz mono float32 samples, decoded by Steady's own ffmpeg (what Whisper expects)."""
    import numpy as np
    d = tempfile.mkdtemp(prefix="steady_asr_")
    raw = os.path.join(d, "a.f32")
    try:
        r = subprocess.run([ffmpeg_path(), "-y", "-loglevel", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000",
                            "-f", "f32le", "-acodec", "pcm_f32le", raw], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0 or not os.path.isfile(raw) or os.path.getsize(raw) < 1600:   # under 0.025 s
            raise NoSpeechTrack("This file has no sound to turn into words.")
        return np.fromfile(raw, dtype=np.float32)
    finally:
        import shutil
        shutil.rmtree(d, ignore_errors=True)        # the old code left one WAV per run in the temp folder


class WhisperTranscriber:
    """Local Whisper via faster-whisper. model: a name (tiny.en / base.en / small) or a folder with the model.
    language: the spoken language ('auto' = detect; ignored by the English-only models)."""

    def __init__(self, model="base.en", root=None, language=None):
        from faster_whisper import WhisperModel
        self.model = model
        self.lang = None if language in (None, "", "auto") else language
        src = find_model(model) or model
        self.m = WhisperModel(src, device="auto", compute_type="int8", download_root=root)

    def __call__(self, path, progress=None, cancel=None):
        audio = speech_audio(path)
        english = self.model.endswith(".en")
        # Whisper gets the samples, not a file name: given a file it opens it with PyAV, and the PyAV in some
        # installs rejects the arguments faster-whisper passes ("unexpected keyword argument 'metadata_errors'")
        segs, info = self.m.transcribe(audio, word_timestamps=True, initial_prompt=PROMPT if english else None,
                                       language=None if english else self.lang,
                                       condition_on_previous_text=False, vad_filter=False)
        self.language = getattr(info, "language", "en")
        words = []
        for s in segs:
            if cancel and cancel():
                raise InterruptedError
            for w in (s.words or []):
                words.append(Word(w.word.strip(), float(w.start), float(w.end)))
            if progress and info.duration:
                progress(min(0.99, s.end / info.duration))
        return Transcript(path, words)


class ScriptTranscriber:
    """Deterministic stand-in (tests, demos): words from a script with given timings."""

    def __init__(self, script):
        self.script = script          # {path: [(text, start, end), ...]}

    def __call__(self, path, progress=None, cancel=None):
        return Transcript(path, [Word(t, a, b) for t, a, b in self.script[path]])


def apply_deletions(project, transcripts):
    """Ghost-cut: ripple-delete every deleted span from every clip (last to first so indices stay valid)."""
    removed = 0.0
    for ci in range(len(project.clusters) - 1, -1, -1):
        c = project.clusters[ci]
        tr = transcripts.get(c.take.path)
        if not tr:
            continue
        sp = tr.spans()
        before = c.length
        project.cut_spans(ci, sp)
        removed += before - sum(x.length for x in project.clusters if x.id == c.id) if False else 0.0
    return removed


def pick_model(setting, lang):
    """'auto': the small English model for English speech, the multilingual 'small' model otherwise
    (Arabic, Urdu, Hindi... need it; it downloads once, about 480 MB). `lang` is the caption language."""
    return model_for(lang, setting)


RTL_SCRIPTS = re.compile("[\u0590-\u08ff]")


def caption_lines(words, max_chars=38, max_dur=3.2, gap=0.55):
    """Words (text, start, end) -> caption lines (text, start, end).

    Speech is first cut into phrases at sentence ends and pauses; a phrase that is too long for one line is shared
    out over as few lines as needed with the lengths balanced (preferring to break after a comma), so captions
    never end on a lone word."""
    phrases, cur = [], []
    for w in words:
        t = w[0].strip()
        if not t:
            continue
        if cur and (w[1] - cur[-1][2] > gap):
            phrases.append(cur)
            cur = []
        cur.append((t, w[1], w[2]))
        if t[-1:] in ".!?؟":
            phrases.append(cur)
            cur = []
    if cur:
        phrases.append(cur)

    def text(ws):
        return re.sub(r"\s+([,.!?;:،؟])", r"\1", " ".join(x[0] for x in ws)).strip()

    lines = []
    for ph in phrases:
        total = len(text(ph))
        dur = ph[-1][2] - ph[0][1]
        k = max(1, -(-total // max_chars), int(dur // max_dur) + (1 if dur % max_dur > max_dur * 0.5 else 0))
        k = min(k, len(ph))
        if k == 1:
            lines.append([text(ph), ph[0][1], ph[-1][2]])
            continue
        target = total / k
        start, acc, made = 0, 0, 0
        for i, wd in enumerate(ph[:-1]):
            acc += len(wd[0]) + 1
            if made == k - 1:
                break
            comma = wd[0][-1:] in ",،;:"
            if (acc >= target * 0.92 or (comma and acc >= target * 0.6)) and len(ph) - (i + 1) >= 2:
                lines.append([text(ph[start:i + 1]), ph[start][1], wd[2]])
                start, acc, made = i + 1, 0, made + 1
        lines.append([text(ph[start:]), ph[start][1], ph[-1][2]])
    out = []
    for txt, a, b in lines:                       # a caption stays up long enough to read, and never overlaps
        out.append([txt, a, max(b, a + 0.9)])
    for i in range(len(out) - 1):
        out[i][2] = min(out[i][2], out[i + 1][1] - 0.02)
    return [tuple(x) for x in out]
