// Real-time helpers: thread priorities and a periodic timer.
//
// On QNX the periodic timer is the native idiom: a POSIX timer that delivers
// a *pulse* to a channel the thread blocks on (MsgReceivePulse). The pulse
// carries its own priority, so the waiting thread is scheduled at that
// priority as soon as the timer fires. Elsewhere (Linux host baseline) it
// falls back to clock_nanosleep(TIMER_ABSTIME).
#pragma once

#include <time.h>

#include <cstdint>
#include <string>
#include <thread>

namespace tqnx {

// Set the scheduling policy/priority of a thread (SCHED_FIFO or SCHED_RR).
// Returns false (and leaves the thread alone) if not permitted.
bool set_thread_priority(std::thread &t, int prio, int policy, std::string *err = nullptr);
bool set_self_priority(int prio, int policy, std::string *err = nullptr);
int self_priority();

int cpu_count();
std::string system_info();  // "QNX 8.0.0 x86_64" or "Linux 6.x x86_64"

// Monotonic clock in nanoseconds.
int64_t mono_ns();

class PeriodicTimer {
 public:
  PeriodicTimer() = default;
  ~PeriodicTimer();
  PeriodicTimer(const PeriodicTimer &) = delete;
  PeriodicTimer &operator=(const PeriodicTimer &) = delete;

  // Call from the thread that will wait. prio is the pulse priority (QNX).
  bool start(int64_t period_ns, int prio, std::string *err);
  // Blocks until the next period boundary; returns the wake-up time (mono_ns).
  int64_t wait();
  int64_t period_ns() const { return period_; }
  const char *mechanism() const;

 private:
  int64_t period_ = 0;
  int64_t next_ = 0;
#ifdef __QNX__
  int chid_ = -1;
  int coid_ = -1;
  bool have_timer_ = false;
  timer_t timer_{};
#endif
};

}  // namespace tqnx
