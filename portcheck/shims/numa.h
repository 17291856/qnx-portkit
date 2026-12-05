/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Minimal libnuma shim for QNX. QNX SDP 8.0 has no libnuma and no NUMA nodes exposed to
 * userland, so numa_available() reports -1 and the node functions degrade to plain
 * malloc()/run-mask behaviour. Only the symbols rt-tests/cyclictest uses are provided.
 */
#ifndef QNX_NUMA_SHIM_H
#define QNX_NUMA_SHIM_H

#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <ctype.h>
#include <errno.h>
#include <sched.h>
#include <sys/neutrino.h>
#include <sys/syspage.h>
#include "qnx-compat.h"

struct bitmask {
	unsigned long size;      /* number of bits */
	unsigned long *maskp;
};

static inline int numa_available(void) { return -1; }
static inline int numa_num_configured_cpus(void) { return _syspage_ptr->num_cpu; }
static inline int numa_node_of_cpu(int cpu) { (void)cpu; return 0; }
static inline int numa_run_on_node(int node) { (void)node; return 0; }
static inline void *numa_alloc_onnode(size_t size, int node) { (void)node; return malloc(size); }
static inline void numa_free(void *p, size_t size) { (void)size; free(p); }

static inline struct bitmask *numa_bitmask_alloc(unsigned int n)
{
	struct bitmask *b = calloc(1, sizeof(*b));
	if (!b)
		return NULL;
	b->size = n;
	b->maskp = calloc((n + 63) / 64, sizeof(unsigned long));
	if (!b->maskp) { free(b); return NULL; }
	return b;
}
static inline struct bitmask *numa_allocate_cpumask(void) { return numa_bitmask_alloc(QNX_MAXCPU); }
static inline void numa_bitmask_free(struct bitmask *b)
{
	if (b) { free(b->maskp); free(b); }
}
static inline unsigned int numa_bitmask_isbitset(const struct bitmask *b, unsigned int i)
{
	return i < b->size ? !!(b->maskp[i / 64] & (1UL << (i % 64))) : 0;
}
static inline struct bitmask *numa_bitmask_setbit(struct bitmask *b, unsigned int i)
{
	if (i < b->size) b->maskp[i / 64] |= (1UL << (i % 64));
	return b;
}
static inline struct bitmask *numa_bitmask_clearbit(struct bitmask *b, unsigned int i)
{
	if (i < b->size) b->maskp[i / 64] &= ~(1UL << (i % 64));
	return b;
}
static inline unsigned int numa_bitmask_weight(const struct bitmask *b)
{
	unsigned int i, n = 0;
	for (i = 0; i < b->size; i++) n += numa_bitmask_isbitset(b, i);
	return n;
}

static inline int numa_sched_getaffinity(pid_t pid, struct bitmask *b)
{
	cpu_set_t set; int i;
	sched_getaffinity(pid, sizeof(set), &set);
	for (i = 0; i < QNX_MAXCPU; i++)
		if (CPU_ISSET(i, &set)) numa_bitmask_setbit(b, i);
	return 0;
}
static inline int numa_sched_setaffinity(pid_t pid, struct bitmask *b)
{
	cpu_set_t set; unsigned int i;
	CPU_ZERO(&set);
	for (i = 0; i < b->size && i < QNX_MAXCPU; i++)
		if (numa_bitmask_isbitset(b, i)) CPU_SET(i, &set);
	return sched_setaffinity(pid, sizeof(set), &set);
}

/* Parses "0,2-3", "all", and a leading '!' (invert) or '+' (relative; treated as plain). */
static inline struct bitmask *numa_parse_cpustring_all(const char *s)
{
	struct bitmask *b = numa_allocate_cpumask();
	int invert = 0, ncpu = _syspage_ptr->num_cpu;
	unsigned int i;
	if (!b) return NULL;
	if (!strcmp(s, "all")) {
		for (i = 0; i < (unsigned)ncpu; i++) numa_bitmask_setbit(b, i);
		return b;
	}
	if (*s == '!') { invert = 1; s++; }
	else if (*s == '+') s++;
	while (*s) {
		char *end;
		long a = strtol(s, &end, 10), z;
		if (end == s) { numa_bitmask_free(b); return NULL; }
		z = a;
		if (*end == '-') { s = end + 1; z = strtol(s, &end, 10); }
		for (; a <= z; a++) numa_bitmask_setbit(b, (unsigned)a);
		s = end;
		if (*s == ',') s++;
		else if (*s) { numa_bitmask_free(b); return NULL; }
	}
	if (invert) {
		for (i = 0; i < b->size; i++) {
			if (i >= (unsigned)ncpu) numa_bitmask_clearbit(b, i);
			else if (numa_bitmask_isbitset(b, i)) numa_bitmask_clearbit(b, i);
			else numa_bitmask_setbit(b, i);
		}
	}
	return b;
}

#endif
