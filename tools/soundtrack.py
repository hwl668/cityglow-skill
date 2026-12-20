"""Original, time-synced synth score, built with oscillators and filtered noise only."""

import wave

import numpy as np
from scipy import signal

RATE = 48000


def score(dest):
    n = 18 * RATE
    rng = np.random.default_rng(2209)
    stereo = np.zeros((n, 2))

    def mix(a, start, pan=0.0):
        i = round(start * RATE)
        j = min(len(a), n - i)
        lr = np.array([np.sqrt((1.0 - pan) / 2), np.sqrt((1.0 + pan) / 2)])
        stereo[i : i + j] += a[:j, None] * lr

    def key(midi, start, amp, length=3.0, pan=0.0, style="soft"):
        f = 440 * 2 ** ((midi - 69) / 12)
        t = np.arange(round(length * RATE)) / RATE
        phase = 2 * np.pi * t * f
        if style == "pad":
            envelope = (1.0 - np.exp(-1.7 * t)) * (1.0 - np.exp(-1.4 * (length - t))) ** 2
            v = 0.62 * np.sin(phase) + 0.24 * np.sin(phase * 1.002) + 0.14 * np.sin(phase * 1.999)
        elif style == "bass":
            envelope = (1.0 - np.exp(-28 * t)) * np.exp(-0.76 * t)
            v = 0.75 * np.sin(phase + 0.1) + 0.25 * np.sin(2 * phase)
        else:
            envelope = (1.0 - np.exp(-64 * t)) * np.exp(-1.42 * t)
            v = (
                np.sin(phase)
                + 0.4 * np.sin(2.002 * phase) * np.exp(-2.1 * t)
                + 0.145 * np.sin(3.006 * phase) * np.exp(-4 * t)
            )
            v += 0.026 * np.sin(5.42 * phase) * np.exp(-7 * t)
        taper = np.minimum(1.0, (length - t) * 7)
        mix(v * envelope * amp * taper, start, pan)

    # Six-beat phrases. The upper line rises when the square blocks light up.
    for pos, notes in [
        (0, [38, 50, 57, 64, 65]),
        (4.5, [34, 50, 53, 57, 60]),
        (9, [41, 48, 55, 57, 64]),
        (13.5, [36, 48, 55, 62, 64]),
    ]:
        for k, note in enumerate(notes):
            key(note, pos + 0.033 * k, 0.103 if not k else 0.043, 5.7, (k % 2 - 0.5) * 0.65, "pad")
        key(notes[0], pos + 0.10, 0.117, 3.7, 0.0, "bass")
        key(notes[0] + 12, pos + 0.14, 0.084, 3.2, -0.1)
    notes = [
        (0.26, 69, 0.158),
        (0.99, 76, 0.079),
        (2.33, 72, 0.121),
        (3.05, 69, 0.060),
        (4.51, 65, 0.118),
        (5.62, 69, 0.131),
        (6.37, 72, 0.088),
        (7.12, 74, 0.075),
        (7.87, 76, 0.10),
        (8.64, 79, 0.097),
        (9.02, 81, 0.136),
        (9.77, 76, 0.082),
        (10.51, 72, 0.12),
        (11.63, 69, 0.091),
        (12.38, 72, 0.116),
        (13.51, 67, 0.142),
        (14.62, 74, 0.095),
        (15.36, 76, 0.085),
        (16.51, 69, 0.089),
    ]
    for i, (sec, pitch, level) in enumerate(notes):
        key(pitch, sec, level, 3.8, (-1) ** i * 0.32)
        key(pitch + 12, sec + 0.043, 0.12 * level, 2.0, (-1) ** (i + 1) * 0.49)
        key(pitch, sec + 0.36, level * 0.18, 2.2, (-1) ** (i + 1) * 0.52)
    for sec, peak, lo, hi, vol in [
        (1.10, 2.28, 140, 1240, 0.019),
        (3.42, 4.74, 150, 1850, 0.010),
        (5.1, 6.19, 900, 3300, 0.006),
        (7.33, 9.26, 95, 900, 0.025),
        (13.45, 15.47, 88, 640, 0.019),
    ]:
        t = np.arange(int((peak - sec) * 2 * RATE)) / RATE
        air = signal.sosfilt(
            signal.butter(3, [lo, hi], btype="bandpass", fs=RATE, output="sos"),
            rng.standard_normal(len(t)),
        )
        air *= vol / air.std()
        mix(air * (np.sin(np.pi * t / t[-1]) ** 2.5), sec, 0.15)
    for i in range(2):
        t = np.arange(2 * RATE) / RATE
        decay = (1 - np.exp(-33 * t)) * np.exp(-3.1 * t)
        impulse = decay * rng.normal(size=len(t))
        impulse *= 0.235 / np.sqrt(np.sum(impulse**2))
        stereo[:, i] += signal.fftconvolve(stereo[:, i], impulse)[:n]
    t = np.arange(n) / RATE
    fade = (
        np.sin(np.minimum(1, t / 0.21) * np.pi / 2) ** 2
        * np.sin(np.minimum(1, (18.0 - t) / 1.22) * np.pi / 2) ** 2
    )
    stereo *= fade[:, None]
    stereo *= 0.68 / max(abs(stereo.min()), stereo.max())
    with wave.open(str(dest), "wb") as wav:
        wav.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
        wav.writeframes((32767 * stereo).astype("<i2").tobytes())
