# SPDX-License-Identifier: GPL-2.0-only
# The kernel build has already signed the final .ko bytes.
%global debug_package %{nil}
%global __os_install_post %{nil}
Name: kernel-pdx215
Version: %{kver}
Release: 1.%{revision}
Summary: Linux kernel and board support for Sony Xperia 1 III
License: GPL-2.0-only
ExclusiveArch: aarch64
AutoReqProv: no
Provides: pdx215-kernel = %{kver}

%description
ARM64 Image.gz, device tree and matching signed modules for the PDX215.
An image builder must supply firmware, early userspace and boot packaging.

%install
mkdir -p %{buildroot}/usr
cp -a %{stage}/usr/lib %{buildroot}/usr/

%files
/usr/lib/modules/%{krel}
