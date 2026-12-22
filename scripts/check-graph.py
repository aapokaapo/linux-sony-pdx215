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
if 'aux-devs' in props('/sound'):
    raise ValueError('WCD is already a DAI codec')
for name, port_id, codecs in (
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
print('PDX215 radio, flash, audio and touch checks passed')
