#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compare Sony camera module descriptions in local, unpacked PDX215 DTBOs."""
import argparse
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory


def check_pipeline(read, cells):
    """Match the Sony SM8350 layout, including nested CSID and shared registers."""
    def block(name, compat, regs, irq):
        node = '/soc/qcom,' + name
        if (read('-ts', node, 'compatible')[0] != 'qcom,' + compat
                or read('-ts', node, 'status') not in (['ok'], ['okay'])
                or cells(node, 'reg') != regs or cells(node, 'interrupts') != (0, irq, 1)):
            raise ValueError(f'Unexpected SM8350 resource at {node}')

    for index, irq in enumerate((477, 478, 479, 448, 122, 89)):
        block(f'csiphy{index}', 'csiphy-v1.2.3', (0xac6a000 + index * 0x2000, 0x2000), irq)
    for variant, pairs in (
        ('', ((0xacb4000, 464), (0xacc3000, 466), (0xacef000, 640))),
        ('-lite', ((0xacd9000, 468), (0xacdb200, 359))),
    ):
        for index, (base, irq) in enumerate(pairs):
            suffix = variant + str(index)
            regs = (base, 0x2200) if variant else (base, 0xd000, 0xac42000, 0x8000)
            offset = 0x200 if variant else 0x1200
            block('ife' + suffix, 'vfe' + variant + '580', regs, irq + 1)
            block('csid' + suffix, 'csid' + variant + '580', (base + offset, 0x1000), irq)


def providers(path, symbols):
    # Overlay phandles are relocated by libfdt. Compare paths, never raw numbers.
    def batch(fmt, pairs):
        args = [arg for pair in pairs for arg in pair]
        return subprocess.check_output(['fdtget', fmt, '-d', '-', str(path.resolve()), *args],
                                       text=True).splitlines()

    nodes = sorted(set(batch('-ts', [('/__symbols__', s) for s in symbols])))
    handles = batch('-tu', [(n, 'phandle') for n in nodes])
    result = {}
    for node, value in zip(nodes, handles, strict=True):
        if value == '-':
            continue
        handle = int(value)
        # fdtget can resolve an unrelated, unit-less alias to the first
        # addressed sibling. Reject ambiguous targets only if actually used.
        if handle not in (0, 0xffffffff):
            result[handle] = None if handle in result else node
    return result


def supplies(read, cells, node, targets):
    props = {key for key in read('-p', node) if key.endswith('-supply')}
    required = {name + '-supply' for name in read('-ts', node, 'cam-vreg-name')}
    if not required <= props:
        raise ValueError(f'Missing supplies at {node}: {sorted(required - props)}')
    rails = {}
    for prop in sorted(props):
        handle, = cells(node, prop)
        if not targets.get(handle):
            raise ValueError(f'Unresolved {prop} at {node}')
        rails[prop] = targets[handle]
    return rails


def inventory(path, merged=False):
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
    labels = read('-p', '/__symbols__')
    if merged:
        check_pipeline(read, cells)
        targets = providers(path, labels)
    symbols = [s for s in labels if re.fullmatch('sony_camera_module_[0-9]+', s)]
    if sorted(symbols) != [f'sony_camera_module_{n}' for n in range(5)]:
        raise ValueError('Expected five PDX215 module symbols')
    for index, symbol in enumerate(sorted(symbols)):
        node, = read('-ts', '/__symbols__', symbol)
        controller, = cells(node, 'cci-device')
        master, = cells(node, 'cci-master')
        addr, = cells(node, 'slave_addr')
        key = controller, master, addr >> 1
        if key in used or controller > 1 or master > 1 or addr & 1 or not 8 <= key[2] <= 0x77:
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
        if reg > 0xffff or width not in (1, 2) or not 0 < ident < 1 << (8 * width):
            raise ValueError(f'Invalid sensor ID at {node}')
        rails = {}
        if merged:
            if read('-ts', node, 'status') not in (['ok'], ['okay']):
                raise ValueError(f'Disabled camera at {node}')
            rails = supplies(read, cells, node, targets)
        rate, = cells(node, 'clock-rates')
        speed, = cells(module, 'i2c_freq_mode')
        on = sequence(module, 'power_on')
        off = sequence(module, 'power_off')
        if rate != 24000000 or dict(on)['cam_clk'][1] != rate:
            raise ValueError(f'Unexpected sensor clock at {node}')
        records.append((index, name, key, reset, reg, width, ident, speed, mapping, on, off, rails))
    return records


def inspect(path, base):
    if base is None:
        return inventory(path)
    with TemporaryDirectory() as directory:
        merged = Path(directory) / 'camera.dtb'
        subprocess.run(['fdtoverlay', '-i', base.resolve(), '-o', merged, path.resolve()],
                       check=True)
        return inventory(merged, merged=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dtbo', type=Path, nargs='+')
    parser.add_argument('--base', type=Path, help='Sony base DTB for CAMSS and supply checks')
    args = parser.parse_args()
    files = args.dtbo
    reference = inspect(files[0], args.base)
    for path in files[1:]:
        for old, new in zip(reference, inspect(path, args.base), strict=True):
            if old != new:
                raise ValueError(f'Module {old[0]} differs in {path}')
    for index, name, (bus, master, addr), reset, reg, width, ident, speed, _, on, off, rails in reference:
        print(f'{index} {name} CCI{bus}.{master} Sony address={addr << 1:#04x} I2C={addr:#04x} reset={reset} '
              f'ID={ident:#x} at {reg:#x}/{width}B mode={speed}')
        for prop, provider in rails.items():
            print(f'  {prop} -> {provider}')
        for label, steps in [('on', on), ('off', off)]:
            print(' ', label, ' '.join(cmd for cmd, _ in steps))
    if args.base:
        print('SM8350: 6 CSIPHY, 3 full and 2 Lite VFE/CSID pairs verified')
    print(f'Validated {len(files)} overlay(s) offline')


if __name__ == '__main__':
    main()
