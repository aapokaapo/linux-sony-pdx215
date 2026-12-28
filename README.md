# Linux for Sony Xperia 1 III

Build the **PDX215 / XQ-BC52** kernel, board device tree and matching modules
for ARM64 Linux. This repository pins [linux-next](kernel.version) and carries
a [reviewed configuration](configs/pdx215.config), [ordered patches](patches/series.sha256),
[device trees](dts/) and [driver sources](modules/). A Linux workstation can
build them without a phone, firmware, root privileges or an installed target OS.

## Build

Install the [host dependencies](docs/distributions.md#build-host) and run

```sh
git clone https://github.com/aapokaapo/linux-sony-pdx215.git
cd linux-sony-pdx215
make
```

The first build fetches the pinned upstream tree. Allow 12 GiB or more for
a kernel build, more for modules. Use a path without spaces. Set `JOBS=4`
to limit parallelism or `LINUX_SRC=/path/to/linux-next` for a clean checkout
at the exact commit. The builder applies patches in a separate worktree.

| Command | Output or check |
| --- | --- |
| `make` | `out/standalone/build/arch/arm64/boot/Image.gz`, raw Image and `out/standalone/pdx215.dtb` |
| `make check` | Source, configuration and patch checks plus host tests for watchdog discovery and audio drivers |
| `make configure` | Kconfig and board checks without a full kernel build |
| `make modules` | Kernel plus three signed early drivers |
| `make bundle` | Verified kernel, DTB, early drivers, UAPI and nolibc headers in `out/bundle/` |
| `make distro` | Bundle and full signed module tree with kernel and DTB in `out/rootfs/usr/lib/modules/` |
| `make rpm` | Build and package the distribution tree for aarch64 under `out/rpm/RPMS/` |
| `make bindings` | Check the built DTB against upstream and local schemas with dtschema |

Run `(cd out/standalone && sha256sum -c SHA256SUMS)` after a build.
The optional Sony sources use [commit and file hashes](modules.sources).
Keep `out/standalone/build/certs/` private. Rebuilding in a new directory
can generate a different signing key.

See [distribution integration](docs/distributions.md) for Debian, Fedora and
postmarketOS packaging and the display handover. **Never flash Image.gz, a
DTB or an RPM to a boot partition.** For the Fedora installer, boot image
and dashboard use [PDX215](https://github.com/aapokaapo/PDX215).
The phone port is experimental. Wired audio and microphone capture use
separate ALSA frontends. Experimental low-level stereo playback requires
the Sony protection profiles and the handset's factory calibration.
See the [hardware plan and test status](docs/hardware.md) for per-device limits.

## Empty battery fallback (experimental)

Keep an early low-battery shutdown policy in userspace. On PDX215, the
battery care worker also requests an orderly shutdown via `/sbin/poweroff`
if two sampling rounds 10–20 seconds apart report all of the following:

- The battery is present and the **raw** capacity in hundredths of a percent
  is zero. A rounded or truncated display reading of 0% is insufficient.
- The battery is discharging or not charging.
- USB and wireless power are both offline.

An unsuccessful check clears the confirmation. The fallback needs the
SM8350 battery service, the Sony care worker and a working userspace
poweroff helper. It does not force a hard power cut, change PMIC limits or
select wake sources. It cannot cover a brownout, a gauge that holds at 1%,
or resets before Linux starts. Physical shutdown and power-on testing
is pending. Run `python3 -B tests/low_battery.py` from this directory
to exercise the driver predicates with simulated replies.

## Contributing

Start with the [contribution guide](CONTRIBUTING.md) for host tests, patch checks and
upstream submission. Read the [code of conduct](CODE_OF_CONDUCT.md) and
[security reporting instructions](SECURITY.md). Original project work is licensed
under [GPL-2.0-only](LICENSE). See [licensing and sources](LICENSING.md) for exceptions.
