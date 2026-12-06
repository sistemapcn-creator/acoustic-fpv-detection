"""Runs the experiments of the paper and saves the measurements to results.json.

Usage (from the repository root):  python paper/run_experiments.py
It takes several minutes. Everything comes from detector.py and stake_network.py,
with no hand-written figures.
"""
import json
import os
import sys
from collections import deque

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import detector as d            # noqa: E402
import stake_network as net     # noqa: E402


def fraction(x):
    """(fraction, alarms, windows) with the full detector."""
    r = [v["alarm"] for _, v in d.scan(x)]
    return float(np.mean(r)), int(np.sum(r)), len(r)


def fraction_isolated(x):
    """Fraction in alarm using each window on its own (no tracking or averaging)."""
    votes, r = deque(maxlen=d.VOTES[1]), []
    for i in range(0, len(x) - d.FRAME + 1, d.HOP):
        votes.append(d.analyze(x[i : i + d.FRAME])[2])
        r.append(sum(votes) >= d.VOTES[0])
    return float(np.mean(r))


def main():
    res = {}

    # 1. Sensitivity to noise (synthetic drone, 3 repetitions of 10 s)
    curve = []
    for snr in np.arange(-15, 10.1, 2.5):
        a, s = [], []
        for seed in range(3):
            rng = np.random.default_rng(100 + seed)
            x = d.mix(d.synth_drone(10, rng), rng, snr)
            a.append(fraction_isolated(x))
            s.append(fraction(x)[0])
        curve.append({"snr": float(snr), "isolated": float(np.mean(a)), "tracking": float(np.mean(s))})
        print("snr", curve[-1], flush=True)
    res["snr_curve"] = curve

    # 2. False alarms with sounds that are not drones
    rng = np.random.default_rng(3)
    _, al, n = fraction(d._noise(600 * d.SR, rng))
    false = {"noise": {"alarms": al, "windows": n}}
    for name, f in (("voice", d.synth_voice), ("motorcycle", d.synth_motorcycle), ("tone", d.synth_tone)):
        tot = [fraction(d.mix(f(60, rng), rng, snr)) for snr in (40, 20, 0)]
        false[name] = {"alarms": sum(t[1] for t in tot), "windows": sum(t[2] for t in tot)}
    res["false_alarms"] = false
    print("false alarms", false, flush=True)

    # 3. Real recording (12 s of FPV drone audio captured from the PC output; not in the repository)
    path = os.path.join(HERE, "real_capture.npy")
    if os.path.exists(path):
        x = np.load(path).astype(float)
        r = list(d.scan(x))
        f0s = [v["f0"] for _, v in r if v["alarm"]]
        bi = max(range(0, len(x) - d.FRAME, d.HOP), key=lambda i: d.analyze(x[i : i + d.FRAME])[0])
        chunk = x[bi : bi + d.FRAME]
        res["real"] = {
            "windows": len(r), "alarms": int(sum(v["alarm"] for _, v in r)),
            "first_alert": float(next(t for t, v in r if v["alarm"])),
            "f0_min": float(min(f0s)), "f0_max": float(max(f0s)),
            "f0": float(d.analyze(chunk)[1]), "score": float(d.analyze(chunk)[0]),
            "hz_per_bin": d.SR / d.NFFT,
            "spectrum": [round(float(v), 1) for v in d.spectrum(chunk)[: int(4000 / (d.SR / d.NFFT))]],
        }
        print("real", {k: v for k, v in res["real"].items() if k != "spectrum"}, flush=True)

    # 4. Bearing with 4 simulated microphones, SNR +5 dB
    rng = np.random.default_rng(7)
    s = d.synth_drone(2, rng)
    spec, f = np.fft.rfft(s), np.fft.rfftfreq(len(s), 1 / d.SR)
    pos = d.MIC_RADIUS * np.array([[1, 0], [-1, 0], [0, 1], [0, -1]])   # E, W, N, S
    bearings = []
    for true in range(0, 360, 30):
        u = np.array([np.cos(np.radians(true)), np.sin(np.radians(true))])
        ch = [d.mix(np.fft.irfft(spec * np.exp(2j * np.pi * f * (p @ u) / d.SOUND_SPEED), len(s)), rng, 5)
              for p in pos]
        est = float(d.bearing(np.stack(ch, axis=1)[: d.FRAME]))
        bearings.append({"true": true, "estimated": est, "error": abs((est - true + 180) % 360 - 180)})
    res["bearing"] = bearings
    print("bearing", bearings, flush=True)

    # 5. Stake network: 16 in a 400 m ring, several bearings and speeds
    runs = []
    for speed in (25.0, 35.0, 45.0):
        for k, bearing in enumerate((10.0, 78.0, 141.25, 200.0, 263.0, 326.25)):
            r = net.simulate(16, 400.0, bearing, speed, 80.0, 10 + k)
            row = {"bearing": bearing, "speed": speed, "network_warning": None, "central_warning": None,
                   "bearing_error": None}
            if r["t_centre"] is not None:
                row["central_warning"] = float(r["dur"] - r["t_centre"])
            if r["received"]:
                est = net.estimated_bearing(r)
                row["network_warning"] = float(r["dur"] - r["received"][0][0])
                row["bearing_error"] = float(abs((est - bearing + 180) % 360 - 180))
                row["stakes"] = sorted({int(j) for _, j, _, _ in r["received"]})
            runs.append(row)
            print("network", row, flush=True)
    res["network"] = runs

    with open(os.path.join(HERE, "results.json"), "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1)
    print("Saved results.json")


if __name__ == "__main__":
    main()
