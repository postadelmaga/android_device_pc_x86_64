#!/bin/bash
# Copy a linux-firmware tree into the source tree (Soong refuses PRODUCT_COPY_FILES from outside it).
#   device/pc/pc_x86_64/kernel/stage_firmware.sh [SRC]   (default SRC: the build host's /lib/firmware)
# Output: vendor/pc/firmware (local, not in git), the default PC_FIRMWARE_DIR of device.mk.
set -euo pipefail
TOP=$(cd "$(dirname "$0")/../../../.." && pwd)
SRC=${1:-/lib/firmware}
mkdir -p "$TOP/vendor/pc/firmware"
rsync -a --delete "$SRC"/ "$TOP/vendor/pc/firmware"/
# b43's own firmware (b43/, extracted from Broadcom's driver with b43-fwcutter) is not redistributable and no
# distribution ships it. The open firmware (OpenFWWF, GPL) sits in b43-open/: b43 asks for b43/ by default,
# so it gets a copy of the open files there, unless the source has a real b43/.
if [[ -d $TOP/vendor/pc/firmware/b43-open && ! -d $TOP/vendor/pc/firmware/b43 ]]; then
    cp -a "$TOP/vendor/pc/firmware/b43-open" "$TOP/vendor/pc/firmware/b43"
fi
echo "firmware: $(find "$TOP/vendor/pc/firmware" -type f | wc -l) files from $SRC"
