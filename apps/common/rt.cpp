#include "rt.hpp"

#include <pthread.h>
#include <sched.h>
#include <sys/utsname.h>
#include <unistd.h>

#include <cerrno>
#include <csignal>
#include <cstring>
#include <ctime>

#ifdef __QNX__
#include <sys/neutrino.h>
#include <sys/siginfo.h>
#endif

namespace tqnx {

namespace {
bool set_prio(pthread_t th, int prio, int policy, std::string *err) {
  sched_param sp{};
  sp.sched_priority = prio;
  int rc = pthread_setschedparam(th, policy, &sp);
  if (rc != 0) {
    if (err) *err = std::string("pthread_setschedparam(") + std::to_string(prio) + "): " + strerror(rc);
    return false;
  }
  return true;
}
}  // namespace

bool set_thread_priority(std::thread &t, int prio, int policy, std::string *err) {
  return set_prio(t.native_handle(), prio, policy, err);
}

bool set_self_priority(int prio, int policy, std::string *err) {
  return set_prio(pthread_self(), prio, policy, err);
}

int self_priority() {
  int policy = 0;
  sched_param sp{};
  pthread_getschedparam(pthread_self(), &policy, &sp);
  return sp.sched_priority;
}

int cpu_count() {
  long n = sysconf(_SC_NPROCESSORS_ONLN);
  return n > 0 ? static_cast<int>(n) : 1;
}

std::string system_info() {
  utsname u{};
  if (uname(&u) != 0) return "unknown";
  return std::string(u.sysname) + " " + u.release + " " + u.machine;
}

int64_t mono_ns() {
  timespec ts{};
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return static_cast<int64_t>(ts.tv_sec) * 1000000000LL + ts.tv_nsec;
}

#ifdef __QNX__

namespace {
constexpr int kTickPulseCode = _PULSE_CODE_MINAVAIL;
}

bool PeriodicTimer::start(int64_t period_ns, int prio, std::string *err) {
  period_ = period_ns;
  chid_ = ChannelCreate(0);
  if (chid_ == -1) {
    if (err) *err = std::string("ChannelCreate: ") + strerror(errno);
    return false;
  }
  coid_ = ConnectAttach(0, 0, chid_, _NTO_SIDE_CHANNEL, 0);
  if (coid_ == -1) {
    if (err) *err = std::string("ConnectAttach: ") + strerror(errno);
    return false;
  }
  struct sigevent ev;
  SIGEV_PULSE_INIT(&ev, coid_, prio, kTickPulseCode, 0);
  if (timer_create(CLOCK_MONOTONIC, &ev, &timer_) == -1) {
    if (err) *err = std::string("timer_create: ") + strerror(errno);
    return false;
  }
  have_timer_ = true;
  struct itimerspec its{};
  its.it_value.tv_sec = period_ns / 1000000000LL;
  its.it_value.tv_nsec = period_ns % 1000000000LL;
  its.it_interval = its.it_value;
  if (timer_settime(timer_, 0, &its, nullptr) == -1) {
    if (err) *err = std::string("timer_settime: ") + strerror(errno);
    return false;
  }
  return true;
}

int64_t PeriodicTimer::wait() {
  struct _pulse pulse;
  for (;;) {
    if (MsgReceivePulse(chid_, &pulse, sizeof pulse, nullptr) == -1) {
      if (errno == EINTR) continue;
      return mono_ns();
    }
    if (pulse.code == kTickPulseCode) return mono_ns();
  }
}

PeriodicTimer::~PeriodicTimer() {
  if (have_timer_) timer_delete(timer_);
  if (coid_ != -1) ConnectDetach(coid_);
  if (chid_ != -1) ChannelDestroy(chid_);
}

const char *PeriodicTimer::mechanism() const { return "QNX timer -> pulse -> MsgReceivePulse"; }

#else  // !__QNX__

bool PeriodicTimer::start(int64_t period_ns, int /*prio*/, std::string * /*err*/) {
  period_ = period_ns;
  next_ = mono_ns() + period_ns;
  return true;
}

int64_t PeriodicTimer::wait() {
  timespec ts{};
  ts.tv_sec = next_ / 1000000000LL;
  ts.tv_nsec = next_ % 1000000000LL;
  while (clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &ts, nullptr) == EINTR) {
  }
  next_ += period_;
  return mono_ns();
}

PeriodicTimer::~PeriodicTimer() = default;

const char *PeriodicTimer::mechanism() const { return "clock_nanosleep(TIMER_ABSTIME)"; }

#endif

}  // namespace tqnx
