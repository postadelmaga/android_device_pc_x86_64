/* memhog: takes MB of memory, as a big app or game would, holds it, then lets it go.
 *
 *   memhog MB [HOLD_SECONDS]
 *
 * Each page is half random bytes and half zeros, so zram compresses it about as well as app memory (a
 * page of zeros would cost zram nothing and say nothing). Run from adb shell it is not an app, so lmkd
 * makes room by killing cached apps: how many survive, with and without zram, is what the memory test
 * of pc_bench.py counts. One line out: memhog mb=N held=S
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define CHUNK (16u << 20)
#define PAGE 4096u

int main(int argc, char **argv)
{
	if (argc < 2 || atoi(argv[1]) <= 0) {
		fprintf(stderr, "usage: %s MB [HOLD_SECONDS]\n", argv[0]);
		return 2;
	}
	size_t mb = (size_t)atoi(argv[1]);
	int hold = argc > 2 ? atoi(argv[2]) : 10;
	size_t chunks = mb * (1u << 20) / CHUNK, got = 0;
	uint64_t x = 88172645463325252ULL;
	for (size_t c = 0; c < chunks; c++) {
		unsigned char *p = malloc(CHUNK);
		if (!p)
			break;
		for (size_t off = 0; off < CHUNK; off += PAGE) {
			memset(p + off + PAGE / 2, 0, PAGE / 2);
			for (size_t i = 0; i < PAGE / 2; i += 8) {
				x ^= x << 13, x ^= x >> 7, x ^= x << 17;
				memcpy(p + off + i, &x, 8);
			}
		}
		got++;
	}
	printf("memhog mb=%zu held=%d\n", got * (CHUNK >> 20), hold);
	fflush(stdout);
	sleep((unsigned)hold);
	return 0;
}
