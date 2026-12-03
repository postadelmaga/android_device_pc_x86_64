"""This fork's kernel additions: cachy.config, cachy-lto.config and the CachyOS patches (patches/01xx)."""

import re
import unittest
from pathlib import Path

from kconfig import read

HERE = Path(__file__).resolve().parent
CACHY = read(HERE / 'cachy.config')
LTO = read(HERE / 'cachy-lto.config')
BUILD = (HERE / 'build_kernel.sh').read_text()
PATCHES = sorted((HERE / 'patches').glob('*.patch'))


class CachyConfigTest(unittest.TestCase):
    def test_bore_is_built_in(self):
        self.assertEqual(CACHY['CONFIG_SCHED_BORE'], 'y')

    def test_zram_is_built_in_and_compresses_with_zstd(self):
        # init's swapon_all (rootdir/init.pc.cachy.rc) runs before anything would load a zram module.
        self.assertEqual(CACHY['CONFIG_ZRAM'], 'y')
        self.assertEqual(CACHY['CONFIG_ZRAM_DEF_COMP_ZSTD'], 'y')
        self.assertIsNone(CACHY['CONFIG_ZRAM_DEF_COMP_LZORLE'])
        self.assertEqual(CACHY['CONFIG_ZRAM_DEF_COMP'], '"zstd"')

    def test_bbr_is_built_in_but_cubic_stays_the_default(self):
        self.assertEqual(CACHY['CONFIG_TCP_CONG_BBR'], 'y')
        self.assertNotIn('CONFIG_DEFAULT_TCP_CONG', CACHY)

    def test_the_kernel_still_starts_on_every_x86_64_cpu(self):
        # x86-64-v3 or -march=native would leave out Celeron N4000/N4100, Sandy and Ivy Bridge, AMD Jaguar.
        for fragment in (CACHY, LTO):
            for name in ('CONFIG_X86_NATIVE_CPU', 'CONFIG_X86_64_VERSION', 'CONFIG_GENERIC_CPU'):
                self.assertNotIn(name, fragment)
        self.assertNotIn('-march', BUILD)

    def test_nothing_contradicts_pc_config(self):
        # build_kernel.sh checks pc.config after the merge: an option both set differently would fail it.
        pc = read(HERE / 'pc.config')
        for fragment in (CACHY, LTO):
            for name, value in fragment.items():
                if name in pc:
                    with self.subTest(option=name):
                        self.assertEqual(value, pc[name])

    def test_thin_lto(self):
        self.assertEqual(LTO, {'CONFIG_LTO_CLANG_THIN': 'y', 'CONFIG_LTO_NONE': None})


class BuildScriptTest(unittest.TestCase):
    def test_fragments_merge_after_pc_config_and_before_the_signing_key(self):
        self.assertIn('"$HERE/pc.config" \\\n    "${CACHY[@]}" "$OUT/signing.config"', BUILD)

    def test_every_fragment_is_checked_after_olddefconfig(self):
        self.assertIn('check "$fragment" "$OUT/.config"', BUILD)
        self.assertLess(BUILD.index('olddefconfig'), BUILD.index('check "$fragment"'))

    def test_lto_can_be_left_out(self):
        self.assertIn('[[ ${KERNEL_LTO:-thin} == none ]] || CACHY+=("$HERE/cachy-lto.config")', BUILD)

    def test_the_release_says_cachy(self):
        self.assertIn('export LOCALVERSION=-cachy\n', BUILD)


class CachyPatchesTest(unittest.TestCase):
    CACHY_PATCHES = [p for p in PATCHES if p.name >= '0100']

    def test_they_come_after_the_trees_own_fixes(self):
        self.assertEqual([p.name[:4] for p in self.CACHY_PATCHES], ['0100', '0101', '0102'])
        self.assertTrue(all(p.name < '0100' for p in PATCHES if p not in self.CACHY_PATCHES))

    def test_each_says_where_it_comes_from(self):
        for patch in self.CACHY_PATCHES:
            with self.subTest(patch=patch.name):
                header = patch.read_text().split('\ndiff --git', 1)[0]
                self.assertRegex(header, r'Source: https://')

    def test_one_diff_per_file(self):
        # build_kernel.sh applies each patch once, checked with `git apply --reverse --check`, which
        # cannot follow a file changed twice in one patch: a series is kept as one diff.
        for patch in self.CACHY_PATCHES:
            with self.subTest(patch=patch.name):
                files = re.findall(r'^diff --git a/(\S+)', patch.read_text(), re.M)
                self.assertEqual(len(files), len(set(files)))


if __name__ == '__main__':
    unittest.main()
