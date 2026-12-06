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
| `red_estacas.py` | Stake-network simulation |
| `paper/paper-acoustic-fpv-detection.pdf` | The paper |
| `paper/run_experiments.py` | Runs the paper's measurements and writes `resultados.json` |
| `paper/build_paper.py` | Builds `paper.html` from `resultados.json` |
| `video/stake-network-usage.mp4` | Animation showing how the network is used |

Identifiers, comments and program messages in the code are in Spanish.

## Usage

Requires Python 3.10 or later.

```
pip install numpy scipy sounddevice soundcard
python detector.py demo              # test with synthetic sounds
python detector.py mic               # listen through the microphone
python detector.py sistema           # listen to what the PC is playing (Windows)
python detector.py wav recording.wav # analyse a file
python red_estacas.py                # simulate the stake network
```

## Main results (simulation)

- Alarm in more than 90 % of the windows down to a −5 dB signal-to-noise ratio.
- 0 false alarms in 4550 windows of noise, voice, motorcycle and pure tone (all synthetic).
- Ring of 16 stakes at 400 m: 16.3 s of mean warning versus 4.2 s for a single central detector.

The limitations are detailed in the paper. The real recording used in section 5.3 is not included in
the repository; without it, `run_experiments.py` skips that part.
