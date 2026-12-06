#!/usr/bin/env python3
"""Run a command while integrating Raspberry Pi 5 PMIC rail power read through the VideoCore mailbox.

usage: energy.py [-o FILE] [--period MS] [--cpu N] -- command...
The sampler is pinned to --cpu; pin the command itself (e.g. taskset). Appends one CSV row per run: start_ns,end_ns,samples, then <rail>_J and mean <rail>_V for every rail
reporting both current and voltage.
"""

import argparse
import fcntl
import os
import re
import struct
import subprocess
import sys
import threading
import time

MBOX_PROPERTY = (3 << 30) | (8 << 16) | (100 << 8)
GET_GENCMD_RESULT = 0x00030080
MAX_STRING = 4096
FIELD = re.compile(rb'(\w+)_([AV]) \w+\(\d+\)=([\d.]+)[AV]')


class Pmic:
    def __init__(self, path='/dev/vcio_gencmd'):
        self.fd = os.open(path, os.O_RDONLY)
        self.buf = bytearray(24 + MAX_STRING + 4)

    def read(self):
        buf = self.buf
        buf[:] = bytes(len(buf))
        struct.pack_into('<6I13s', buf, 0, len(buf), 0, GET_GENCMD_RESULT, MAX_STRING + 4, 0, 0, b'pmic_read_adc')
        fcntl.ioctl(self.fd, MBOX_PROPERTY, buf, True)
        status, error = struct.unpack_from('<I', buf, 4)[0], struct.unpack_from('<I', buf, 20)[0]
        if status != 0x80000000 or error:
            return None
        amps, volts = {}, {}
        for rail, kind, value in FIELD.findall(bytes(buf[24:]).split(b'\0', 1)[0]):
            (amps if kind == b'A' else volts)[rail.decode()] = float(value)
        return {rail: (amps[rail], volts[rail]) for rail in amps if rail in volts}


def sample(pmic, period, stop, samples):
    while not stop.is_set():
        before = time.monotonic_ns()
        reading = pmic.read()
        after = time.monotonic_ns()
        if reading:
            samples.append(((before + after) // 2, reading))
        stop.wait(period)


def integrate(samples, start, end):
    window = [s for s in samples if start <= s[0] <= end]
    rails = sorted(window[0][1])
    energy = dict.fromkeys(rails, 0.0)
    volts = dict.fromkeys(rails, 0.0)
    edges = [(start, window[0][1])] + window + [(end, window[-1][1])]
    for (t0, r0), (t1, r1) in zip(edges, edges[1:]):
        dt = (t1 - t0) / 1e9
        for rail in rails:
            (a0, v0), (a1, v1) = r0[rail], r1[rail]
            energy[rail] += (a0 * v0 + a1 * v1) / 2 * dt
            volts[rail] += (v0 + v1) / 2 * dt
    seconds = (end - start) / 1e9
    return len(window), energy, {rail: v / seconds for rail, v in volts.items()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('-o', '--output')
    parser.add_argument('--period', type=float, default=0, help='pause between samples in ms')
    parser.add_argument('--cpu', type=int, default=3, help='core for the sampler thread')
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ['--'] else args.command

    os.sched_setaffinity(0, {args.cpu})
    pmic, samples, stop = Pmic(), [], threading.Event()
    sampler = threading.Thread(target=sample, args=(pmic, args.period / 1000, stop, samples))
    sampler.start()
    while len(samples) < 2:
        time.sleep(0.01)

    start = time.monotonic_ns()
    status = subprocess.run(command).returncode
    end = time.monotonic_ns()
    stop.set()
    sampler.join()

    count, energy, volts = integrate(samples, start, end)
    header = 'start_ns,end_ns,samples,' + ','.join(f'{rail}_J,{rail}_V' for rail in energy)
    row = f'{start},{end},{count},' + ','.join(f'{energy[rail]:.6f},{volts[rail]:.6f}' for rail in energy)
    if not args.output:
        print(header, row, sep='\n')
    else:
        fresh = not os.path.exists(args.output) or os.path.getsize(args.output) == 0
        with open(args.output, 'a') as out:
            out.write(f'{header}\n{row}\n' if fresh else f'{row}\n')
    sys.exit(status)


if __name__ == '__main__':
    main()
