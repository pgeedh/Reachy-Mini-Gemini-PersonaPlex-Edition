# How much perception latency can a desk robot's gaze tolerate?

A simulation study with Reachy Mini. Pruthvi Geedh. Version 2.0.0.

## Summary

A social robot looks at people using detections that are already old when they arrive. We compared four
ways of using them, plus a "stay still" baseline, at latencies from 0 to 1600 ms, in MuJoCo physics with
the official Reachy Mini model.

- For a **smoothly moving** person, constant-velocity prediction gave the lowest error from 50 to 400 ms
  (3.7 to 9.1 deg). At 800 ms and above, no controller did better than not moving at all (16.7 deg).
- For a person who **jumps** between positions, matching each detection to the head pose at capture time
  ("pose-stamping") was enough, and stayed better than not moving up to 800 ms (16.0 vs 19.9 deg).
  Prediction did not help here.
- Prediction was **fragile**: with a 3 Hz detector or 3 deg noise, and settings tuned for a 10 Hz, 1 deg
  detector, it was much worse than pose-stamping.
- Our starting assumption, that pose-stamping always beats ignoring latency, was **wrong** for smooth
  motion at 200 ms and below.

## Question

At what latency does gaze following stop being worth doing, and how much does the choice of controller
move that point? This matters when the detector is slow, for example a cloud vision model.

## Method

**Robot.** The `reachy_mini` MJCF model with its Stewart-platform closed chain, position actuators and
official analytical inverse kinematics. Physics at 500 Hz, control at 50 Hz, contacts disabled.

**Person.** Ground-truth direction (yaw, pitch) over 20 s, within ±35 deg yaw and ±12 deg pitch.
*Smooth*: a sum of three sinusoids per axis (0.05 to 0.4 Hz). *Jumps*: a new random position every 2 to 4 s.

**Detector (modelled, not run).** 10 Hz; reports the person's offset from the view centre plus Gaussian noise
(sd 1 deg); 5% of frames are missed; nothing is reported outside a ±35 × ±25 deg field of view. The result
arrives after the chosen latency. Head motion within a frame (blur) is not modelled.

**Controllers.** All share a 200 deg/s command limit.

| Name | Goal when a detection arrives |
|---|---|
| Stay still | none |
| Naive | current head angle + gain × offset |
| Pose-stamped | head angle at capture time + offset |
| Smoothed | exponential average of the pose-stamped goal |
| Prediction | constant-velocity Kalman filter over pose-stamped goals, extrapolated forward |

**Tuning and testing.** Each controller was tuned separately at each latency on 6 development seeds
(both scenarios pooled, lowest mean error), then scored on 30 different seeds. All controllers see the same
paths, noise and dropouts, so differences are paired. Intervals are 95% bootstrap intervals over seeds.
The first search grids had optima on their edges; they were widened before the reported run.

**Metrics.** Angle between head forward axis and person (mean), share of time within 10 deg, and RMS head
jerk. The first 2 s of each trial are ignored.

## Results

![Gaze error against latency](../research/figures/gaze_error.png)

![Time on target](../research/figures/on_target.png)

Full tables, paired differences and the robustness runs: [TABLES.md](../research/results/TABLES.md).

Mean gaze error (deg), smooth motion:

| Latency (ms) | Stay still | Naive | Pose-stamped | Smoothed | Prediction |
|---:|---:|---:|---:|---:|---:|
| 0 | 16.7 | 4.7 | 6.0 | 6.0 | 4.8 |
| 100 | 16.7 | 4.9 | 8.2 | 8.2 | 3.7 |
| 200 | 16.7 | 6.9 | 10.4 | 10.4 | 5.3 |
| 400 | 16.7 | 16.9 | 14.7 | 14.7 | 9.1 |
| 800 | 16.7 | 17.0 | 20.9 | 20.9 | 19.7 |

### Why can ignoring latency win?

When the head is already following a steadily moving person, "current head angle + old offset" moves the
goal forward by about as much as the person has moved since the frame was taken. It extrapolates by
accident. Pose-stamping removes that and aims where the person *was*. The trick fails at 400 ms, where the
only stable gain the tuner found was close to zero, so the naive controller effectively stops moving.

### Smoothing

At 1 deg noise the tuner chose no smoothing at every latency except 1600 ms.

### Jerk

The higher-performing controllers generally move more abruptly (see [jerk.png](../research/figures/jerk.png)).
We did not measure whether people notice or mind this.

## What this suggests for builders

1. Run face detection locally. A detector slower than about 400 ms leaves little to gain.
2. Use pose-stamping by default. It is the safest choice here for sudden movement and weak detectors,
   and is what the app ships with.
3. Add prediction only after tuning it for your detector's rate and noise.

## Limits

- Simulation only. Actuator dynamics come from the vendor model and were not checked against hardware.
- The detector is a statistical model. Real face detectors fail in correlated ways.
- Latency is constant. Real network latency jitters.
- The two motion patterns are synthetic, not recorded human movement.
- No participants: lower angular error is not shown to feel more attentive.
- Tuning used latency known in advance. Some tuned values still sit at grid edges (naive gain 1.3 and 0.01,
  prediction lead 1.5).
- These are established control techniques. The contribution is a reproducible measurement on this robot,
  not a new method.

## Next steps

Measure real capture-to-command latency on a robot; replay recorded head trajectories of people; model
latency jitter; adapt the filter to the observed detector rate; run a small user study.

## Reproduce

```bash
pip install -e ".[research]"
python research/benchmark.py   # a few minutes on a laptop
python research/analyze.py
```
