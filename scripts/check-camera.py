#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compare Sony camera module descriptions in local, unpacked PDX215 DTBOs."""
import argparse
from pathlib import Path
import re
import subprocess


def inventory(path):
    def read(option, node, *prop):
        return subprocess.check_output(['fdtget', option, str(path.resolve()), node, *prop],
                                       text=True).split()

    def cells(node, prop):
        return tuple(map(int, read('-tu', node, prop)))

    def sequence(module, name):
        node = module + '/' + name
        steps = read('-ts', node, 'commands')
        if not steps or steps[-1] != 'exit' or not {'gpio_reset', 'cam_clk'} <= set(steps):
            raise ValueError(f'Incomplete sequence at {node}')
        return tuple((step, cells(node, step)) for step in steps)

    records = []
    used = set()
    symbols = [s for s in read('-p', '/__symbols__') if re.fullmatch('sony_camera_module_[0-9]+', s)]
    if sorted(symbols) != [f'sony_camera_module_{n}' for n in range(5)]:
        raise ValueError('Expected five PDX215 module symbols')
    for index, symbol in enumerate(sorted(symbols)):
        node, = read('-ts', '/__symbols__', symbol)
        controller, = cells(node, 'cci-device')
        master, = cells(node, 'cci-master')
        addr, = cells(node, 'slave_addr')
        key = controller, master, addr
        if key in used or controller > 1 or master > 1 or not 0 < addr < 256:
            raise ValueError(f'Conflicting or invalid CCI endpoint {key}')
        used.add(key)
        name, = read('-l', node)
        module = node + '/' + name
        labels = read('-ts', node, 'gpio-req-tbl-label')
        indices = cells(node, 'gpio-req-tbl-num')
        pins = cells(node, 'gpios')
        if len(pins) % 3 or any(n >= len(pins)//3 for n in indices):
            raise ValueError(f'Invalid GPIO map at {node}')
        mapping = {label: pins[3*n+1] for label, n in zip(labels, indices, strict=True)}
        if mapping[f'CAMIF_MCLK{index}'] != 100+index:
            raise ValueError(f'Unexpected MCLK at {node}')
        reset = mapping['SONY_CAMERA_RESET']
        reg, width, ident = cells(node, 'match_id')
        rate, = cells(node, 'clock-rates')
        speed, = cells(module, 'i2c_freq_mode')
        on = sequence(module, 'power_on')
        off = sequence(module, 'power_off')
        if rate != 24000000 or dict(on)['cam_clk'][1] != rate:
            raise ValueError(f'Unexpected sensor clock at {node}')
        records.append((index, name, key, reset, reg, width, ident, speed, mapping, on, off))
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dtbo', type=Path, nargs='+')
    files = parser.parse_args().dtbo
    reference = inventory(files[0])
    for path in files[1:]:
        for old, new in zip(reference, inventory(path), strict=True):
            if old != new:
                raise ValueError(f'Module {old[0]} differs in {path}')
    for index, name, (bus, master, addr), reset, reg, width, ident, speed, _, on, off in reference:
        print(f'{index} {name} CCI{bus}.{master} Sony address={addr:#04x} reset={reset} '
              f'ID={ident:#x} at {reg:#x}/{width}B mode={speed}')
        for label, steps in [('on', on), ('off', off)]:
            print(' ', label, ' '.join(cmd for cmd, _ in steps))
    print(f'Validated {len(files)} overlay(s) offline')


if __name__ == '__main__':
    main()
