"""Simulation of a network of microphone stakes linked by radio (LoRa-like).

A drone flies in a straight line towards the centre of the position. Each stake
"hears" its own version of the sound (weaker and more delayed the farther away,
with Doppler effect and its own noise), runs the same detector as detector.py
and, if it raises the alarm, sends a short message to the central receiver.

Usage:
    python stake_network.py
    python stake_network.py --stakes 12 --radius 500 --bearing 200 --speed 40

Everything is simulated: the real acoustic range depends on the drone, the wind
and the terrain, and here it is set with --range.
"""
import argparse

import numpy as np

import detector as d

C = 343.0            # speed of sound, m/s
RADIO_DELAY = 0.06   # s a short message takes in fast mode
RADIO_LOSS = 0.05    # fraction of messages that do not arrive
REPEAT = 1.0         # s between messages while the stake stays in alarm


def heard_at(point, drone_pos, source, acoustic_range, rng):
    """Sound reaching a point: variable delay (Doppler), attenuation and noise."""
    t = np.arange(len(drone_pos)) / d.SR
    dist = np.maximum(5.0, np.hypot(*(drone_pos - point).T))
    emitted = np.interp(t - dist / C, t, source, left=0.0)
    # acoustic_range = distance at which the drone is as loud as the background noise
    return emitted * (acoustic_range / dist) + d._noise(len(t), rng)


def alarms(audio):
    """List of (time, harmonic level, trend) for each window in alarm."""
    det = d.Detector()
    out = []
    for i in range(0, len(audio) - d.FRAME + 1, d.HOP):
        r = det.step(audio[i : i + d.FRAME])
        if r["alarm"]:
            level = det.levels[-1][1] if det.levels else 0.0
            out.append(((i + d.FRAME) / d.SR, level, r["trend"]))
    return out


def messages(events, rng):
    """Moments when the stake transmits: when the alarm starts and every REPEAT s."""
    last = -1e9
    for t, level, trend in events:
        if t - last >= REPEAT:
            last = t
            if rng.random() >= RADIO_LOSS:
                yield t + RADIO_DELAY, level, trend


def simulate(n, radius, bearing, speed, acoustic_range, seed, start=900.0):
    rng = np.random.default_rng(seed)
    dur = start / speed
    t = np.arange(int(dur * d.SR)) / d.SR
    u = np.array([np.cos(np.radians(bearing)), np.sin(np.radians(bearing))])
    drone_pos = np.outer(start - speed * t, u)      # reaches the centre at the end
    source = d.synth_drone(dur, rng)

    ang = np.radians(np.arange(n) * 360 / n)
    stakes = radius * np.stack([np.cos(ang), np.sin(ang)], axis=1)

    received = []   # (reception time, stake, level, trend)
    for j, p in enumerate(stakes):
        if np.hypot(*(drone_pos - p).T).min() > 2.5 * acoustic_range:
            continue   # too far from the route: not simulated, it would hear nothing
        ev = alarms(heard_at(p, drone_pos, source, acoustic_range, rng))
        received += [(tr, j, lv, td) for tr, lv, td in messages(ev, rng)]
    received.sort()

    centre = alarms(heard_at(np.zeros(2), drone_pos, source, acoustic_range, rng))
    return {"dur": dur, "stakes": stakes, "received": received, "u": u,
            "t_centre": centre[0][0] if centre else None}


def estimated_bearing(res):
    """Centre of the stakes that alerted in the first 2 seconds, weighted by level."""
    rec = res["received"]
    t0 = rec[0][0]
    weights = {}
    for tr, j, level, _ in rec:
        if tr <= t0 + 2:
            weights[j] = max(weights.get(j, 0), 10 ** (level / 20))
    c = sum(w * res["stakes"][j] for j, w in weights.items()) / sum(weights.values())
    return float(np.degrees(np.arctan2(c[1], c[0])) % 360)


def report(res, radius, bearing, speed):
    dur, rec = res["dur"], res["received"]
    print(f"The drone starts at 900 m, bearing {bearing:.0f} degrees, and reaches the centre in {dur:.1f} s.\n")
    if not rec:
        print("No stake raised the alarm.")
        return
    print("  t (s)   stake  drone dist. (m)  message")
    seen, confirmed = {}, None
    for tr, j, level, trend in rec:
        dist = 900 - speed * tr
        note = "first alert" if not seen else ""
        if j not in seen and seen and confirmed is None:
            confirmed, note = tr, "CONFIRMED by a second stake"
        seen.setdefault(j, tr)
        if trend is not None and abs(trend) >= d.TREND_DB:
            note += ("  " if note else "") + ("approaching" if trend > 0 else "moving away")
        print(f"  {tr:5.2f}  {j:>6}  {dist:15.0f}  {note}")

    t0 = rec[0][0]
    est = estimated_bearing(res)
    error = abs((est - bearing + 180) % 360 - 180)

    print(f"\nFirst network alert:        {dur - t0:5.1f} s before arrival")
    if confirmed:
        print(f"Confirmed alert:            {dur - confirmed:5.1f} s before arrival")
    if res["t_centre"] is not None:
        print(f"A single central detector:  {dur - res['t_centre']:5.1f} s before arrival")
    else:
        print("A single central detector:  never raised the alarm")
    print(f"Bearing estimated by the network: {est:5.0f} degrees (true {bearing:.0f}, error {error:.0f})")


def main():
    ap = argparse.ArgumentParser(description="Simulation of an acoustic stake network")
    ap.add_argument("--stakes", type=int, default=16)
    ap.add_argument("--radius", type=float, default=400.0, help="ring radius, m")
    ap.add_argument("--bearing", type=float, default=30.0, help="direction the drone comes from, degrees")
    ap.add_argument("--speed", type=float, default=35.0, help="m/s")
    ap.add_argument("--range", type=float, default=80.0, dest="acoustic_range",
                    help="distance (m) at which the drone equals the background noise")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    print(f"Network of {a.stakes} stakes in a {a.radius:.0f} m ring "
          f"(one every {2 * np.pi * a.radius / a.stakes:.0f} m).")
    report(simulate(a.stakes, a.radius, a.bearing, a.speed, a.acoustic_range, a.seed),
           a.radius, a.bearing, a.speed)


if __name__ == "__main__":
    main()
