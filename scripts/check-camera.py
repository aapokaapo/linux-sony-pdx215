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

    def check_bus():
        node = '/soc/qcom,cam-cpas'
        gcc = handle('clock_gcc')
        cc = handle('clock_camcc')
        if (read('-ts', node, 'reg-names') != ['cam_cpas_top', 'cam_camnoc', 'cam_rpmh']
                or cells(node, 'reg') != (0xac40000, 0x1000, 0xac42000, 0x8000, 0xbbf0000, 0x1f00)
                or cells(node, 'interrupts') != (0, 459, 1)
                or cells(node, 'camss-vdd-supply') != (handle('cam_cc_titan_top_gdsc'),)):
            raise ValueError('Unexpected CPAS and CAMNOC layout')
        clocks = (gcc, 21, gcc, 22, gcc, 23, cc, 118, cc, 13, cc, 12, cc, 6, cc, 5, cc, 33)
        rates = cells(node, 'clock-rates')
        names = ('gcc_ahb_clk gcc_axi_hf_clk gcc_axi_sf_clk slow_ahb_clk_src '
                 'cpas_ahb_clk cpas_core_ahb_clk camnoc_axi_clk_src camnoc_axi_clk '
                 'cpas_fast_ahb_clk_src').split()
        levels = 'suspend lowsvs svs svs_l1 nominal nominal_l1 turbo'.split()
        # Sony requests MHz on slow AHB, CAMNOC AXI and fast AHB sources only.
        requests = [(0, 0, 0), (80, 300, 100), (80, 400, 200), (80, 400, 300),
                    (80, 400, 400), (80, 400, 400), (80, 480, 400)]
        expected = tuple(mhz * 1000000 for slow, axi, fast in requests
                         for mhz in (0, 0, 0, slow, 0, 0, axi, 0, fast))
        if (cells(node, 'clocks') != clocks or rates != expected
                or read('-ts', node, 'clock-names') != names
                or read('-ts', node, 'clock-cntl-level') != levels
                or read('-ts', node, 'src-clock-name') != ['camnoc_axi_clk_src']
                or cells(node, 'control-camnoc-axi-clk') != ()
                or cells(node, 'camnoc-bus-width') != (32,)
                or cells(node, 'camnoc-axi-clk-bw-margin-perc') != (20,)
                or cells(node, 'camnoc-axi-min-ib-bw') != (3000000000,)):
            raise ValueError('Unexpected Sony CAMNOC clock or bandwidth parameters')

        if (cells(node, 'cam-ahb-num-cases') != (8,)
                or cells(node, 'cam-ahb-bw-KBps') !=
                (0, 0, 0, 76800, 0, 76800, 0, 150000, 0, 150000,
                 0, 300000, 0, 300000, 0, 300000)):
            raise ValueError('Unexpected Sony CPAS AHB votes')

        # Android interconnect IDs differ from the upstream Linux bindings.
        if cells(node, 'interconnects') != (handle('gem_noc'), 2, handle('config_noc'), 0x205):
            raise ValueError('Unexpected camera configuration path')
        mmss, memory = handle('mmss_noc'), handle('mc_virt')
        for bus, name, master in [('rt0', 'cam_hf_0', 15), ('nrt0', 'cam_sf_0', 17),
                                  ('nrt1', 'cam_sf_icp', 16)]:
            port = symbol(f'level3_{bus}_rd_wr_sum')
            if ('ib-bw-voting-needed' in read('-p', port)) != (bus == 'rt0'):
                raise ValueError(f'Unexpected instantaneous bandwidth policy at {port}')
            path = port + '/qcom,axi-port-mnoc'
            if (read('-ts', path, 'interconnect-names') != [name]
                    or cells(path, 'interconnects') != (mmss, master, memory, 0x200)):
                raise ValueError(f'Unexpected Sony interconnect at {path}')

        # Follow every raw write to the real-time HF port by phandle.
        def link(child, parent, merge):
            path = symbol(child)
            if (cells(path, 'parent-node') != (handle(parent),)
                    or cells(path, 'traffic-merge-type') != (merge,)):
                raise ValueError(f'Unexpected raw write aggregation at {path}')

        link('level2_rt0_wr', 'level3_rt0_rd_wr_sum', 1)
        for group in (1, 2, 3):
            link(f'level1_rt0_wr{group}', 'level2_rt0_wr', 0)
        for i, group in enumerate((3, 3, 2, 1, 2)):
            suffix = 'pixel_raw' if i < 3 else 'all'
            leaf = symbol(f'ife{i}_rdi_{suffix}_wr')
            if (read('-ts', leaf, 'client-name') != [f'ife{i}']
                    or cells(leaf, 'traffic-transaction-type') != (1,)
                    or cells(leaf, 'constituent-paths') != (4, 5, 6, 9 if i < 3 else 7)
                    or cells(leaf, 'parent-node') != (handle(f'level1_rt0_wr{group}'),)):
                raise ValueError(f'Unexpected raw write route at {leaf}')

    check_bus()
    # Sony lists source clocks as well as gates. Rates apply to the sources.
    cc = handle('clock_camcc')
    titan = handle('cam_cc_titan_top_gdsc')
    pll = handle('pm8350_l6')
    phy = handle('pm8350_l5')
    for index in range(6):
        node = f'/soc/qcom,csiphy{index}'
        timer = 15 + 2 * index
        names = ['cphy_rx_clk_src', f'csiphy{index}_clk',
                 f'csi{index}phytimer_clk_src', f'csi{index}phytimer_clk']
        if (read('-ts', node, 'clock-names') != names
                or cells(node, 'clocks') != (cc, 14, cc, 27 + index, cc, timer + 1, cc, timer)
                or cells(node, 'clock-rates') != (400000000, 0, 300000000, 0)):
            raise ValueError(f'Unexpected CSIPHY clocks at {node}')
        if (cells(node, 'gdscr-supply') != (titan,)
                or cells(node, 'csi-vdd-1p2-supply') != (pll,)
                or cells(node, 'csi-vdd-0p9-supply') != (phy,)
                or read('-ts', node, 'regulator-names') != ['gdscr', 'csi-vdd-1p2', 'csi-vdd-0p9']
                or cells(node, 'rgltr-min-voltage') != (0, 1200000, 880000)
                or cells(node, 'rgltr-max-voltage') != (0, 1208000, 888000)
                or cells(node, 'rgltr-load-current') != (0, 54000, 96400)):
            raise ValueError(f'Unexpected CSIPHY supplies at {node}')

    # Full decoders share a domain with the corresponding IFE. Both Lite
    # pairs use the same local gates and only the Titan Top domain.
    for i, suffix in enumerate(('0', '1', '2', '-lite0', '-lite1')):
        lite = i >= 3
        start = 38 + 9 * i
        ife = (64, 65, 67, 66) if lite else tuple(start + k for k in (0, 1, 4, 3, 2))
        csid = ((70, 69, 14, 68, 67, 64, 66) if lite else
                (start + 7, start + 6, 14, start + 5, *ife[2:4], ife[1], ife[0], ife[4]))
        for kind, gates in [('ife', ife), ('csid', csid)]:
            node = '/soc/qcom,' + kind + suffix
            if (cells(node, 'camss-supply') != (titan,)
                    or cells(node, 'clocks') != tuple(v for gate in gates for v in (cc, gate))):
                raise ValueError(f'Unexpected Titan clock or supply at {node}')
            if not lite and cells(node, f'ife{i}-supply') != (handle(f'cam_cc_ife_{i}_gdsc'),):
                raise ValueError(f'Unexpected IFE domain at {node}')
            rates = cells(node, 'clock-rates')
            core = 4 if kind == 'csid' else 2
            expected = (400, 480, 480, 480, 480) if lite else (338, 475, 600, 720, 720)
            if (len(rates) != 5 * len(gates)
                    or rates[core::len(gates)] != tuple(v * 1000000 for v in expected)
                    or (kind == 'csid' and rates[::len(gates)] != (400000000,) * 5)):
                raise ValueError(f'Unexpected Titan clock rates at {node}')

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
    step = sensor + '/SUN08BS0/power_on'
    # PM8008i L7 may reset to 2800 mV, above the sensor's 1800 mV I/O setting.
    rails = {
        'cam_vio': ('pm8008i_l7', (1, 1800, 0, 1000)),
        'cam_vana': ('pm8008i_l6', (2, 2800, 0, 1000)),
        'cam_vdig': ('pm8008j_l1', (0, 1200, 0, 13500)),
    }
    if read('-ts', step, 'commands') != [*rails, 'cam_clk', 'gpio_reset', 'exit']:
        raise ValueError('Unexpected SUN08BS0 power sequence')
    for supply, (provider, command) in rails.items():
        if cells(sensor, supply + '-supply') != (handle(provider),):
            raise ValueError(f'Unexpected SUN08BS0 {supply} supply')
        if cells(step, supply) != command:
            raise ValueError(f'Unexpected SUN08BS0 {supply} power command')
        minimum, = cells(symbol(provider), 'regulator-min-microvolt')
        maximum, = cells(symbol(provider), 'regulator-max-microvolt')
        if not minimum <= command[1] * 1000 <= maximum:
            raise ValueError(f'SUN08BS0 {supply} outside {provider} limits')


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


# Non-combo CSIPHY v1.2.3 reference. All addresses are relative offsets.
# Register data adapted from cam_csiphy_1_2_3_hwreg.h (GPL-2.0-only)
# Copyright (c) 2019-2021, The Linux Foundation. All rights reserved.
CPHY_LIMITS = (4332000000, 6840000000, 7980000000, 10260000000)
COMMON = ((0x818, 1), (0x81c, 0x5a))


def shared_writes(active, slot, start):
    """Model the first start and last stop across the six mapped receivers."""
    if slot not in range(6) or (slot in active) == start:
        raise ValueError('Invalid CSIPHY transition')
    if active != (set() if start else {slot}):
        return []
    return [(port, offset, value if start else 0)
            for port in range(6) for offset, value in COMMON]


def receiver_writes(cphy, lanes, settle, rate):
    """Yield (offset, value, minimum delay in us) for local mode configuration."""
    if not cphy:
        yield (0x814, 0xd5, 0)
        yield from ((offset, value, 0) for offset, value in COMMON)
        yield (0x824, 0x72, 0)
        # The reference configures every bank, including the clock at 0x700.
        for base in (0, 0x700, 0x200, 0x400, 0x600):
            clock = base == 0x700
            yield (base + 0x30, 0, 0)
            yield (base + 0x24, 0, 0)
            if clock:
                yield (base + 0x28, 4, 0)
            yield (base, 0x80 if clock else 0x91, 0)
            if clock:
                yield (base + 0x0c, 0xff, 0)
            for reg, value in ((0x38, 0x1f if clock else 0xfe), (0x2c, 1),
                               (0x34, 15), (0x10, 0x52), (0x1c, 10), (0x14, 0x60),
                               (0x3c, 0xb8), (4, 12), (0x20, 0), (8, settle)):
                yield (base + reg, value, 0)
            yield (0x800, 2, 0)
    else:
        limit = next((n for n in CPHY_LIMITS if rate <= n), None)
        if limit is None:
            raise ValueError('C-PHY rate exceeds the reference table')
        yield (0x814, 0x2a, 0)
        yield from ((offset, value, 0) for offset, value in COMMON)
        for bank in range(3):
            base, aux = 0x100 + bank * 0x200, 0x900 + bank * 0x100
            for reg, value in ((0x90, 8), (0x94, 8), (0x98, 0x1a)):
                yield (aux + reg, value, 0)
            yield (aux + 0x8c, 0xaf, 100)
            for reg, value in ((0x68, 0x80), (0x6c, 0x25), (0x5c, 0x46), (4, 6),
                               (12, settle & 255), (8, settle >> 8), (0x14, 0x20),
                               (0x50, 0), (0x88, 0), (0x8c, 127), (0x90, 127),
                               (0x18, 0x3e), (0x1c, 0x41), (0x20, 0x41), (0x24, 127),
                               (0x28, 0), (0x2c, 0), (0x60, 2), (0xcc, 0x41),
                               (0x64, 0x33), (0xdc, 0x50)):
                yield (base + reg, value, 0)
            yield (aux + 0x84, 0x20, 0)
            yield (aux + 0xb0, 1, 0)
            yield (0x800, 14, 0)
        for lane in lanes:
            aux = 0x900 + lane * 0x100
            fast = limit > CPHY_LIMITS[0]
            yield (0x144 + lane * 0x200, 0xa2 if fast else 0x22, 0)
            if fast:
                yield (aux + 0x88, 5, 0)
                yield (aux + 0x80, 0x61, 0)
            yield (aux + 0xb4, 4 if limit > CPHY_LIMITS[1] else 8, 10)

    for i, mask in enumerate(bytes.fromhex('ff ff fb ff 7f ff ff ef ff ff ff')):
        yield (0x82c + 4 * i, mask, 0)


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
                or not 0 < settle <= (65535 if three_phase else 255)):
            raise ValueError(f'Invalid CSI timing or lane count in mode {i}')
        order = tuple(lane_map >> (4 * n) & 15 for n in range(lanes))
        clock = fields[7]
        if (len(set(order)) != lanes or max(order) >= 4 - three_phase
                or not 0 < clock <= (2**64 - 1) // bits):
            raise ValueError(f'Invalid CSI transport in mode {i}')
        phy = f'C-PHY {lanes} trios' if three_phase else f'D-PHY {lanes} lanes'
        rate = clock * bits // lanes
        writes = list(receiver_writes(three_phase, order, settle, rate))
        modes.append((f'mode={i} {width}x{height} RAW{bits} {fps:g} fps '
                     f'{phy} settleTimeNs={settle} dataRate={rate}', writes))
    return modes


def check_modules(directory, records, trace=None):
    selected = None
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
        for i, (mode, writes) in enumerate(modes):
            print(' ', mode)
            if trace == [slot, i]:
                selected = writes
    if trace is not None:
        if selected is None:
            raise ValueError('Unknown receiver or mode')
        slot = trace[0]
        for offset, value, delay in selected:
            print(f'local {slot} {offset:#05x} {value:#04x} delay_us={delay}')
        for start, active in ((True, set()), (False, {slot})):
            event = 'first-start' if start else 'last-stop'
            for port, offset, value in shared_writes(active, slot, start):
                print(f'{event} {port} {offset:#05x} {value:#04x}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dtbo', type=Path, nargs='+')
    parser.add_argument('--base', type=Path, help='Sony base DTB for CAMSS and supply checks')
    parser.add_argument('--modules', type=Path, help='extracted Sony vendor/lib64/camera directory')
    parser.add_argument('--trace', type=int, nargs=2, metavar=('SLOT', 'MODE'),
                        help='print offline SM8350 register reference for one mode')
    args = parser.parse_args()
    if args.trace and not (args.base and args.modules):
        parser.error('--trace requires --base and --modules')
    files = args.dtbo
    reference = inspect(files[0], args.base)
    for path in files[1:]:
        for old, new in zip(reference, inspect(path, args.base), strict=True):
            if old != new:
                raise ValueError(f'Module {old[0]} differs in {path}')
    if args.modules:
        check_modules(args.modules, reference, args.trace)
    for index, name, (bus, master, addr), reset, reg, width, ident, speed, _, on, off, rails in reference:
        print(f'{index} {name} CCI{bus}.{master} Sony address={addr << 1:#04x} I2C={addr:#04x} reset={reset} '
              f'ID={ident:#x} at {reg:#x}/{width}B mode={speed}')
        for prop, provider in rails.items():
            print(f'  {prop} -> {provider}')
        for label, steps in [('on', on), ('off', off)]:
            print(' ', label, ' '.join(cmd for cmd, _ in steps))
    if args.base:
        print('PDX215: 4 camera switches and both PM8008 reset routes and 14 LDO margins verified')
        print('SM8350: CPAS, 5 raw write routes, shared CAMNOC and 4 interconnect paths verified')
        print('SM8350: 6 CSIPHY clock and supply routes, 3 full and 2 Lite VFE/CSID pairs verified')
    print(f'Validated {len(files)} overlay(s) offline')


if __name__ == '__main__':
    main()
