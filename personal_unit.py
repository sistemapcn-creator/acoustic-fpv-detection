# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Lucio Ricardo Rojas Vera
"""Personal warning unit: the wearable that listens to the stake network.

Each stake that hears a drone sends a 20-byte LoRa message. The unit worn by the
soldier collects those messages, estimates where the drone is, and turns that
into three things a person can use without looking at a screen:

  * a direction light (1 of 8, relative to where the soldier is facing),
  * a vibration rhythm (faster when the drone is closing, fastest once it has
    passed a stake and may be inside the perimeter),
  * a "ready" signal for the launcher status light. It never fires anything.

Usage:
    python personal_unit.py selftest
    python personal_unit.py demo
    python personal_unit.py demo --heading 90 --east 50 --north -30

Everything is simulated. No radio, compass or GNSS hardware is driven here.
"""
import argparse
import binascii
import math
import struct

VERSION = 1
FORMAT = "<BBHHIhhhhH"          # 20 bytes, little endian
SIZE = struct.calcsize(FORMAT)
FLAG_CLOSING = 0x01
FLAG_AWAY = 0x02

WINDOW = 2.0        # s of recent messages used for the estimate
HOLD = 4.0          # s the warning stays on after the last message
SECTORS = 8         # direction lights around the unit
TREND_DB = 1.5      # dB/s that counts as closing or moving away
VIBRATION = {"closing": 0.15, "steady": 0.40, "passed": 0.10}  # s between pulses


def encode(stake, seq, t, x, y, level, trend):
    """Pack one stake alert. x, y in metres from the network origin (east, north)."""
    flags = 0
    if trend is not None and trend >= TREND_DB:
        flags |= FLAG_CLOSING
    if trend is not None and trend <= -TREND_DB:
        flags |= FLAG_AWAY
    body = struct.pack(
        FORMAT[:-1], VERSION, flags, stake, seq & 0xFFFF, int(t * 1000) & 0xFFFFFFFF,
        round(x * 10), round(y * 10), _cdb(level), _cdb(trend or 0.0))
    return body + struct.pack("<H", binascii.crc_hqx(body, 0xFFFF))


def decode(packet):
    """Return the alert as a dict, or None if the packet is damaged or unknown."""
    if len(packet) != SIZE:
        return None
    body, (crc,) = packet[:-2], struct.unpack("<H", packet[-2:])
    if binascii.crc_hqx(body, 0xFFFF) != crc:
        return None
    version, flags, stake, seq, ms, x, y, level, trend = struct.unpack(FORMAT[:-1], body)
    if version != VERSION:
        return None
    return {"stake": stake, "seq": seq, "t": ms / 1000, "x": x / 10, "y": y / 10,
            "level": level / 100, "trend": trend / 100,
            "closing": bool(flags & FLAG_CLOSING), "away": bool(flags & FLAG_AWAY)}


def _cdb(value):
    """dB as hundredths in a signed 16-bit field."""
    return max(-32768, min(32767, round(value * 100)))


def compass_bearing(dx, dy):
    """Bearing to a point dx metres east and dy metres north: 0 = north, clockwise."""
    return math.degrees(math.atan2(dx, dy)) % 360


def sector(bearing, heading):
    """Which light to switch on: 0 = straight ahead, then clockwise."""
    return round(((bearing - heading) % 360) / (360 / SECTORS)) % SECTORS


class PersonalUnit:
    """State of one wearable. Feed it packets and ask for the current warning."""

    def __init__(self):
        self.alerts = []        # decoded messages, newest last
        self.accepted = 0
        self.rejected = 0

    def receive(self, packet):
        alert = decode(packet)
        if alert is None:
            self.rejected += 1
            return False
        self.alerts.append(alert)
        self.accepted += 1
        return True

    def state(self, now, east, north, heading):
        """Warning at time `now` for a soldier at (east, north) facing `heading`."""
        if self.alerts and now - self.alerts[-1]["t"] > HOLD:
            self.alerts.clear()
        recent = [a for a in self.alerts if now - a["t"] <= WINDOW]
        if not recent:
            return {"warning": False, "confirmed": False, "sector": None, "bearing": None,
                    "motion": None, "vibration": None, "launcher_ready": False}

        # loudest report per stake; the drone is near the level-weighted centre
        best = {}
        for a in recent:
            if a["stake"] not in best or a["level"] > best[a["stake"]]["level"]:
                best[a["stake"]] = a
        weights = {k: 10 ** (a["level"] / 20) for k, a in best.items()}
        total = sum(weights.values())
        cx = sum(weights[k] * a["x"] for k, a in best.items()) / total
        cy = sum(weights[k] * a["y"] for k, a in best.items()) / total
        bearing = compass_bearing(cx - east, cy - north)

        # The loudest stake decides. A stake that hears the drone fading has been
        # passed: with a single ring that may mean the drone is now inside the
        # perimeter, so it gets the most urgent rhythm rather than a relaxed one.
        loudest = max(best.values(), key=lambda a: a["level"])
        motion = "closing" if loudest["closing"] else "passed" if loudest["away"] else "steady"
        return {"warning": True, "confirmed": len(best) >= 2,
                "sector": sector(bearing, heading), "bearing": bearing, "motion": motion,
                "vibration": VIBRATION[motion], "launcher_ready": True}


LIGHTS = ["ahead", "ahead-right", "right", "behind-right",
          "behind", "behind-left", "left", "ahead-left"]


def selftest():
    p = encode(7, 3, 12.5, -123.4, 400.0, 9.87, 2.1)
    a = decode(p)
    assert len(p) == SIZE == 20
    assert a["stake"] == 7 and a["seq"] == 3 and a["closing"] and not a["away"]
    assert abs(a["x"] + 123.4) < 0.06 and abs(a["level"] - 9.87) < 0.006
    assert decode(p[:-1] + bytes([p[-1] ^ 1])) is None          # damaged packet
    assert decode(p[:10]) is None                               # short packet
    assert compass_bearing(0, 1) == 0 and round(compass_bearing(1, 0)) == 90
    assert sector(90, 0) == 2 and sector(90, 90) == 0 and sector(350, 0) == 0

    u = PersonalUnit()
    assert not u.state(0, 0, 0, 0)["warning"]
    u.receive(encode(1, 0, 1.0, 400, 0, 10, 2.0))               # stake due east
    s = u.state(1.2, 0, 0, 0)
    assert s["warning"] and not s["confirmed"] and s["sector"] == 2
    assert u.state(1.2, 0, 0, 90)["sector"] == 0                # turn to face it
    assert u.state(1.2, 800, 0, 0)["sector"] == 6               # stand east of it
    u.receive(encode(2, 0, 1.5, 0, 400, 10, 2.0))               # second stake, north
    s = u.state(1.6, 0, 0, 0)
    assert s["confirmed"] and s["sector"] == 1 and s["vibration"] == VIBRATION["closing"]
    u.receive(encode(1, 1, 2.0, 400, 0, 14, -2.0))              # loudest stake: fading
    assert u.state(2.1, 0, 0, 0)["motion"] == "passed"
    assert not u.state(9.0, 0, 0, 0)["warning"]                 # warning times out
    print("selftest: all checks passed")


def demo(heading, east, north, seed):
    import stake_network as net   # heavy import (numpy + detector), only for the demo

    bearing_math, speed = 30.0, 35.0
    res = net.simulate(16, 400.0, bearing_math, speed, 80.0, seed)
    true_bearing = (90 - bearing_math) % 360
    print(f"Drone from compass bearing {true_bearing:.0f} degrees, arriving at t = {res['dur']:.1f} s.")
    print(f"Soldier at {east:.0f} m east, {north:.0f} m north, facing {heading:.0f} degrees.\n")
    print("   t (s)  stake  light          motion   vibration     confirmed  to arrival")

    unit, last = PersonalUnit(), None
    for seq, (t, j, level, trend) in enumerate(res["received"]):
        x, y = res["stakes"][j]
        unit.receive(encode(j, seq, t, x, y, level, trend))
        s = unit.state(t, east, north, heading)
        key = (s["sector"], s["motion"], s["confirmed"])
        if key != last:
            last = key
            print(f"  {t:6.2f}  {j:>5}  {LIGHTS[s['sector']]:<13}  {s['motion']:<7}  "
                  f"every {s['vibration']:.2f} s  {'yes' if s['confirmed'] else 'no':<9}  "
                  f"{res['dur'] - t:5.1f} s")
    if last is None:
        print("  no stake raised the alarm")
    print(f"\nMessages received: {unit.accepted}, rejected: {unit.rejected}, {SIZE} bytes each.")


def main():
    ap = argparse.ArgumentParser(description="Personal warning unit (simulation)")
    ap.add_argument("mode", choices=["selftest", "demo"])
    ap.add_argument("--heading", type=float, default=0.0, help="where the soldier faces, compass degrees")
    ap.add_argument("--east", type=float, default=0.0, help="soldier position, m east of the centre")
    ap.add_argument("--north", type=float, default=0.0, help="soldier position, m north of the centre")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    if a.mode == "selftest":
        selftest()
    else:
        demo(a.heading, a.east, a.north, a.seed)


if __name__ == "__main__":
    main()
