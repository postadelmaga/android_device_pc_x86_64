import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from remaster_iso import (ANDROID_MODULES, FOLDER, INSTALLER_BUFFER, KERNEL_KEY, KEY_NOTE, RESERVE, ZRAM_CONTEXT,
                          absolute_dep, add_kernel_key, debugfs_commands, debugfs_script, flat_modules, grown_size,
                          list_dir, load_order, on_disk, put_file_commands, with_zram_context)


class ModulesTest(unittest.TestCase):
    def test_flat_by_name_and_two_of_one_name_stop_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'kernel/a').mkdir(parents=True)
            (root / 'kernel/b').mkdir(parents=True)
            (root / 'kernel/a/x.ko').write_bytes(b'')
            (root / 'kernel/b/y.ko').write_bytes(b'')
            self.assertEqual(set(flat_modules(root)), {'x.ko', 'y.ko'})
            (root / 'kernel/b/x.ko').write_bytes(b'')
            with self.assertRaises(SystemExit):
                flat_modules(root)

    def test_modules_dep_paths_are_android_ones(self):
        # As the official system.img has them: /vendor/lib/modules/cnic.ko: /vendor/lib/modules/uio.ko
        dep = 'vendor/lib/modules/cnic.ko: vendor/lib/modules/uio.ko\nvendor/lib/modules/fintek-cir.ko:\n'
        self.assertEqual(absolute_dep(dep), f'{ANDROID_MODULES}/cnic.ko: {ANDROID_MODULES}/uio.ko\n'
                                            f'{ANDROID_MODULES}/fintek-cir.ko:\n')

    def test_load_order_keeps_the_official_one_and_adds_new_modules_by_name(self):
        self.assertEqual(load_order(['b.ko', 'a.ko', 'z.ko', 'c.ko'], ['c.ko', 'gone.ko', 'a.ko', 'b.ko']),
                         ['c.ko', 'a.ko', 'b.ko', 'z.ko'])


class SpaceTest(unittest.TestCase):
    BLOCK = 4096

    def test_no_growth_while_the_reserve_stays_free(self):
        self.assertIsNone(grown_size(1 << 30, RESERVE, 100 << 20, 100 << 20, self.BLOCK))

    def test_grows_by_what_is_missing_and_never_to_a_multiple_of_the_installer_buffer(self):
        size = grown_size(1 << 30, 0, 0, 10 << 20, self.BLOCK)
        self.assertGreaterEqual(size - (1 << 30), (10 << 20) + RESERVE)
        self.assertNotEqual(size % INSTALLER_BUFFER, 0)

    def test_whole_blocks(self):
        self.assertEqual(on_disk([1, 4096, 4097], self.BLOCK), 4 * self.BLOCK)


class SystemImageTest(unittest.TestCase):
    LABELS = {'u:object_r:vendor_file:s0': Path('/w/l1'), 'u:object_r:vendor_configs_file:s0': Path('/w/l2')}

    def test_zram_context_goes_in_once(self):
        text = with_zram_context('/x u:object_r:y:s0\n')
        self.assertTrue(text.endswith(ZRAM_CONTEXT + '\n'))
        self.assertIsNone(with_zram_context(text))

    def test_official_modules_go_before_ours_come(self):
        cmds = debugfs_commands({'old.ko': 1, 'modules.dep': 1}, {'new.ko': Path('/w/new.ko')},
                                {'modules.dep': Path('/w/modules.dep')}, [], set(), None, self.LABELS)
        writes = [i for i, c in enumerate(cmds) if c.startswith('write ')]
        removes = [i for i, c in enumerate(cmds) if c.startswith('rm ')]
        self.assertLess(max(removes), min(writes))
        self.assertIn('ea_set -f /w/l1 /system/vendor/lib/modules/new.ko security.selinux', cmds)

    def test_a_file_already_there_is_replaced(self):
        dest = '/system/vendor/etc/fstab.zram'
        cmds = debugfs_commands({}, {}, {}, [(Path('/w/fstab.zram'), dest)], {dest}, None, self.LABELS)
        self.assertEqual(cmds[0], f'rm {dest}')
        self.assertIn(f'ea_set -f /w/l2 {dest} security.selinux', cmds)

    @unittest.skipUnless(shutil.which('mke2fs') and shutil.which('debugfs'), 'needs e2fsprogs')
    def test_debugfs_writes_owner_mode_and_label_and_stops_on_a_failed_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            image = tmp / 't.img'
            subprocess.run(['mke2fs', '-q', '-t', 'ext4', str(image), '8M'], check=True)
            for d in ('/system', '/system/vendor'):
                subprocess.run(['debugfs', '-w', '-R', f'mkdir {d}', str(image)], check=True, capture_output=True)
            (tmp / 'a.ko').write_text('x')
            label = tmp / 'label'
            label.write_bytes(b'u:object_r:vendor_file:s0\0')
            script = tmp / 'cmds'
            script.write_text('\n'.join(put_file_commands(tmp / 'a.ko', '/system/vendor/a.ko', label)) + '\n')
            debugfs_script(image, script)
            self.assertEqual(list_dir(image, '/system/vendor'), {'a.ko': 1})
            attrs = subprocess.run(['debugfs', '-R', 'ea_list /system/vendor/a.ko', str(image)],
                                   capture_output=True, text=True).stdout
            self.assertIn('"u:object_r:vendor_file:s0\\000"', attrs)
            script.write_text('write /nonexistent /system/vendor/b.ko\n')
            with self.assertRaises(SystemExit):
                debugfs_script(image, script)


class KernelKeyTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which('mformat') and shutil.which('mcopy'), 'needs mtools')
    def test_key_and_note_go_on_the_efi_image_and_in_the_folder_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            (tree / FOLDER).mkdir()
            efi = tree / 'efi.img'
            subprocess.run(['mformat', '-i', str(efi), '-C', '-T', '2880', '-h', '2', '-s', '18', '::'], check=True)
            (tree / FOLDER / 'SECURE_BOOT.txt').write_text('LineageOS for PCs: Secure Boot\n')
            der = tree / 'pc-secureboot.der'
            der.write_bytes(b'\x30\x82key')
            add_kernel_key(tree, der)
            add_kernel_key(tree, der)
            note = (tree / FOLDER / 'SECURE_BOOT.txt').read_text()
            self.assertEqual(note.count(KEY_NOTE.strip()), 1)
            self.assertEqual((tree / FOLDER / KERNEL_KEY).read_bytes(), der.read_bytes())
            on_efi = subprocess.run(['mtype', '-i', str(efi), '::/' + KERNEL_KEY], capture_output=True).stdout
            self.assertEqual(on_efi, der.read_bytes())
            text = subprocess.run(['mtype', '-i', str(efi), '::/SECURE_BOOT.txt'], capture_output=True, text=True).stdout
            self.assertIn(KERNEL_KEY, text)


if __name__ == '__main__':
    unittest.main()
