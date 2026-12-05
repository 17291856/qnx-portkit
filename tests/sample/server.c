#include <sys/epoll.h>
#include <sys/eventfd.h>
#include <linux/futex.h>
// epoll_wait in a comment must be ignored
int main(void){
  int ep = epoll_create1(0);
  int efd = eventfd(0, 0);
  FILE *f = fopen("/proc/self/status","r");
  int c = accept4(3, 0, 0, 0);
#ifdef __linux__
  prctl(15, "worker");
#endif
  return 0;
}

#include <sys/syscall.h>   /* does not exist on QNX */
#ifdef __UCLIBC__
static int sleepy(void){ return syscall(__NR_clock_nanosleep, 0, 0, 0, 0); } /* compiled out on QNX */
#endif
#if defined(__linux__) && !defined(__QNXNTO__)
static int never(void){ return eventfd(0,0); }                                /* compiled out on QNX */
#endif
