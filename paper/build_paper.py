"""Builds paper.html from results.json (every figure comes from the measurements).

Usage (from the repository root):  python paper/build_paper.py
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import detector as d  # noqa: E402

BLUE, ORANGE, GREY, RED = "#1f5fa8", "#c96a12", "#666", "#b3261e"


def n(x, dec=1):
    """Number with a fixed count of decimals."""
    return f"{x:.{dec}f}"


def axes(w, h, m, xs, ys, xlab, ylab, fx, fy):
    """Frame, grid and labels of a chart. fx/fy map data -> pixel."""
    o = [f'<rect x="{m[0]}" y="{m[1]}" width="{w - m[0] - m[2]}" height="{h - m[1] - m[3]}" fill="none" stroke="#999"/>']
    for v in xs:
        o.append(f'<line x1="{fx(v):.1f}" y1="{m[1]}" x2="{fx(v):.1f}" y2="{h - m[3]}" stroke="#e3e3e3"/>'
                 f'<text x="{fx(v):.1f}" y="{h - m[3] + 16}" text-anchor="middle">{v:g}</text>')
    for v in ys:
        o.append(f'<line x1="{m[0]}" y1="{fy(v):.1f}" x2="{w - m[2]}" y2="{fy(v):.1f}" stroke="#e3e3e3"/>'
                 f'<text x="{m[0] - 6}" y="{fy(v) + 4:.1f}" text-anchor="end">{v:g}</text>')
    o.append(f'<text x="{(m[0] + w - m[2]) / 2}" y="{h - 6}" text-anchor="middle">{xlab}</text>')
    o.append(f'<text transform="translate(13 {(m[1] + h - m[3]) / 2}) rotate(-90)" text-anchor="middle">{ylab}</text>')
    return o


def svg(w, h, body):
    return (f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" font-family="Arial, sans-serif" '
            f'font-size="11" fill="#222">{"".join(body)}</svg>')


def fig_system():
    cx, cy, r = 190, 150, 110
    o = [f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#bbb" stroke-dasharray="3 5"/>']
    for k in range(16):
        a = np.radians(k * 22.5)
        x, y = cx + r * np.cos(a), cy - r * np.sin(a)
        alert = k in (1, 2)
        if alert:
            o.append(f'<line x1="{x:.1f}" y1="{y:.1f}" x2="{cx}" y2="{cy}" stroke="{ORANGE}" stroke-dasharray="4 4"/>')
        o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5.5" fill="{RED if alert else ORANGE}"/>')
    c30, s30 = np.cos(np.radians(30)), np.sin(np.radians(30))
    dx, dy = cx + 168 * c30, cy - 168 * s30
    o += [f'<defs><marker id="fl" markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto"><path d="M0 0L8 4L0 8Z" fill="{RED}"/></marker></defs>',
          f'<rect x="{cx - 11}" y="{cy - 10}" width="22" height="20" rx="3" fill="#ddd" stroke="#555"/>',
          f'<line x1="{dx:.1f}" y1="{dy:.1f}" x2="{cx + 128 * c30:.1f}" y2="{cy - 128 * s30:.1f}" stroke="{RED}" stroke-width="1.5" marker-end="url(#fl)"/>',
          f'<text x="{dx + 6:.1f}" y="{dy - 4:.1f}" fill="{RED}">drone</text>',
          f'<text x="{cx}" y="{cy + 26}" text-anchor="middle">central receiver</text>',
          f'<text x="{cx}" y="{cy + r + 24}" text-anchor="middle">16 stakes, 400 m ring</text>']
    # one stake in detail
    o += ['<line x1="420" y1="255" x2="640" y2="255" stroke="#999"/>',
          '<path d="M467 150 L473 150 L472 262 L470 278 L468 262 Z" fill="#888"/>',
          '<rect x="452" y="105" width="36" height="48" rx="4" fill="#eee" stroke="#555"/>',
          f'<circle cx="470" cy="122" r="8" fill="none" stroke="{ORANGE}" stroke-width="2"/>',
          '<line x1="482" y1="105" x2="482" y2="70" stroke="#333" stroke-width="2"/>',
          '<rect x="457" y="138" width="26" height="9" fill="#9bb4c9"/>',
          '<path d="M480 122 H520 M484 78 H520 M485 143 H520" stroke="#999"/>',
          '<text x="524" y="126">MEMS microphone</text>', '<text x="524" y="82">LoRa radio</text>',
          '<text x="524" y="147">processor and battery</text>',
          '<text x="470" y="296" text-anchor="middle">stake (side view)</text>']
    return svg(680, 305, o)


def fig_spectrum(real):
    w, h, m = 680, 250, (46, 12, 14, 38)
    db = np.array(real["spectrum"])
    f = np.arange(len(db)) * real["hz_per_bin"]
    lo, hi = float(np.floor(db.min() / 10) * 10), float(np.ceil(db.max() / 10) * 10)
    fx = lambda v: m[0] + (w - m[0] - m[2]) * v / 4000
    fy = lambda v: h - m[3] - (h - m[1] - m[3]) * (v - lo) / (hi - lo)
    o = axes(w, h, m, range(0, 4001, 500), np.arange(lo, hi + 1, 10), "Frequency (Hz)", "Level (dB)", fx, fy)
    for k in range(1, d.HARMONICS + 1):
        x = fx(k * real["f0"])
        if k * real["f0"] < 4000:
            o.append(f'<line x1="{x:.1f}" y1="{m[1]}" x2="{x:.1f}" y2="{h - m[3]}" stroke="{ORANGE}" stroke-dasharray="4 3"/>'
                     f'<text x="{x + 3:.1f}" y="{m[1] + 12}" fill="{ORANGE}">{k}·f0</text>')
    pts = " ".join(f"{fx(a):.1f},{fy(b):.1f}" for a, b in zip(f, db))
    o.append(f'<polyline points="{pts}" fill="none" stroke="{BLUE}" stroke-width="1.3"/>')
    return svg(w, h, o)


def fig_snr(curve):
    w, h, m = 680, 250, (46, 12, 14, 38)
    fx = lambda v: m[0] + (w - m[0] - m[2]) * (v + 15) / 25
    fy = lambda v: h - m[3] - (h - m[1] - m[3]) * v / 100
    o = axes(w, h, m, [-15, -10, -5, 0, 5, 10], [0, 25, 50, 75, 100], "Signal-to-noise ratio (dB)",
             "Windows in alarm (%)", fx, fy)
    for key, color, dash in (("isolated", GREY, ' stroke-dasharray="6 4"'), ("tracking", BLUE, "")):
        pts = " ".join(f"{fx(c['snr']):.1f},{fy(100 * c[key]):.1f}" for c in curve)
        o.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2"{dash}/>')
        o += [f'<circle cx="{fx(c["snr"]):.1f}" cy="{fy(100 * c[key]):.1f}" r="3" fill="{color}"/>' for c in curve]
    o.append(f'<text x="{fx(-8.6):.1f}" y="{fy(62):.1f}" fill="{BLUE}" text-anchor="end">with tracking and integration</text>')
    o.append(f'<text x="{fx(-3.3):.1f}" y="{fy(40):.1f}" fill="{GREY}">isolated windows only</text>')
    return svg(w, h, o)


def fig_network(by_speed):
    w, h, m = 680, 240, (46, 16, 14, 38)
    top = float(5 * np.ceil((max(v["network"] for v in by_speed.values()) + 1) / 5))
    fy = lambda v: h - m[3] - (h - m[1] - m[3]) * v / top
    o = axes(w, h, m, [], np.arange(0, top + 1, 5), "Drone speed (m/s)", "Warning before arrival (s)",
             lambda v: 0, fy)
    step = (w - m[0] - m[2] - 150) / len(by_speed)
    for i, (speed, v) in enumerate(by_speed.items()):
        x0 = m[0] + step * i + step / 2
        for dx, key, color in ((-52, "network", BLUE), (4, "centre", GREY)):
            o.append(f'<rect x="{x0 + dx:.1f}" y="{fy(v[key]):.1f}" width="48" height="{h - m[3] - fy(v[key]):.1f}" fill="{color}"/>'
                     f'<text x="{x0 + dx + 24:.1f}" y="{fy(v[key]) - 4:.1f}" text-anchor="middle">{n(v[key])}</text>')
        o.append(f'<text x="{x0:.1f}" y="{h - m[3] + 16}" text-anchor="middle">{speed:g}</text>')
    o.append(f'<rect x="{w - 150}" y="26" width="12" height="12" fill="{BLUE}"/><text x="{w - 132}" y="36">stake network</text>')
    o.append(f'<rect x="{w - 150}" y="46" width="12" height="12" fill="{GREY}"/><text x="{w - 132}" y="56">one central detector</text>')
    return svg(w, h, o)


def table(head, rows):
    th = "".join(f"<th>{c}</th>" for c in head)
    tr = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in f) + "</tr>" for f in rows)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>"


def main():
    with open(os.path.join(HERE, "results.json"), encoding="utf-8") as fh:
        R = json.load(fh)
    curve, false, real, bearing, network = R["snr_curve"], R["false_alarms"], R["real"], R["bearing"], R["network"]

    def threshold(key):  # lowest SNR with at least 90 % of windows in alarm
        return min(c["snr"] for c in curve if c[key] >= 0.9)

    def db(v):  # dB value with a proper minus sign
        return n(v, 1).replace("-", "−")

    ceiling = 100 * max(c["tracking"] for c in curve)
    real_sec = (real["windows"] - 1) * d.HOP / d.SR + d.FRAME / d.SR
    tot_f = sum(v["alarms"] for v in false.values())
    tot_v = sum(v["windows"] for v in false.values())
    err = [r["error"] for r in bearing]
    by_speed = {}
    for speed in sorted({r["speed"] for r in network}):
        g = [r for r in network if r["speed"] == speed]
        by_speed[speed] = {"network": float(np.mean([r["network_warning"] for r in g])),
                        "centre": float(np.mean([r["central_warning"] for r in g]))}
    warnings = [r["network_warning"] for r in network]
    centrals = [r["central_warning"] for r in network]
    errs = [r["bearing_error"] for r in network]
    gain = np.mean(warnings) / np.mean(centrals)

    params = table(["Parameter", "Value"], [
        ["Sampling rate", f"{d.SR} Hz"],
        ["Analysis window / hop", f"{n(d.FRAME / d.SR, 2)} s / {n(d.HOP / d.SR, 2)} s"],
        ["FFT size", f"{d.NFFT} points ({n(d.SR / d.NFFT, 1)} Hz per bin)"],
        ["Fundamental (f0) search range", f"{d.F0_SEARCH[0]:g}–{d.F0_SEARCH[1]:g} Hz, {len(d._F0S)} candidates"],
        ["Harmonics evaluated", str(d.HARMONICS)],
        ["Minimum mean contrast", f"{n(d.SCORE_MIN, 1)} dB"],
        ["Clear harmonics required", f"{d.STRONG_MIN} above {n(d.STRONG_DB, 1)} dB"],
        ["Minimum fundamental for “drone”", f"{d.F0_DRONE:g} Hz"],
        ["Voting", f"{d.VOTES[0]} of the last {d.VOTES[1]} windows"],
        ["Threshold with tracking / with integration", f"{n(d.SCORE_TRACK, 1)} dB / {n(d.SCORE_LONG, 1)} dB"],
        ["Maximum f0 jump between windows", f"{round(100 * d.F0_JUMP)} %"],
    ])
    t_false = table(["Sound", "Conditions", "Windows", "False alarms"], [
        ["Background noise", "10 minutes", false["noise"]["windows"], false["noise"]["alarms"]],
        ["Synthetic voice (f0 ≈ 170 Hz)", "SNR 40, 20 and 0 dB", false["voice"]["windows"], false["voice"]["alarms"]],
        ["Synthetic motorcycle engine (f0 ≈ 95 Hz)", "SNR 40, 20 and 0 dB", false["motorcycle"]["windows"], false["motorcycle"]["alarms"]],
        ["Pure 1 kHz tone", "SNR 40, 20 and 0 dB", false["tone"]["windows"], false["tone"]["alarms"]],
    ])
    t_network = table(["Speed (m/s)", "True bearing (°)", "Network warning (s)", "Central warning (s)", "Bearing error (°)", "Stakes that alerted"], [
        [f"{r['speed']:g}", f"{r['bearing']:g}", n(r["network_warning"]), n(r["central_warning"]),
         n(r["bearing_error"]), len(r["stakes"])] for r in network])

    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>Acoustic detection of FPV drones using harmonic contrast and a low-cost stake network</title>
<style>
@page {{ size: A4; margin: 20mm 19mm; }}
body {{ font-family: Georgia, "Times New Roman", serif; font-size: 10.6pt; line-height: 1.42; color: #111; max-width: 172mm; margin: 0 auto; }}
h1 {{ font-size: 18pt; line-height: 1.2; text-align: center; margin: 0 0 6pt; }}
.author {{ text-align: center; color: #333; margin-bottom: 12pt; }}
h2 {{ font-size: 12.5pt; margin: 15pt 0 4pt; break-after: avoid; }}
h3 {{ font-size: 11pt; margin: 10pt 0 3pt; break-after: avoid; }}
p {{ margin: 0 0 6pt; text-align: justify; }}
.abstract {{ border: 1px solid #bbb; padding: 8pt 10pt; margin: 8pt 0 10pt; font-size: 10pt; text-align: justify; }}
.notice {{ background: #f4efe2; border-left: 3px solid {ORANGE}; padding: 6pt 9pt; font-size: 9.6pt; margin: 8pt 0; }}
figure {{ margin: 9pt 0; break-inside: avoid; }}
figcaption {{ font-size: 9.3pt; color: #333; margin-top: 3pt; }}
table {{ border-collapse: collapse; width: 100%; font-size: 9.4pt; margin: 6pt 0 3pt; font-family: Arial, sans-serif; }}
th, td {{ border-bottom: 1px solid #ccc; padding: 2.5pt 5pt; text-align: left; }}
th {{ border-bottom: 1.5px solid #333; }}
.formula {{ text-align: center; font-style: italic; margin: 6pt 0; }}
ol.refs li {{ font-size: 9.4pt; margin-bottom: 3pt; word-break: break-word; }}
.foot {{ font-size: 9.3pt; color: #333; }}
</style></head><body>

<h1>Acoustic detection of FPV drones using harmonic contrast and a low-cost stake network: prototype and preliminary evaluation</h1>
<div class="author">Lucio Ricardo Rojas Vera · Technical draft, December 2026</div>

<div class="abstract"><b>Abstract.</b> FPV attack drones, especially fibre-optic guided ones, cannot be detected or
defeated by radio, but they still make noise. This work presents a simple acoustic detector, with no machine learning,
that recognises the harmonic “comb” of the motors by comparing each harmonic with the valleys around it, and proposes
deploying it as a network of microphone stakes linked by LoRa radio around the position to be protected. On synthetic
audio the detector keeps the alarm on in more than 90 % of the windows down to a signal-to-noise ratio of
{db(threshold("tracking"))} dB and produced no false alarms in {tot_v} windows of noise, voice, motorcycle engine and
pure tone. On a real {n(real_sec, 0)} s recording it raised the alarm in {real["alarms"]} of {real["windows"]}
windows, with the first warning at {n(real["first_alert"])} s. In simulation, a ring of 16 stakes at 400 m warned on
average {n(np.mean(warnings))} s before the drone arrived, compared with {n(np.mean(centrals))} s for a single detector at
the centre ({n(gain)} times longer). The results are preliminary: varied real recordings and field tests are still
missing.</div>

<div class="notice"><b>Scope of this document.</b> This is a technical draft, not a peer-reviewed article. Every figure
comes from running the code described here; validation relies on synthetic audio, a single real recording and a
simulation of the network. No physical stake has been built or tested yet.</div>

<h2>1. Introduction</h2>
<p>Explosive-laden FPV drones have become one of the main causes of casualties in recent conflicts. They are cheap, fly
low and fast, and leave very few seconds to react. The most widespread defences (jammers and radio-frequency detectors)
lose effectiveness against fibre-optic guided drones, which neither emit nor receive radio signals. Radar, in turn,
struggles with small targets close to the ground and is expensive for a small unit.</p>
<p>Sound is one of the few signatures the drone cannot hide: propellers and motors produce a tone with many harmonics,
clearly different from a voice or a vehicle. The limitation is range, from tens to a few hundred metres, which at
25–45 m/s means only a few seconds. The central idea of this work is to <b>compensate for the short range of each
microphone by moving the microphones away</b>: instead of one detector next to the people, many cheap stakes spread
far out, reporting by radio.</p>
<p>The contributions are: (1) an explainable detection method with few operations, suitable for a microcontroller;
(2) the design of a network of stakes that process sound locally and transmit only short alerts; and (3) a preliminary
evaluation that can be reproduced with the accompanying code.</p>

<h2>2. Related work</h2>
<p>Acoustic drone detection with sensor networks is already used at large scale. In Ukraine, the <i>Sky Fortress</i>
network brings together thousands of low-cost acoustic sensors, based on microphones and mobile phones on poles, and is
used to cue air defence [2, 4]; a NATO lessons-learned document puts the cost of each sensor between 400 and 1000 US
dollars and notes its usefulness against targets that radar detects poorly [3]. The Ukrainian company Zvook has also
presented a tactical sensor aimed at FPV drones, with a manufacturer-declared range of 150 to 450 m and an optional LoRa
link [5]. In research, the MIT Media Lab is developing a portable, decentralised acoustic system for front-line troops
[6], and the US Army has tested an acoustic network with machine learning against FPV drones [7]. In the academic
literature there is work using high-order harmonics to recognise drones at a distance [8] and projects on acoustic
sensor networks with LoRa and solar power [9].</p>
<p>The proposal in this work is therefore not new as a concept. It differs in three respects: it aims for a per-node
cost an order of magnitude lower, using hobbyist components; it uses a method without training, which can be audited
and tuned by hand; and it is intended for a small unit protecting a specific point, not for a national network. Most
of the systems cited use classifiers trained on large collections of recordings, which will presumably perform better
in real noise; that comparison remains to be done.</p>

<h2>3. System concept</h2>
<p>The system has two levels (Figure 1). Each <b>stake</b> contains a microphone, a small processor, a LoRa radio and a
battery. It analyses the sound itself and stays radio-silent until it detects a drone; it then sends a message of about
20 bytes with its identifier, the harmonic level and the trend (whether the sound is rising or falling). The
<b>central receiver</b> collects the alerts, ideally requires confirmation from a second stake, and presents the alert
and the approximate direction of arrival.</p>
<figure>{fig_system()}<figcaption><b>Figure 1.</b> Simulated layout: ring of stakes around the position and detail of
one stake. The stakes in red are the first to hear a drone arriving from 30°.</figcaption></figure>
<p>Processing at the stake and transmitting only events has three advantages: radio power consumption is minimal, the
message fits in a fast LoRa frame, and the stake hardly ever transmits, which makes it harder to locate. As a
complement, a node with four microphones in a cross can estimate the direction of the sound from time differences of
arrival (GCC-PHAT [1]).</p>

<h2>4. Detection method</h2>
<h3>4.1. Harmonic contrast</h3>
<p>Audio is sampled at {d.SR} Hz and analysed in windows of {n(d.FRAME / d.SR, 1)} s that advance every
{n(d.HOP / d.SR, 2)} s. An averaged power spectrum is obtained from each window ({d.NFFT}-point FFT with 50 % overlap).
For each candidate fundamental f0 we measure, at each harmonic k, how far the peak stands above the two valleys located
halfway to the neighbouring harmonics:</p>
<p class="formula">C(f0) = (1/K) · Σ<sub>k=1..K</sub> [ P(k·f0) − ½ ( V(k·f0 − f0/2) + V(k·f0 + f0/2) ) ]</p>
<p>where P is the maximum of the spectrum (in dB) in a ±3 % band around the harmonic and V is the mean of the spectrum
in a band of ±10 % of f0 around each valley. The f0 with the highest contrast is selected and the window is considered
“drone” if the mean contrast reaches {n(d.SCORE_MIN, 0)} dB, at least {d.STRONG_MIN} harmonics exceed
{n(d.STRONG_DB, 0)} dB and f0 is {d.F0_DRONE:g} Hz or higher. Comparing with the valleys, rather than with a global
noise level, makes the measure independent of volume and of the shape of the background noise. The {d.F0_DRONE:g} Hz
limit rejects voice and vehicle engines, whose fundamentals are much lower; requiring several harmonics rejects pure
tones.</p>
<figure>{fig_spectrum(real)}<figcaption><b>Figure 2.</b> Spectrum of one window of the real recording. The dashed lines
mark the estimated fundamental (f0 = {n(real["f0"], 0)} Hz) and its harmonics; the mean contrast of this window is
{n(real["score"])} dB.</figcaption></figure>
<h3>4.2. Tracking, integration and trend</h3>
<p>An isolated window fails with distant drones. The detector adds three supports: a vote ({d.VOTES[0]} of
{d.VOTES[1]} windows) so as not to react to a momentary noise; <b>tracking</b>, which, once the fundamental has been
located, accepts a lower threshold ({n(d.SCORE_TRACK, 1)} dB) if the new f0 is within {round(100 * d.F0_JUMP)} % of
the previous one; and <b>integration</b>, which repeats the test on the average of the last three spectra. In addition,
a straight line is fitted to the harmonic level over the last few seconds: if it rises by more than
{n(d.TREND_DB, 1)} dB/s the detector reports “approaching”.</p>
<figure>{params}<figcaption><b>Table 1.</b> Detector parameters as set in the code.</figcaption></figure>

<h2>5. Evaluation</h2>
<h3>5.1. Sensitivity to noise</h3>
<p>The sound of a synthetic drone was generated (four motors with fundamentals close to 600 Hz and eight harmonics
each) and mixed with background noise at different signal-to-noise ratios (SNR), three 10 s repetitions per point.
Figure 3 compares the use of isolated windows with the full detector. The full detector keeps at least 90 % of the
windows in alarm down to {db(threshold("tracking"))} dB; with isolated windows that level is only reached from
{db(threshold("isolated"))} dB upwards. The maximum ({n(ceiling, 0)} %) does not reach 100 % because the vote needs the first
windows to confirm: the first warning takes about 1 s.</p>
<figure>{fig_snr(curve)}<figcaption><b>Figure 3.</b> Percentage of windows in alarm as a function of signal-to-noise
ratio, with synthetic audio.</figcaption></figure>
<h3>5.2. False alarms</h3>
<p>Sounds that are not drones were tested (Table 2). In total, {tot_f} false alarms in {tot_v} windows. It must be
stressed that the voice and the motorcycle are synthetic, and that music, sirens, chainsaws and brush cutters have not
been tested; these are the most likely candidates to confuse the method.</p>
<figure>{t_false}<figcaption><b>Table 2.</b> False alarms with non-drone sounds.</figcaption></figure>
<h3>5.3. Real recording</h3>
<p>The only real signal available is a {n(real_sec, 0)} s recording of the sound of an FPV drone, captured from the
audio output of a computer. The detector raised the alarm in {real["alarms"]} of {real["windows"]} windows
({n(100 * real["alarms"] / real["windows"], 0)} %), with the first warning at {n(real["first_alert"])} s. This
confirms that the method works with a real motor, but it does not allow detection rates to be estimated.</p>
<h3>5.4. Bearing with four microphones</h3>
<p>With four simulated microphones in a cross, {round(100 * d.MIC_RADIUS)} cm from the centre, and an SNR of +5 dB, the
bearing error over {len(err)} directions was {n(np.mean(err), 2)}° on average and {n(max(err), 2)}° at most. The
simulation is ideal (no wind, no reflections and perfectly placed microphones), so the real error will be larger.</p>
<h3>5.5. Stake network</h3>
<p>A ring of 16 stakes at 400 m from the centre (one every 157 m) was simulated. The drone starts at 900 m and flies in
a straight line towards the centre. Each stake receives its own version of the sound, with the propagation delay (which
includes the Doppler effect), attenuation inversely proportional to distance and its own noise, and runs the same
detector. The acoustic range was set so that the drone equals the background noise at 80 m. The radio link was modelled
with a 60 ms delay and 5 % of messages lost. Six bearings and three speeds were tested ({len(network)} runs).</p>
<figure>{fig_network(by_speed)}<figcaption><b>Figure 4.</b> Mean warning time before the drone arrives, by speed (six
bearings per bar).</figcaption></figure>
<p>The network raised the alert in all {len(network)} runs, on average {n(np.mean(warnings))} s before arrival (between
{n(min(warnings))} and {n(max(warnings))} s), compared with {n(np.mean(centrals))} s for the central detector (between
{n(min(centrals))} and {n(max(centrals))} s). The direction of arrival, estimated as the level-weighted centre of the
stakes that alert within the first two seconds, had a mean error of {n(np.mean(errs))}° and a maximum of
{n(max(errs))}°. Between {min(len(r["stakes"]) for r in network)} and {max(len(r["stakes"]) for r in network)} stakes alerted
in each run.</p>
<figure>{t_network}<figcaption><b>Table 3.</b> Results of each run of the network simulation.</figcaption></figure>

<h2>6. Limitations</h2>
<p><b>Data.</b> Validation rests on synthetic audio and a single real recording. The “zero false alarms” result cannot
be extrapolated to a real environment.</p>
<p><b>Acoustic range.</b> The 80 m value is an assumption. The real range depends on the drone model, wind, terrain
and, above all, the noise of combat itself; all the network warning times depend on it.</p>
<p><b>Trajectory.</b> Only one drone flying in a straight line towards the centre at constant speed was simulated.
Several drones at once, diving approaches and drones passing between two widely separated stakes have not been
studied.</p>
<p><b>Radio.</b> The LoRa model is very simple. In a real environment there are jammers, friendly and hostile, that can
block the link; message repetition, frequency hopping or cable on critical stretches would have to be considered.</p>
<p><b>Use.</b> A warning of 10 to 25 s is only useful if there is a rehearsed response (taking cover, concealment,
triggering other measures). The system warns; it does not stop the drone.</p>

<h2>7. Future work</h2>
<p>The next steps, in order of importance, are: (1) to collect real recordings of several drone models at known
distances, together with confusable sounds, in order to measure real range and false alarms; (2) to build a physical
stake and check that the method runs in real time on a microcontroller with the expected power consumption; (3) to
compare the method with a trained classifier, or combine them; (4) to test the network in the field with a real drone
under safe conditions; and (5) to study the radio link in the presence of interference.</p>

<h2>8. Conclusion</h2>
<p>A simple method based on the contrast between harmonics and valleys detects the sound of an FPV drone without any
training and, in the tests carried out, without confusing it with voice, low-frequency engines or pure tones. The most
relevant result is architectural: moving the microphones away by means of a stake network multiplied the warning time
by {n(gain)} in simulation. The idea matches systems already in use at large scale, which supports its feasibility;
what this work contributes is a minimal, cheap and reproducible version whose real performance has yet to be measured
in the field.</p>

<h2>Code availability</h2>
<p class="foot">The detector (<code>detector.py</code>), the network simulation (<code>stake_network.py</code>) and the
programs that generate the measurements and this document (<code>paper/run_experiments.py</code>,
<code>paper/build_paper.py</code>) accompany the document. Every figure can be reproduced by running them.</p>

<h2>References</h2>
<ol class="refs">
<li>C. H. Knapp and G. C. Carter, “The generalized correlation method for estimation of time delay”, <i>IEEE
Transactions on Acoustics, Speech, and Signal Processing</i>, vol. 24, no. 4, pp. 320–327, 1976.</li>
<li>U.S. Army, “Listening to the Sky: Acoustic Drone Detection Systems – Ukraine &amp; Emerging Technologies”.
https://www.army.mil/article/292099/</li>
<li>NATO Joint Analysis and Lessons Learned Centre, “UAS acoustic sensor systems for artillery and drone threat
detection”, 2026. https://nllp.jallc.nato.int/</li>
<li>Wikipedia, “Sky Fortress (drone defense system)”. https://en.wikipedia.org/wiki/Sky_Fortress_(drone_defense_system)</li>
<li>Militarnyi, “Ukraine Develops Acoustic Detector for FPV Drones”.
https://militarnyi.com/en/news/ukraine-develops-acoustic-detector-for-fpv-drones/</li>
<li>MIT Media Lab, “Acoustic Drone Detection” project.
https://www.media.mit.edu/projects/acoustic-drone-detection/overview/</li>
<li>Army Recognition, “U.S. Army tests in South Korea AI acoustic sensor network to detect FPV drones”, 2026.
https://www.armyrecognition.com/</li>
<li>Article on long-distance drone sound recognition using high-order harmonics, <i>Drones</i> (MDPI), vol. 10, no. 1,
art. 25. https://www.mdpi.com/2504-446X/10/1/25</li>
<li>“Acoustic Drone Detection Sensor Network”, Embry-Riddle Aeronautical University.
https://core.ac.uk/outputs/651410979</li>
</ol>
<p class="foot">Note: references 2 to 9 were located through an internet search in December 2026 and are cited from
their summaries; they should be read in full and the data checked before any formal publication.</p>
</body></html>
"""
    with open(os.path.join(HERE, "paper.html"), "w", encoding="utf-8") as fh:
        fh.write(html)
    print("Saved paper.html")


if __name__ == "__main__":
    main()
