#!/usr/bin/env python3
"""Put this fork's kernel into an official LineageOS for PCs ISO, without building Android.

  iso/remaster_iso.py OFFICIAL.iso OUT.iso --kernel BZIMAGE --modules MODULES_DIR [--key DER] [--work DIR]

BZIMAGE replaces the ISO's kernel (sign it with sbsign first if it is to boot with Secure Boot on). The
modules in its system.img (/system/vendor/lib/modules) give way to MODULES_DIR's
(out/kernel-pc/modules-install/lib/modules/<release>), laid out as the Android build lays them out: flat,
with modules.dep, modules.alias, modules.softdep and modules.load. The official modules cannot stay: they
were built for the official kernel's release and signed with its builder's key. This fork's Android files
go in too (rootdir/fstab.zram, rootdir/init.pc.cachy.rc, the zram0 line of vendor_file_contexts).

With Secure Boot on, the official GRUB (signed with upstream's key) starts this kernel only if the key that
signed it is enrolled too: --key puts that key's .der (pc-secureboot.der) beside upstream's, on the EFI
image where MokManager finds it and in /lineage, and SECURE_BOOT.txt says to enroll both.

Everything else stays as it was: the boot records (BIOS El Torito, efi.img, the hybrid MBR and GPT), the
volume id and the date, which is also the ISO's UUID that the UEFI GRUB searches for. system.img is edited
with debugfs (owners, modes and SELinux labels as the build sets them) and grows if the new modules need
the room; e2fsck checks it before the ISO is made. Needs xorriso, e2fsprogs, kmod's depmod and, for --key,
mtools; no root.
"""
import argparse
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEVICE = HERE.parent
FOLDER = 'lineage'
MODULES = '/system/vendor/lib/modules'
ANDROID_MODULES = '/vendor/lib/modules'
INDEXES = ('modules.dep', 'modules.alias', 'modules.softdep', 'modules.load')
VENDOR_FILE = 'u:object_r:vendor_file:s0'
VENDOR_CONFIGS = 'u:object_r:vendor_configs_file:s0'
CONTEXTS = '/system/vendor/etc/selinux/vendor_file_contexts'
ZRAM_CONTEXT = '/dev/block/zram0 u:object_r:swap_block_device:s0'
# (file in this tree, path in system.img)
ANDROID_FILES = (
    (DEVICE / 'rootdir/fstab.zram', '/system/vendor/etc/fstab.zram'),
    (DEVICE / 'rootdir/init.pc.cachy.rc', '/system/vendor/etc/init/init.pc.cachy.rc'),
)
# What the build leaves free in system.img for files changed in place (BOARD_SYSTEMIMAGE_PARTITION_RESERVED_SIZE).
RESERVE = 64 << 20
# The installers up to 20261201 refuse an image whose size is a multiple of this (docs/UPDATES.md).
INSTALLER_BUFFER = 256 << 10
KERNEL_KEY = 'ENROLL_THIS_KEY_TOO_cachy_kernel.der'
UPSTREAM_KEY = 'ENROLL_THIS_KEY_IN_MOKMANAGER.der'
KEY_NOTE = f'''
This ISO's kernel (cachy fork)
Its kernel is signed with another key. Enroll {KERNEL_KEY} the same way, as well as
{UPSTREAM_KEY} (GRUB's): with only that one, GRUB starts and the kernel is refused.
'''


def run(args, stderr=subprocess.PIPE):
    done = subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=stderr)
    if done.returncode:
        raise SystemExit(f'{" ".join(args[:3])}...: exit {done.returncode}\n{done.stderr or ""}')
    return done.stdout


# ---- modules ---------------------------------------------------------------------------------------------

def flat_modules(modules_dir):
    """Every .ko under modules_dir by file name, as the Android build flattens them; two of one name stop it."""
    found = {}
    for path in sorted(Path(modules_dir).rglob('*.ko')):
        if path.name in found:
            raise SystemExit(f'two modules named {path.name}: {found[path.name]} and {path}')
        found[path.name] = path
    if not found:
        raise SystemExit(f'no modules in {modules_dir}')
    return found


def absolute_dep(text):
    """depmod's modules.dep, run on a tree rooted at vendor/lib/modules, with the paths Android's modprobe reads."""
    return re.sub(r'(?<![\w/])vendor/lib/modules/', ANDROID_MODULES + '/', text)


def load_order(names, official_order):
    """modules.load: the official file's order for the modules both have, then the new ones by name."""
    names = set(names)
    kept = [name for name in official_order if name in names]
    return kept + sorted(names - set(kept))


def make_indexes(modules, official_load, work):
    """modules.dep, .alias, .softdep (depmod) and .load for the flat modules, in work/indexes."""
    root = work / 'depmod'
    stage = root / 'lib/modules/0.0/vendor/lib/modules'
    stage.mkdir(parents=True)
    for name, path in modules.items():
        try:
            os.link(path, stage / name)
        except OSError:
            shutil.copy(path, stage / name)
    run(['depmod', '-b', str(root), '0.0'])
    out = work / 'indexes'
    out.mkdir()
    built = root / 'lib/modules/0.0'
    (out / 'modules.dep').write_text(absolute_dep((built / 'modules.dep').read_text()))
    for name in ('modules.alias', 'modules.softdep'):
        shutil.copy(built / name, out / name)
    (out / 'modules.load').write_text(''.join(f'{n}\n' for n in load_order(modules, official_load)))
    return {name: out / name for name in INDEXES}


# ---- system.img ------------------------------------------------------------------------------------------

def debugfs(image, request):
    return run(['debugfs', '-R', request, str(image)])


def debugfs_script(image, script):
    """Run a debugfs command file on image. debugfs exits 0 even when a command fails and only says so on
    stderr, after its banner: any other line there stops the remaster."""
    done = subprocess.run(['debugfs', '-w', '-f', str(script), str(image)], text=True, capture_output=True)
    errors = [line for line in done.stderr.splitlines() if line.strip() and not line.startswith('debugfs ')]
    if done.returncode or errors:
        raise SystemExit('debugfs failed on system.img:\n' + '\n'.join(errors[:20]))


def list_dir(image, path):
    """{name: size} of the regular files in path (debugfs ls -p: /inode/mode/uid/gid/name/size/)."""
    files = {}
    for line in debugfs(image, f'ls -p {path}').splitlines():
        fields = line.split('/')
        if len(fields) >= 7 and fields[2].startswith('100'):
            files[fields[5]] = int(fields[6])
    return files


def free_bytes(image):
    head = run(['dumpe2fs', '-h', str(image)], stderr=subprocess.DEVNULL)
    value = {k.strip(): v.strip() for k, v in (line.split(':', 1) for line in head.splitlines() if ':' in line)}
    return int(value['Free blocks']) * int(value['Block size']), int(value['Block size'])


def blocks(size, block):
    return -(-size // block)


def on_disk(sizes, block):
    """What files of these sizes take in whole blocks."""
    return sum(blocks(size, block) for size in sizes) * block


def grown_size(image_size, free, removed, added, block):
    """The image size that leaves RESERVE free once removed bytes go and added ones come (None: no need),
    never a multiple of INSTALLER_BUFFER. removed and added are in whole blocks (on_disk)."""
    short = added + RESERVE - free - removed
    if short <= 0:
        return None
    size = image_size + blocks(short, 1 << 20) * (1 << 20)
    return size + block if size % INSTALLER_BUFFER == 0 else size


def label_file(work, label):
    """debugfs ea_set reads the value from a file: the label with the NUL the build writes."""
    path = work / ('label-' + label.split(':')[2])
    path.write_bytes(label.encode() + b'\0')
    return path


def put_file_commands(src, dest, label_path, mode='0100644'):
    return [f'write {src} {dest}', f'sif {dest} uid 0', f'sif {dest} gid 0', f'sif {dest} mode {mode}',
            f'ea_set -f {label_path} {dest} security.selinux']


def debugfs_commands(old_files, modules, indexes, android_files, present, contexts, labels):
    """Remove the official modules and their indexes, put ours and the fork's files in their place.
    present: the android_files destinations system.img already has (an ISO remastered before)."""
    cmds = [f'rm {MODULES}/{name}' for name in sorted(old_files)]
    for name, path in sorted(modules.items()) + sorted(indexes.items()):
        cmds += put_file_commands(path, f'{MODULES}/{name}', labels[VENDOR_FILE])
    for src, dest in android_files:
        cmds += ([f'rm {dest}'] if dest in present else []) + put_file_commands(src, dest, labels[VENDOR_CONFIGS])
    if contexts:
        cmds += [f'rm {CONTEXTS}'] + put_file_commands(contexts, CONTEXTS, labels[VENDOR_CONFIGS])
    return cmds


def with_zram_context(text):
    """vendor_file_contexts with this fork's zram0 line (sepolicy/vendor/file_contexts), or None if it has it."""
    if ZRAM_CONTEXT in text:
        return None
    return text.rstrip('\n') + '\n\n# zram swap (cachy fork: fstab.zram)\n' + ZRAM_CONTEXT + '\n'


def edit_system(image, modules, work):
    official_load = debugfs(image, f'cat {MODULES}/modules.load').split()
    indexes = make_indexes(modules, official_load, work)
    old = list_dir(image, MODULES)
    free, block = free_bytes(image)
    added = on_disk([p.stat().st_size for p in list(modules.values()) + list(indexes.values())], block)
    size = grown_size(image.stat().st_size, free, on_disk(old.values(), block), added, block)
    if size:
        run(['e2fsck', '-fy', str(image)])
        os.truncate(image, size)
        run(['resize2fs', str(image)])
        print(f'system.img: grown to {size >> 20} MiB for the modules')
    contexts = None
    new_contexts = with_zram_context(debugfs(image, f'cat {CONTEXTS}'))
    if new_contexts:
        contexts = work / 'vendor_file_contexts'
        contexts.write_text(new_contexts)
    present = {f'{os.path.dirname(dest)}/{name}' for _, dest in ANDROID_FILES
               for name in list_dir(image, os.path.dirname(dest))}
    labels = {label: label_file(work, label) for label in (VENDOR_FILE, VENDOR_CONFIGS)}
    script = work / 'debugfs.cmds'
    script.write_text('\n'.join(debugfs_commands(old, modules, indexes, ANDROID_FILES, present, contexts,
                                                 labels)) + '\n')
    debugfs_script(image, script)
    run(['e2fsck', '-fn', str(image)])
    left = list_dir(image, MODULES)
    if set(left) != set(modules) | set(INDEXES):
        raise SystemExit(f'{MODULES} in system.img does not hold exactly the new modules')
    return len([name for name in old if name.endswith('.ko')]), len(modules)


# ---- the ISO ---------------------------------------------------------------------------------------------

def boot_options(iso):
    """The original's mkisofs options for its boot records, volume id and date, as xorriso reports them."""
    report = run(['xorriso', '-indev', str(iso), '-report_el_torito', 'as_mkisofs'], stderr=subprocess.DEVNULL)
    options = shlex.split(report)
    if '--modification-date' not in ' '.join(options) or '-e' not in options:
        raise SystemExit(f'{iso}: no UEFI boot image or date in it; is it a LineageOS for PCs ISO?')
    return options


def add_kernel_key(tree, der):
    """der beside upstream's key, on efi.img (FAT, where MokManager looks) and in /lineage; the note in both
    SECURE_BOOT.txt."""
    efi = tree / 'efi.img'
    note = tree / FOLDER / 'SECURE_BOOT.txt'
    text = note.read_text() if note.exists() else ''
    if KEY_NOTE not in text:
        note.write_text(text.rstrip('\n') + '\n' + KEY_NOTE)
    shutil.copy(der, tree / FOLDER / KERNEL_KEY)
    run(['mcopy', '-o', '-i', str(efi), str(der), '::/' + KERNEL_KEY])
    run(['mcopy', '-o', '-i', str(efi), str(note), '::/SECURE_BOOT.txt'])


def make_iso(iso, tree, out):
    run(['xorriso', '-as', 'mkisofs', *boot_options(iso), '-r', '-iso-level', '3', '-o', str(out), str(tree)])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('iso', type=Path, help='the official ISO')
    ap.add_argument('out', type=Path, help='the ISO to write')
    ap.add_argument('--kernel', type=Path, required=True, help='bzImage (signed, for Secure Boot)')
    ap.add_argument('--modules', type=Path, required=True, help='modules-install/lib/modules/<release>')
    ap.add_argument('--key', type=Path, help="the .der of the key that signed BZIMAGE, for MokManager")
    ap.add_argument('--work', type=Path, help='work folder (default: beside OUT); it needs about 5 GB')
    a = ap.parse_args()
    for tool in ('xorriso', 'debugfs', 'e2fsck', 'resize2fs', 'dumpe2fs', 'depmod') + (('mcopy',) if a.key else ()):
        if not shutil.which(tool):
            raise SystemExit(f'{tool} is missing')
    modules = flat_modules(a.modules)
    work = Path(tempfile.mkdtemp(prefix='pc-remaster-', dir=a.work or a.out.parent))
    try:
        tree = work / 'iso'
        run(['xorriso', '-osirrox', 'on', '-indev', str(a.iso), '-extract', '/', str(tree)], stderr=subprocess.STDOUT)
        for path in [tree, *tree.rglob('*')]:
            path.chmod(path.stat().st_mode | 0o200)
        (tree / 'boot.catalog').unlink(missing_ok=True)  # xorriso writes it again (-c)
        old, new = edit_system(tree / FOLDER / 'system.img', modules, work)
        shutil.copy(a.kernel, tree / FOLDER / 'kernel')
        if a.key:
            add_kernel_key(tree, a.key)
        make_iso(a.iso, tree, a.out)
    finally:
        shutil.rmtree(work)
    print(f'{a.out}: {a.out.stat().st_size >> 20} MiB, {old} official modules replaced by {new}')


if __name__ == '__main__':
    main()
