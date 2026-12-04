"""The tuning fragments in config.d/, one per change, and how build_kernel.sh merges them."""

import unittest
from pathlib import Path

from kconfig import read

HERE = Path(__file__).resolve().parent
BUILD = (HERE / 'build_kernel.sh').read_text()
FRAGMENTS = {path.stem: read(path) for path in sorted((HERE / 'config.d').glob('*.config'))}


class BuildScriptTest(unittest.TestCase):
    def test_fragments_merge_after_pc_config_and_before_the_signing_key(self):
        self.assertIn('"$HERE/pc.config" \\\n    "${FRAGMENTS[@]}" "$OUT/signing.config"', BUILD)

    def test_every_fragment_is_checked_after_olddefconfig(self):
        self.assertIn('for fragment in "$HERE/pc.config" "${FRAGMENTS[@]}"; do', BUILD)
        self.assertLess(BUILD.index('olddefconfig'), BUILD.index('check "$fragment" "$OUT/.config"'))


class FragmentsTest(unittest.TestCase):
    def test_the_kernel_still_starts_on_every_x86_64_cpu(self):
        # x86-64-v3 or -march=native would leave out Celeron N4000/N4100, Sandy and Ivy Bridge, AMD Jaguar.
        for name, fragment in FRAGMENTS.items():
            for option in ('CONFIG_X86_NATIVE_CPU', 'CONFIG_X86_64_VERSION', 'CONFIG_GENERIC_CPU'):
                with self.subTest(fragment=name, option=option):
                    self.assertNotIn(option, fragment)
        self.assertNotIn('-march', BUILD)

    def test_nothing_contradicts_pc_config(self):
        # build_kernel.sh checks pc.config after the merge: an option both set differently would fail it.
        pc = read(HERE / 'pc.config')
        for name, fragment in FRAGMENTS.items():
            for option, value in fragment.items():
                if option in pc:
                    with self.subTest(fragment=name, option=option):
                        self.assertEqual(value, pc[option])

    def test_no_two_fragments_set_the_same_option(self):
        seen = {}
        for name, fragment in FRAGMENTS.items():
            for option in fragment:
                with self.subTest(fragment=name, option=option):
                    self.assertNotIn(option, seen)
                seen[option] = name

    def test_zram_is_built_in_and_compresses_with_zstd(self):
        # init's swapon_all (rootdir/init.pc.tuning.rc) runs before anything would load a zram module.
        zram = FRAGMENTS['zram']
        self.assertEqual(zram['CONFIG_ZRAM'], 'y')
        self.assertEqual(zram['CONFIG_ZRAM_DEF_COMP_ZSTD'], 'y')
        self.assertIsNone(zram['CONFIG_ZRAM_DEF_COMP_LZORLE'])
        self.assertEqual(zram['CONFIG_ZRAM_DEF_COMP'], '"zstd"')
        # Fedora's config builds the zstd backend; the default compressor needs it.
        self.assertEqual(read(HERE / 'fedora-7.2.config')['CONFIG_ZRAM_BACKEND_ZSTD'], 'y')

    def test_bore_is_built_in(self):
        # Its option comes from kernel/patches/0100; sysctl kernel.sched_bore switches it at run time.
        self.assertEqual(FRAGMENTS['bore'], {'CONFIG_SCHED_BORE': 'y'})
        self.assertTrue(list((HERE / 'patches').glob('0100-sched-BORE-*.patch')))

    def test_bbr_is_built_in_but_cubic_stays_the_default(self):
        # rootdir/init.pc.tuning.rc switches to it only when persist.vendor.pc.tcp_bbr=1.
        self.assertEqual(FRAGMENTS['bbr'], {'CONFIG_TCP_CONG_BBR': 'y'})
        self.assertEqual(read(HERE / 'fedora-7.2.config')['CONFIG_DEFAULT_TCP_CONG'], '"cubic"')

    def test_mglru_stays_on_for_its_patch(self):
        # kernel/patches/0101 changes MGLRU's reclaim; Fedora's config has MGLRU on, nothing to add.
        fedora = read(HERE / 'fedora-7.2.config')
        self.assertEqual((fedora['CONFIG_LRU_GEN'], fedora['CONFIG_LRU_GEN_ENABLED']), ('y', 'y'))
        self.assertTrue(list((HERE / 'patches').glob('0101-mm-mglru-*.patch')))


if __name__ == '__main__':
    unittest.main()
