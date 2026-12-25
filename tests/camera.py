# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the camera checks with synthetic data, without vendor firmware."""
from pathlib import Path
import runpy
import struct
import unittest

root = Path(__file__).resolve().parents[1]
script = root / 'scripts/check-camera.py'
camera = runpy.run_path(str(script if script.exists() else root.parent / 'tools/check-camera.py'))


class Camera(unittest.TestCase):
    def setUp(self):
        self.tree = {}
        for n, irq in enumerate([477, 478, 479, 448, 122, 89]):
            self.block(f'csiphy{n}', 'csiphy-v1.2.3', (0xac6a000 + n * 8192, 8192), irq)
        for suffix, start, csid, spi in [
            ('0', 0xacb4000, 0xacb5200, 465),
            ('1', 0xacc3000, 0xacc4200, 467),
            ('2', 0xacef000, 0xacf0200, 641),
            ('-lite0', 0xacd9000, 0xacd9200, 469),
            ('-lite1', 0xacdb200, 0xacdb400, 360),
        ]:
            lite = suffix.startswith('-lite')
            version = '-lite580' if lite else '580'
            regs = (start, 0x2200) if lite else (start, 0xd000, 0xac42000, 0x8000)
            self.block('ife' + suffix, 'vfe' + version, regs, spi)
            self.block('csid' + suffix, 'csid' + version, (csid, 4096), spi - 1)

    def block(self, name, compatible, regs, spi):
        self.tree['/soc/qcom,' + name] = {
            'compatible': ['qcom,' + compatible], 'status': ['ok'],
            'reg': regs, 'interrupts': (0, spi, 1),
        }

    def check(self):
        camera['check_pipeline'](lambda fmt, n, p: self.tree[n][p],
                                 lambda n, p: self.tree[n][p])

    def test_layout(self):
        self.check()
        for name, prop, value in [
            ('csid2', 'reg', (0xacef200, 4096)),
            ('ife2', 'compatible', ['qcom,vfe-lite580']),
            ('ife0', 'reg', (0xacb4000, 0xd000)),
            ('csid-lite0', 'interrupts', (0, 469, 1)),
            ('csiphy5', 'status', ['disabled']),
        ]:
            with self.subTest(name=name):
                node = self.tree['/soc/qcom,' + name]
                old, node[prop] = node[prop], value
                with self.assertRaises(ValueError):
                    self.check()
                node[prop] = old

    def test_sensor_fields(self):
        names = [b'sensorName', b'sensorName', b'laneAssign', b'isComboMode']
        blob = bytearray(232 + 72 * 4 + 48 + 32)
        struct.pack_into('<28s', blob, 0, b'QTI Chromatix Header')
        struct.pack_into('<III', blob, 28, len(blob), 2, 0)
        struct.pack_into('<II', blob, 152, 160, 3)
        data = 232 + 72 * 4
        struct.pack_into('<9Q', blob, 160, 0, 232, 288, 1, data, 48, 2, data + 48, 32)
        for i, (name, offset) in enumerate(zip(names, (0, 16, 32, 40), strict=True)):
            struct.pack_into('<Q32sQQQQ', blob, 232 + i * 72, i + 1, name, 0, 0,
                             offset, 16 if i < 2 else 8)
        struct.pack_into('<16s16sQQ', blob, data, b'TEST', b'TEST', 0x210, 0)
        def parse(data):
            return camera['sensor_fields'](camera['sensor_records'](data))

        self.assertEqual(parse(bytes(blob)), ('TEST', 0x210, 0))
        for index in (0, 28, 32, 152, 176, 232, 232 + 56, data + 16):
            changed = bytearray(blob)
            changed[index] ^= 0xff
            with self.subTest(index=index), self.assertRaises(ValueError):
                parse(bytes(changed))
        with self.assertRaises(ValueError):
            parse(blob[:100])

    def test_camera_slot(self):
        def config(value):
            return b'moduleConfiguration', struct.pack('<Q360x', value)

        slot = camera['camera_slot']
        rows = {1: config(0x301)}
        self.assertEqual(slot(rows, 3), (0x301, 3))
        for bad in ({}, {1: config(0x201)}, {1: config(0x10301)},
                    {1: config(0x301), 2: config(0x301)}):
            with self.assertRaises(ValueError):
                slot(bad, 3)

    def test_mixed_phy(self):
        def mode(ref=3, fps=238.32, lanes=4, phase=0, clock=466290000, settle=34):
            return struct.pack('<3Q32xQ16xdQ16x2Q224x', 0, 1, ref, clock, fps, lanes, settle, phase)

        def image(bits):
            return b'streamConfiguration', struct.pack('<8Q', 0, 43, 0, 0, 720, 700, bits, 1)

        rows = {
            1: (b'resolutionInfo', struct.pack('<4Q', 0, 0, 2, 2)),
            2: (b'resolutionData', mode() + mode(4, 330, 3, 1)),
            3: image(10), 4: image(10),
        }
        parse = camera['sensor_modes']
        self.assertEqual([label for label, _ in parse(rows, 0x3210)], [
            'mode=0 720x700 RAW10 238.32 fps D-PHY 4 lanes settleTimeNs=34 dataRate=1165725000',
            'mode=1 720x700 RAW10 330 fps C-PHY 3 trios settleTimeNs=34 dataRate=1554300000',
        ])
        for bad in (mode(ref=0), mode(ref=2), mode(phase=1), mode(phase=2),
                    mode(lanes=0), mode(clock=0), mode(settle=256), mode(fps=float('nan')), b''):
            with self.assertRaises(ValueError):
                parse(rows | {2: (b'resolutionData', mode() + bad)}, 0x3210)
        with self.assertRaises(ValueError):
            parse(rows | {4: image(12)}, 0x3210)
        with self.assertRaises(ValueError):
            parse(rows, 0x2210)

        with self.assertRaises(ValueError):
            parse(rows, 0x4210)

    def test_shared_receiver_state(self):
        writes = camera['shared_writes']
        for mask in range(64):
            active = {i for i in range(6) if mask & (1 << i)}
            for slot in range(6):
                start = slot not in active
                with self.assertRaises(ValueError):
                    writes(active, slot, not start)
                expected = []
                if not active - {slot}:
                    for port in range(6):
                        expected.extend([(port, 0x818, int(start)),
                                         (port, 0x81c, 90 if start else 0)])
                self.assertEqual(writes(active, slot, start), expected)
        with self.assertRaises(ValueError):
            writes(set(), 6, True)

    def test_receiver_trace(self):
        plan = camera['receiver_writes']
        trace = list(plan(False, (0, 1), 18, 300000000))
        self.assertEqual(len(trace), 87)
        self.assertEqual(trace[:4], [(0x814, 0xd5, 0), (0x818, 1, 0),
                                     (0x81c, 90, 0), (0x824, 0x72, 0)])
        self.assertEqual([reg for reg, value, _ in trace if value == 18],
                         [8, 0x708, 0x208, 0x408, 0x608])
        self.assertNotIn((0x28, 0, 0), trace)
        self.assertIn((0x728, 4, 0), trace)
        for rate, count, value in ((4332000000, 104, 8), (4332000001, 110, 8),
                                   (6840000000, 110, 8), (6840000001, 110, 4),
                                   (7980000000, 110, 4), (7980000001, 110, 4),
                                   (10260000000, 110, 4)):
            trace = list(plan(True, (2, 0, 1), 0x1234, rate))
            self.assertEqual(len(trace), count)
            self.assertEqual(trace[0], (0x814, 42, 0))
            self.assertIn((0x10c, 0x34, 0), trace)
            self.assertIn((0x108, 0x12, 0), trace)
            self.assertEqual([r for r in trace if r[2] == 10],
                             [(0xbb4, value, 10), (0x9b4, value, 10), (0xab4, value, 10)])
            self.assertEqual(sum(r[2] for r in trace), 330)
        with self.assertRaises(ValueError):
            list(plan(True, (0, 1, 2), 34, 10260000001))

    def test_rails(self):
        props = {'cam_vio-supply': (12,), 'cam-vreg-name': ['cam_vio']}
        def resolve(targets):
            return camera['supplies'](lambda fmt, n, *p: props[p[0]] if p else list(props),
                                      lambda n, p: props[p], '/module', targets)
        expected = {'cam_vio-supply': '/regulator'}
        self.assertEqual(resolve({12: '/regulator'}), expected)
        props['cam_vio-supply'] = (27,)
        self.assertEqual(resolve({27: '/regulator'}), expected)
        for targets in ({}, {27: None}):
            with self.assertRaises(ValueError):
                resolve(targets)
        del props['cam_vio-supply']
        with self.assertRaises(ValueError):
            resolve({27: '/regulator'})


if __name__ == '__main__':
    unittest.main()
