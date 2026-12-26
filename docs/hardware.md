# Xperia 1 III hardware plan

Target the XQ-BC52 with the kernel revision in [kernel.version](../kernel.version).
Treat a successful build, a driver probe and an end-to-end hardware test as
three separate milestones. The device tree describes wiring. Distribution
packages provide firmware, audio controls, radio policy and applications.

## Implementation and test order

1. **Radios.** Reuse the PCIe WLAN power sequencer for the Bluetooth side of
   QCA6490. Wire all four UART signals. Bring up NXP NCI separately from the
   secure element. Verify cold boot with Wi-Fi active, Bluetooth discovery,
   pairing, concurrent traffic and a read-only NFC tag scan.
2. **Wired audio.** Add WCD9380 stereo output and headset input while
   preserving the internal digital microphones. Verify jack insertion,
   left/right playback at low gain, unplug, and both capture sources.
   Bind the Cirrus amplifiers separately. Require matched speaker protection
   data and validated I2S clocks before driving the internal speakers.
3. **USB-C video.** Check the DP controller, QMP PHY, PMIC GLINK and SBU
   switch against Sony wiring. Require both plug orientations, hotplug,
   display sleep, and USB host/device regression tests.
4. **Touch.** Preserve the bootloader state and the working event protocol.
   A previous generic touchscreen bring-up caused a boot loop. Test a
   read-only input path independently of panel and power sequencing.
5. **Camera, flash, biometrics and positioning.** Identify silicon, rails,
   clocks, interrupt ownership and firmware interfaces before enabling
   individual devices. Require a working SM8350 capture pipeline before
   attaching sensors. Verify positioning via the modem service interface.
6. **Power and regression.** Measure idle current, suspend/resume and USB
   charging with each device independently. Verify Wi-Fi, display, storage,
   sound, sensors, haptics, keys, GPU and video after each change.

Keep a known-good recovery image available. Test one subsystem at a time
before combining changes on a phone. Keep personal radio addresses, vendor
blobs, calibration data and modem partitions out of the source tree.

## What is in this build

The additions below have build and host checks. A focused XQ-BC52 test
enabled only the Wi-Fi and Bluetooth changes on a working Fedora system.
GENI registered UART18 as ttyHS0 via the serial0 alias. Without a serial
alias the driver failed with "Invalid line -19". BlueZ discovered nearby
devices with Wi-Fi active. Sustained traffic and the complete board
configuration still need hardware tests.

A later XQ-BC52 test paired a WH-1000XM3 headset and confirmed left and
right LDAC playback. BlueZ used a signed upstream uinput module for AVRCP
play, next and previous events. The configuration now builds uinput in.
Bluetooth volume changed in both directions during active playback.
The HFP mSBC microphone delivered a 30-second signal with automatic
profile switching temporarily disabled. The first direct capture lost its
source after four seconds with switching enabled. Automatic switching and
pause handling still need verification.

For this WCN6855 revision, include qca/wcnhpbtfw10.tlv and
qca/wcnhpnv10.bin in the initramfs if the built-in driver probes before
the root filesystem is available. The upstream driver tried the board
file wcnhpnv10.b48 and fell back to the generic NVM. Keep the firmware
names intact. If the controller lacks a unique address, provide one
per device through the Bluetooth management API. Never ship a shared
address in the device tree.

| Function | Kernel implementation | What remains to verify |
| --- | --- | --- |
| Bluetooth | QCA HCI over GENI UART18 with CTS/RFR, WCN6855 shared power sequencing, BR/EDR, LE, HID, RFCOMM and PAN | Verify board-specific calibration, cold power-on, automatic reconnection, suspend and concurrent transfers. |
| NFC | SN1X0 at I2C15 address 0x28 using the generic NXP NCI transport with the Sony rising-edge IRQ | Controller initialization, physical tag detection and shutdown verified on an XQ-BC52 development build. Tag contents, secure elements, payments and firmware updates remain untested. |
| USB-C DisplayPort | MSM DP, QMP combo PHY, GPIO SBU mux and DP Alt Mode, initially two lanes | Monitor hotplug, AUX readout, native modes and USB 3 traffic. DP audio has no sound-card route yet. |
| Wired audio | WCD938x headphone playback on MultiMedia1, headset and internal microphone capture on MultiMedia2 | Tested wired stereo channel order and capture on an XQ-BC52 development build. Use a matching ALSA UCM profile. |
| Internal speakers | Senary MI2S and two CS35L41 codecs with shared fault handling | Experimental low-level stereo verified on a provisioned XQ-BC52. Both outputs default to off. |
| Torch and flash | PM8350C channels 1 and 4, off at startup, 100 mA total torch, 200 mA total flash, 100 ms maximum pulse | Verify at minimum brightness first, then test timeout, shutdown and thermal behavior. No synchronized camera strobe. |
| Touch | Explicit post-boot AC3792 client with 10 ms input polling while open, ten slots and a bounded 64-record FIFO read | Confirm multitouch, release, wake, latency and power use before changing the boot default. |
| Camera control | Built-in CAMCC and Qualcomm CCI drivers, two disabled controllers with two I2C masters each | Confirm timing and power sequencing before enabling any port. No image capture yet. |

## Camera control buses

The compiled tree describes CCI0 at 0xac4f000 (SPI 460) and CCI1 at
0xac50000 (SPI 271). Both depend on the CAMCC Titan Top power domain.
The existing CCI v2 driver matches through the MSM8996 fallback. Both
controllers stay disabled and have no sensor clients. This keeps the
control pins idle during bring-up. CCI carries control transactions.
Image capture also requires the CSI PHY, CSID and VFE pipeline in CAMSS.

The two inspected Sony overlays agree on these module descriptions.
[Sony's CCI implementation](https://github.com/sonyxperiadev/kernel-copyleft/blob/a5e4c8edf6ad6b90bad0029c8dba7b25b96ccbdd/kernel-modules/camera-kernel-module/sony_camera/sony_camera.c#L1360)
shifts the address right by one. Use the resulting seven-bit address in
Linux. The ID read uses a two-byte register address and either one byte
or two bytes in big-endian order for the response.

| Module | CCI.master | Sony address | Linux I2C | ID register | Expected ID | Reset GPIO |
| --- | --- | --- | --- | --- | --- | --- |
| SEM12BC2 | 0.0 | 0x34 | 0x1a | 0x16 | 0x0557 | 17 |
| LGI12BS0 | 0.1 | 0x20 | 0x10 | 0x16 | 0x0663 | 16 |
| SUN08BS0 | 1.0 | 0x20 | 0x10 | 0x19 | 0x09 | 106 |
| SEM12BS7 | 1.1 | 0x20 | 0x10 | 0x16 | 0x0363 | 117 |
| SUNHQCN1 | 1.0 | 0x34 | 0x1a | 0x01 | 0x31 | 158 |

Use `python3 scripts/check-camera.py first.dtbo second.dtbo` with local
unpacked Sony overlays containing symbols. The tool uses `fdtget` and
compares module routes, IDs, GPIO maps, 24 MHz master clocks and power
sequences offline. It never accesses the phone. For example, SEM12BS7
changes reset before starting its clock. The other four start the clock
first. Do not apply a shared power sequence to all five modules.

To inspect the final supply references and capture resources, supply
the matching Sony base DTB with symbols. Each overlay is applied
independently to a temporary file with `fdtoverlay`.

```sh
python3 scripts/check-camera.py --base base.dtb first.dtbo second.dtbo
```

Compare provider paths across overlays because merging relocates
phandles. Both PM8008 chips and the SLG51000 appear on I2C13. Modules
0, 2, 3 and 4 share PM8008i L7 for I/O. Module 1 uses PM8008j L7.
Module 4 also uses SLG51000 LDO1, LDO3 and LDO5. A driver must account
for other consumers when disabling rails. This check covers direct
references, not voltage, sequencing delays or electrical availability.

The four active-high switches are disabled in the Linux tree. Sony
specifies no fixed output voltages for these switches.

| Module | Supply | GPIO controller | Line |
| --- | --- | --- | --- |
| SEM12BC2 | VANA | PM8350c | 9 |
| LGI12BS0 | VANA | TLMM | 166 |
| SEM12BS7 | VANA | TLMM | 2 |
| SUNHQCN1 | VDIG2 (LVDD) | PM8350b | 6 |

The merged-tree check also verifies both PM8008 input banks. PM8008i
uses addresses 0x08/0x09 and reset GPIO 6. PM8008j uses 0x0c/0x0d
and reset GPIO 167. Both reset lines are driven high by Sony pinctrl.
PM8008j L1/L2 use PM8350 S12. The other input groups on both chips use
PM8350c BOB. Linux names the IRQ lines on GPIOs 116 and 165, but the
Sony nodes lack interrupt trigger information. Pull-ups alone do not
establish polarity or trigger type. The upstream MFD claims the second
I2C address itself, so describe only the primary address in Linux.

The PM8008 MFD and regulator drivers are built in. There are no active
PM8008 nodes. A local patch allows a board to describe only the regulators
when it supplies no interrupt. This mode registers no IRQ domain, GPIO
controller or temperature alarm. An unresolved interrupt declaration
still fails probe. Boards with a working interrupt retain both MFD cells.
Confirm the wiring before enabling interrupt-dependent functions.

A read-only check on one Xperia found PM8008j accessible with all seven
outputs disabled. L1 was programmed for 1200 mV. L2 was also set to
1200 mV (Sony maximum 1056 mV) and L5 to 1800 mV (Sony minimum 2696 mV).
These are stored setpoints. Measuring output voltage requires a separate
test. Linux can apply voltage constraints during registration even when
an output is disabled. On a subsequent boot, the regulator-only driver
registered all seven
outputs. All stayed disabled and their voltage settings were unchanged.
The test device tree described L1 with its dropout and no voltage limits.

With the sensor reset lines low, briefly releasing PM8008i reset allowed
reads at both addresses. All outputs were disabled. **L7 was programmed
for 2800 mV, while SUN08BS0 requires 1800 mV on its I/O supply.** Before
enabling L7, program 1800 mV and verify the setting while disabled.
Sony orders the supplies as PM8008i L7 (I/O), PM8008i L6 (analog, 2800 mV)
and PM8008j L1 (digital, 1200 mV). The offline checker verifies all three
providers, voltage limits, commands and order. The handset test did not
power the sensor or read its ID.

The merged-tree check verifies the fourteen Sony dropout values and
compares each regulator's maximum output plus dropout with the maximum
of its upstream supply. This is a static check of voltage constraints.
It does not measure the actual load, input voltage or available current.

| Minimum dropout (mV) | L1 | L2 | L3 | L4 | L5 | L6 | L7 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| PM8008i | 224 | 150 | 200 | 200 | 70 | 200 | 200 |
| PM8008j | 100 | 225 | 70 | 70 | 200 | 200 | 200 |

[The Sony driver](https://github.com/sonyxperiadev/kernel-copyleft/blob/a5e4c8edf6ad6b90bad0029c8dba7b25b96ccbdd/drivers/regulator/qcom_pm8008-regulator.c#L697)
reads `qcom,min-dropout-voltage` in microvolts. The local Linux binding
uses `qcom,min-dropout-microvolt` on individual LDO nodes. For SUN08BS0,
PM8008j L1 requires 1200 mV plus 100 mV, within S12's 1360 mV ceiling.
The upstream 225 mV default would request 1425 mV. L2 retains 225 mV.
The local parser accepts 70–300 mV, covering the observed board and
upstream values. Missing or invalid settings keep the driver default.
The binding support takes effect only when a board supplies the property.

The Sony SM8350 capture layout has six CSIPHY v1.2.3 blocks. Each of
the three full VFE580 blocks contains CSID at offset 0x1200 and lists
the same additional range at 0xac42000 (size 0x8000). Each of the two
Lite blocks contains CSID at offset 0x200. The shared range must be
reserved only once.

The kernel builds the CAMSS platform driver and V4L2 subdevice API.
The local patch moves the CSID offset into each resource descriptor.
A nonzero offset reuses the parent VFE mapping. A zero offset requests
a separate named resource. This preserves the SM8250 layout and allows
a third full VFE on SM8350 without treating index 2 as Lite.

The staged `csid_res_8350` table pairs decoders 0–2 with full VFEs
and 3–4 with Lite VFEs. Each decoder uses its parent's mapping and a
separate interrupt. Both Lite decoders share a clock pair. Their
receiver gate inherits the shared source rate. Fixed-rate failures
now abort decoder startup before the IRQ or register access.

| Decoder | Parent base | Decoder base | Decoder SPI | Parent SPI |
| --- | --- | --- | --- | --- |
| 0 | 0xacb4000 | 0xacb5200 | 464 | 465 |
| 1 | 0xacc3000 | 0xacc4200 | 466 | 467 |
| 2 | 0xacef000 | 0xacf0200 | 640 | 641 |
| 3 | 0xacd9000 | 0xacd9200 | 468 | 469 |
| 4 | 0xacdb200 | 0xacdb400 | 359 | 360 |

Run `python3 tests/camss.py` with the pinned kernel checkout to test
the decoder descriptors, clock errors and simulated register windows.
The disabled CAMSS node describes the local gates and power domains.
The staged `vfe_res_8350` table pairs all five VFEs with their
decoders in hardware order. Each full VFE has its own power domain
and local core rates of 338, 475, 600 and 720 MHz. Both Lite blocks
share gates with 400 and 480 MHz core rates. The raw path uses the
480 write bus and top IRQ layout from the SM8350 reference.

| VFE | Raw lines per block | Bus clients | Completion groups |
| --- | --- | --- | --- |
| Full 0–2 | 3 | 23–25 | 11–13 |
| Lite 0–1 | 4 | 0–3 | 0–3 |

The full SM8350 VFEs clear the raw line's epoch register before the first
register update. RDI0–2 use offsets `0x9a70`, `0x9c70` and `0x9e70`.
Lite skips this step. Existing platforms without epoch offsets skip it too.
This follows the [OnePlus SM8350 RDI startup sequence](https://github.com/LineageOS/android_kernel_oneplus_sm8350/blob/lineage-24.0/techpack/camera/drivers/cam_isp/isp_hw_mgr/isp_hw/vfe_hw/vfe_top/cam_vfe_camif_lite_ver3.c#L278-L324)
and the [580 resource table](https://github.com/LineageOS/android_kernel_oneplus_sm8350/blob/lineage-24.0/techpack/camera/drivers/cam_isp/isp_hw_mgr/isp_hw/vfe_hw/vfe17x/cam_vfe580.h#L43-L77).
The Sony XQ-BC52 vendor module confirms the three epoch offsets,
zero epoch values and update masks 2, 4 and 8 through the relocations
of `vfe580_rdi_hw_info_arr`. Hardware capture remains untested.

Stopping a line disables its write master, clears the active buffer
count and removes the channel mapping under one output lock. The 480
backend also drops that line's pending register update so another raw
line cannot replay it after stop.
A late completion cannot consume the buffer waiting for queue cleanup
after stop. Run `python3 tests/vfe.py` with the pinned kernel checkout
to exercise register offsets, frame stride, buffer rotation, IRQ masks
and shutdown with simulated registers.

Shared bus programming, remaining Titan 580 top checks and the SM8350
device-tree match remain open. No frames have been captured on hardware.
The SM8350 reference uses the Lite 48x table for Lite 580. Its full
VFE580 has a distinct top configuration. The RDI1 mux shift in that
table alone does not establish a need to write the mux during raw capture.

### Shared camera interconnects

The disabled CAMSS node describes the CPAS top window at `0xac40000`
and one shared CAMNOC window at `0xac42000` with rising-edge SPI 459.
Sony lists that same 32 KiB range for CPAS and all three full VFEs.
The Linux tree leaves the separate vendor RPMh window to platform
power management. The GCC driver already keeps the camera AHB gate on.

| Path | Linux source | Linux destination |
| --- | --- | --- |
| cam_ahb | MASTER_APPSS_PROC | SLAVE_CAMERA_CFG |
| cam_hf_0_mnoc | MASTER_CAMNOC_HF | SLAVE_EBI1 |
| cam_sf_0_mnoc | MASTER_CAMNOC_SF | SLAVE_EBI1 |
| cam_sf_icp_mnoc | MASTER_CAMNOC_ICP | SLAVE_EBI1 |

Use the provider-specific Linux IDs. Android uses different identifiers.
Sony describes a 32-byte bus, 20% clock margin and a minimum instantaneous
bandwidth of 3,000,000,000 bytes/s. Its turbo row requests 480 MHz.
The [Sony CAMCC driver](https://github.com/sonyxperiadev/kernel-copyleft/blob/a5e4c8edf6ad6b90bad0029c8dba7b25b96ccbdd/drivers/clk/qcom/camcc-lahaina.c#L653-L679)
lists 19.2, 300 and 400 MHz for this source. Its v2 fixup changes PLL2 only.
The [RCG2 rate selection](https://github.com/sonyxperiadev/kernel-copyleft/blob/a5e4c8edf6ad6b90bad0029c8dba7b25b96ccbdd/drivers/clk/qcom/clk-rcg2.c#L319-L363)
uses [qcom_find_freq](https://github.com/sonyxperiadev/kernel-copyleft/blob/a5e4c8edf6ad6b90bad0029c8dba7b25b96ccbdd/drivers/clk/qcom/common.c#L36-L50),
which selects the last entry for an above-table request. For 480 MHz
this selects 400 MHz from PLL0 odd, divider 1. The pinned Linux table
and lookup agree. This is a source-level result. The actual clock during
capture has yet to be measured.

`scripts/check-camera.py` checks all seven stock CPAS levels including
the slow and fast AHB requests. `tests/camss.py` compiles the Linux
CAMNOC table and frequency lookup to check the selected rates.

The staged SM8350 resource table groups six PHYs, five CSID/VFE pairs,
seven shared clocks and four interconnects. It has no device-tree match.
The RDI stride alignment is 16 bytes, as on SM8250. The stock tree
routes IFE0–4 raw writes through groups 3, 3, 2, 1 and 2, respectively.
All five converge on the HF port. Only that port requests instantaneous
bandwidth among the three memory paths.

| Startup path | Average (kB/s) | Peak (kB/s) |
| --- | ---: | ---: |
| cam_ahb | 0 | 76 |
| cam_hf_0_mnoc | 10,640,000 | 10,640,000 |
| Both SF paths | 0 | 0 |

The values model one VFE starting with no other camera client.
The reference is the XQ-BC52 stock vendor module `/lib/modules/camera.ko`
from Sony build `61.2.A.0.472A` (SHA256
`f6d8f9b741cfb89224c708f7f83ba8a9100ea19ad1e78c82485a1c3430e50972`).
It is not distributed with this project.

- `cam_vfe_enable_soc_resources` requests AHB index 2 and sets the
  CAMNOC, average and peak bandwidth inputs to 10,640,000,000 bytes/s.
- `cam_cpas_get_custom_dt_info` stores the indexed AHB pairs directly.
  Despite the `cam-ahb-bw-KBps` property name, the Sony module divides
  both numbers by 1,000 in `cam_soc_bus_client_update_request`.
  Index 2 therefore yields a peak of 76 kB/s. The eight peak values
  passed to `icc_set_bw` are 0, 76, 76, 150, 150, 300, 300 and 300.
- `cam_soc_bus_client_update_bw` uses the same integer division for
  dynamic requests. Linux uses `Bps_to_icc` with a 64-bit HF input.
  The CAMSS tests check the resulting requests and rollback at each path.

These are API arguments derived from the stock code. Actual throughput,
clock rates and simultaneous streams still require hardware validation.

The CAMSS runtime PM callbacks roll back earlier path votes if a later
one fails. A failed clock suspend also restores the active votes and
keeps the CPU latency request. The simulated tests in `tests/camss.py`
exercise zero through four paths with PM clock support on and off,
including a second failure during rollback.

### Stock camera module metadata

Use the five original `com.sony.sensormodule.*.bin` files from the
`lib64/camera` directory of your extracted Android vendor image.
Keep these files local. To match both embedded sensor names in each
file against the DTBO inventory and verify the raw lane settings, run

```sh
python3 scripts/check-camera.py --modules vendor/lib64/camera first.dtbo second.dtbo
```

| DTBO module | Stock filename suffix | laneAssign | cameraId | CSIPHY slot | Image modes |
| --- | --- | --- | --- | --- | --- |
| SEM12BC2 | hohgant_imx557 | 0x0210 | 0x0000 | 0 | 11 C-PHY, 3 trios |
| LGI12BS0 | lohner_imx663 | 0x3210 | 0x0101 | 1 | 7 D-PHY, 4 lanes |
| SUN08BS0 | ayame_s5k4h7 | 0x3210 | 0x0201 | 2 | 4 D-PHY, 4 lanes |
| SEM12BS7 | hohgant_imx363 | 0x3210 | 0x0301 | 3 | 7 D-PHY, 4 lanes and 1 C-PHY, 3 trios |
| SUNHQCN1 | icarus_imx316 | 0x0010 | 0x0401 | 4 | 1 D-PHY, 2 lanes |

In the inspected Sony HAL, the high byte of the 16-bit module
`cameraId` supplies `CSIPHYSlotInfo`. The reader compares this software
slot with the DTBO module index. All five report `isComboMode=0`.
Physical routing and capture still need verification on a phone.

The reader follows the Chromatix 2.0 resolution and stream references.
[CamX mode definitions](https://github.com/bjzhou/CamxChi/blob/9f17f1b568626b393e785b369c5dc94543774d7a/chi-cdk/api/sensor/camxsensordriver.xsd#L488-L521)
describe the lane count, settle time and three-phase flag.
[CamX assigns the receiver separately](https://github.com/bjzhou/CamxChi/blob/9f17f1b568626b393e785b369c5dc94543774d7a/camx/src/core/camximagesensordata.cpp#L1869-L1871).
Use the mode index when comparing identical image sizes. IMX363 mode 6
uses D-PHY at 720×700 and 238.32 fps. Mode 7 uses C-PHY at 720×700
and 330 fps. The IMX316 primary stream is RAW12 with `settleTimeNs=18`.
The other four report RAW10 and 34. Frame rates and timing fields are
nominal metadata. Verify the timer conversion before programming CAMSS.

### CSIPHY timing and supplies

Sony describes six CSIPHY v1.2.3 receivers. The merged-tree check
verifies their individual CAMCC gates and timer sources. Each uses
a 400 MHz receiver source and a 300 MHz timer source. The 1.2 V and
0.9 V supply names resolve to PM8350 L6 and L5 respectively. Keep the
board regulator constraints, including 880–888 mV on L5.

The legacy CAMSS path reads the actual timer rate at stream start.
It rejects missing clocks and unrepresentable settle counts before
writing the clock mux or enabling lanes. Run `python3 tests/csiphy.py`
against the pinned checkout to check both legacy timing formulas.
For a simulated 400 MHz link and 300 MHz timer, the three-phase IP's
D-PHY calculation returns 21. Using the receiver clock would give 31.

The experimental `csiphy_ops_sm8350` implements non-combo D-PHY
programming for two or four straight, unflipped data lanes.
The six entries in `csiphy_res_8350` pair each receiver with its timer
and use the Linux CAMSS supply convention. For the PHYs, the disabled
node in `dts/camera.dtsi` maps six 8 KiB windows, six rising-edge interrupts,
twelve clock gates and the Titan Top power domain.

| Linux supply | Sony supply | Regulator | Voltage | Load per powered receiver |
| --- | --- | --- | --- | --- |
| vdda-phy | csi-vdd-0p9 | PM8350 L5 | 880–888 mV | 96,400 µA |
| vdda-pll | csi-vdd-1p2 | PM8350 L6 | 1,200–1,208 mV | 54,000 µA |

Only receivers with a power request vote for load on the shared rails.
The first request also acquires runtime PM and all six clock pairs.
The driver checks their rates before accessing registers. A per-CAMSS
mutex serializes power and streaming. The last stream clears shared
controls. The final power release drops the clocks and runtime PM
before releasing the last supply vote. A failed supply release is
retried before the next vote.

The receiver, decoder and VFE tables are staged without an SM8350
driver match. Sensor links and physical DMA validation remain open.
Camera capture stays disabled. Before enabling it, validate regulator
and clock dependencies, reset behavior, interrupt masks and the computed
settle count against measured link timing. The C-PHY modes remain
offline references. Never select D-PHY for a C-PHY-only sensor.

Run `python3 tests/csiphy.py` to compile the patched functions with
simulated resources. The test compares reset and register order against
the offline reference at a supplied settle count of 34. It separately
checks timing arithmetic, startup failures and concurrent power cycles.
The mock cannot establish electrical timing or capture quality.

### Comparing a receiver trace offline

To print the reference sequence for IMX363 mode 7, run

```sh
python3 scripts/check-camera.py --base base.dtb --modules vendor/lib64/camera \
    --trace 3 7 first.dtbo second.dtbo
```

The arguments are the receiver slot and zero-based mode index. The
tool uses relative offsets and never accesses the phone. Each local
record gives the slot, register offset, value and minimum delay in
microseconds. The two following groups model a single active stream
with all six receivers mapped. The first start sets 0x818 and 0x81c
across the receivers after local configuration. Only the last stop
clears them. A driver must serialize these transitions with the active
receiver state and ensure every target is powered and accessible.

The [CamX calculation](https://github.com/bjzhou/CamxChi/blob/9f17f1b568626b393e785b369c5dc94543774d7a/camx/src/core/camximagesensordata.cpp#L2682-L2708)
uses output pixel clock times primary bit depth divided by lane count.
The model assumes zero output clock override. This nominal dataRate
selects a C-PHY table. It is distinct from the physical symbol rate.
IMX363 mode 7 produces 1,554,300,000 and 104 local writes. IMX557
mode 6 produces 6,425,133,333 and 110 local writes. The D-PHY
reference programs all five banks even for the two-lane IMX316.

Register order and delays follow the non-combo path in the
[OnePlus SM8350 driver](https://github.com/LineageOS/android_kernel_oneplus_sm8350/tree/lineage-24.0/techpack/camera/drivers/cam_sensor_module/cam_csiphy)
with `techpack/camera` tree `25651c33932babd091af57f5c3f6273192956712`.
Its settle count follows the CamX multiplication and driver division
by 200,000,000. The trace covers local mode programming, interrupt
masks and shared defaults only. Power, clocks, reset, stream teardown
and Sony hardware behavior require separate validation. The Linux
CAMSS endpoint parser in the pinned tree currently accepts D-PHY only.

### CCI probing

The 100 kHz bus setting is a conservative starting point for later
identification. Sony uses a 37.5 MHz CCI source with board-specific
fast and fast-plus timing. Linux may select 19.2 MHz in standard mode.
Verify the actual CCI rate and SCL waveform, PM8008 supply dependencies
and module-specific reset delays before probing. The IDs in the table
come from firmware. Physical sensor identification is pending.

## Experimental USB-C DisplayPort

The PDX215 firmware sends a 36-byte DisplayPort notification. The default
handler acknowledges it without switching the AUX lines. The upstream
32-byte notification path is unchanged. For a development kernel with
MSM DP and the Sagami SBU switch, add `pmic_glink_altmode.pdx215_dp=1`
to the kernel command line for a controlled test. Remove the parameter
to restore the default. Keep a working recovery image available.

The experimental path accepts port zero, USB3 plus DP, CC1 or CC2 and pin
assignment D. It does not request the USB SuperSpeed lanes for four-lane DP.
The [Sony display driver](https://github.com/sonyxperiadev/kernel-techpack-display/blob/49462d6b5930b0de8a6ad84136420fd6b4fcc257/msm/dp/dp_altmode.c)
uses payload byte 8 for the assignment and HPD bits. That byte still needs
confirmation on retail firmware. With dynamic debug enabled for
`pmic_glink_altmode.c`, compare the reported orientation, mux and DP byte
against the dock state. A reported mux value alone does not confirm video.

Run `make check` for the software tests. On hardware, check the internal
panel first, then use a two-lane DP dock and inspect
`/sys/class/drm/card*-DP-*/status` and `modes`. Verify a stable external
image, USB 3 traffic, both cable orientations, unplug and reconnect.
Repeat with the internal display blanked. A USB-only connection should
leave the AUX switch off. The host tests simulate the mux and hotplug
bridge and cannot validate the wire format, electrical routing or link training.

## Panel brightness

The retained ANA6707 panel exposes levels 1–2047 in normal mode. Sony
specifies 2047 as the panel brightness limit and provides separate high
brightness mode commands. The driver leaves that mode alone. Userspace
should read `max_brightness` rather than infer the range from the 12-bit
DCS payload. Use display blanking to switch the screen off.

## Audio integration

The [audio patches](../patches/sound/) provide SoundWire reset and port
handling, LPASS mixer fixes, Q6ASM stream handling and a guarded stereo
backend. The separate capture frontend avoids replacing the playback
route when a recording starts. The headset and internal microphones
share a capture path. Select one input at a time.

The speaker path requires matching left and right protection firmware,
tuning and the individual handset's calibration. These inputs are absent
from the repository. The driver checks DSP state, locks mixer settings
during playback and reports protection failures to ALSA. A changed
nonzero excursion counter emits a rate-limited warning. The driver
leaves the logger intact and still checks abnormal mute in the same
poll. Overtemperature and abnormal mute still latch a fault. A failed
read still stops the pair. Never reuse calibration from another handset.

The two `Protected Speaker Switch` controls request playback while the
pair is idle. Both must be enabled. Preparing a PCM stream leaves both
outputs muted. The playback trigger verifies the two DSPs and receivers,
then sets the analog gain to the Sony regular stereo index of 18 on
both channels while muted. Both gain fields must read back correctly
before either output stage can turn on. The guard checks the same
fields throughout playback. Shutdown disables the outputs and restores
index zero, including after a partially completed start. This is a
higher gain than earlier builds. Begin at a low playback level and
check the mixer before playing any audio. The handset and low-latency
routes use different settings and are outside this stereo test.
Pause, suspend, stop and teardown isolate both channels. The ordinary
DAPM speaker pins stay disconnected by design.

An XQ-BC52 development kernel completed a 16-second stereo check at
level 20 with the PipeWire sink at 100%. Both analog controls read 18
during playback and zero after suspend. No speaker fault interrupt
occurred. This check does not validate limiting at high output levels.

The shared ALSA control `Protected Speaker Playback Volume` ranges from
0 (digital mute) to 43 (0 dB). Levels 1 through 43 use 2 dB steps.
The initial setting is 20 (−46 dB). Higher levels are experimental.
Coil temperature and DSP limiting remain unverified. Keep the phone
away from your ears and start quietly. The protection image supplies CAL_AMBIENT
at XM offset 7. Both live words must match its initial value of 23.
This is a calibration parameter. It does not measure coil temperature.

On start, resume or unmute the initial target is the lower of level 20
and the requested level. Higher requests continue on the live ramp.
Both channels begin 12 dB below the initial target,
reach −6 dB relative to target after 2200 ms and reach the target
after another 1000 ms. Both use the Sony left speaker's startup timing
and [1/8 dB steps](https://github.com/sonyxperiadev/kernel-copyleft/blob/a5e4c8edf6ad6b90bad0029c8dba7b25b96ccbdd/kernel-modules/cs35l41/sound/soc/codecs/cs35l41.c#L1087-L1189).
The protection worker applies each request to the pair and checks both
chips. If a second step is already due in the faster segment, the
worker can apply it after verifying the first write. Each write releases
1/8 dB of attenuation. Delays can extend the ramp. A failure stops both
outputs. Idle readback shows mute. Each live increase adds a second
ramp that releases at most 1/8 dB per 20 ms after startup. A new
target preserves the current gain or reduces it immediately.
A hardware fault latches the affected chip, masks its interrupt sources
before acknowledgement and requests immediate paired shutdown work.
Workqueue scheduling and bus transfers still add latency.

The paired path powers the five monitor ADCs used by the Sony DSP1
route. The temperature input on DSP RX7 needs TEMPMON enabled in
PWR_CTRL2 alongside VMON, IMON, VPMON and VBSTMON. The driver checks
the whole register during preparation and playback. The
[MI2S tests](../tests/mi2s.py) exercise monitor readback and reject
unexpected output enable. A working chip temperature input alone
cannot establish speaker coil temperature or a safe gain increase.

On one provisioned XQ-BC52 a separate diagnostic build sampled VMON and
IMON together on SD1 during protected playback. Only one amplifier drove
SD1 at a time. At level 20 and S16 peak 4096, both monitors tracked the
selected tone on both sides. Each side had four 20 ms tone captures and
four digital silence controls. These are RMS projections at the marker
frequency in raw signed 16-bit counts.

| Side | Marker | VMON tone | VMON silence max | IMON tone | IMON silence max |
|---|---:|---:|---:|---:|---:|
| L | 1500 Hz | 1.824–2.183 | 0.068 | 1.571–1.822 | 0.237 |
| R | 1000 Hz | 1.415–1.518 | 0.097 | 1.042–1.246 | 0.208 |

This confirms a low-level electrical response. The DSP still reported
zero output power and the voltage monitor flag stayed set. Absolute
monitor calibration and limiting under load remain unverified. The
diagnostic SD1 probe is separate from this playback-only build.

A second diagnostic build sampled the DSP output (DSPTX1) and VMON
in the same SD1 frames. For each side and input it used three 20 ms
captures with the analog index at 0 and protected level at 20 (−46 dB).
The table gives median RMS projections at the selected frequencies.

| Side | Marker | S16 input peak | DSPTX1 counts | VMON counts |
|---|---:|---:|---:|---:|
| L | 1500 Hz | 2048 | 1968.03 | 1.104 |
| L | 1500 Hz | 4096 | 3935.89 | 2.153 |
| R | 1000 Hz | 2048 | 1426.39 | 0.729 |
| R | 1000 Hz | 4096 | 2854.59 | 1.515 |

DSPTX1 returned zeros during all six silent captures. Its median tone
response changed by 6.02 dB on L and 6.03 dB on R for a 6.02 dB input
step. One L capture at peak 4096 was still rising within the window.
Both channels also showed a component consistent with 48 Hz during
the tones. Its role is unknown. Different test frequencies preclude
a channel balance comparison. The raw DSP and voltage counts use
different scales. These results cannot establish absolute gain or
qualify the protection limiter.

The measurements used the digital amplifier return without microphone
capture. Across 12 tone windows the estimated 48 Hz peak stayed between
290.27 and 290.71 S16 counts, even when the input amplitude doubled.
Earlier tests with a digital marker and muted speaker outputs gave
290.69 on L and 290.68 on R. These observations favor an internal
signal over acoustic pickup. A [Cirrus patent](https://patents.google.com/patent/US10582300B2/en)
describes a 48 Hz pilot for estimating coil temperature. The precise
purpose of this component in the Sony firmware remains unconfirmed.

The PDX215 guard reads both chips directly before output and on each
poll during the ramp, then at 100 ms intervals. It requires the [Sony PDX215 overlay](https://github.com/sonyxperiadev/kernel-sony-msm-5.4-common/blob/bc2e2f92a841dda3b62698264741b48001407203/dtbo-pdx215.img)
boost FET peak of 4000 mA (IPK field 0x40) and the [Sony driver defaults](https://github.com/sonyxperiadev/kernel-copyleft/blob/a5e4c8edf6ad6b90bad0029c8dba7b25b96ccbdd/kernel-modules/cs35l41/sound/soc/codecs/cs35l41-tables.c#L63-L94)
for DTEMP_WARN_THLD (2) and OVERTEMP_CFG (1). The [binding](https://github.com/sonyxperiadev/kernel-copyleft/blob/a5e4c8edf6ad6b90bad0029c8dba7b25b96ccbdd/kernel-modules/cs35l41/Documentation/devicetree/bindings/sound/cs35l41.txt#L71-L80)
maps 2 to a 125 °C amplifier die warning. A mismatch or read error
blocks both outputs. Existing boost setup and chip defaults supply
these settings. The guard leaves the channel-specific DSP tuning intact.

On PDX215, the driver unmasks the six protection sources handled by the
CS35L41 interrupt handler, including the early temperature warning. The
stereo monitor reads the mask back from hardware. An incomplete interrupt
snapshot blocks the affected codec even if the driver cannot identify the
source on the shared line. A blocked codec requires a fresh probe. Check
the kernel log for the original error before attempting playback again.
The [IRQ test](../tests/speaker_irq.py) simulates failed reads and fault
acknowledgments. It checks all 64 fault combinations with all four
combinations of power-up and power-down completion bits. The handler
must leave those completion bits for the power transition code.

On an XQ-BC52 development kernel with the same codec patch, direct reads
after two idle runtime resumes returned `IRQ1_MASK1 = 0x7ffd7e3f` on both
chips. Both protection DSPs ran through two four-second silent stereo
streams at 48 kHz and returned to runtime suspend between streams.
The physical outputs stayed disconnected. No hardware fault was induced.

With the paired playback controls on a provisioned development handset,
ordinary ALSA playback produced distinct 1.5 kHz and 1 kHz signals.
The nearer microphones each detected their channel in 19 simultaneous
and 39 sequential 20 ms windows. The muted control produced no matches.
Both chips returned to runtime suspend after close. These short tests
do not establish sound pressure, continuous power limits, physical fault
delivery or DSP hibernation with preloaded firmware.

## Hardware still missing

* Camera capture needs an SM8350 CAMSS implementation, CCI validation, PM8008
  supplies, per-sensor power sequences, CSI lane maps and sensor drivers.
  Test a single unprocessed frame before adding autofocus, stabilization,
  additional lenses or depth data. The separate TCS3490 RGB/IR sensor needs
  its own IIO driver and verified switched rails. Do not substitute TCS3472.
* The fingerprint SPI pins do not establish which sensor protocol or trusted
  application is present. Establish ownership and an authorized enrollment
  and verification interface before attaching a driver.
* For GNSS, check for a modem location service over QRTR. Test a real fix
  through a userspace client. Calls, SMS, IMS and data registration require
  modem provisioning and userspace support. No serial GPS receiver is assumed.
* Verify Qi charging with a pad and recorded battery current. A wireless
  power-supply entry does not prove energy transfer. Leave reverse charging
  off until thermal and current limits and the firmware interface are known.
* Cold panel start, the other panel variant, deep suspend, Wi-Fi/BT wake and
  reliable sustained hardware video transcoding still need separate tests.

## Evidence and regression checks

The pinned tree supplies the Sagami GPIO names and amplifier nodes, the
SM8350 HDK DP graph, the SM8450 HDK WCN6855 supply layout and the SM8250
MTP WCD9380 routes. Sony's stock XQ-BC52 base tree and overlays 6 and 12
agree on the relevant UART and board wiring. The PM8350C switch mask is
0x09 with zero-based channel numbers. The Linux binding uses one-based
numbers. The [Sony Sagami configuration](https://github.com/sonyxperiadev/kernel-techpack-display/blob/49462d6b5930b0de8a6ad84136420fd6b4fcc257/config/sagamidispconf.h)
selects the [active-high AUX enable](https://github.com/sonyxperiadev/kernel-techpack-display/blob/49462d6b5930b0de8a6ad84136420fd6b4fcc257/msm/dp/dp_power.c).
The SBU binding names the board assembly because the exact switch IC is
unknown. It uses the existing generic GPIO driver.

Run `make check configure`, `make bindings` and `make bundle`. The
[graph checks](../scripts/check-graph.py) inspect the compiled DTB, including
both ends of physical links, shared power, polarity, flash limits and
separate capture paths. The original DSI handover is still mandatory.

For the optional touch experiment, stop any FIFO reader before creating
the I2C client named `sec-ac3792`. The driver requires the PDX215 root
compatible, controller at 0x990000, target 0x48, application mode, ID
`ac 37 92` and dimensions 1644 × 3840. Only the FIFO and identification
registers are read. There is no boot-time client, reset, regulator cycling,
sense command or IRQ request. Remove the test client before resuming the
FIFO reader. Do not force I2C access while a kernel driver owns the address.

## PMK8350 clock and timed wake

The Sagami device tree enables the PMK8350 counter and alarm at 0x6100
and 0x6200. Build the upstream PM8xxx RTC driver into the kernel so a
minimal initramfs can use it without loading modules. The board supplies
no validated UTC offset storage. Use network time for wall-clock time
and relative RTC alarms for wake tests. The configuration disables both
automatic clock transfers. Do not write a handset-specific offset into
the device tree or enable writes to the PMIC counter.

Check the RTC name, power/wakeup and wakealarm before testing. Leave any
existing alarm intact. With no pending alarm, write +5 to wakealarm and
verify the pm8xxx_rtc_alarm interrupt counter advances while awake.
Confirm an independent wake source before attempting system suspend.
After resume, check suspend_stats, the wake IRQ, storage, wireless links,
watchdog, display and sound. An alarm interrupt while awake alone does
not establish deep sleep support.

An XQ-BC52 development build registered rtc0 and delivered the expected
interrupt for a five-second relative alarm while awake. A separate s2idle
attempt ended in an unexpected reboot. No cause was recorded. Avoid
automatic suspend pending successful staged PM tests and verified wake.
Display blanking can be tested independently of system suspend.

### Setting Linux RTC time on the Xperia

On the PDX215 with the PMK8350 alarm and no direct clock writes, NVMEM
offset or UEFI backing, the driver supports a volatile epoch offset.
RTC_SET_TIME updates RAM under the RTC core lock and refuses to move an
enabled alarm. The existing read and alarm paths apply the offset in
opposite directions. No offset is committed on shutdown. The PMIC counter
continues to run against its original epoch.

The read-only attribute /sys/class/rtc/rtc0/device/volatile_offset
reports the unsigned offset in seconds. Subtract it from since_epoch to
obtain the original count. Distributions can associate that count with
verified UTC and reapply the difference on the next boot. On other
boards or firmware-backed clocks the attribute is absent.
