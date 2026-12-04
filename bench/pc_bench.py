#!/usr/bin/env python3
"""A/B measurements of this fork's kernel on a real PC, driven from another computer over adb.

  bench/pc_bench.py check [-s IP:PORT]
  bench/pc_bench.py run --label cachy [-s IP:PORT] [--conditions bore1,bore0] [--runs 5] [--tests ...]
  bench/pc_bench.py summary results.csv [more.csv ...]

run appends rows to results.csv (--out): time,label,run,condition,test,item,metric,value. The label
names the system that booted (cachy, upstream); conditions are what run switches on that system, so
an A/B of one piece runs on one boot of one stick, and the rest of the system is the same:

  asis            the system as it booted (the only one on upstream's kernel)
  bore1, bore0    kernel.sched_bore on, off
  zram1, zram0    the zram swap on, off
  inherit2, inherit0  kernel.sched_burst_inherit_type: a new task takes its burst score from its
                  ancestors (2, BORE's default; on Android every app forks from zygote), or starts fresh (0)
  blur1, blur0    SurfaceFlinger's blurs on, off (wm disable-blur)
  bfq1, bfq0      bfq or mq-deadline on every SATA, USB and eMMC disk
  pc3, pc0        vm.page-cluster: swap-in reads 8 pages around a fault (3, the default) or one (0)
  swap60, swap100 vm.swappiness

A run without asis puts back, at its end, how the system boots for each switch it used (bfq excepted).

Switching needs root: Settings > System > Root access (Developer options on), and allowing adb shell's su
once. Each run goes through every condition, starting each time from the next one, so none always runs
first (warm caches, temperature).

Tests:
  sched   schedlat: how late a 200 us burst every 1 ms wakes up, idle and with 2 spinning threads per CPU
  start   process-cold app starts (am start -S -W), idle and under those threads
  jank    scrolling Settings: janky frames and frame-time percentiles (dumpsys gfxinfo), idle and loaded
  mem     open the apps, memhog takes --mem-fraction of the RAM, then how many apps are still alive and
          how they start again (HOT, WARM, COLD)
  boot    when the screen came on in this boot (events log), recorded once per invocation

Around every test, rows of test "thermal" (item: the test) record the CPU's temperature at its start and end
and the CPU's thermal throttle events during it: a small PC that heats up gets slower from one series to the
next, which is not the kernel.

schedlat and memhog (bench/*.c) are built static for baseline x86_64 with musl-gcc or gcc and pushed to
/data/local/tmp.
"""
import argparse
import csv
import os
import re
import shlex
import shutil
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REMOTE = '/data/local/tmp'
PROGRAMS = ('schedlat', 'memhog')
FIELDS = ('time', 'label', 'run', 'condition', 'test', 'item', 'metric', 'value')
# The I/O scheduler of every SATA, USB and eMMC disk that offers it.
SCHEDULER = ('for q in /sys/block/sd*/queue/scheduler /sys/block/mmcblk*/queue/scheduler; do '
             '[ -w $q ] && grep -qw {0} $q && echo {0} > $q; done; true')
CONDITIONS = {
    'asis': None,
    'bore1': 'echo 1 > /proc/sys/kernel/sched_bore',
    'bore0': 'echo 0 > /proc/sys/kernel/sched_bore',
    'zram1': 'grep -q zram0 /proc/swaps || swapon /dev/block/zram0 || (mkswap /dev/block/zram0 && swapon /dev/block/zram0)',
    'zram0': 'grep -q zram0 /proc/swaps && swapoff /dev/block/zram0; true',
    'inherit2': 'echo 2 > /proc/sys/kernel/sched_burst_inherit_type',
    'inherit0': 'echo 0 > /proc/sys/kernel/sched_burst_inherit_type',
    'blur1': 'wm disable-blur false',
    'blur0': 'wm disable-blur true',
    'bfq1': SCHEDULER.format('bfq'),
    'bfq0': SCHEDULER.format('mq-deadline'),
    'pc3': 'echo 3 > /proc/sys/vm/page-cluster',
    'pc0': 'echo 0 > /proc/sys/vm/page-cluster',
    'swap60': 'echo 60 > /proc/sys/vm/swappiness',
    'swap100': 'echo 100 > /proc/sys/vm/swappiness',
}
# What each switch goes back to after a run without asis: how the system boots. bfq is left as it is (it
# depends on the kernel).
DEFAULTS = {'bore': 'bore1', 'zram': 'zram1', 'inherit': 'inherit2', 'blur': 'blur1', 'pc': 'pc3', 'swap': 'swap60'}
TESTS = ('sched', 'start', 'jank', 'mem')
# Apps tried first for start and mem, when installed; then the other launcher apps, by name.
PREFERRED = ('com.android.settings', 'com.android.vending', 'org.lineageos.jelly', 'com.android.chrome',
             'org.chromium.chrome', 'com.android.documentsui', 'org.lineageos.etar', 'com.android.contacts',
             'org.lineageos.aperture', 'org.lineageos.recorder', 'com.android.calculator2',
             'com.android.deskclock', 'com.google.android.apps.photos', 'com.google.android.youtube')
SKIP = re.compile(r'launcher|setupwizard|provision|trebuchet|stk|pcinstaller', re.I)


# ---- parsing (unit tested) -------------------------------------------------------------------------------

def parse_kv(line, prefix):
    """'prefix a=1 b=2.5' -> {'a': 1.0, 'b': 2.5}"""
    for raw in line.splitlines():
        if raw.startswith(prefix + ' '):
            return {k: float(v) for k, v in re.findall(r'(\w+)=([-\d.]+)', raw)}
    raise ValueError(f'no "{prefix}" line in: {line[-200:]!r}')


def parse_am_start(text):
    """am start -W: TotalTime, WaitTime (ms) and LaunchState (COLD, WARM, HOT, or '' on older Android)."""
    if 'Status: ok' not in text and 'Complete' not in text:
        raise ValueError(f'am start failed: {text[-300:]!r}')
    out = {}
    for key in ('TotalTime', 'WaitTime'):
        m = re.search(rf'^{key}: (\d+)', text, re.M)
        if m:
            out[key] = float(m.group(1))
    m = re.search(r'^LaunchState: (\w+)', text, re.M)
    out['LaunchState'] = m.group(1) if m else ''
    return out


def parse_gfxinfo(text):
    """dumpsys gfxinfo PKG: frames, janky frames and percent, frame-time percentiles (ms)."""
    out = {}
    m = re.search(r'Total frames rendered: (\d+)', text)
    if m:
        out['frames'] = float(m.group(1))
    m = re.search(r'Janky frames: (\d+) \(([\d.]+)%\)', text)
    if m:
        out['janky'], out['janky_pct'] = float(m.group(1)), float(m.group(2))
    for p in (50, 90, 95, 99):
        m = re.search(rf'^\s*{p}th percentile: (\d+)ms', text, re.M)
        if m:
            out[f'p{p}_ms'] = float(m.group(1))
    if 'frames' not in out:
        raise ValueError('no frame statistics in gfxinfo output')
    return out


def parse_scrollable(xml):
    """uiautomator dump: the bounds (x1, y1, x2, y2) of the largest scrollable view, or None."""
    best = None
    for node in re.findall(r'<node [^>]*>', xml):
        if 'scrollable="true"' not in node:
            continue
        m = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', node)
        if m:
            x1, y1, x2, y2 = map(int, m.groups())
            if best is None or (x2 - x1) * (y2 - y1) > (best[2] - best[0]) * (best[3] - best[1]):
                best = (x1, y1, x2, y2)
    return best


def parse_launcher_apps(text):
    """cmd package query-activities --brief: 'pkg/.Activity' lines -> {pkg: component}, first one kept."""
    apps = {}
    for line in text.split():
        if '/' in line and not line.startswith('priority'):
            pkg = line.split('/', 1)[0]
            apps.setdefault(pkg, line)
    return apps


def choose_apps(apps, count, wanted=None):
    """wanted (package names) in that order, or PREFERRED then the rest by name, without launchers."""
    if wanted:
        missing = [p for p in wanted if p not in apps]
        if missing:
            raise SystemExit(f'not installed or not launchable: {", ".join(missing)}')
        return [(p, apps[p]) for p in wanted]
    order = [p for p in PREFERRED if p in apps] + sorted(p for p in apps if p not in PREFERRED)
    return [(p, apps[p]) for p in order if not SKIP.search(p)][:count]


def rotate(conditions, run):
    """Run n starts from condition n % len, so no condition always goes first."""
    k = run % len(conditions)
    return conditions[k:] + conditions[:k]


def switch_name(condition):
    """'bore0' -> 'bore', 'swap100' -> 'swap', 'asis' -> 'asis'."""
    return re.sub(r'\d+$', '', condition)


def killinfo_count(events):
    """lmkd's kills in the events log ('killinfo' lines)."""
    return sum(1 for line in events.splitlines() if 'killinfo' in line)


# The thermal zones, then the CPU's thermal throttle counters (each core's, and the package's once).
THERMAL = ('for z in /sys/class/thermal/thermal_zone*; do echo "zone $(cat $z/type) $(cat $z/temp)"; done 2>/dev/null; '
           'for f in /sys/devices/system/cpu/cpu*/thermal_throttle/core_throttle_count '
           '/sys/devices/system/cpu/cpu0/thermal_throttle/package_throttle_count; do '
           '[ -r $f ] && echo "throttle $(cat $f)"; done; true')
CPU_ZONES = ('x86_pkg_temp', 'cpu', 'soc', 'acpitz')


def parse_thermal(text):
    """THERMAL's output -> {'temp_c': the CPU's temperature, 'throttle': throttle events so far}.
    The CPU is x86_pkg_temp when the kernel has it, else the first zone named like a CPU, else the hottest
    zone. Either key is missing when nothing was readable."""
    zones, throttle = [], None
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0] == 'zone' and parts[2].lstrip('-').isdigit():
            zones.append((parts[1], int(parts[2]) / 1000))
        elif len(parts) == 2 and parts[0] == 'throttle' and parts[1].isdigit():
            throttle = (throttle or 0) + int(parts[1])
    out = {}
    for name in CPU_ZONES:
        found = [t for z, t in zones if name in z.lower()]
        if found:
            out['temp_c'] = found[0]
            break
    else:
        if zones:
            out['temp_c'] = max(t for _, t in zones)
    if throttle is not None:
        out['throttle'] = throttle
    return out


# ---- the device ------------------------------------------------------------------------------------------

class Device:
    def __init__(self, serial=None):
        self.adb = [shutil.which('adb') or 'adb'] + (['-s', serial] if serial else [])
        if serial and ':' in serial:
            subprocess.run(self.adb[:1] + ['connect', serial], capture_output=True, text=True)

    def sh(self, cmd, root=False, check=True, timeout=900):
        if root:
            cmd = 'su -c ' + shlex.quote(cmd)
        done = subprocess.run(self.adb + ['shell', cmd], capture_output=True, text=True, timeout=timeout)
        if check and done.returncode:
            raise RuntimeError(f'adb shell {cmd!r}: exit {done.returncode}\n{done.stdout[-500:]}{done.stderr[-500:]}')
        return done.stdout

    def has_root(self):
        try:
            return 'uid=0' in self.sh('id', root=True, timeout=60)
        except (RuntimeError, subprocess.TimeoutExpired):
            return False

    def push(self, local, remote):
        subprocess.run(self.adb + ['push', str(local), remote], check=True, capture_output=True)
        self.sh(f'chmod 755 {remote}')

    def start_hogs(self, hogs, seconds=1800):
        out = self.sh(f'nohup {REMOTE}/schedlat -k -H {hogs} -d {seconds} >/dev/null 2>&1 & echo $!')
        return out.strip().splitlines()[-1]

    def stop(self, pid):
        self.sh(f'kill {pid}', check=False)

    def ncpu(self):
        return int(self.sh('nproc').strip() or 1)

    def home(self):
        self.sh('input keyevent KEYCODE_HOME')

    def thermal(self):
        return parse_thermal(self.sh(THERMAL, check=False, timeout=60))


def build_programs(cache):
    cache.mkdir(parents=True, exist_ok=True)
    cc = shutil.which('musl-gcc') or shutil.which('gcc')
    if not cc:
        raise SystemExit('needs musl-gcc or gcc to build schedlat and memhog')
    out = {}
    for name in PROGRAMS:
        src, dst = HERE / f'{name}.c', cache / name
        if not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime:
            subprocess.run([cc, '-O2', '-static', '-march=x86-64', '-mtune=generic', '-pthread', '-o', str(dst),
                            str(src)], check=True)
        out[name] = dst
    return out


# ---- tests -----------------------------------------------------------------------------------------------

class Bench:
    def __init__(self, dev, args, writer):
        self.dev, self.args, self.writer = dev, args, writer
        self.hogs = args.hogs or 2 * dev.ncpu()
        self.apps = []

    def row(self, run, cond, test, item, metric, value):
        self.writer.writerow([datetime.now().isoformat(timespec='seconds'), self.args.label, run, cond, test,
                              item, metric, value])
        self.args.out_file.flush()

    def thermal_rows(self, run, cond, test, before, after):
        """The CPU's temperature at the start and end of a test, and its throttle events during it."""
        if 'temp_c' in before:
            self.row(run, cond, 'thermal', test, 'temp_start_c', before['temp_c'])
        if 'temp_c' in after:
            self.row(run, cond, 'thermal', test, 'temp_end_c', after['temp_c'])
        if 'throttle' in before and 'throttle' in after:
            self.row(run, cond, 'thermal', test, 'throttle_events', after['throttle'] - before['throttle'])

    def loaded(self, fn):
        """fn() idle, then fn() while the hogs spin; yields ('idle'|'load', result)."""
        yield 'idle', fn()
        pid = self.dev.start_hogs(self.hogs)
        try:
            time.sleep(2)
            yield 'load', fn()
        finally:
            self.dev.stop(pid)
            time.sleep(2)

    def sched(self, run, cond):
        for hogs in (0, self.hogs):
            out = self.dev.sh(f'{REMOTE}/schedlat -d {self.args.sched_seconds} -H {hogs}')
            for k, v in parse_kv(out, 'schedlat').items():
                if k in ('p50', 'p90', 'p99', 'p999', 'max'):
                    self.row(run, cond, 'sched', 'idle' if hogs == 0 else 'load', k + '_us', v)

    def start(self, run, cond):
        def starts():
            res = {}
            for pkg, comp in self.apps:
                times = []
                for _ in range(self.args.start_reps):
                    r = parse_am_start(self.dev.sh(f'am start -S -W -n {comp}'))
                    times.append(r.get('TotalTime', r.get('WaitTime')))
                    self.dev.home()
                    time.sleep(1)
                res[pkg] = statistics.median(times)
            return res
        for load, res in self.loaded(starts):
            for pkg, ms in res.items():
                self.row(run, cond, 'start', f'{pkg}:{load}', 'total_ms', ms)

    def jank(self, run, cond):
        size = re.search(r'(\d+)x(\d+)', self.dev.sh('wm size').splitlines()[-1])
        w, h = int(size.group(1)), int(size.group(2))
        pkg = 'com.android.settings'

        def scroll():
            # Full screen (windowing mode 1): on the desktop Settings opens as a window wherever it was last,
            # and swipes at the middle of the screen could miss it. The swipes go inside its list.
            self.dev.sh(f'am start -S -W --windowingMode 1 -n {pkg}/.Settings')
            time.sleep(2)
            xml = self.dev.sh(f'uiautomator dump {REMOTE}/ui.xml >/dev/null 2>&1; cat {REMOTE}/ui.xml', check=False)
            box = parse_scrollable(xml) or (0, 0, w, h)
            x, top, height = (box[0] + box[2]) // 2, box[1], box[3] - box[1]
            self.dev.sh(f'dumpsys gfxinfo {pkg} reset')
            for i in range(self.args.swipes):
                y1, y2 = (top + int(height * .8), top + int(height * .25))
                if i % 2:
                    y1, y2 = y2, y1
                self.dev.sh(f'input swipe {x} {y1} {x} {y2} 180')
                time.sleep(.4)
            res = parse_gfxinfo(self.dev.sh(f'dumpsys gfxinfo {pkg}'))
            res['list_h_px'] = height
            self.dev.home()
            return res
        for load, res in self.loaded(scroll):
            for k, v in res.items():
                self.row(run, cond, 'jank', load, k, v)

    def mem(self, run, cond):
        meminfo = self.dev.sh('cat /proc/meminfo')
        total_mb = int(re.search(r'MemTotal:\s+(\d+)', meminfo).group(1)) // 1024
        self.dev.sh('logcat -b events -c', root=self.root, check=False)
        for pkg, comp in self.apps:
            self.dev.sh(f'am start -W -n {comp}')
            time.sleep(3)
            self.dev.home()
            time.sleep(1)
        out = self.dev.sh(f'{REMOTE}/memhog {int(total_mb * self.args.mem_fraction)} 10', check=False, timeout=600)
        took = parse_kv(out, 'memhog').get('mb', 0) if 'memhog mb=' in out else 0
        time.sleep(3)
        alive = [p for p, _ in self.apps if self.dev.sh(f'pidof {p}', check=False).strip()]
        self.row(run, cond, 'mem', 'memhog', 'mb', took)
        self.row(run, cond, 'mem', 'apps', 'alive', len(alive))
        self.row(run, cond, 'mem', 'apps', 'opened', len(self.apps))
        self.row(run, cond, 'mem', 'lmkd', 'kills', killinfo_count(self.dev.sh('logcat -b events -d', check=False)))
        states, times = {'HOT': 0, 'WARM': 0, 'COLD': 0}, []
        for pkg, comp in self.apps:
            r = parse_am_start(self.dev.sh(f'am start -W -n {comp}'))
            states[r['LaunchState']] = states.get(r['LaunchState'], 0) + 1
            times.append(r.get('TotalTime', 0))
            self.dev.home()
            time.sleep(1)
        for state, n in states.items():
            self.row(run, cond, 'mem', 'relaunch', state.lower(), n)
        self.row(run, cond, 'mem', 'relaunch', 'median_ms', statistics.median(times))
        swaps = self.dev.sh('cat /proc/swaps', check=False)
        m = re.search(r'zram0\s+\w+\s+\d+\s+(\d+)', swaps)
        self.row(run, cond, 'mem', 'zram', 'used_mb', int(m.group(1)) // 1024 if m else 0)
        for pkg, _ in self.apps:
            self.dev.sh(f'am force-stop {pkg}', check=False)


def info(dev):
    keys = {
        'kernel': 'uname -r',
        'build': 'getprop ro.lineage.display.version; getprop ro.build.version.incremental',
        'cpu': "grep -m1 'model name' /proc/cpuinfo",
        'cpus': 'nproc',
        'mem': 'grep MemTotal /proc/meminfo',
        'swap': 'cat /proc/swaps',
        'sched_bore': 'cat /proc/sys/kernel/sched_bore 2>/dev/null || echo absent',
        'governor': 'cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null',
        'boot_ms': 'logcat -b events -d -s boot_progress_enable_screen | tail -1',
    }
    return {k: ' | '.join(dev.sh(c, check=False).split('\n')).strip(' |') for k, c in keys.items()}


def run(args):
    dev = Device(args.serial)
    conditions = args.conditions.split(',')
    for c in conditions:
        if c not in CONDITIONS:
            raise SystemExit(f'unknown condition {c}: {", ".join(CONDITIONS)}')
    tests = args.tests.split(',')
    root = dev.has_root()
    if any(CONDITIONS[c] for c in conditions) and not root:
        raise SystemExit('switching conditions needs root: Settings > System > Root access, then allow adb shell')
    for name, path in build_programs(Path(args.cache)).items():
        dev.push(path, f'{REMOTE}/{name}')
    apps = parse_launcher_apps(dev.sh(
        'cmd package query-activities --brief -a android.intent.action.MAIN -c android.intent.category.LAUNCHER'))
    new = not args.out.exists()
    with open(args.out, 'a', newline='') as f:
        args.out_file = f
        writer = csv.writer(f)
        if new:
            writer.writerow(FIELDS)
        bench = Bench(dev, args, writer)
        bench.root = root
        bench.apps = choose_apps(apps, args.apps_count, args.apps.split(',') if args.apps else None)
        about = info(dev)
        for k, v in about.items():
            print(f'{k:11} {v}')
        print('apps       ', ', '.join(p for p, _ in bench.apps))
        m = re.search(r'boot_progress_enable_screen: (\d+)', about['boot_ms'])
        if m:
            bench.row(0, 'asis', 'boot', 'screen_on', 'ms', int(m.group(1)))
        for r in range(1, args.runs + 1):
            for cond in rotate(conditions, r - 1):
                if CONDITIONS[cond]:
                    dev.sh(CONDITIONS[cond], root=True)
                for t in tests:
                    print(f'{datetime.now():%H:%M:%S} run {r}/{args.runs} {cond} {t}', flush=True)
                    before = dev.thermal()
                    try:
                        getattr(bench, t)(r, cond)
                    except (RuntimeError, ValueError, subprocess.TimeoutExpired) as e:
                        print(f'  {t} failed: {e}', file=sys.stderr)
                        bench.row(r, cond, t, 'error', 'count', 1)
                    bench.thermal_rows(r, cond, t, before, dev.thermal())
        if 'asis' not in conditions and root:
            # Back to how the system booted (DEFAULTS), for each switch the run used.
            for prefix in {switch_name(c) for c in conditions}:
                if prefix in DEFAULTS:
                    dev.sh(CONDITIONS[DEFAULTS[prefix]], root=True, check=False)
    print(f'rows in {args.out}')


# ---- summary ---------------------------------------------------------------------------------------------

def summarize(rows):
    """{(test, item, metric): {group: [values]}}, group = 'label/condition', in first-seen order."""
    out = {}
    for r in rows:
        if r['item'] == 'error':
            continue
        key = (r['test'], r['item'], r['metric'])
        out.setdefault(key, {}).setdefault(f"{r['label']}/{r['condition']}", []).append(float(r['value']))
    return out


def fmt(values):
    med = statistics.median(values)
    spread = f' ±{(max(values) - min(values)) / 2:.0f}' if len(values) > 1 else ''
    return f'{med:.1f}{spread} (n={len(values)})' if med < 100 else f'{med:.0f}{spread} (n={len(values)})'


def summary_table(groups_by_key):
    groups = []
    for per in groups_by_key.values():
        for g in per:
            if g not in groups:
                groups.append(g)
    lines = ['| test | item | metric | ' + ' | '.join(groups) + (' | change |' if len(groups) == 2 else ' |'),
             '|' + '---|' * (3 + len(groups) + (len(groups) == 2))]
    for (test, item, metric), per in sorted(groups_by_key.items()):
        cells = [fmt(per[g]) if g in per else '' for g in groups]
        change = ''
        if len(groups) == 2 and all(g in per for g in groups):
            a, b = (statistics.median(per[g]) for g in groups)
            change = f'{(b - a) / a * 100:+.0f}%' if a else ''
        lines.append(f'| {test} | {item} | {metric} | ' + ' | '.join(cells) + (f' | {change} |' if len(groups) == 2 else ' |'))
    return '\n'.join(lines)


def summary(args):
    rows = []
    for path in args.csv:
        with open(path, newline='') as f:
            rows += list(csv.DictReader(f))
    print(summary_table(summarize(rows)))
    errors = sum(1 for r in rows if r['item'] == 'error')
    if errors:
        print(f'\n{errors} failed test runs (rows with item=error) are left out.')
    print('\nmedian ±half the range (n runs); change: second column against the first. '
          'Lower is better except alive, hot, warm and frames.')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('check', help='adb connection, root, kernel and what the tests would use')
    c.add_argument('-s', '--serial')
    r = sub.add_parser('run', help='run the tests and append to the CSV')
    r.add_argument('-s', '--serial', help='adb serial, or IP:PORT for adb over network')
    r.add_argument('--label', required=True, help='the system that booted: cachy, upstream, ...')
    r.add_argument('--conditions', default='asis', help='comma list of: ' + ', '.join(CONDITIONS))
    r.add_argument('--tests', default=','.join(TESTS))
    r.add_argument('--runs', type=int, default=5)
    r.add_argument('--out', type=Path, default=Path('results.csv'))
    r.add_argument('--apps', help='comma list of packages (default: up to --apps-count launcher apps)')
    r.add_argument('--apps-count', type=int, default=6)
    r.add_argument('--start-reps', type=int, default=3)
    r.add_argument('--swipes', type=int, default=16)
    r.add_argument('--sched-seconds', type=int, default=20)
    r.add_argument('--hogs', type=int, default=0, help='spinning threads for "load" (default 2 per CPU)')
    r.add_argument('--mem-fraction', type=float, default=0.6, help='share of the RAM memhog takes')
    r.add_argument('--cache', default=os.path.join(os.environ.get('XDG_CACHE_HOME', Path.home() / '.cache'),
                                                   'pc_bench'))
    s = sub.add_parser('summary', help='median per test, system and condition, as a Markdown table')
    s.add_argument('csv', nargs='+')
    args = ap.parse_args()
    if args.cmd == 'run':
        run(args)
    elif args.cmd == 'summary':
        summary(args)
    else:
        dev = Device(args.serial)
        for k, v in info(dev).items():
            print(f'{k:11} {v}')
        print(f'{"root":11} {"yes" if dev.has_root() else "no (Settings > System > Root access)"}')


if __name__ == '__main__':
    main()
