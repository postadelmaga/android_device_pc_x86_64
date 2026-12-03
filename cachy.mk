# This fork's additions on the Android side (the kernel's are kernel/cachy.config and kernel/patches/01xx),
# inherited at the end of device.mk.

# zram swap and opt-in TCP BBR (rootdir/init.pc.cachy.rc; /vendor/etc/init is read whole by init).
PRODUCT_COPY_FILES += \
    device/pc/pc_x86_64/rootdir/fstab.zram:$(TARGET_COPY_OUT_VENDOR)/etc/fstab.zram \
    device/pc/pc_x86_64/rootdir/init.pc.cachy.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.pc.cachy.rc
