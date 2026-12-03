import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from pc_bench import (CONDITIONS, build_programs, choose_apps, killinfo_count, parse_am_start, parse_gfxinfo,
                      parse_kv, parse_launcher_apps, rotate, summarize, summary_table)

AM_START = """Starting: Intent { act=android.intent.action.MAIN cmp=com.android.settings/.Settings }
Status: ok
LaunchState: COLD
Activity: com.android.settings/.Settings
TotalTime: 812
WaitTime: 815
Complete
"""

GFXINFO = """Applications Graphics Acceleration Info:
** Graphics info for pid 4242 [com.android.settings] **

Stats since: 123456789ns
Total frames rendered: 240
Janky frames: 18 (7.50%)
Janky frames (legacy): 30 (12.50%)
50th percentile: 9ms
90th percentile: 17ms
95th percentile: 22ms
99th percentile: 41ms
Number Missed Vsync: 3
"""


class ParseTest(unittest.TestCase):
    def test_am_start(self):
        self.assertEqual(parse_am_start(AM_START), {'TotalTime': 812.0, 'WaitTime': 815.0, 'LaunchState': 'COLD'})

    def test_am_start_error_stops(self):
        with self.assertRaises(ValueError):
            parse_am_start('Error: Activity class {x/.Y} does not exist.')

    def test_gfxinfo_takes_the_current_janky_line_not_the_legacy_one(self):
        r = parse_gfxinfo(GFXINFO)
        self.assertEqual(r['frames'], 240)
        self.assertEqual((r['janky'], r['janky_pct']), (18, 7.5))
        self.assertEqual((r['p50_ms'], r['p90_ms'], r['p95_ms'], r['p99_ms']), (9, 17, 22, 41))

    def test_schedlat_line(self):
        out = 'noise\nschedlat samples=2998 p50=122.8 p90=159.1 p99=178.6 p999=508.6 max=1015.1 hogs=8\n'
        self.assertEqual(parse_kv(out, 'schedlat')['p99'], 178.6)
        with self.assertRaises(ValueError):
            parse_kv('nothing', 'schedlat')

    def test_killinfo(self):
        self.assertEqual(killinfo_count('12-03 killinfo: [1,2]\nam_proc_start\n12-03 killinfo: [3]\n'), 2)


class AppsTest(unittest.TestCase):
    LAUNCHABLE = ('com.android.settings/.Settings\norg.lineageos.trebuchet/com.android.launcher3.Launcher\n'
                  'com.zeta/.Main\ncom.android.vending/.AssetBrowserActivity\ncom.alpha/.Main\n')

    def test_preferred_first_then_by_name_without_launchers(self):
        apps = parse_launcher_apps(self.LAUNCHABLE)
        self.assertEqual([p for p, _ in choose_apps(apps, 10)],
                         ['com.android.settings', 'com.android.vending', 'com.alpha', 'com.zeta'])
        self.assertEqual(len(choose_apps(apps, 2)), 2)

    def test_named_apps_must_exist(self):
        apps = parse_launcher_apps(self.LAUNCHABLE)
        self.assertEqual(choose_apps(apps, 1, ['com.zeta']), [('com.zeta', 'com.zeta/.Main')])
        with self.assertRaises(SystemExit):
            choose_apps(apps, 1, ['com.missing'])


class ConditionsTest(unittest.TestCase):
    def test_no_condition_always_first(self):
        firsts = {rotate(['bore1', 'bore0'], r)[0] for r in range(4)}
        self.assertEqual(firsts, {'bore1', 'bore0'})
        self.assertEqual(sorted(rotate(['a', 'b', 'c'], 5)), ['a', 'b', 'c'])

    def test_switches_touch_only_what_they_name(self):
        self.assertIsNone(CONDITIONS['asis'])
        self.assertIn('sched_bore', CONDITIONS['bore0'])
        self.assertIn('swapoff /dev/block/zram0', CONDITIONS['zram0'])
        self.assertIn('swapon /dev/block/zram0', CONDITIONS['zram1'])


class SummaryTest(unittest.TestCase):
    def test_median_and_change_per_group(self):
        rows = [{'label': 'cachy', 'condition': c, 'test': 'sched', 'item': 'load', 'metric': 'p99_us', 'value': v}
                for c, v in (('bore1', '100'), ('bore1', '120'), ('bore0', '200'), ('bore0', '220'))]
        rows.append({'label': 'cachy', 'condition': 'bore0', 'test': 'jank', 'item': 'error', 'metric': 'count',
                     'value': '1'})
        groups = summarize(rows)
        self.assertEqual(list(groups), [('sched', 'load', 'p99_us')])
        table = summary_table(groups)
        self.assertIn('cachy/bore1', table)
        self.assertIn('+91%', table)


@unittest.skipUnless(shutil.which('musl-gcc') or shutil.which('gcc'), 'needs a C compiler')
class ProgramsTest(unittest.TestCase):
    def test_build_and_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            progs = build_programs(Path(tmp))
            out = subprocess.run([progs['schedlat'], '-d', '1', '-H', '1'], capture_output=True, text=True).stdout
            self.assertGreater(parse_kv(out, 'schedlat')['samples'], 100)
            out = subprocess.run([progs['memhog'], '32', '0'], capture_output=True, text=True).stdout
            self.assertEqual(parse_kv(out, 'memhog')['mb'], 32)
            bad = subprocess.run([progs['schedlat'], '-w', '2000', '-p', '1000'], capture_output=True)
            self.assertEqual(bad.returncode, 2)


if __name__ == '__main__':
    unittest.main()
