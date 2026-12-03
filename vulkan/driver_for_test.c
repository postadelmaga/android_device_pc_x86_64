/* Host test entry for the kernel driver (and PCI id) -> Vulkan driver table of vulkan_pc.c. */
#include <stdio.h>
#include <stdlib.h>
#include "driver_map.h"

int main(int argc, char **argv)
{
	uint16_t device_id = argc == 3 ? (uint16_t)strtoul(argv[2], NULL, 0) : 0;
	const char *lib = argc >= 2 ? vulkan_driver_for(argv[1], device_id) : NULL;
	puts(lib ? lib : "");
	return 0;
}
