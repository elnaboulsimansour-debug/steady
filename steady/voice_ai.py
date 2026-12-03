"""AI voice clean-up (7.0): a small neural speech enhancer that runs on this computer.

Model: GTCRN (Rong et al., ICASSP 2024; MIT licence), 0.5 MB, trained on the DNS3 noisy-speech set. It works on
16 kHz speech in the frequency domain (512-point STFT, hop 256, square-root Hann window), one frame at a time
with its own memory, so it streams through any length at many times real time on a CPU.

Speech above 8 kHz (air, sibilance) is not in the model's world, so it is added back from the original - but only
as loud as the model judged the speech to be in its own top band, frame by frame: hiss goes, breath and "s" stay."""
import os

import numpy as np

SR_MODEL = 16000
N_FFT, HOP = 512, 256
_MODEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "models", "gtcrn_voice.onnx")
_sess = None


def available():
    if not os.path.isfile(_MODEL):
        return False
    try:
        import onnxruntime  # noqa
        return True
    except Exception:
        return False


def _session():
    global _sess
    if _sess is None:
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.intra_op_num_threads = 1                      # one frame at a time: threads only add overhead
        so.inter_op_num_threads = 1
        _sess = ort.InferenceSession(_MODEL, so, providers=["CPUExecutionProvider"])
    return _sess


def _resample(x, sr_in, sr_out):
    if sr_in == sr_out:
        return x.astype(np.float32)
    from math import gcd
    from scipy.signal import resample_poly
    g = gcd(int(sr_in), int(sr_out))
    return resample_poly(x, int(sr_out) // g, int(sr_in) // g).astype(np.float32)


def _win():
    return np.sqrt(np.hanning(N_FFT + 1)[:-1]).astype(np.float32)      # periodic sqrt-Hann, as torch.hann_window


def _stft(x):
    w = _win()
    pad = N_FFT // 2
    xp = np.pad(x, (pad, pad), mode="reflect")
    n = 1 + (len(xp) - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n)[:, None]
    return np.fft.rfft(xp[idx] * w, axis=1)                             # (frames, 257)


def _istft(S, length):
    w = _win()
    frames = np.fft.irfft(S, n=N_FFT, axis=1).astype(np.float32) * w
    n = S.shape[0]
    out = np.zeros(N_FFT + HOP * (n - 1), np.float32)
    norm = np.zeros_like(out)
    for i in range(n):
        out[i * HOP:i * HOP + N_FFT] += frames[i]
        norm[i * HOP:i * HOP + N_FFT] += w * w
    out /= np.maximum(norm, 1e-6)
    pad = N_FFT // 2
    return out[pad:pad + length]


def enhance16(x16, progress=None, cancel=None):
    """Mono 16 kHz float -> (enhanced, noisy spectrum, enhanced spectrum)."""
    sess = _session()
    S = _stft(x16)
    conv = np.zeros([2, 1, 16, 16, 33], np.float32)
    tra = np.zeros([2, 3, 1, 1, 16], np.float32)
    inter = np.zeros([2, 1, 33, 16], np.float32)
    out = np.empty_like(S)
    mix = np.zeros([1, 257, 1, 2], np.float32)
    n = S.shape[0]
    for i in range(n):
        mix[0, :, 0, 0] = S[i].real
        mix[0, :, 0, 1] = S[i].imag
        enh, conv, tra, inter = sess.run(None, {"mix": mix, "conv_cache": conv, "tra_cache": tra, "inter_cache": inter})
        out[i] = enh[0, :, 0, 0] + 1j * enh[0, :, 0, 1]
        if i % 400 == 0:
            if cancel is not None and cancel():
                raise InterruptedError
            if progress is not None:
                progress(i / n)
    return _istft(out, len(x16)), S, out


def clean(buf, sr=48000, strength=1.0, progress=None, cancel=None):
    """buf (n, ch) float32 -> cleaned (n, ch). strength 0..1 mixes back some of the original."""
    buf = np.asarray(buf, np.float32)
    if buf.ndim == 1:
        buf = buf[:, None]
    n, ch = buf.shape
    mono = buf.mean(axis=1)
    x16 = _resample(mono, sr, SR_MODEL)
    y16, S, E = enhance16(x16, progress, cancel)
    y = _resample(y16, SR_MODEL, sr)[:n]
    if len(y) < n:
        y = np.pad(y, (0, n - len(y)))
    # the air above 8 kHz: from the original, gated by how much speech the model kept in 4-8 kHz
    if sr > 2 * SR_MODEL - 1:
        from scipy.signal import butter, sosfiltfilt
        band = slice(128, 257)                                      # 4-8 kHz bins
        g = (np.abs(E[:, band]) ** 2).sum(1) / np.maximum((np.abs(S[:, band]) ** 2).sum(1), 1e-9)
        g = np.clip(np.sqrt(g), 0.0, 1.0)
        k = np.ones(5, np.float32) / 5
        g = np.convolve(g, k, mode="same")                          # no flutter between frames
        t_frames = (np.arange(len(g)) * HOP) / SR_MODEL
        gain = np.interp(np.arange(n) / sr, t_frames, g).astype(np.float32)
        sos = butter(6, 7800, btype="highpass", fs=sr, output="sos")
        air = sosfiltfilt(sos, mono).astype(np.float32)
        y = y + air * gain
    s = float(np.clip(strength, 0.0, 1.0))
    out = np.repeat(y[:, None], ch, axis=1) * s + buf * (1 - s)
    peak = float(np.abs(out).max()) if out.size else 0.0
    if peak > 0.999:
        out *= 0.999 / peak
    if progress is not None:
        progress(1.0)
    return out.astype(np.float32)
