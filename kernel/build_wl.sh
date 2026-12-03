#!/bin/bash
# Build Broadcom's wl (broadcom-sta) against the PC kernel and install it with the in-tree modules.
#   device/pc/pc_x86_64/kernel/build_wl.sh   (run from the top of the Lineage tree, after build_kernel.sh built
#                                             the kernel: it needs $KERNEL_OUT's .config and Module.symvers)
# wl is the only Linux driver for the 802.11ac BCM4352 and BCM4360 and for chips b43 has no firmware to run
# (BCM4311, BCM4312, BCM4321, BCM4322, BCM4331, BCM43142). Broadcom publishes it as a source wrapper around a
# binary blob (lib/wlc_hybrid.o_shipped): the tarball is downloaded here from Broadcom, checked against its
# SHA-512 and patched with external/broadcom-wl (our fork of joanbm/broadcom-wl-linux-mainline: its patches
# for current kernels and ours: the PCI ids, wlan0), and never stored in a git repository.
# Output: $KERNEL_OUT/modules-install/lib/modules/<release>/extra/wl.ko, signed like the other modules, with
# Broadcom's license next to it (the license requires a copy with every distribution).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
TOP=$(cd "$HERE/../../../.." && pwd)
SRC=${KERNEL_SRC:-$TOP/kernel/pc}
OUT=${KERNEL_OUT:-$TOP/out/kernel-pc}
CLANG=${KERNEL_CLANG:-$TOP/prebuilts/clang/host/linux-x86/clang-r596125/bin}
JOBS=${KERNEL_JOBS:-$(nproc)}
FORK=${WL_FORK:-$TOP/external/broadcom-wl}
TARBALL=hybrid-v35_64-nodebug-pcoem-6_30_223_271.tar.gz
URL=${WL_URL:-https://docs.broadcom.com/docs-and-downloads/docs/linux_sta/$TARBALL}
SHA512=6855781f7c69a9aecb9461932423688964879d5a4df571f01ae7adaa7bf21a410bef839605d555afb6c8f4eec92fe8510af6cb120930095617ff6cdcccedaf17
# Patches of the fork this build leaves out: it is for the staging kernels (Linux next), ours is a release.
SKIPPED=(025-linuxnext.patch)
# As in build_kernel.sh: an unset LOCALVERSION makes the release end in "-dirty" (kernel/patches leave the tree modified).
export LOCALVERSION=
WORK=$OUT/wl
INSTALL=${WL_INSTALL_ROOT:-$OUT/modules-install}
MAKE=(make -C "$SRC" O="$OUT" LLVM=1 PATH="$CLANG:$PATH" KBUILD_NOPEDANTIC=1)

fail() { echo "build_wl: $*" >&2; exit 1; }
isSkipped() { local name=$1 skipped; for skipped in "${SKIPPED[@]}"; do [[ $name == "$skipped" ]] && return 0; done; return 1; }

downloadTarball() {
    mkdir -p "$WORK"
    [[ -f $WORK/$TARBALL ]] || curl -fL --retry 3 -o "$WORK/$TARBALL.tmp" "$URL"
    [[ -f $WORK/$TARBALL.tmp ]] && mv "$WORK/$TARBALL.tmp" "$WORK/$TARBALL"
    echo "$SHA512  $WORK/$TARBALL" | sha512sum -c --quiet || fail "$TARBALL does not match its SHA-512 (delete $WORK/$TARBALL)"
}

extractAndPatch() {
    local patch
    rm -rf "$WORK/src"
    mkdir -p "$WORK/src"
    tar xf "$WORK/$TARBALL" -C "$WORK/src"
    for patch in "$FORK"/patches/*.patch; do
        isSkipped "$(basename "$patch")" && continue
        patch -d "$WORK/src" -Np1 -s -i "$patch" || fail "$patch does not apply"
    done
}

[[ -d $FORK/patches ]] || fail "no $FORK: sync external/broadcom-wl (local_manifest.xml) or set WL_FORK"
[[ -f $OUT/Module.symvers ]] || fail "no kernel build in $OUT: run build_kernel.sh first"
downloadTarball
extractAndPatch
env PATH="$CLANG:$PATH" "${MAKE[@]}" M="$WORK/src" -j"$JOBS" modules
# modules_install strips and signs (CONFIG_MODULE_SIG_ALL) and runs depmod: wl's aliases join modules.alias.
env PATH="$CLANG:$PATH" "${MAKE[@]}" M="$WORK/src" INSTALL_MOD_PATH="$INSTALL" INSTALL_MOD_STRIP=1 \
    INSTALL_MOD_DIR=extra modules_install >/dev/null
RELEASE=$("${MAKE[@]}" -s kernelrelease)
install -m 644 "$WORK/src/lib/LICENSE.txt" "$INSTALL/lib/modules/$RELEASE/extra/wl-LICENSE.txt"
echo "wl: $INSTALL/lib/modules/$RELEASE/extra/wl.ko"
