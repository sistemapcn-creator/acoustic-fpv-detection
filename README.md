# Acoustic FPV drone detection with a stake network

A **defensive** early-warning prototype: it detects an approaching FPV drone by its sound and proposes
spreading cheap microphone "stakes", linked by LoRa radio, around the position to be protected in order
to gain seconds of warning. It only warns; it does not jam or shoot down anything.

Author: Lucio Ricardo Rojas Vera

> Status: preliminary technical draft. Validated with synthetic audio, a single real recording and
> simulation. No physical stake has been built or tested.

## Contents

| File | What it is |
|---|---|
| `detector.py` | Acoustic detector (harmonic contrast, tracking, trend, and bearing with 4 microphones) |
| `stake_network.py` | Stake-network simulation |
| `personal_unit.py` | Personal warning unit: 20-byte LoRa message, direction light and vibration logic |
| `docs/personal-system.md` | Design sheet for what the soldier carries: warning unit and powder launcher, with target sizes |
| `paper/paper-acoustic-fpv-detection.pdf` | The paper |
| `paper/run_experiments.py` | Runs the paper's measurements and writes `results.json` |
| `paper/build_paper.py` | Builds `paper.html` from `results.json` |
| `video/stake-network-usage.mp4` | Animation showing how the network is used |
| `video/personal-warning-lora.mp4` | Animation of the personal warning unit and launcher in use |

## Usage

Requires Python 3.10 or later.

```
pip install numpy scipy sounddevice soundcard
python detector.py demo              # test with synthetic sounds
python detector.py mic               # listen through the microphone
python detector.py system            # listen to what the PC is playing (Windows)
python detector.py wav recording.wav # analyse a file
python stake_network.py             # simulate the stake network
python personal_unit.py selftest     # check the message format and warning logic
python personal_unit.py demo         # drive the personal unit from the simulated network
```

## Main results (simulation)

- Alarm in more than 90 % of the windows down to a −5 dB signal-to-noise ratio.
- 0 false alarms in 4550 windows of noise, voice, motorcycle and pure tone (all synthetic).
- Ring of 16 stakes at 400 m: 16.3 s of mean warning versus 4.2 s for a single central detector.

The limitations are detailed in the paper. The real recording used in section 5.3 is not included in
the repository; without it, `run_experiments.py` skips that part.

## Personal system

The stake network feeds a small wearable that warns one soldier by vibration and a
direction light, and switches on the status light of an L-shaped CO2 powder launcher
that is always fired by hand. Target carried weight is about 410 g (60 g warning unit,
350 g launcher). These are design targets; neither device has been built.
See [`docs/personal-system.md`](docs/personal-system.md).

## License

MIT, for everything in this repository: the code, the paper, the design sheets, the
figures and the videos. Copyright (c) 2026 Lucio Ricardo Rojas Vera. See [`LICENSE`](LICENSE).
