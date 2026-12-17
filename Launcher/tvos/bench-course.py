#!/usr/bin/env python3
"""Measure a course from a console.log captured with NSMBW_LOG_FPS=1."""

import argparse
import re
from statistics import median


def runs(lines, target):
    samples = None
    for line in lines:
        if "[vi] scene ->" in line:
            # Drop partial windows at entry and exit. Ignore unfinished scenes at EOF.
            if samples and len(samples) >= 5:
                yield samples[1:-1]
            samples = None
        elif line.strip() == f"[vi] loaded course {target}":
            samples = []
        elif samples is not None:
            match = re.search(r"\[vi\] fps ([\d.]+): game ([\d.]+) ms .*end_frame ([\d.]+) ms", line)
            if match:
                # A sleep/resume gap spans many sampling periods. Discard
                # that entire replay, including interruptions at its edges.
                worst = re.search(r"worst frame ([\d.]+) ms", line)
                if float(match[1]) == 0 or (worst and float(worst[1]) >= 10000):
                    samples = None
                else:
                    samples.append(tuple(map(float, match.groups())))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log")
    parser.add_argument("--course", default="8-7", help="default 8-7 (lava bone coaster)")
    args = parser.parse_args()
    with open(args.log, errors="replace") as log:
        complete = list(runs(log, args.course))
    if not complete:
        parser.error(f"no complete {args.course} run with five or more FPS samples")
    for number, samples in enumerate(complete, 1):
        fps, game, end = zip(*samples)
        print(f"{args.course} run {number}, {len(fps)} windows: median {median(fps):.1f} FPS, "
              f"lowest {min(fps):.1f} FPS, median game {median(game):.2f} ms, "
              f"median end_frame {median(end):.2f} ms")


if __name__ == "__main__":
    main()
