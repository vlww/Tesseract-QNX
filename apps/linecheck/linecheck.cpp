// linecheck: OCR print inspection for a pharmaceutical packaging line,
// running on QNX 8.0 with Tesseract.
//
// Cartons pass under a camera. Tesseract reads the lot code, expiry date and
// serial number printed on each label, and an inspection rule decides PASS or
// REJECT. A reject gate further down the line must act on every carton at the
// exact moment it arrives, whether or not OCR has finished: no verdict in time
// means the carton is rejected (fail safe).
//
// Threads and priorities (higher number = more urgent, QNX range 1..255):
//   gate     60  1 kHz control loop, woken by a QNX timer pulse
//   camera   50  a new carton every --period-ms
//   web      40  dashboard (HTTP + Server-Sent Events)
//   stress   30  optional CPU load, "mid" level, below the gate
//   ocr      10  Tesseract workers, the heavy, non-critical work
// The demo shows that heavy OCR, and even CPU hogs above OCR priority, cannot
// disturb the gate loop, because QNX always runs the highest-priority ready
// thread. A "priority bug" button raises the CPU hogs above the gate for three
// seconds to show what happens when that design rule is broken.

#include <pthread.h>
#include <sched.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <fstream>
#include <map>
#include <memory>
#include <mutex>
#include <regex>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#include "../common/http_server.hpp"
#include "../common/ocr_engine.hpp"
#include "../common/rt.hpp"

using namespace tqnx;

namespace {

// ---------------------------------------------------------------- options --
struct Options {
  std::string labels_dir = "demo/labels";
  std::string web_dir = "demo/web";
  std::string tessdata = "share/tessdata";
  std::string lang = "eng";
  int port = 8080;
  int period_ms = 450;    // time between cartons
  int transit_ms = 1200;  // camera -> reject gate: the OCR deadline
  int tick_us = 1000;     // gate control loop period
  int workers = 1;        // OCR threads
  // The "below the gate" load runs at 15: under QNX's network stack (io-sock),
  // so the dashboard stays reachable. At 30 it starved io-sock and the
  // dashboard froze while the gate itself kept running.
  int prio_gate = 60, prio_camera = 50, prio_web = 40, prio_stress_mid = 15,
      prio_stress_high = 70, prio_ocr = 10;
  int bug_seconds = 3;    // duration of the "priority bug" stress
  int run_seconds = 0;    // 0 = run until Ctrl-C
  float roi[4] = {0.03f, 0.40f, 0.68f, 0.45f};  // where the variable data is printed
};

void usage() {
  printf(
      "usage: linecheck [options]   (run from the bundle directory)\n"
      "  --port N            dashboard port (default 8080)\n"
      "  --period-ms N       time between cartons (default 450)\n"
      "  --transit-ms N      camera-to-gate time = OCR deadline (default 1200)\n"
      "  --tick-us N         gate loop period (default 1000)\n"
      "  --workers N         OCR threads (default 1)\n"
      "  --run-seconds N     stop after N seconds and print a summary\n"
      "  --labels DIR --web DIR --tessdata DIR --lang L\n"
      "  --prio-gate N --prio-camera N --prio-web N --prio-load N --prio-ocr N\n");
}

bool parse_args(int argc, char **argv, Options &o) {
  for (int i = 1; i < argc; ++i) {
    std::string a = argv[i];
    auto need = [&](const char *name) -> const char * {
      if (i + 1 >= argc) {
        fprintf(stderr, "%s needs a value\n", name);
        exit(2);
      }
      return argv[++i];
    };
    if (a == "--port") o.port = atoi(need("--port"));
    else if (a == "--period-ms") o.period_ms = atoi(need("--period-ms"));
    else if (a == "--transit-ms") o.transit_ms = atoi(need("--transit-ms"));
    else if (a == "--tick-us") o.tick_us = atoi(need("--tick-us"));
    else if (a == "--workers") o.workers = std::max(1, atoi(need("--workers")));
    else if (a == "--run-seconds") o.run_seconds = atoi(need("--run-seconds"));
    else if (a == "--labels") o.labels_dir = need("--labels");
    else if (a == "--web") o.web_dir = need("--web");
    else if (a == "--tessdata") o.tessdata = need("--tessdata");
    else if (a == "--lang") o.lang = need("--lang");
    else if (a == "--prio-gate") o.prio_gate = atoi(need("--prio-gate"));
    else if (a == "--prio-camera") o.prio_camera = atoi(need("--prio-camera"));
    else if (a == "--prio-web") o.prio_web = atoi(need("--prio-web"));
    else if (a == "--prio-ocr") o.prio_ocr = atoi(need("--prio-ocr"));
    else if (a == "--prio-load") o.prio_stress_mid = atoi(need("--prio-load"));
    else if (a == "-h" || a == "--help") {
      usage();
      exit(0);
    } else {
      fprintf(stderr, "unknown option %s\n", a.c_str());
      usage();
      return false;
    }
  }
  return true;
}

bool read_file(const std::string &path, std::string &out) {
  std::ifstream f(path, std::ios::binary);
  if (!f) return false;
  std::ostringstream ss;
  ss << f.rdbuf();
  out = ss.str();
  return true;
}

// ----------------------------------------------------------------- labels --
struct Label {
  std::string file, defect, expected, png;
};

struct Batch {
  std::string product, lot, exp;
};

bool load_labels(const std::string &dir, std::vector<Label> &labels, Batch &batch,
                 std::string *err) {
  std::string manifest;
  if (!read_file(dir + "/manifest.json", manifest)) {
    *err = "cannot read " + dir + "/manifest.json";
    return false;
  }
  std::smatch m;
  std::regex batch_re(
      "\"batch\"\\s*:\\s*\\{\\s*\"product\"\\s*:\\s*\"([^\"]*)\"\\s*,\\s*\"lot\"\\s*:\\s*\"([^\"]*)\""
      "\\s*,\\s*\"exp\"\\s*:\\s*\"([^\"]*)\"");
  if (!std::regex_search(manifest, m, batch_re)) {
    *err = "manifest.json: no batch";
    return false;
  }
  batch = {m[1], m[2], m[3]};
  std::regex label_re(
      "\"file\"\\s*:\\s*\"([^\"]+)\"\\s*,\\s*\"defect\"\\s*:\\s*\"([^\"]+)\"\\s*,\\s*"
      "\"expected\"\\s*:\\s*\"([^\"]+)\"");
  for (auto it = std::sregex_iterator(manifest.begin(), manifest.end(), label_re);
       it != std::sregex_iterator(); ++it) {
    Label l{(*it)[1], (*it)[2], (*it)[3], {}};
    if (!read_file(dir + "/" + l.file, l.png)) {
      *err = "cannot read " + dir + "/" + l.file;
      return false;
    }
    labels.push_back(std::move(l));
  }
  if (labels.empty()) {
    *err = "manifest.json lists no labels";
    return false;
  }
  return true;
}

// ------------------------------------------------------------- inspection --
struct Fields {
  std::string lot, exp, sn;
};

// OCR confusions between letters and digits, for fields that are all digits.
char as_digit(char c) {
  switch (c) {
    case 'O': case 'Q': case 'D': case 'U': return '0';
    case 'I': case 'L': case '|': case '!': case 'T': case 'J': return '1';
    case 'Z': return '2';
    case 'S': return '5';
    case 'G': case 'b': return '6';
    case 'B': return '8';
    default: return c;
  }
}

Fields parse_fields(const std::string &text) {
  Fields f;
  std::istringstream in(text);
  std::string line;
  while (std::getline(in, line)) {
    std::string up;
    for (char c : line) up += static_cast<char>(toupper(static_cast<unsigned char>(c)));
    size_t i = up.find_first_not_of(" \t|:;.,'\"");
    if (i == std::string::npos) continue;
    // Key: the first token, 2-4 characters (LOT / EXP / SN).
    size_t j = i;
    while (j < up.size() && isalnum(static_cast<unsigned char>(up[j]))) ++j;
    std::string key = up.substr(i, j - i);
    std::string rest = up.substr(j);
    if (key.size() < 2 || key.size() > 4) continue;
    std::string val;
    if (key[0] == 'L' || key[0] == '1') {
      for (char c : rest)
        if (isalnum(static_cast<unsigned char>(c))) val += c;
      if (f.lot.empty()) f.lot = val;
    } else if (key[0] == 'E' || key[0] == 'F') {
      for (char c : rest) {
        char d = as_digit(c);
        if (isdigit(static_cast<unsigned char>(d))) val += d;
      }
      if (val.size() == 6 && f.exp.empty()) f.exp = val.substr(0, 4) + "-" + val.substr(4, 2);
    } else if (key[0] == 'S' || key[0] == '5') {
      for (char c : rest) {
        char d = as_digit(c);
        if (isdigit(static_cast<unsigned char>(d))) val += d;
      }
      if (val.size() == 7 && f.sn.empty()) f.sn = val.substr(0, 6) + "-" + val.substr(6, 1);
    }
  }
  return f;
}

bool luhn_ok(const std::string &sn) {  // "dddddd-c"
  if (sn.size() != 8) return false;
  int total = 0;
  for (int i = 5, k = 0; i >= 0; --i, ++k) {
    int d = sn[i] - '0';
    if (k % 2 == 0) {
      d *= 2;
      if (d > 9) d -= 9;
    }
    total += d;
  }
  return (10 - total % 10) % 10 == sn[7] - '0';
}

enum Verdict { kNone = 0, kPass = 1, kReject = 2 };

Verdict inspect(const Fields &f, const Batch &b, std::string &reason) {
  std::string missing;
  if (f.lot.empty()) missing += " LOT";
  if (f.exp.empty()) missing += " EXP";
  if (f.sn.empty()) missing += " SN";
  if (!missing.empty()) {
    reason = "print unreadable:" + missing;
    return kReject;
  }
  if (f.lot != b.lot) {
    reason = "lot " + f.lot + " does not match batch " + b.lot;
    return kReject;
  }
  if (f.exp != b.exp) {
    reason = "expiry " + f.exp + " does not match batch " + b.exp;
    return kReject;
  }
  if (!luhn_ok(f.sn)) {
    reason = "serial " + f.sn + ": check digit invalid";
    return kReject;
  }
  reason = "";
  return kPass;
}

// ------------------------------------------------------------ line model --
struct Part {
  int id = 0;
  int label = 0;
  int64_t t_arr = 0, t_gate = 0;  // ns, monotonic
  std::atomic<int> verdict{kNone};
  std::string reason;  // written before verdict is published
};
using PartPtr = std::shared_ptr<Part>;

struct Stats {
  // gate loop
  std::atomic<uint64_t> ticks{0};
  std::atomic<int64_t> late_max_ns{0};
  std::atomic<int64_t> late_win_max_ns{0};  // since the last stats event
  std::atomic<uint64_t> late_sum_ns{0};
  static constexpr int kBuckets = 12;  // <5,<10,<20,<50,<100,<200,<500,<1k,<2k,<5k,<10k,>=10k us
  std::atomic<uint64_t> hist[kBuckets];
  std::atomic<uint64_t> gate_misses{0};  // carton gated > 2 ticks late
  // cartons
  std::atomic<uint64_t> parts{0}, passed{0}, rejected{0}, noread{0}, correct{0}, escapes{0},
      false_rejects{0};
  // OCR latency
  std::mutex ocr_mu;
  std::deque<double> ocr_ms;  // recent
  double ocr_max = 0;

  Stats() { reset(); }
  void reset() {
    ticks = 0;
    late_max_ns = 0;
    late_win_max_ns = 0;
    late_sum_ns = 0;
    for (auto &h : hist) h = 0;
    gate_misses = 0;
    parts = passed = rejected = noread = correct = escapes = false_rejects = 0;
    std::lock_guard<std::mutex> lk(ocr_mu);
    ocr_ms.clear();
    ocr_max = 0;
  }
  static int bucket(int64_t ns) {
    static const int64_t edges_us[kBuckets - 1] = {5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000};
    int64_t us = ns / 1000;
    for (int i = 0; i < kBuckets - 1; ++i)
      if (us < edges_us[i]) return i;
    return kBuckets - 1;
  }
};

void atomic_max(std::atomic<int64_t> &a, int64_t v) {
  int64_t cur = a.load(std::memory_order_relaxed);
  while (v > cur && !a.compare_exchange_weak(cur, v, std::memory_order_relaxed)) {
  }
}

std::atomic<bool> g_running{true};
void on_signal(int) { g_running = false; }

class Line {
 public:
  Line(Options o, std::vector<Label> labels, Batch batch)
      : opt_(std::move(o)), labels_(std::move(labels)), batch_(std::move(batch)),
        period_ms_(opt_.period_ms), web_([this](const HttpRequest &q, HttpResponse &r) { handle(q, r); }) {}

  int run();

 private:
  void gate_loop();
  void camera_loop();
  void ocr_loop(int idx);
  void stress_loop(int idx);
  void stats_loop();
  void set_stress(int level);
  void handle(const HttpRequest &q, HttpResponse &r);
  std::string hello_json();
  std::string stats_json();
  void note(const std::string &msg);  // log to console and dashboard

  Options opt_;
  std::vector<Label> labels_;
  Batch batch_;
  std::atomic<int> period_ms_;
  Stats st_;
  HttpServer web_;
  std::atomic<const char *> timer_mech_{"?"};  // set by the gate thread
  std::atomic<bool> rt_ok_{true};
  int64_t t_start_ = mono_ns();

  std::mutex q_mu_;
  std::condition_variable q_cv_;
  std::deque<PartPtr> ocr_q_;  // waiting for OCR
  std::mutex gate_mu_;
  std::deque<PartPtr> gate_q_;  // on the conveyor, in arrival order

  // CPU stress
  std::atomic<int> stress_level_{0};  // 0 off, 1 mid (below gate), 2 bug (above gate)
  std::atomic<int64_t> stress_until_{0};
  std::mutex stress_mu_;
  std::condition_variable stress_cv_;
  std::vector<std::thread> stress_thr_;
};

void Line::note(const std::string &msg) {
  printf("[linecheck] %s\n", msg.c_str());
  fflush(stdout);
  web_.broadcast("{\"type\":\"note\",\"msg\":\"" + json_escape(msg) + "\"}");
}

// The gate: a 1 kHz control loop. Every tick it measures how late it woke up,
// then actuates the reject gate for every carton that has reached it.
void Line::gate_loop() {
  std::string err;
  if (!set_self_priority(opt_.prio_gate, SCHED_FIFO, &err)) {
    rt_ok_ = false;
    note("gate priority not applied (" + err + "); run as root for real-time priorities");
  }
  PeriodicTimer timer;
  if (!timer.start(int64_t(opt_.tick_us) * 1000, opt_.prio_gate, &err)) {
    note("gate timer: " + err);
    g_running = false;
    return;
  }
  timer_mech_ = timer.mechanism();
  const int64_t period = timer.period_ns();
  int64_t first = timer.wait();
  uint64_t k = 0;
  while (g_running) {
    const int64_t now = timer.wait();
    ++k;
    int64_t late = now - (first + int64_t(k) * period);
    if (late < 0) late = 0;
    if (late > 50 * period) {  // we were descheduled for a long time: resync
      first = now - int64_t(k) * period;
    }
    st_.ticks.fetch_add(1, std::memory_order_relaxed);
    st_.late_sum_ns.fetch_add(uint64_t(late), std::memory_order_relaxed);
    st_.hist[Stats::bucket(late)].fetch_add(1, std::memory_order_relaxed);
    atomic_max(st_.late_max_ns, late);
    atomic_max(st_.late_win_max_ns, late);

    // Actuate the gate for cartons that have arrived at it.
    for (;;) {
      PartPtr p;
      {
        std::lock_guard<std::mutex> lk(gate_mu_);
        if (gate_q_.empty() || gate_q_.front()->t_gate > now) break;
        p = gate_q_.front();
        gate_q_.pop_front();
      }
      const int v = p->verdict.load(std::memory_order_acquire);
      const int64_t gate_late_us = (now - p->t_gate) / 1000;
      // More than two periods late, the carton has already slid past the
      // reject arm: it goes through whatever the verdict was.
      const bool missed = gate_late_us > 2 * opt_.tick_us;
      if (missed) st_.gate_misses++;
      const bool pass = missed || (v == kPass);
      const Label &L = labels_[p->label];
      const bool expected_pass = (L.expected == "PASS");
      st_.parts++;
      if (pass) st_.passed++; else st_.rejected++;
      if (v == kNone) st_.noread++;
      if (pass == expected_pass) st_.correct++;
      else if (pass) st_.escapes++;
      else st_.false_rejects++;
      char buf[512];
      snprintf(buf, sizeof buf,
               "{\"type\":\"gate\",\"id\":%d,\"action\":\"%s\",\"why\":\"%s\",\"late_us\":%lld,"
               "\"expected\":\"%s\",\"correct\":%s}",
               p->id, missed ? "MISSED" : (pass ? "PASS" : "REJECT"),
               missed ? "gate fired late: carton went through unchecked"
                      : (v == kNone ? "no verdict in time (fail safe)" : json_escape(p->reason).c_str()),
               static_cast<long long>(gate_late_us), L.expected.c_str(),
               pass == expected_pass ? "true" : "false");
      web_.broadcast(buf);
    }
  }
}

// The camera: a new carton every period_ms. It goes into the OCR queue and onto
// the conveyor toward the gate.
void Line::camera_loop() {
  std::string err;
  if (!set_self_priority(opt_.prio_camera, SCHED_FIFO, &err)) rt_ok_ = false;
  int id = 0;
  // Cartons arrive on a fixed schedule because the belt keeps moving whatever
  // the CPU is doing. If this thread is starved and wakes up late, it still
  // stamps each carton with the time it actually passed the camera, so the
  // gate sees the consequences.
  int64_t next = mono_ns();
  while (g_running) {
    next += int64_t(period_ms_.load()) * 1000000;
    const int64_t wait = next - mono_ns();
    if (wait > 0) std::this_thread::sleep_for(std::chrono::nanoseconds(wait));
    if (!g_running) break;
    auto p = std::make_shared<Part>();
    p->id = ++id;
    p->label = (id - 1) % static_cast<int>(labels_.size());
    p->t_arr = next;
    p->t_gate = p->t_arr + int64_t(opt_.transit_ms) * 1000000;
    {
      std::lock_guard<std::mutex> lk(gate_mu_);
      gate_q_.push_back(p);
    }
    {
      std::lock_guard<std::mutex> lk(q_mu_);
      ocr_q_.push_back(p);
    }
    q_cv_.notify_one();
    char buf[256];
    snprintf(buf, sizeof buf, "{\"type\":\"part\",\"id\":%d,\"label\":\"%s\",\"t\":%.1f}", p->id,
             labels_[p->label].file.c_str(), (p->t_arr - t_start_) / 1e6);
    web_.broadcast(buf);
  }
}

// OCR workers: the heavy work, at low priority.
void Line::ocr_loop(int idx) {
  std::string err;
  if (!set_self_priority(opt_.prio_ocr, SCHED_RR, &err)) rt_ok_ = false;
  OcrEngine ocr;
  if (!ocr.init(opt_.tessdata.c_str(), opt_.lang.c_str(), 6, &err)) {
    note("OCR worker " + std::to_string(idx) + ": " + err);
    g_running = false;
    return;
  }
  while (g_running) {
    PartPtr p;
    {
      std::unique_lock<std::mutex> lk(q_mu_);
      q_cv_.wait(lk, [&] { return !ocr_q_.empty() || !g_running; });
      if (!g_running) break;
      p = ocr_q_.front();
      ocr_q_.pop_front();
    }
    if (mono_ns() >= p->t_gate) continue;  // already past the gate: too late to matter
    const Label &L = labels_[p->label];
    OcrResult r = ocr.recognize(reinterpret_cast<const uint8_t *>(L.png.data()), L.png.size(), opt_.roi);
    Fields f = parse_fields(r.text);
    std::string reason;
    Verdict v = r.ok ? inspect(f, batch_, reason) : kReject;
    if (!r.ok) reason = "OCR error: " + r.error;
    const int64_t done = mono_ns();
    const bool in_time = done < p->t_gate;
    p->reason = reason;
    p->verdict.store(v, std::memory_order_release);
    {
      std::lock_guard<std::mutex> lk(st_.ocr_mu);
      st_.ocr_ms.push_back(r.ms);
      if (st_.ocr_ms.size() > 200) st_.ocr_ms.pop_front();
      st_.ocr_max = std::max(st_.ocr_max, r.ms);
    }
    std::string ev = "{\"type\":\"ocr\",\"id\":" + std::to_string(p->id) + ",\"worker\":" +
                     std::to_string(idx) + ",\"verdict\":\"" + (v == kPass ? "PASS" : "REJECT") +
                     "\",\"reason\":\"" + json_escape(reason) + "\",\"in_time\":" +
                     (in_time ? "true" : "false") + ",\"fields\":{\"lot\":\"" + json_escape(f.lot) +
                     "\",\"exp\":\"" + json_escape(f.exp) + "\",\"sn\":\"" + json_escape(f.sn) +
                     "\"},\"label\":\"" + L.file + "\",\"defect\":\"" + L.defect +
                     "\",\"expected\":\"" + L.expected + "\",\"ocr\":" + to_json(r) + "}";
    web_.broadcast(std::move(ev));
  }
}

// CPU hogs, one per CPU. Level 1 runs them below the gate (and above OCR);
// level 2 (the "priority bug") above the gate, for opt_.bug_seconds only.
void Line::stress_loop(int idx) {
  (void)idx;
  while (g_running) {
    {
      std::unique_lock<std::mutex> lk(stress_mu_);
      stress_cv_.wait(lk, [&] { return stress_level_ > 0 || !g_running; });
    }
    const int level = stress_level_.load();
    set_self_priority(level == 2 ? opt_.prio_stress_high : opt_.prio_stress_mid, SCHED_FIFO);
    volatile uint64_t spin = 0;
    while (g_running && stress_level_.load(std::memory_order_relaxed) == level) {
      for (int i = 0; i < 100000; ++i) spin = spin + 1;
      if (level == 2 && mono_ns() > stress_until_.load(std::memory_order_relaxed)) {
        int expected = 2;
        stress_level_.compare_exchange_strong(expected, 0);
      }
    }
    set_self_priority(1, SCHED_RR);  // idle
  }
}

void Line::set_stress(int level) {
  if (level == 2) stress_until_ = mono_ns() + int64_t(opt_.bug_seconds) * 1000000000LL;
  stress_level_ = level;
  stress_cv_.notify_all();
  std::string name = level == 0 ? "off"
                     : level == 1 ? "CPU hogs below the gate (prio " + std::to_string(opt_.prio_stress_mid) + ")"
                                  : "PRIORITY BUG: CPU hogs above the gate (prio " +
                                        std::to_string(opt_.prio_stress_high) + ")";
  note("stress: " + name);
}

std::string Line::hello_json() {
  char buf[1024];
  snprintf(buf, sizeof buf,
           "{\"type\":\"hello\",\"system\":\"%s\",\"tesseract\":\"%s\",\"cpus\":%d,\"timer\":\"%s\","
           "\"tick_us\":%d,\"period_ms\":%d,\"transit_ms\":%d,\"workers\":%d,\"rt\":%s,"
           "\"labels\":%zu,\"batch\":{\"product\":\"%s\",\"lot\":\"%s\",\"exp\":\"%s\"},"
           "\"roi\":[%.3f,%.3f,%.3f,%.3f],\"prio\":{\"gate\":%d,\"camera\":%d,\"web\":%d,"
           "\"stress\":%d,\"bug\":%d,\"ocr\":%d}}",
           json_escape(system_info()).c_str(), json_escape(OcrEngine::version()).c_str(), cpu_count(),
           timer_mech_.load(), opt_.tick_us, period_ms_.load(), opt_.transit_ms, opt_.workers,
           rt_ok_ ? "true" : "false", labels_.size(), batch_.product.c_str(), batch_.lot.c_str(),
           batch_.exp.c_str(), opt_.roi[0], opt_.roi[1], opt_.roi[2], opt_.roi[3], opt_.prio_gate,
           opt_.prio_camera, opt_.prio_web, opt_.prio_stress_mid, opt_.prio_stress_high, opt_.prio_ocr);
  return buf;
}

std::string Line::stats_json() {
  const uint64_t ticks = st_.ticks.load();
  uint64_t h[Stats::kBuckets];
  for (int i = 0; i < Stats::kBuckets; ++i) h[i] = st_.hist[i].load();
  // p99 / p99.9 upper bounds from the histogram
  static const int edges_us[Stats::kBuckets] = {5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, -1};
  auto pct = [&](double q) {
    uint64_t need = uint64_t(q * double(ticks)), acc = 0;
    for (int i = 0; i < Stats::kBuckets; ++i) {
      acc += h[i];
      if (acc >= need && need > 0) return edges_us[i];
    }
    return 0;
  };
  double p50 = 0, p95 = 0, omax = 0;
  {
    std::lock_guard<std::mutex> lk(st_.ocr_mu);
    std::vector<double> v(st_.ocr_ms.begin(), st_.ocr_ms.end());
    std::sort(v.begin(), v.end());
    if (!v.empty()) {
      p50 = v[v.size() / 2];
      p95 = v[std::min(v.size() - 1, size_t(v.size() * 0.95))];
    }
    omax = st_.ocr_max;
  }
  size_t qlen;
  {
    std::lock_guard<std::mutex> lk(q_mu_);
    qlen = ocr_q_.size();
  }
  std::string hs;
  for (int i = 0; i < Stats::kBuckets; ++i) hs += (i ? "," : "") + std::to_string(h[i]);
  char buf[1400];
  snprintf(buf, sizeof buf,
           "{\"type\":\"stats\",\"t\":%.1f,\"ticks\":%llu,\"late_max_us\":%.1f,\"late_win_max_us\":%.1f,"
           "\"late_avg_us\":%.2f,\"late_p99_us\":%d,\"late_p999_us\":%d,\"hist\":[%s],"
           "\"gate_misses\":%llu,\"parts\":%llu,\"passed\":%llu,\"rejected\":%llu,\"noread\":%llu,"
           "\"correct\":%llu,\"escapes\":%llu,\"false_rejects\":%llu,\"ocr_p50\":%.1f,\"ocr_p95\":%.1f,"
           "\"ocr_max\":%.1f,\"ocr_queue\":%zu,\"stress\":%d,\"period_ms\":%d,\"clients\":%zu}",
           (mono_ns() - t_start_) / 1e6, static_cast<unsigned long long>(ticks),
           st_.late_max_ns.load() / 1e3, st_.late_win_max_ns.exchange(0) / 1e3,
           ticks ? double(st_.late_sum_ns.load()) / double(ticks) / 1e3 : 0.0, pct(0.99), pct(0.999),
           hs.c_str(), static_cast<unsigned long long>(st_.gate_misses.load()),
           static_cast<unsigned long long>(st_.parts.load()),
           static_cast<unsigned long long>(st_.passed.load()),
           static_cast<unsigned long long>(st_.rejected.load()),
           static_cast<unsigned long long>(st_.noread.load()),
           static_cast<unsigned long long>(st_.correct.load()),
           static_cast<unsigned long long>(st_.escapes.load()),
           static_cast<unsigned long long>(st_.false_rejects.load()), p50, p95, omax, qlen,
           stress_level_.load(), period_ms_.load(), web_.clients());
  return buf;
}

void Line::stats_loop() {
  set_self_priority(opt_.prio_web, SCHED_FIFO);
  int n = 0;
  while (g_running) {
    std::this_thread::sleep_for(std::chrono::milliseconds(250));
    web_.broadcast(stats_json());
    if (++n % 20 == 0) {  // console heartbeat every 5 s
      printf("[linecheck] t=%.0fs cartons=%llu correct=%llu escapes=%llu no-read=%llu | gate late max=%.0fus misses=%llu | ocr p50=%.0fms\n",
             (mono_ns() - t_start_) / 1e9, (unsigned long long)st_.parts.load(),
             (unsigned long long)st_.correct.load(), (unsigned long long)st_.escapes.load(),
             (unsigned long long)st_.noread.load(), st_.late_max_ns.load() / 1e3,
             (unsigned long long)st_.gate_misses.load(),
             [&] { std::lock_guard<std::mutex> lk(st_.ocr_mu); std::vector<double> v(st_.ocr_ms.begin(), st_.ocr_ms.end()); std::sort(v.begin(), v.end()); return v.empty() ? 0.0 : v[v.size()/2]; }());
      fflush(stdout);
    }
  }
}

void Line::handle(const HttpRequest &q, HttpResponse &r) {
  auto qi = [&](const char *k, int dflt) {
    auto it = q.query.find(k);
    return it == q.query.end() ? dflt : atoi(it->second.c_str());
  };
  if (q.path == "/" || q.path == "/index.html") {
    if (!read_file(opt_.web_dir + "/index.html", r.body)) {
      r.status = 404;
      r.body = "index.html not found in " + opt_.web_dir;
      return;
    }
    r.content_type = "text/html; charset=utf-8";
  } else if (q.path == "/events") {
    r.sse = true;
  } else if (q.path.rfind("/labels/", 0) == 0) {
    const std::string name = q.path.substr(8);
    for (const auto &L : labels_) {
      if (L.file == name) {
        r.content_type = "image/png";
        r.body = L.png;
        return;
      }
    }
    r.status = 404;
  } else if (q.path == "/api/stress") {
    set_stress(std::min(2, std::max(0, qi("level", 0))));
    r.content_type = "application/json";
    r.body = "{\"ok\":true}";
  } else if (q.path == "/api/period") {
    period_ms_ = std::min(5000, std::max(150, qi("ms", opt_.period_ms)));
    note("carton spacing now " + std::to_string(period_ms_.load()) + " ms");
    r.content_type = "application/json";
    r.body = "{\"ok\":true}";
  } else if (q.path == "/api/reset") {
    st_.reset();
    note("counters reset");
    r.content_type = "application/json";
    r.body = "{\"ok\":true}";
  } else if (q.path == "/api/stats") {
    r.content_type = "application/json";
    r.body = stats_json();
  } else if (q.path == "/api/hello") {
    r.content_type = "application/json";
    r.body = hello_json();
  } else {
    r.status = 404;
    r.body = "not found";
  }
}

int Line::run() {
  std::string err;
  web_.set_sse_hello([this] { return hello_json(); });
  if (!web_.start(opt_.port, &err)) {
    fprintf(stderr, "linecheck: %s\n", err.c_str());
    return 1;
  }
  set_thread_priority(web_.accept_thread(), opt_.prio_web, SCHED_FIFO);
  set_thread_priority(web_.broadcast_thread(), opt_.prio_web, SCHED_FIFO);

  std::vector<std::thread> thr;
  thr.emplace_back(&Line::gate_loop, this);
  for (int i = 0; i < opt_.workers; ++i) thr.emplace_back(&Line::ocr_loop, this, i);
  for (int i = 0; i < cpu_count(); ++i) stress_thr_.emplace_back(&Line::stress_loop, this, i);
  thr.emplace_back(&Line::stats_loop, this);
  std::this_thread::sleep_for(std::chrono::milliseconds(300));  // let OCR models load
  thr.emplace_back(&Line::camera_loop, this);

  printf("[linecheck] %s | Tesseract %s | %d CPU(s) | gate %d us via %s\n", system_info().c_str(),
         OcrEngine::version().c_str(), cpu_count(), opt_.tick_us, timer_mech_.load());
  printf("[linecheck] batch %s lot %s exp %s | %zu labels | carton every %d ms, gate after %d ms\n",
         batch_.product.c_str(), batch_.lot.c_str(), batch_.exp.c_str(), labels_.size(),
         opt_.period_ms, opt_.transit_ms);
  printf("[linecheck] dashboard: http://<target-ip>:%d/\n", opt_.port);
  fflush(stdout);

  const int64_t t_end = opt_.run_seconds > 0 ? mono_ns() + int64_t(opt_.run_seconds) * 1000000000LL : 0;
  while (g_running && (t_end == 0 || mono_ns() < t_end)) {
    std::this_thread::sleep_for(std::chrono::milliseconds(100));
  }
  g_running = false;
  q_cv_.notify_all();
  stress_cv_.notify_all();
  for (auto &t : thr) t.join();
  for (auto &t : stress_thr_) t.join();

  // Summary, for logs and evidence.
  printf("\n== linecheck summary ==\n%s\n", stats_json().c_str());
  printf("system: %s | Tesseract %s | timer: %s | real-time priorities: %s\n", system_info().c_str(),
         OcrEngine::version().c_str(), timer_mech_.load(), rt_ok_ ? "yes" : "NO (not root?)");
  printf("cartons %llu: correct %llu, escapes %llu, false rejects %llu (no verdict in time %llu)\n",
         (unsigned long long)st_.parts.load(), (unsigned long long)st_.correct.load(),
         (unsigned long long)st_.escapes.load(), (unsigned long long)st_.false_rejects.load(),
         (unsigned long long)st_.noread.load());
  printf("gate loop: %llu ticks of %d us, lateness avg %.1f us, max %.1f us, gate misses %llu\n",
         (unsigned long long)st_.ticks.load(), opt_.tick_us,
         st_.ticks ? double(st_.late_sum_ns.load()) / double(st_.ticks.load()) / 1e3 : 0.0,
         st_.late_max_ns.load() / 1e3, (unsigned long long)st_.gate_misses.load());
  web_.stop();
  return st_.escapes.load() == 0 ? 0 : 3;
}

}  // namespace

int main(int argc, char **argv) {
  Options opt;
  if (!parse_args(argc, argv, opt)) return 2;
  signal(SIGINT, on_signal);
  signal(SIGTERM, on_signal);

  std::vector<Label> labels;
  Batch batch;
  std::string err;
  if (!load_labels(opt.labels_dir, labels, batch, &err)) {
    fprintf(stderr, "linecheck: %s\n", err.c_str());
    return 1;
  }
  Line line(opt, std::move(labels), batch);
  return line.run();
}
