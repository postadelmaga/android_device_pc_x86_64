"""The tuning patches taken from CachyOS (patches/01xx): after the tree's own fixes, each one traceable."""

import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PATCHES = sorted((HERE / 'patches').glob('*.patch'))
TUNING = [p for p in PATCHES if p.name[:2] == '01']


class TuningPatchesTest(unittest.TestCase):
    def test_they_come_after_the_trees_own_fixes(self):
        self.assertTrue(TUNING)
        self.assertTrue(all(p.name[:4] < '0100' for p in PATCHES if p not in TUNING))

    def test_each_says_where_it_comes_from(self):
        for patch in TUNING:
            with self.subTest(patch=patch.name):
                header = patch.read_text().split('\ndiff --git', 1)[0]
                self.assertRegex(header, r'Source: https://')

    def test_one_diff_per_file(self):
        # build_kernel.sh applies each patch once, checked with `git apply --reverse --check`, which
        # cannot follow a file changed twice in one patch: a series is kept as one diff.
        for patch in TUNING:
            with self.subTest(patch=patch.name):
                files = re.findall(r'^diff --git a/(\S+)', patch.read_text(), re.M)
                self.assertEqual(len(files), len(set(files)))

    def test_amd_pstate_epp_boost_is_off_by_default(self):
        # amd_pstate.epp_boost=1 (command line or /sys/module/amd_pstate/parameters) turns it on.
        [patch] = (HERE / 'patches').glob('0102-cpufreq-amd-pstate-*.patch')
        text = patch.read_text()
        self.assertIn('+static bool epp_boost __read_mostly;\n', text)
        self.assertIn('+module_param_cb(epp_boost, &epp_boost_param_ops, &epp_boost, 0644);', text)


if __name__ == '__main__':
    unittest.main()
