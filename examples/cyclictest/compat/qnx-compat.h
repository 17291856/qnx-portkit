/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * qnx-compat.h - porting layer that lets rt-tests/cyclictest build for QNX SDP 8.0.
 * Force-included on the command line (-include qnx-compat.h); upstream sources are
 * only touched where a header shim is not enough (see patches/).
 */
#ifndef QNX_COMPAT_H
#define QNX_COMPAT_H

#ifdef __QNXNTO__

#include <stdint.h>
#include <string.h>
#include <sched.h>
#include <pthread.h>
#include <sys/neutrino.h>
#include <sys/syspage.h>

/* Linux-only scheduling policies. QNX uses other values for 4..6, so pick unused numbers.
 * cyclictest only passes SCHED_FIFO / SCHED_RR / SCHED_OTHER to the kernel. */
#ifndef SCHED_BATCH
#define SCHED_BATCH     100
#endif
#ifndef SCHED_IDLE
#define SCHED_IDLE      101
#endif
#ifndef SCHED_DEADLINE
#define SCHED_DEADLINE  102
#endif

/* QNX has no RLIMIT_RTPRIO (real-time priority is governed by process abilities).
 * The patched cyclictest never calls get/setrlimit with it on QNX; this only lets the
 * remaining Linux-shaped code compile. */
#ifndef RLIMIT_RTPRIO
#define RLIMIT_RTPRIO   0x7fff
#endif

/* ---- CPU sets (userland <sched.h> has none; the kernel-only one lives under devs/) ---- */
#define QNX_MAXCPU 64
typedef struct { uint64_t bits[(QNX_MAXCPU + 63) / 64]; } cpu_set_t;

#define CPU_ZERO(p)      memset((p), 0, sizeof(cpu_set_t))
#define CPU_SET(n, p)    ((p)->bits[(n) / 64] |= (UINT64_C(1) << ((n) % 64)))
#define CPU_CLR(n, p)    ((p)->bits[(n) / 64] &= ~(UINT64_C(1) << ((n) % 64)))
#define CPU_ISSET(n, p)  (!!((p)->bits[(n) / 64] & (UINT64_C(1) << ((n) % 64))))
static inline int CPU_COUNT(const cpu_set_t *p)
{
	int i, n = 0;
	for (i = 0; i < QNX_MAXCPU; i++)
		n += CPU_ISSET(i, p);
	return n;
}

/* QNX binds a thread with the run mask (ThreadCtl). Mask bit n == CPU n. */
static inline int qnx_set_runmask(const cpu_set_t *set)
{
	unsigned mask = (unsigned)(set->bits[0] & 0xffffffffu);   /* _NTO_TCTL_RUNMASK: 32 CPUs */
	if (mask == 0)
		return EINVAL;
	return ThreadCtl(_NTO_TCTL_RUNMASK, (void *)(uintptr_t)mask) == -1 ? errno : 0;
}

/* pthread_setaffinity_np(): cyclictest only calls it from the thread being pinned (pthread_self()). */
static inline int pthread_setaffinity_np(pthread_t t, size_t sz, const cpu_set_t *set)
{
	(void)sz;
	return pthread_equal(t, pthread_self()) ? qnx_set_runmask(set) : ENOSYS;
}

/* sched_[gs]etaffinity(): report/accept the online CPUs; setting applies to the calling thread. */
static inline int sched_getaffinity(pid_t pid, size_t sz, cpu_set_t *set)
{
	int i, n = _syspage_ptr->num_cpu;
	(void)pid; (void)sz;
	CPU_ZERO(set);
	for (i = 0; i < n && i < QNX_MAXCPU; i++)
		CPU_SET(i, set);
	return 0;
}
static inline int sched_setaffinity(pid_t pid, size_t sz, const cpu_set_t *set)
{
	(void)pid; (void)sz;
	errno = qnx_set_runmask(set);
	return errno ? -1 : 0;
}

/* sched_getcpu(): no direct call; the run mask is what matters for latency tests. */
static inline int sched_getcpu(void) { return 0; }

#endif /* __QNXNTO__ */
#endif /* QNX_COMPAT_H */
