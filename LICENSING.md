# Licensing and sources

Original project code, configuration, integration changes and documentation are licensed under the [GNU General Public License, version 2 only](LICENSE) (`GPL-2.0-only`). Keep file-specific terms and third-party notices intact.

| Material | Origin and terms |
| --- | --- |
| Board description | [pdx215.dts](dts/pdx215.dts) includes the upstream Sony Sagami board from the pinned Linux checkout. That upstream board, Sagami base and SM8350 descriptions carry BSD-3-Clause notices. They retain their own terms. |
| Panel schema | The [panel binding](bindings/sony,pdx215-panel1-retained.yaml) retains its existing `GPL-2.0-only OR BSD-2-Clause` choice. |
| Kernel changes | [Local patches](patches/series.sha256) apply to the pinned [linux-next](https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/) tree. Preserve the affected files' notices, including licensing exceptions for exported headers. Consult the upstream `COPYING` and `LICENSES/` files. |
| Haptics | [modules.sources](modules.sources) records hashes and the exact [Sony kernel-copyleft sources](https://github.com/sonyxperiadev/kernel-copyleft/tree/a5e4c8edf6ad6b90bad0029c8dba7b25b96ccbdd/kernel-modules/cs40l25). The four Cirrus source files have GPL-2.0 notices. They are fetched separately and the [compatibility patch](modules/cs40l2x.diff) is applied during the build. |

The GPL-2.0 identifier in Linux sources represents version 2 only. The project does not grant rights to redistribute proprietary firmware, boot images or third-party trademarks. Keep those files and all private signing material out of Git. Before distributing compiled kernels or modules, account for the corresponding source, changes, build instructions and applicable notices for that exact build.
