# Personal system: warning unit and powder launcher

This page describes the part of the concept that a single soldier carries: a small
warning unit that listens to the stake network, and an L-shaped launcher that puts a
cloud of harmless powder between the soldier and the drone. Both are **design targets**.
Nothing here has been built or tested. Sizes and weights are estimates to design
towards, not measurements.

The system is defensive. It warns and hides; it does not jam, damage or shoot down
anything.

## How the pieces connect

1. A stake at the edge of the position hears the drone and detects it on its own.
2. The stake sends a 20-byte LoRa message.
3. The personal unit receives it, works out which way the drone is, and warns the wearer.
4. The same alert switches on the launcher's status light. It does nothing else.
5. The soldier decides, pulls the side ring, and moves to cover behind the cloud.

A usage animation is in [`video/personal-warning-lora.mp4`](../video/personal-warning-lora.mp4).

## What the soldier carries

| Item | Target size | Target weight | Worn |
|---|---|---|---|
| Personal warning unit | 45 × 45 × 14 mm | about 60 g | wrist or chest webbing |
| L-shaped launcher | 120 × 90 × 40 mm | about 350 g loaded | shoulder strap or chest |
| **Total** | | **about 410 g** | |

For comparison, a stake is planned as a 30 cm tube of about 250 g; stakes stay in the
ground and are not carried during movement.

## Personal warning unit

![Personal warning unit](img/wearable.svg)

**What it tells the wearer, without a screen**

| Signal | Meaning |
|---|---|
| One of 8 lights | Direction of the drone relative to where the wearer is facing |
| Vibration every 0.40 s | A stake hears a drone, level steady |
| Vibration every 0.15 s | The loudest stake reports the drone closing |
| Vibration every 0.10 s | The drone has passed a stake and may be inside the perimeter |
| Optional tone | Same information in an earpiece, for night or noise |

**Why it needs a compass and a position.** The network knows where the drone is on
the map. The light has to point relative to the wearer's body. The unit therefore takes
its own position (GNSS), computes the compass bearing to the estimated drone position,
and subtracts the heading read from its compass. If the wearer turns, the light turns
with them.

**Parts (all off-the-shelf classes of component)**

- LoRa transceiver and small antenna
- Low-power microcontroller
- 3-axis magnetometer with accelerometer (tilt-compensated compass)
- GNSS receiver
- Vibration motor, 8 LEDs, one button
- Rechargeable cell of about 500 mAh

**Fallback.** The unit keeps the stand-alone microphone detector described in the paper,
so it still gives a late warning outside the network's coverage.

**Known weak points**

- A magnetometer is disturbed by nearby steel (weapon, plates). It must be calibrated
  while mounted on the equipment, and the error has not been measured.
- With a single ring of stakes, "the drone passed a stake" cannot distinguish a drone
  now inside the perimeter from one leaving. The unit treats it as the urgent case.
- Battery life has not been estimated from measurements.

### Message format

`personal_unit.py` implements the message and the decision logic and can be run
against the stake-network simulation.

| Field | Bytes | Content |
|---|---|---|
| version | 1 | format version, currently 1 |
| flags | 1 | bit 0 closing, bit 1 moving away |
| stake | 2 | stake identifier |
| sequence | 2 | message counter |
| time | 4 | milliseconds |
| x, y | 2 + 2 | stake position, decimetres east and north of the origin |
| level | 2 | harmonic level, hundredths of a dB |
| trend | 2 | level trend, hundredths of a dB per second |
| CRC-16 | 2 | integrity check |

Total: 20 bytes. Damaged or unknown-version packets are discarded.

```
python personal_unit.py selftest
python personal_unit.py demo
python personal_unit.py demo --heading 60
```

In the default simulated run (drone at 35 m/s, 16 stakes in a 400 m ring) the unit gives
its first warning 13.9 s before arrival and a two-stake confirmation in the same
instant; the light shows "ahead-right" for a wearer facing north and "ahead" for one
facing the drone.

The message carries no authentication. A real system would need it, so that a third
party cannot inject false alerts.

## L-shaped launcher

![L-shaped launcher](img/launcher.svg)

**Layout**

- Two powder chambers at a right angle, one pointing up and one pointing forward, fed
  from a single CO2 cartridge in the elbow. The cloud forms above and in front of the
  wearer at the same time.
- A light burst cap closes each outlet. It keeps the powder dry and sealed and comes
  off when the gas is released.
- A side pull ring, reachable with one hand, with a safety pin against snagging.
- A status light linked to the personal unit.

**Firing is always manual.** The network alert only switches the status light on. A
false alarm must not empty the launcher or give away the position, so no radio message
can trigger it.

**Pressure parts are bought, not built.** The cartridge is a sealed, threaded,
commercial CO2 cartridge of the kind used in life-jacket and bicycle inflators, pierced
by a commercial pull-to-fire inflator head. It is replaced after each use and never
refilled or modified. The powder chambers are open at the outlet and hold no pressure;
the cartridge is the only pressurised part.

**Powder.** An inert, non-toxic mineral powder that is intended to be harmless on skin and in brief
contact with eyes and airways. The choice of powder, its grain size and its amount
are open questions for testing, together with eye and breathing safety at close range.

**Not yet known**

- Cartridge size. It depends on how much powder has to be moved and can only be settled
  with a prototype.
- How large and how long-lasting the cloud is. The cloud shown in the animation is
  illustrative; the volume that fits in a 350 g unit may be considerably smaller.
- Behaviour in wind and rain.
- Whether the cloud blocks thermal cameras. A plain mineral powder mostly blocks
  visible light.

## Related devices

Wearable drone warners already exist, mostly based on radio detection: MyDefence
Wingman, and the Ukrainian Tsukorok, Chuika and ZORKO detectors. Radio detection does
not see fibre-optic drones, which do not transmit. This concept differs in using sound
picked up by a network of stakes, and in adding a body-relative direction and a personal
obscurant. No fielded soldier-worn powder launcher was found in a brief search.

## License

Copyright (c) 2026 Lucio Ricardo Rojas Vera. This design sheet, its figures and
`personal_unit.py` are released under the MIT License, like the rest of the repository.
See [`LICENSE`](../LICENSE). Provided "as is", without warranty of any kind.
