#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check resolved connector graph, including both ends of each physical link."""
import subprocess
from pathlib import Path

dt = Path('out/standalone/pdx215.dtb')
def get(node,key):
    return subprocess.check_output(['fdtget','-tx',dt,node,key],text=True).strip()

def props(node):
    return subprocess.check_output(['fdtget','-p',dt,node],text=True).splitlines()

rtc = '/soc@0/spmi@c440000/pmic@0/rtc@6100'
for key, expected in (('compatible','qcom,pmk8350-rtc'), ('status','okay')):
    if subprocess.check_output(['fdtget','-ts',dt,rtc,key],text=True).strip() != expected:
        raise ValueError('Expected the enabled PMK8350 RTC')
if get(rtc,'reg') != '6100 6200' or get(rtc,'interrupts') != '0 62 1 1':
    raise ValueError('Unexpected PMK8350 RTC or alarm wiring')
if {'allow-set-time', 'qcom,no-alarm'} & set(props(rtc)):
    raise ValueError('Expected a read-only RTC counter with alarm support')

usb = '/soc@0/usb@a600000'
phy = '/soc@0/phy@88e8000'
pmic = '/pmic-glink'
port = pmic + '/connector@0'
tlmm = '/soc@0/pinctrl@f100000'
if get(pmic,'orientation-gpios').split() != [get(tlmm,'phandle'),'51','0']:
    raise ValueError('expected TLMM 81 active high')
if 'orientation-switch' not in props(phy):
    raise ValueError('unexpected GPIO override or missing PHY switch')
if 'usb-role-switch' not in props(usb):
    raise ValueError('missing role switch')
if any('maximum-speed' in props(node) for node in (usb,phy,port)):
    raise ValueError('expected controller speed defaults')


def link(a, b):
    if (get(a, 'phandle') != get(b, 'remote-endpoint') or
            get(b, 'phandle') != get(a, 'remote-endpoint')):
        raise ValueError((a, b))
    print(a, '<->', b)


def endpoint(node, index):
    return f'{node}/ports/port@{index}/endpoint'


def expect(node, key, value, fmt='x'):
    actual = subprocess.check_output(['fdtget', '-t' + fmt, dt, node, key],
                                     text=True).strip()
    if actual != value:
        raise ValueError(f'{node} {key}: {actual!r}, expected {value!r}')


def gpio(node, key, pin, flags=0):
    expect(node, key, f"{get(tlmm, 'phandle')} {pin:x} {flags:x}")


dp = '/soc@0/display-subsystem@ae00000/displayport-controller@ae90000'
mux = '/sbu-mux'
link(endpoint(usb, 0), endpoint(port, 0))
link(endpoint(usb, 1), endpoint(phy, 1))
link(endpoint(phy, 0), endpoint(port, 1))
link(endpoint(phy, 2), endpoint(dp, 1))
link(endpoint(port, 2), mux + '/port/endpoint')
expect(dp, 'status', 'okay', 's')
expect(endpoint(dp, 1), 'data-lanes', '0 1')
gpio(mux, 'enable-gpios', 54)
gpio(mux, 'select-gpios', 55)
if not {'orientation-switch', 'mode-switch'} <= set(props(mux)):
    raise ValueError('SBU mux needs orientation and alternate mode')

# The UART requires hardware flow control. Its upstream default has two pins.
qup = '/soc@0/geniqup@8c0000'
uart = qup + '/serial@890000'
pins = tlmm + '/bt-uart-state'
expect('/aliases', 'serial0', uart, 's')
expect(uart, 'compatible', 'qcom,geni-uart', 's')
expect(uart, 'status', 'okay', 's')
expect(uart, 'pinctrl-0', get(pins, 'phandle'))
for group, names in [('cts-rx', 'gpio68 gpio71'), ('rfr', 'gpio69'), ('tx', 'gpio70')]:
    node = f'{pins}/{group}-pins'
    expect(node, 'function', 'qup18', 's')
    expect(node, 'pins', names, 's')
bt = uart + '/bluetooth'
wifi = '/soc@0/pcie@1c00000/pcie@0/wifi@0'
pmu = '/wcn6855-pmu'
expect(bt, 'compatible', 'qcom,wcn6855-bt', 's')
gpio(pmu, 'bt-enable-gpios', 65)
gpio(pmu, 'wlan-enable-gpios', 64)
gpio(pmu, 'swctrl-gpios', 153)
for client in (wifi, bt):
    expect(client, 'vddaon-supply', get(pmu + '/regulators/ldo1', 'phandle'))
expect(bt, 'vddbtcmx-supply', get(pmu + '/regulators/ldo4', 'phandle'))
nfc = qup + '/i2c@884000/nfc@28'
expect(qup + '/i2c@884000', 'status', 'okay', 's')
expect(nfc, 'compatible', 'nxp,nxp-nci-i2c', 's')
expect(nfc, 'reg', '28')
gpio(nfc, 'enable-gpios', 62)
gpio(nfc, 'firmware-gpios', 86)
gpio(nfc, 'interrupts-extended', 87, 1)

flash = '/soc@0/spmi@c440000/pmic@2/led-controller@ee00'
expect(flash, 'status', 'okay', 's')
expect(flash + '/led-0', 'led-sources', '1 4')
for key, limit in [('led-max-microamp', 100000), ('flash-max-microamp', 200000),
                   ('flash-max-timeout-us', 100000)]:
    expect(flash + '/led-0', key, str(limit), 'u')

# The headset should neither claim the internal DMIC back end nor add a
# second WCD component via aux-devs.
# The SM8450 fallback selects the v9.2 LPASS TX widget table.
# Preserve the DT string boundaries, including spaces within widget names.
expect('/soc@0/codec@3220000', 'compatible',
       'qcom,sm8350-lpass-tx-macro qcom,sm8450-lpass-tx-macro', 's')
raw = subprocess.check_output(['fdtget', '-tbx', dt, '/sound', 'audio-routing'])
raw = bytes(int(v, 16) for v in raw.split())
routing = raw.removesuffix(b'\0').decode().split('\0')
routes = list(zip(routing[::2], routing[1::2], strict=True))
required = {('TX SWR_INPUT1', 'ADC2_OUTPUT'), ('AMIC2', 'MIC BIAS2'),
            ('IN1_HPHL', 'HPHL_OUT'), ('IN2_HPHR', 'HPHR_OUT'),
            ('TX DMIC0', 'VA DMIC0'), ('TX DMIC3', 'VA DMIC3'),
            ('VA DMIC0', 'MIC BIAS3'), ('VA DMIC3', 'MIC BIAS1')}
if len(routes) != len(set(routes)) or set(routes) != required:
    raise ValueError(f'Unexpected Xperia audio routes: {routes}')
if 'aux-devs' in props('/sound'):
    raise ValueError('WCD is already a DAI codec')
aprs = '/soc@0/remoteproc@3000000/glink-edge/apr'
asm = get(aprs + '/service@7/dais', 'phandle')
for number in (1, 2):
    frontend = f'/sound/mm{number}-dai-link'
    expect(frontend, 'link-name', f'MultiMedia{number}', 's')
    expect(frontend + '/cpu', 'sound-dai', f'{asm} {number - 1}')
clock = get('/soc@0/clock-controller@32a9000', 'phandle')
for index, addr in enumerate(('3210000', '3230000')):
    bus = '/soc@0/soundwire@' + addr
    expect(bus, 'resets', f'{clock} {index}')
    expect(bus, 'reset-names', 'swr_audio_cgcr', 's')
amps = '/soc@0/geniqup@ac0000/i2c@a8c000/speaker-amp@'
for addr, side in (('40', 'L'), ('41', 'R')):
    expect(amps + addr, 'sound-name-prefix', side, 's')
    expect(amps + addr, 'cirrus,subsystem-id', 'sony-pdx215', 's')
afe = aprs + '/service@4/dais'
expect(afe + '/dai@93', 'qcom,sd-lines', '0')
expect('/sound/speaker-playback-dai-link/cpu', 'sound-dai', get(afe, 'phandle') + ' 93')
for name, port_id, codecs in (
    ('speaker-playback', 0x93, [(amps + '40', 0), (amps + '41', 0)]),
    ('wcd-playback', 113, [('/audio-codec', 0), ('/soc@0/soundwire@3210000', 0),
                           ('/soc@0/codec@3200000', 0)]),
    ('wcd-capture', 114, [('/audio-codec', 1), ('/soc@0/soundwire@3230000', 0),
                          ('/soc@0/codec@3220000', 1)]),
    ('dmic-capture', 120, [('/soc@0/codec@3220000', 0)]),
):
    dai = f'/sound/{name}-dai-link'
    if get(dai + '/cpu', 'sound-dai').split()[1:] != [f'{port_id:x}']:
        raise ValueError(dai)
    expect(dai + '/codec', 'sound-dai',
           ' '.join(f"{get(node, 'phandle')} {index}" for node, index in codecs))

children = subprocess.check_output(['fdtget', '-l', dt, '/soc@0/geniqup@9c0000/i2c@990000'],
                                   text=True).splitlines()
if any(child.endswith('@48') for child in children):
    raise ValueError('touch must remain opt-in after boot')
camcc = '/soc@0/clock-controller@ad00000'
expect(camcc, 'compatible', 'qcom,sm8350-camcc', 's')
expect(camcc, 'reg', '0 ad00000 0 10000')

# Sideband switches are active high. Keep GPIOs untouched during bring-up.
spmi = '/soc@0/spmi@c440000'
for suffix, bank, pin in (
    ('0-vana', spmi + '/pmic@2/gpio@8800', 9),
    ('1-vana', tlmm, 166),
    ('3-vana', tlmm, 2),
    ('4-lvdd', spmi + '/pmic@3/gpio@8800', 6),
):
    switch = '/regulator-camera' + suffix
    expect(switch, 'compatible', 'regulator-fixed', 's')
    expect(switch, 'status', 'disabled', 's')
    expect(switch, 'gpio', f"{get(bank, 'phandle')} {pin:x} 0")
    expect(switch, 'enable-active-high', '')
    if {'regulator-always-on', 'regulator-boot-on', 'gpios'} & set(props(switch)):
        raise ValueError(f'Unexpected camera switch override at {switch}')

# Sagami has two masters per CCI. The first stage must not probe sensors.
cam = get(camcc, 'phandle')
receiver = '/soc@0/camss@ac6a000'
expect(receiver, 'compatible', 'qcom,sm8350-camss', 's')
expect(receiver, 'status', 'disabled', 's')
expect(receiver, 'power-domains', ' '.join(f'{cam} {pd}' for pd in (3, 4, 5, 6)))
expect(receiver, 'power-domain-names', 'ife0 ife1 ife2 top', 's')
phys = [f'csiphy{i}' for i in range(6)]
vfes = ['vfe0', 'vfe1', 'vfe2', 'vfe_lite0', 'vfe_lite1']
windows = [(0xac6a000 + i * 0x2000, 0x2000) for i in range(6)]
windows += [(0xacb4000, 0xd000), (0xacc3000, 0xd000), (0xacef000, 0xd000),
            (0xacd9000, 0x2200), (0xacdb200, 0x2200)]
windows += [(0xac40000, 0x1000), (0xac42000, 0x8000)]
expect(receiver, 'reg-names', ' '.join(phys + vfes + ['cpas_top', 'camnoc']), 's')
expect(receiver, 'reg', ' '.join(f'0 {base:x} 0 {size:x}' for base, size in windows))
irqs = [477, 478, 479, 448, 122, 89, 465, 467, 641, 469, 360, 464, 466, 640, 468, 359, 459]
expect(receiver, 'interrupt-names', ' '.join(phys + vfes + [f'csid{i}' for i in range(5)] + ['camnoc']), 's')
expect(receiver, 'interrupts', ' '.join(f'0 {irq:x} 1' for irq in irqs))
gates = {}
for i, name in enumerate(phys):
    gates[name] = 27 + i
    gates[name + '_timer'] = 15 + 2 * i
for i in range(3):
    for j, suffix in enumerate(('_ahb', '_areg', '_axi', '', None, '_cphy_rx', '_csid')):
        if suffix is not None:
            gates[f'vfe{i}' + suffix] = 38 + 9 * i + j
gates.update(vfe_lite_ahb=64, vfe_lite_axi=65, vfe_lite=66, vfe_lite_cphy_rx=68, vfe_lite_csid=69)
gates.update(slow_ahb_src=118, cpas_ahb=13, core_ahb=12, camnoc_axi=5, fast_ahb_src=33)
gate_ids = {name: f'{cam} {gate:x}' for name, gate in gates.items()}
gcc = get('/soc@0/clock-controller@100000', 'phandle')
gate_ids.update(gcc_axi_hf=f'{gcc} 15', gcc_axi_sf=f'{gcc} 16')
gate_names = subprocess.check_output(['fdtget', '-ts', dt, receiver, 'clock-names'], text=True).split()
if len(gate_names) != len(gate_ids) or set(gate_names) != gate_ids.keys():
    raise ValueError('Missing or duplicate CAMSS gate')
expect(receiver, 'clocks', ' '.join(gate_ids[name] for name in gate_names))
gem, config, mmss, memory = (get('/soc@0/interconnect@' + addr, 'phandle')
                             for addr in ('9100000', '1500000', '1740000', '1580000'))
expect(receiver, 'interconnect-names', 'cam_ahb cam_hf_0_mnoc cam_sf_0_mnoc cam_sf_icp_mnoc', 's')
paths = [f'{gem} 2 0 {config} 7 0'] + [f'{mmss} {n} 0 {memory} 1 0' for n in (0, 2, 1)]
expect(receiver, 'interconnects', ' '.join(paths))
for rail, number, low, high in [('phy', 5, 880000, 888000), ('pll', 6, 1200000, 1208000)]:
    regulator = f'/soc@0/rsc@18200000/regulators-0/ldo{number}'
    expect(receiver, f'vdda-{rail}-supply', get(regulator, 'phandle'))
    expect(regulator, 'regulator-min-microvolt', f'{low:x}')
    expect(regulator, 'regulator-max-microvolt', f'{high:x}')
    expect(regulator, 'regulator-allow-set-load', '')

for index, (address, irq) in enumerate((('ac4f000', 460), ('ac50000', 271))):
    cci = '/soc@0/cci@' + address
    expect(cci, 'compatible', 'qcom,sm8350-cci qcom,msm8996-cci', 's')
    expect(cci, 'status', 'disabled', 's')
    expect(cci, 'reg', f'0 {address} 0 1000')
    expect(cci, 'interrupts', f'0 {irq:x} 1')
    expect(cci, 'power-domains', f'{cam} 6')
    clocks = (5, 118, 13, 8 + 2*index, 9 + 2*index)
    expect(cci, 'clocks', ' '.join(f'{cam} {clk:x}' for clk in clocks))
    expect(cci, 'clock-names', 'camnoc_axi slow_ahb_src cpas_ahb cci cci_src', 's')
    expect(cci, 'pinctrl-names', 'default sleep', 's')
    for num, (state, bias) in enumerate((('default', 'bias-pull-up'), ('sleep', 'bias-pull-down'))):
        pins = f'{tlmm}/cci{index}-{state}-state'
        expect(cci, f'pinctrl-{num}', get(pins, 'phandle'))
        expect(pins, 'pins', ' '.join(f'gpio{107 + 4*index + i}' for i in range(4)), 's')
        expect(pins, 'function', 'cci_i2c', 's')
        expect(pins, 'drive-strength', '2')
        if {p for p in props(pins) if p.startswith('bias-')} != {bias}:
            raise ValueError(f'Unexpected CCI bias on {pins}')
    buses = subprocess.check_output(['fdtget', '-l', dt, cci], text=True).splitlines()
    if sorted(buses) != ['i2c-bus@0', 'i2c-bus@1']:
        raise ValueError(f'Unexpected masters on {cci}')
    for master in range(2):
        bus = f'{cci}/i2c-bus@{master}'
        expect(bus, 'reg', str(master))
        expect(bus, 'clock-frequency', '186a0')
        if subprocess.check_output(['fdtget', '-l', dt, bus]).strip():
            raise ValueError(f'Unreviewed camera client on {bus}')
print('PDX215 camera control buses verified (disabled)')
print('PDX215 radio, flash, audio and touch checks passed')
