# Contributing to the PDX215 kernel

This repository supports the Sony Xperia 1 III XQ-BC52 across Linux distributions. Keep hardware descriptions, kernel changes and packaging here. Send Fedora policy, installers and dashboard work to [PDX215](https://github.com/aapokaapo/PDX215).

## A first change without a phone

Install the [build dependencies](docs/distributions.md#build-host), fork the repository, and create a topic branch from `main`. A documentation fix, a reproducible build report or a regression test is welcome. Run the following from the repository root.

```sh
git switch -c topic
make check
make configure
git diff --check
```

The first run obtains the exact [linux-next revision](kernel.version). To reuse an existing clean checkout, export `LINUX_SRC` with its absolute path. `make check` verifies the configuration and the ordered patch series. `make configure` also builds and inspects the board DTB. For driver changes, run `make bundle` and verify the checksums in `out/bundle`. For binding changes, also run `make bindings` with dtschema available.

## Kernel changes

1. Search the pinned tree and upstream history for an equivalent change. Record the relevant commit or mailing-list link. Check that the existing device tree does not already provide the property.
2. Keep one logical change per commit. Use a subsystem prefix and explain the symptom, cause and test. Preserve author credit and licensing. Keep temporary tracing out of production patches.
3. For a changed patch, update the corresponding digest in [patches/series.sha256](patches/series.sha256) while preserving dependency order. A new patch needs its own entry. The current builder rejects duplicate patch IDs and multiple patches touching the same file.
4. Include the commit, toolchain, test results and remaining hardware risks in your pull request. Never attach a private module signing key or device image. You can contribute without flashing.

## Sending work upstream

A pull request here only changes this integration tree. For upstream Linux, rework each independent change against the appropriate maintainer tree, follow [Submitting patches](https://docs.kernel.org/process/submitting-patches.html) and identify recipients with `scripts/get_maintainer.pl` in Linux. Review the [rules for coding assistants](https://docs.kernel.org/process/coding-assistants.html). Only a human contributor who can certify the Developer Certificate of Origin may add their own `Signed-off-by`.

Read [licensing](LICENSING.md), [community expectations](CODE_OF_CONDUCT.md) and [private reporting](SECURITY.md) before submitting.
