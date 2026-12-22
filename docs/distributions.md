# Distribution integration

## Build host

Use a native Linux build host and Clang's ARM64 target. Build in an
unprivileged directory. The kernel configuration check reports compiler
metadata differences and refuses changes to feature choices.

On Fedora

```sh
sudo dnf install git curl make gcc clang llvm lld binutils bc bison flex openssl openssl-devel elfutils-libelf-devel dwarves dtc python3 gzip util-linux kmod perl rsync patch findutils diffutils
# Optional RPM builds
sudo dnf install rpm-build
```

On Debian with a sufficiently recent LLVM toolchain

```sh
sudo apt install git curl build-essential clang llvm lld binutils bc bison flex openssl libssl-dev libelf-dev dwarves device-tree-compiler python3 gzip util-linux kmod perl rsync patch
```

For schema checks install dtschema in your build environment. Set
`LINUX_SRC` consistently for the build and the schema check.

## Distribution files

Run `make distro`. Verify with `(cd out/rootfs && sha256sum -c SHA256SUMS)`.
The staging root contains a versioned `usr/lib/modules/<kernel-release>/`
with `vmlinuz` (Image.gz), `config`, `dtb/qcom/pdx215.dtb`, signed kernel
modules, the two extra device modules and depmod metadata. Use the complete
tree from a single build. Module signature enforcement is enabled.

* **Debian** can package the contents of `out/rootfs/usr/` under `/usr/`
  through debhelper and place the kernel and DTB in its boot packaging step.
  Regenerate module indexes in the target root when your package manager
  changes the tree.
* **Fedora** can use `make rpm`. The RPM stages the same files without
  stripping signatures or writing a phone partition. The separate PDX215
  image builder uses the smaller `make bundle` interface.
* **postmarketOS / Alpine** maintainers can use the staging tree in a
  device-specific APKBUILD. Map modules to the target's module directory,
  use the DTB and Image.gz in the device package and build the target's
  initramfs. Supply the source and build dependencies in the packaging
  environment before building offline.

These are packaging interfaces. Only the Fedora integration has been tested
as an OS here. This repository includes no root filesystem or firmware.

## Early userspace

Use the exact PDX215 DTB. It leaves the two DSI hosts disabled while the
bootloader framebuffer is active. Include the signed
`qcom-refgen-regulator.ko`, `pdx-display-boot.ko` and `cirrus_cs40l2x.ko`
from `out/bundle/modules/` as needed. Only request the MSM display handover
on the matching panel. Release framebuffer mappings first, load the regulator,
then load `pdx-display-boot` with `activate=1`. Reopen the framebuffer after
probe. Arrange device firmware, root detection, networking and charging
policy in the distribution's own early userspace and services.

For a separate kernel packaging tree, run
`scripts/apply-patches.sh --check /path/to/clean/tree`. Use `--apply`
only on a disposable checkout of the pinned commit. The same ordered
manifest is used for both modes. Keep upstream and patch revisions paired.

## Choosing a module set

Use `make` for the kernel and DTB or `make bundle` for the early drivers.
The Fedora phone installer uses only the bundle. The regulator and display
handover support the MSM panel. The haptic driver is optional for boot.
Storage, ext4, Btrfs, Wi-Fi, WireGuard and the USB gadget are built in.

Use `make distro` or `make rpm` for the full selection from Kconfig if your
distribution needs extra peripherals. The build removes debug sections from
the staging copies before signing. Keep the unstripped build tree for debugging.

## Recovery, memory and storage

The Qualcomm watchdog driver is built in. The PDX215 device tree keeps
the APSS watchdog **disabled**. The Sony Lahaina DTBs report SPI 0,
level high, and a 4 KiB region at `0x17c10000`. The local
[binding patch](../patches/power/watchdog.patch) describes the proposed
SM8350 compatible with the KPSS fallback for offline validation.
Remove the patch when upstream provides this compatible.

Reading `WDT_EN` at `0x17c10008` caused a synchronous external abort
during probe on a retail XQ-BC52. Keep this node disabled until the
register layout and firmware access requirements have been verified.
Both the kernel build and `make bindings` check the compiled status.
No hardware watchdog is available through this node.
A panic reboot delay such as `panic=10` applies only after a panic.

PSI and zram are built in. No swap device is activated by the board
code. Zram writeback and zswap are disabled. The distribution can
configure compressed RAM swap with zram-generator.

Device mapper, dm-crypt, AES-XTS and USB Attached SCSI are built in.
Encrypted volumes still require key management and userspace tools.
A root volume needs an unlock step in the initramfs. UAS requires
support from the enclosure, drive and USB link.

IPv4 and IPv6 iptables support and bridge netfilter are built in.
Use the nftables backend. This does not enable legacy xtables.
NFS and SMB servers are optional signed modules in the full
`make distro` tree. They need server tools and an explicit export or
share configuration. The small early-boot bundle omits these modules.
