"""Acoustic FPV drone detector (heuristic prototype, no trained model).

It looks for a sustained "comb" of harmonics in the sound, which is the signature
of the propellers, and raises an alert when it lasts for about a second.

Usage:
    python detector.py demo              test with synthetic audio
    python detector.py wav file.wav      analyse a recording (16-bit PCM)
    python detector.py mic               listen to the microphone live
    python detector.py mic --channels 4  with 4 microphones in a cross (E, W, N, S)
    python detector.py system            listen to what the PC is playing (no microphone)
    python detector.py devices           list the audio inputs
Options for mic and system: --record saves each event to captures/ ; mic --mute disables the beep.
"""
import argparse
import queue
import sys
import wave
from collections import deque

import numpy as np

SR = 16000            # sampling rate, Hz
FRAME = SR // 2       # analysis window: 0.5 s
HOP = SR // 4         # one decision every 0.25 s
NFFT = 2048
F0_SEARCH = (70.0, 1600.0)  # range in which the fundamental is searched
F0_DRONE = 300.0      # below this it is assumed to be a voice or a combustion engine
HARMONICS = 5
SCORE_MIN = 7.0       # mean dB of the harmonics above the valleys (noise alone: about 4)
STRONG_DB = 6.0
STRONG_MIN = 3        # harmonics that must stand out clearly
VOTES = (3, 4)        # alarm if 3 of the last 4 windows are positive
SCORE_LONG = 6.0      # threshold on the spectrum averaged over the last 3 windows
SCORE_TRACK = 5.5     # threshold for not dropping a drone that was already being tracked
F0_JUMP = 0.12        # relative frequency change allowed between consecutive windows
TREND_DB = 1.5        # dB/s from which it is reported as approaching or moving away
SOUND_SPEED = 343.0
SILENT_LEVEL = -60.0  # dBFS; below this the input is considered to have no signal
MIC_RADIUS = 0.10     # distance from each microphone to the centre of the cross, m

_F0S = np.geomspace(*F0_SEARCH, 260)
_WINDOW = np.hanning(NFFT)


def spectrum(x):
    """Mean power spectrum of the window, in dB."""
    segs = np.lib.stride_tricks.sliding_window_view(x, NFFT)[:: NFFT // 2]
    p = (np.abs(np.fft.rfft(segs * _WINDOW, axis=1)) ** 2).mean(axis=0)
    return 10 * np.log10(p + 1e-12)


def contrast(db, f0):
    """How far the harmonics of f0 stand above the valleys between them.

    Returns (mean in dB, number of clear harmonics). Because each peak is compared
    with its neighbouring valleys, neither the spectral tilt nor the noise level
    matters, and the true fundamental beats its multiples and submultiples.
    """
    df = SR / NFFT
    diffs = []
    for k in range(1, HARMONICS + 1):
        f = k * f0
        if f * 1.03 + f0 / 2 >= SR / 2:
            break
        peak = db[int(f * 0.97 / df) : int(np.ceil(f * 1.03 / df)) + 1].max()
        valleys = []
        for g in (f - f0 / 2, f + f0 / 2):
            lo = int((g - 0.1 * f0) / df)
            hi = max(lo + 1, int(np.ceil((g + 0.1 * f0) / df)) + 1)
            valleys.append(db[lo:hi].mean())
        diffs.append(peak - np.mean(valleys))
    if len(diffs) < STRONG_MIN:
        return -99.0, 0
    diffs = np.array(diffs)
    return float(diffs.mean()), int((diffs > STRONG_DB).sum())


def best(db):
    """Best candidate in the spectrum: (score, clear harmonics, f0)."""
    return max(contrast(db, f) + (f,) for f in _F0S)


def is_drone(score, strong, f0, minimum=SCORE_MIN, clear=STRONG_MIN):
    return score >= minimum and strong >= clear and f0 >= F0_DRONE


def analyze(frame):
    """Returns (score, f0, is_drone) for an isolated mono window."""
    if np.sqrt(np.mean(frame ** 2)) < 1e-5:
        return 0.0, 0.0, False
    score, strong, f0 = best(spectrum(frame))
    return score, f0, is_drone(score, strong, f0)


def harmonic_level(db, f0):
    """Mean level (dB) of the harmonics of f0: it rises as the drone approaches."""
    df = SR / NFFT
    peaks = [db[int(k * f0 * 0.97 / df) : int(np.ceil(k * f0 * 1.03 / df)) + 1].max()
             for k in range(1, HARMONICS + 1) if k * f0 * 1.03 < SR / 2]
    return float(np.mean(peaks))


def gcc_delay(a, b, tau_max, interp=16):
    """Seconds by which signal a arrives after b (GCC-PHAT, 300-6000 Hz band)."""
    n = len(a) + len(b)
    r = np.fft.rfft(a, n) * np.conj(np.fft.rfft(b, n))
    r /= np.abs(r) + 1e-12
    f = np.fft.rfftfreq(n, 1 / SR)
    r[(f < 300) | (f > 6000)] = 0
    cc = np.fft.irfft(r, n * interp)
    m = int(interp * SR * tau_max) + 1
    cc = np.concatenate((cc[-m:], cc[: m + 1]))
    return (np.argmax(cc) - m) / (interp * SR)


def bearing(frame4):
    """Direction of the sound in degrees (0 = East, 90 = North). Channels: E, W, N, S."""
    tmax = 2 * MIC_RADIUS / SOUND_SPEED * 1.2
    t_ew = gcc_delay(frame4[:, 0], frame4[:, 1], tmax)
    t_ns = gcc_delay(frame4[:, 2], frame4[:, 3], tmax)
    return float(np.degrees(np.arctan2(-t_ns, -t_ew)) % 360)


class Detector:
    """Follows the drone from one window to the next.

    Besides the current window it uses two supports: the spectrum averaged over
    the last windows (detects weaker drones) and the frequency it was tracking
    (does not drop the drone because of one weak window). From the level of the
    harmonics it estimates whether the drone is approaching or moving away.
    """

    def __init__(self):
        self.votes = deque(maxlen=VOTES[1])
        self.spectra = deque(maxlen=3)
        self.levels = deque(maxlen=10)    # (time, harmonic level) of the positive windows
        self.track = None                 # base frequency being tracked
        self.lost = 0
        self.t = 0.0

    def step(self, frame):
        """frame: (FRAME,) or (FRAME, channels). Returns a dict with the result."""
        frame = np.atleast_2d(frame.T).T
        mono = frame.mean(axis=1)
        self.t += HOP / SR
        level = 20 * np.log10(np.sqrt(np.mean(frame ** 2)) + 1e-12)
        score, f0, positive, db = 0.0, 0.0, False, None
        if level > -100:
            db = spectrum(mono)
            self.spectra.append(db)
            score, strong, f0 = best(db)
            positive = is_drone(score, strong, f0)
            if not positive and self.track and is_drone(score, strong, f0, SCORE_TRACK, 2) \
                    and abs(np.log(f0 / self.track)) < F0_JUMP:
                positive = True
            if not positive and len(self.spectra) == 3:
                s3, st3, f3 = best(np.mean(self.spectra, axis=0))
                if is_drone(s3, st3, f3, SCORE_LONG):
                    score, f0, positive = s3, f3, True
        else:
            self.spectra.clear()
        if positive:
            self.track, self.lost = f0, 0
            self.levels.append((self.t, harmonic_level(db, f0)))
        else:
            self.lost += 1
            if self.lost > 4:
                self.track = None
                self.levels.clear()
        self.votes.append(positive)
        alarm = sum(self.votes) >= VOTES[0]
        trend = None
        if alarm and len(self.levels) >= 5:
            ts, ns = zip(*self.levels)
            trend = float(np.polyfit(ts, ns, 1)[0])
        b = bearing(frame) if alarm and frame.shape[1] >= 4 else None
        return {"score": score, "f0": f0, "alarm": alarm, "bearing": b, "level": level,
                "trend": trend}


def scan(x):
    det = Detector()
    for i in range(0, len(x) - FRAME + 1, HOP):
        yield (i + FRAME) / SR, det.step(x[i : i + FRAME])


# ---------- synthetic audio for the demo ----------

def _noise(n, rng):
    white = rng.standard_normal(n)
    low = np.cumsum(rng.standard_normal(n))
    low -= np.convolve(low, np.ones(800) / 800, mode="same")
    x = white + 0.5 * low / low.std()
    return x / x.std()


def _harmonic(f, rng, n_harm, decay=1.0):
    phase = 2 * np.pi * np.cumsum(f) / SR
    x = np.zeros(len(f))
    for k in range(1, n_harm + 1):
        if k * f.max() < SR / 2:
            x += np.sin(k * phase + rng.uniform(0, 6.28)) / k ** decay
    return x


def synth_drone(sec, rng, base=600.0):
    t = np.arange(int(sec * SR)) / SR
    throttle = base + 60 * np.sin(2 * np.pi * 0.2 * t + rng.uniform(0, 6.28))
    x = sum(_harmonic(throttle * (1 + 0.04 * (m - 1.5)), rng, 8) for m in range(4))
    return x / x.std()


def synth_voice(sec, rng):
    t = np.arange(int(sec * SR)) / SR
    f0 = 170 + 50 * np.sin(2 * np.pi * 0.7 * t) + 20 * np.sin(2 * np.pi * 2.3 * t)
    syllables = (np.sin(2 * np.pi * 3.5 * t) > -0.2).astype(float)
    x = _harmonic(f0, rng, 20, decay=1.2) * syllables
    return x / x.std()


def synth_motorcycle(sec, rng):
    t = np.arange(int(sec * SR)) / SR
    x = _harmonic(95 + 10 * np.sin(2 * np.pi * 0.3 * t), rng, 30, decay=0.7)
    return x / x.std()


def synth_tone(sec, rng):
    t = np.arange(int(sec * SR)) / SR
    x = np.sin(2 * np.pi * 1000 * t)
    return x / x.std()


def mix(signal, rng, snr_db):
    return signal * 10 ** (snr_db / 20) + _noise(len(signal), rng)


def _summary(x):
    res = list(scan(x))
    frac = np.mean([r["alarm"] for _, r in res])
    first = next((t for t, r in res if r["alarm"]), None)
    return frac, first


def demo():
    rng = np.random.default_rng(7)
    sec = 10
    print("Case                            % in alarm   first alert")
    cases = [("noise only", _noise(sec * SR, rng))]
    for snr in (10, 0, -5, -10, -15):
        cases.append((f"drone, SNR {snr:+d} dB", mix(synth_drone(sec, rng), rng, snr)))
    cases.append(("drone at full throttle (900 Hz)", mix(synth_drone(sec, rng, 900), rng, 0)))
    for name, f in (("voice", synth_voice), ("motorcycle", synth_motorcycle), ("1 kHz tone", synth_tone)):
        cases.append((f"{name}, SNR +10 dB", mix(f(sec, rng), rng, 10)))
    for name, x in cases:
        frac, first = _summary(x)
        alert = f"{first:.2f} s" if first else "-"
        print(f"{name:<32}{100 * frac:>8.0f} %   {alert:>10}")

    print("\nBearing with 4 simulated microphones (drone, SNR +5 dB)")
    s = synth_drone(2, rng)
    spec = np.fft.rfft(s)
    f = np.fft.rfftfreq(len(s), 1 / SR)
    pos = MIC_RADIUS * np.array([[1, 0], [-1, 0], [0, 1], [0, -1]])
    for true in (20, 135, 250, 330):
        u = np.array([np.cos(np.radians(true)), np.sin(np.radians(true))])
        channels = []
        for p in pos:
            tau = -(p @ u) / SOUND_SPEED
            channels.append(mix(np.fft.irfft(spec * np.exp(-2j * np.pi * f * tau), len(s)), rng, 5))
        est = bearing(np.stack(channels, axis=1)[:FRAME])
        print(f"  true {true:>3} degrees -> estimated {est:5.1f} degrees")


# ---------- real inputs ----------

def read_wav(path):
    with wave.open(path, "rb") as w:
        if w.getsampwidth() != 2:
            sys.exit("The WAV file must be 16-bit PCM.")
        sr, ch = w.getframerate(), w.getnchannels()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(float) / 32768
    x = x.reshape(-1, ch)
    if sr != SR:
        from math import gcd
        from scipy.signal import resample_poly
        g = gcd(SR, sr)
        x = resample_poly(x, SR // g, sr // g, axis=0)
    return x


def line(t, r):
    bar = "#" * int(min(r["score"], 20))
    txt = f"{t:7.2f} s  level {r['level']:4.0f} dBFS  {r['score']:5.1f} dB  {r['f0']:6.0f} Hz  {bar:<20}"
    if r["alarm"]:
        txt += "  *** DRONE ALERT ***"
        td = r["trend"]
        if td is not None and abs(td) >= TREND_DB:
            txt += f"  {'APPROACHING' if td > 0 else 'moving away'} ({td:+.0f} dB/s)"
        if r["bearing"] is not None:
            txt += f"  bearing {r['bearing']:.0f} degrees"
    return txt


def wav_mode(path):
    x = read_wav(path)
    alarms = 0
    for t, r in scan(x):
        alarms += r["alarm"]
        print(line(t, r))
    print(f"\nWindows in alarm: {alarms}")


def save_wav(chunks, folder="captures"):
    """Saves the audio of an event so it can be reviewed or used for training later."""
    import os
    import time
    folder_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), folder)
    os.makedirs(folder_path, exist_ok=True)
    path = os.path.join(folder_path, time.strftime("drone_%Y%m%d_%H%M%S.wav"))
    x = np.concatenate(chunks)
    x = x / max(1e-9, np.abs(x).max()) * 0.9
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    return path


def beep(urgent):
    """Audible warning without stopping the analysis (Windows only)."""
    try:
        import threading
        import winsound
        threading.Thread(target=winsound.Beep, args=(2400 if urgent else 1700, 180), daemon=True).start()
    except ImportError:
        pass


def listen(blocks, channels, hint, record=False, sound=False):
    """Analyses live the audio blocks (samples, channels) as they arrive."""
    det = Detector()
    buf = np.zeros((0, channels))
    t, peak, warned = 0.0, -200.0, False
    previous = deque(maxlen=8)    # the 2 s before the alarm
    event, tail, steps = None, 0, 0
    try:
        for block in blocks:
            buf = np.concatenate((buf, block))
            while len(buf) >= FRAME:
                t += HOP / SR
                r = det.step(buf[:FRAME])
                print(line(t, r))
                chunk = buf[:HOP].mean(axis=1)
                if r["alarm"]:
                    if event is None:
                        event, steps = list(previous), 0
                    tail = 4
                    urgent = (r["trend"] or 0) >= TREND_DB
                    if sound and steps % (2 if urgent else 4) == 0:
                        beep(urgent)
                    steps += 1
                if event is not None:
                    event.append(chunk)
                    tail -= not r["alarm"]
                    if tail <= 0 or len(event) > 240:
                        if record:
                            print("Event saved:", save_wav(event))
                        event = None
                previous.append(chunk)
                peak = max(peak, r["level"])
                if t >= 5 and not warned and peak < SILENT_LEVEL:
                    warned = True
                    print("WARNING: almost no sound is coming in. " + hint)
                buf = buf[HOP:]
    except KeyboardInterrupt:
        if record and event:
            print("Event saved:", save_wav(event))
        print("Done.")


def mic_mode(channels, device, record=False, sound=True):
    try:
        import sounddevice as sd
    except ImportError:
        sys.exit("The microphone library is missing. Install it with: pip install sounddevice")
    q = queue.Queue()
    print("Listening:", sd.query_devices(device, "input")["name"], "- Ctrl+C to quit.")
    with sd.InputStream(samplerate=SR, channels=channels, blocksize=HOP, device=device,
                        callback=lambda d, *_: q.put(d.copy())):
        listen(iter(q.get, None), channels,
               "Try another input with --device N (list them: python detector.py devices).",
               record, sound)


def system_mode(record=False):
    """Analyses what is playing through the PC audio output, with no microphone."""
    try:
        import soundcard as sc
    except ImportError:
        sys.exit("The capture library is missing. Install it with: pip install soundcard")
    import time

    def blocks():
        # If the audio output changes or is disconnected, attach to the new one.
        while True:
            try:
                out = sc.default_speaker()
                source = sc.get_microphone(id=str(out.name), include_loopback=True)
                print("Listening to the PC audio:", out.name, "- Ctrl+C to quit.")
                with source.recorder(samplerate=SR, channels=1) as rec:
                    while True:
                        yield rec.record(numframes=HOP)
            except RuntimeError:
                print("The audio output has changed; reconnecting...")
                time.sleep(1)

    listen(blocks(), 1, "Play something on the PC and turn up the application volume.", record)


def devices_mode():
    import sounddevice as sd
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0 and sd.query_hostapis(d["hostapi"])["name"] == "MME":
            mark = "  <- default" if i == sd.default.device[0] else ""
            print(f"{i:>3}  {d['name']}  ({d['max_input_channels']} channels){mark}")


def main():
    ap = argparse.ArgumentParser(description="Acoustic FPV drone detector (prototype)")
    sub = ap.add_subparsers(dest="mode", required=True)
    sub.add_parser("demo")
    sub.add_parser("devices")
    sub.add_parser("system").add_argument("--record", action="store_true", help="save each event to captures/")
    sub.add_parser("wav").add_argument("path")
    m = sub.add_parser("mic")
    m.add_argument("--channels", type=int, default=1)
    m.add_argument("--device", type=int, default=None)
    m.add_argument("--record", action="store_true", help="save each event to captures/")
    m.add_argument("--mute", action="store_true", help="no warning beep")
    a = ap.parse_args()
    if a.mode == "demo":
        demo()
    elif a.mode == "system":
        system_mode(a.record)
    elif a.mode == "devices":
        devices_mode()
    elif a.mode == "wav":
        wav_mode(a.path)
    else:
        mic_mode(a.channels, a.device, a.record, not a.mute)


if __name__ == "__main__":
    main()
