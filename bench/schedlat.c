/* schedlat: how late a short periodic task wakes up while other threads keep every CPU busy.
 *
 *   schedlat [-d SECONDS] [-p PERIOD_US] [-w WORK_US] [-H HOGS]
 *   schedlat -k -H HOGS [-d SECONDS]      only the hogs, for other tests to run under load
 *
 * The task sleeps until the next period (absolute CLOCK_MONOTONIC), notes how late it woke, then works
 * WORK_US: a short burst, as an app's UI thread does per frame. HOGS threads spin all along, as a
 * compile or a game's worker threads do. BORE ranks tasks by how long they ran since they last slept,
 * so the burst should wake sooner; with kernel.sched_bore=0 it is plain EEVDF.
 * One line out: schedlat samples=N p50=US p90=US p99=US p999=US max=US hogs=H work_us=W period_us=P
 * Static, no AVX: it runs on every x86_64 CPU Android for PCs runs on.
 */
#define _GNU_SOURCE
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

static volatile int stop;

static int64_t now_ns(void)
{
	struct timespec t;
	clock_gettime(CLOCK_MONOTONIC, &t);
	return (int64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}

static void *hog(void *arg)
{
	volatile uint64_t x = (uintptr_t)arg;
	while (!stop)
		x = x * 6364136223846793005ULL + 1;
	return NULL;
}

static void spin_ns(int64_t ns)
{
	int64_t end = now_ns() + ns;
	while (now_ns() < end)
		;
}

static int cmp(const void *a, const void *b)
{
	int64_t x = *(const int64_t *)a, y = *(const int64_t *)b;
	return (x > y) - (x < y);
}

static double pct(const int64_t *v, size_t n, double p)
{
	size_t i = (size_t)(p * (double)(n - 1) + 0.5);
	return v[i] / 1000.0;
}

int main(int argc, char **argv)
{
	int seconds = 20, period_us = 1000, work_us = 200, hogs = 0, hogs_only = 0, opt;
	while ((opt = getopt(argc, argv, "d:p:w:H:k")) != -1) {
		switch (opt) {
		case 'd': seconds = atoi(optarg); break;
		case 'p': period_us = atoi(optarg); break;
		case 'w': work_us = atoi(optarg); break;
		case 'H': hogs = atoi(optarg); break;
		case 'k': hogs_only = 1; break;
		default:
			fprintf(stderr, "usage: %s [-d s] [-p us] [-w us] [-H hogs] [-k]\n", argv[0]);
			return 2;
		}
	}
	if (seconds <= 0 || period_us <= 0 || work_us < 0 || work_us >= period_us || hogs < 0) {
		fprintf(stderr, "schedlat: bad arguments\n");
		return 2;
	}
	pthread_t *threads = calloc((size_t)hogs + 1, sizeof *threads);
	for (int i = 0; i < hogs; i++)
		pthread_create(&threads[i], NULL, hog, (void *)(uintptr_t)(i + 1));
	if (hogs_only) {
		sleep((unsigned)seconds);
		stop = 1;
		for (int i = 0; i < hogs; i++)
			pthread_join(threads[i], NULL);
		return 0;
	}

	size_t max = (size_t)seconds * 1000000 / (size_t)period_us + 1, n = 0;
	int64_t *lat = malloc(max * sizeof *lat);
	if (!lat)
		return 1;
	int64_t period = (int64_t)period_us * 1000, next = now_ns() + period, end = next + (int64_t)seconds * 1000000000;
	while (next < end && n < max) {
		struct timespec t = { .tv_sec = next / 1000000000, .tv_nsec = next % 1000000000 };
		clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &t, NULL);
		int64_t woke = now_ns();
		lat[n++] = woke - next;
		spin_ns((int64_t)work_us * 1000);
		next += period;
		if (next < now_ns())  /* missed periods: start again from now, as a frame loop would */
			next = now_ns() + period;
	}
	stop = 1;
	for (int i = 0; i < hogs; i++)
		pthread_join(threads[i], NULL);
	qsort(lat, n, sizeof *lat, cmp);
	printf("schedlat samples=%zu p50=%.1f p90=%.1f p99=%.1f p999=%.1f max=%.1f hogs=%d work_us=%d period_us=%d\n",
	       n, pct(lat, n, .5), pct(lat, n, .9), pct(lat, n, .99), pct(lat, n, .999), lat[n - 1] / 1000.0,
	       hogs, work_us, period_us);
	return 0;
}
