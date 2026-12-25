#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compare Sony camera module descriptions in local, unpacked PDX215 DTBOs."""
import argparse
import math
from pathlib import Path
import re
import struct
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


def check_power(read, cells):
    """Check Sony's GPIO switches and both PM8008 input supply banks."""
    def symbol(label):
        path, = read('-ts', '/__symbols__', label)
        return path

    def handle(label):
        value, = cells(symbol(label), 'phandle')
        return value

    # Sony lists source clocks as well as gates. Rates apply to the sources.
    cc = handle('clock_camcc')
    vdda = handle('pm8350_l6')
    pll = handle('pm8350_l5')
    for index in range(6):
        node = f'/soc/qcom,csiphy{index}'
        timer = 15 + 2 * index
        names = ['cphy_rx_clk_src', f'csiphy{index}_clk',
                 f'csi{index}phytimer_clk_src', f'csi{index}phytimer_clk']
        if (read('-ts', node, 'clock-names') != names
                or cells(node, 'clocks') != (cc, 14, cc, 27 + index, cc, timer + 1, cc, timer)
                or cells(node, 'clock-rates') != (400000000, 0, 300000000, 0)):
            raise ValueError(f'Unexpected CSIPHY clocks at {node}')
        if (cells(node, 'csi-vdd-1p2-supply') != (vdda,)
                or cells(node, 'csi-vdd-0p9-supply') != (pll,)):
            raise ValueError(f'Unexpected CSIPHY supplies at {node}')

    for index, bank, pin in (
        (0, 'pm8350c_gpios', 9),
        (1, 'tlmm', 166),
        (3, 'tlmm', 2),
        (4, 'pm8350b_gpios', 6),
    ):
        rail = 'lvdd' if index == 4 else 'vana'
        label = f'camera{index}_{rail}_vreg'
        node = symbol(label)
        if (read('-ts', node, 'compatible') != ['regulator-fixed']
                or cells(node, 'gpio') != (handle(bank), pin, 0)
                or 'enable-active-high' not in read('-p', node)):
            raise ValueError(f'Unexpected camera switch at {node}')
        module = symbol(f'sony_camera_module_{index}')
        supply = 'cam_vdig2' if index == 4 else 'cam_vana'
        if cells(module, supply + '-supply') != (handle(label),):
            raise ValueError(f'Unexpected switch consumer at {module}')

    # Sony encodes board-specific minimum headroom in microvolts.
    dropouts = {
        'pm8008i': (224000, 150000, 200000, 200000, 70000, 200000, 200000),
        'pm8008j': (100000, 225000, 70000, 70000, 200000, 200000, 200000),
    }
    bus = symbol('qupv3_se13_i2c')
    for chip, address, pin in (('pm8008i', 8, 6), ('pm8008j', 12, 167)):
        pmic = f'{bus}/{chip}@{address:x}'
        state = f'sm_gpio_{pin}'
        config = symbol(state) + '/config'
        if (cells(pmic, 'reg') != (address,)
                or cells(pmic, 'pinctrl-0') != (handle(state),)
                or read('-ts', config, 'pins') != [f'gpio{pin}']
                or 'output-high' not in read('-p', config)):
            raise ValueError(f'Unexpected PM8008 reset at {pmic}')
        second = f'{bus}/{chip}@{address + 1:x}'
        if cells(second, 'reg') != (address + 1,):
            raise ValueError(f'Unexpected PM8008 secondary address at {second}')
        regulators = second + f'/qcom,{chip}-regulator'
        for group in ('l1_l2', 'l3_l4', 'l5', 'l6', 'l7'):
            source = 'pm8350_s12' if chip == 'pm8008j' and group == 'l1_l2' else 'pm8350c_bob'
            if cells(regulators, f'vdd_{group}-supply') != (handle(source),):
                raise ValueError(f'Unexpected input supply for {chip} {group}')
            ceiling, = cells(symbol(source), 'regulator-max-microvolt')
            for output in group.split('_'):
                number = int(output[1:])
                ldo = symbol(f'{chip}_{output}')
                if ldo != f'{regulators}/regulator@{0x3f00 + 0x100 * number:x}':
                    raise ValueError(f'Wrong regulator address for {chip} {output}')
                dropout, = cells(ldo, 'qcom,min-dropout-voltage')
                maximum, = cells(ldo, 'regulator-max-microvolt')
                if dropout != dropouts[chip][number - 1]:
                    raise ValueError(f'Unexpected dropout at {ldo}')
                if maximum + dropout > ceiling:
                    raise ValueError(f'{source} cannot supply {ldo} at maximum voltage')

    sensor = symbol('sony_camera_module_2')
    if cells(sensor, 'cam_vdig-supply') != (handle('pm8008j_l1'),):
        raise ValueError('Unexpected SUN08BS0 digital supply')
    step = sensor + '/SUN08BS0/power_on'
    if cells(step, 'cam_vdig')[1] != 1200:
        raise ValueError('Unexpected SUN08BS0 digital voltage')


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
        check_power(read, cells)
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


# Stock vendor/lib64/camera filenames and raw laneAssign fields.
MODULES = {
    'SEM12BC2': ('hohgant_imx557', 0x0210),
    'LGI12BS0': ('lohner_imx663', 0x3210),
    'SUN08BS0': ('ayame_s5k4h7', 0x3210),
    'SEM12BS7': ('hohgant_imx363', 0x3210),
    'SUNHQCN1': ('icarus_imx316', 0x0010),
}


def sensor_records(blob):
    """Index the one-based records of Sony's Chromatix 2.0 module layout."""
    if (len(blob) < 232 or blob[:28] != b'QTI Chromatix Header'.ljust(28, b'\0')
            or struct.unpack_from('<III', blob, 28) != (len(blob), 2, 0)
            or struct.unpack_from('<II', blob, 152) != (160, 3)):
        raise ValueError('Unsupported sensor module header')
    first, table, size, second, data, length, third, tail, end = struct.unpack_from(
        '<9Q', blob, 160)
    record = struct.Struct('<Q32sQQQQ')
    if ((first, second, third) != (0, 1, 2) or table != 232 or size % record.size
            or table + size != data or data + length != tail or tail + end != len(blob)):
        raise ValueError('Invalid sensor module sections')

    rows = {}
    cursor = 0
    for index, row in enumerate(record.iter_unpack(blob[table:data]), 1):
        number, raw, _, _, offset, count = row
        if number != index or offset != cursor or offset + count > length:
            raise ValueError(f'Invalid sensor record {index}')
        rows[index] = raw.rstrip(b'\0'), blob[data + offset:data + offset + count]
        cursor += count
    if cursor != length:
        raise ValueError('Incomplete sensor record table')
    return rows


def sensor_fields(rows):
    names = []
    values = {}
    for key, payload in rows.values():
        if key == b'sensorName':
            if len(payload) != 16:
                raise ValueError('Invalid sensor name length')
            names.append(payload.rstrip(b'\0').decode('ascii'))
        elif key in (b'laneAssign', b'isComboMode'):
            if len(payload) != 8 or key in values:
                raise ValueError(f'Invalid sensor field {key!r}')
            values[key], = struct.unpack('<Q', payload)
    if len(names) != 2 or names[0] != names[1] or len(values) != 2:
        raise ValueError('Inconsistent sensor module fields')
    return names[0], values[b'laneAssign'], values[b'isComboMode']


def single_record(rows, key, size):
    matches = [data for name, data in rows.values() if name == key]
    if len(matches) != 1 or len(matches[0]) != size:
        raise ValueError(f'Expected one {size}-byte {key!r} record')
    return matches[0]


def camera_slot(rows, index):
    # Sony HAL extracts CSIPHYSlotInfo from the upper byte of the 16-bit ID.
    config = single_record(rows, b'moduleConfiguration', 46 * 8)
    camera_id, = struct.unpack_from('<Q', config)
    slot = camera_id >> 8
    if slot >= 6 or slot != index:
        raise ValueError(f'CSIPHY slot {slot} disagrees with DTBO module {index}')
    return camera_id, slot


def sensor_modes(rows, lane_map):
    """Decode the inspected Sony resolutionData and primary image stream layout."""
    mode = struct.Struct('<10Qd33Q')
    stream = struct.Struct('<8Q')

    def referenced(key, count, ref, layout):
        name, data = rows.get(ref, (None, b''))
        if not count or name != key or len(data) != count * layout.size:
            raise ValueError(f'Invalid {key!r} reference {ref} or count {count}')
        return layout.iter_unpack(data)

    info = single_record(rows, b'resolutionInfo', 32)
    _, _, count, ref = struct.unpack('<4Q', info)
    modes = []
    for i, fields in enumerate(referenced(b'resolutionData', count, ref, mode)):
        streams = referenced(b'streamConfiguration', fields[1], fields[2], stream)
        vc, dt, _, _, width, height, bits, kind = next(streams)
        fps, lanes, settle, three_phase = fields[10:12] + fields[14:16]
        if (vc != 0 or kind != 1 or (dt, bits) not in ((0x2b, 10), (0x2c, 12))
                or not width or not height or not math.isfinite(fps) or fps <= 0):
            raise ValueError(f'Invalid primary image in mode {i}')
        if (three_phase not in (0, 1) or not 1 <= lanes <= 4 - three_phase
                or not settle or len({lane_map >> (4 * n) & 15 for n in range(lanes)}) != lanes):
            raise ValueError(f'Invalid CSI transport in mode {i}')
        phy = f'C-PHY {lanes} trios' if three_phase else f'D-PHY {lanes} lanes'
        modes.append(f'mode={i} {width}x{height} RAW{bits} {fps:g} fps '
                     f'{phy} settleTimeNs={settle}')
    return modes


def check_modules(directory, records):
    indices = {row[1]: row[0] for row in records}
    if indices.keys() != MODULES.keys():
        raise ValueError('Unexpected PDX215 sensor set')
    for name, (module, lane_map) in MODULES.items():
        path = directory / f'com.sony.sensormodule.{module}.bin'
        with path.open('rb') as stream:
            blob = stream.read(1024 * 1024 + 1)
        if len(blob) > 1024 * 1024:
            raise ValueError(f'Oversized module {path}')
        rows = sensor_records(blob)
        if sensor_fields(rows) != (name, lane_map, 0):
            raise ValueError(f'Unexpected module identity or lane settings in {path}')
        camera_id, slot = camera_slot(rows, indices[name])
        modes = sensor_modes(rows, lane_map)
        print(f'{name} {module} laneAssign={lane_map:#06x} isComboMode=0 '
              f'cameraId={camera_id:#06x} CSIPHY={slot}')
        for mode in modes:
            print(' ', mode)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dtbo', type=Path, nargs='+')
    parser.add_argument('--base', type=Path, help='Sony base DTB for CAMSS and supply checks')
    parser.add_argument('--modules', type=Path, help='extracted Sony vendor/lib64/camera directory')
    args = parser.parse_args()
    files = args.dtbo
    reference = inspect(files[0], args.base)
    for path in files[1:]:
        for old, new in zip(reference, inspect(path, args.base), strict=True):
            if old != new:
                raise ValueError(f'Module {old[0]} differs in {path}')
    if args.modules:
        check_modules(args.modules, reference)
    for index, name, (bus, master, addr), reset, reg, width, ident, speed, _, on, off, rails in reference:
        print(f'{index} {name} CCI{bus}.{master} Sony address={addr << 1:#04x} I2C={addr:#04x} reset={reset} '
              f'ID={ident:#x} at {reg:#x}/{width}B mode={speed}')
        for prop, provider in rails.items():
            print(f'  {prop} -> {provider}')
        for label, steps in [('on', on), ('off', off)]:
            print(' ', label, ' '.join(cmd for cmd, _ in steps))
    if args.base:
        print('PDX215: 4 camera switches and both PM8008 reset routes and 14 LDO margins verified')
        print('SM8350: 6 CSIPHY clock and supply routes, 3 full and 2 Lite VFE/CSID pairs verified')
    print(f'Validated {len(files)} overlay(s) offline')


if __name__ == '__main__':
    main()
