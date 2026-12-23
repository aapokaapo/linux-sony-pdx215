# SPDX-License-Identifier: GPL-2.0-only
.DEFAULT_GOAL := kernel
.PHONY: kernel check configure modules bundle distro rpm bindings
kernel:
	./scripts/build-kernel.sh
check:
	./scripts/build-kernel.sh --check
	bash tests/config.sh
	@set -e; for test in tests/*.py; do python3 -B "$$test"; done
configure:
	./scripts/build-kernel.sh --configure
modules:
	./scripts/build-kernel.sh --modules
bundle: modules
	./scripts/export.sh
distro:
	./scripts/build-kernel.sh --distro
	./scripts/export.sh
rpm: distro
	./scripts/build-rpm.sh
bindings:
	./scripts/check-bindings.sh
