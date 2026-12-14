// ocrbench: run Tesseract over a set of images, save the recognized text and
// report timing. tests/run-tests.sh uses it to check that QNX produces exactly
// the same text as the Linux build of the same sources.
//
//   ocrbench --tessdata share/tessdata --out /tmp/out tests/images/*.png
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>

#include "../common/ocr_engine.hpp"
#include "../common/rt.hpp"

using namespace tqnx;

int main(int argc, char **argv) {
  std::string tessdata = "share/tessdata", lang = "eng", out_dir;
  int psm = 6, repeat = 1;
  bool have_roi = false;
  float roi[4] = {0, 0, 1, 1};
  std::vector<std::string> images;
  for (int i = 1; i < argc; ++i) {
    std::string a = argv[i];
    auto val = [&]() -> std::string {
      if (i + 1 >= argc) {
        fprintf(stderr, "%s needs a value\n", a.c_str());
        exit(2);
      }
      return argv[++i];
    };
    if (a == "--tessdata") tessdata = val();
    else if (a == "--lang") lang = val();
    else if (a == "--psm") psm = atoi(val().c_str());
    else if (a == "--repeat") repeat = std::max(1, atoi(val().c_str()));
    else if (a == "--out") out_dir = val();
    else if (a == "--roi") {
      have_roi = sscanf(val().c_str(), "%f,%f,%f,%f", &roi[0], &roi[1], &roi[2], &roi[3]) == 4;
    } else if (a == "-h" || a == "--help") {
      printf("usage: ocrbench [--tessdata DIR] [--lang L] [--psm N] [--roi x,y,w,h]\n"
             "                [--repeat N] [--out DIR] image.png...\n");
      return 0;
    } else {
      images.push_back(a);
    }
  }
  if (images.empty()) {
    fprintf(stderr, "ocrbench: no images given (--help)\n");
    return 2;
  }
  OcrEngine ocr;
  std::string err;
  const double t_init = now_ms();
  if (!ocr.init(tessdata.c_str(), lang.c_str(), psm, &err)) {
    fprintf(stderr, "ocrbench: %s\n", err.c_str());
    return 1;
  }
  printf("# %s | Tesseract %s | %d CPU(s) | model load %.0f ms | psm %d\n", system_info().c_str(),
         OcrEngine::version().c_str(), cpu_count(), now_ms() - t_init, psm);

  std::vector<double> times;
  int failures = 0;
  for (const auto &path : images) {
    std::ifstream f(path, std::ios::binary);
    std::stringstream ss;
    ss << f.rdbuf();
    const std::string data = ss.str();
    if (data.empty()) {
      fprintf(stderr, "ocrbench: cannot read %s\n", path.c_str());
      ++failures;
      continue;
    }
    OcrResult r;
    for (int k = 0; k < repeat; ++k) {
      r = ocr.recognize(reinterpret_cast<const uint8_t *>(data.data()), data.size(),
                        have_roi ? roi : nullptr);
      times.push_back(r.ms);
    }
    if (!r.ok) {
      ++failures;
      printf("%-28s FAILED: %s\n", path.c_str(), r.error.c_str());
      continue;
    }
    std::string one_line = r.text;
    std::replace(one_line.begin(), one_line.end(), '\n', '|');
    const char *base = strrchr(path.c_str(), '/');
    base = base ? base + 1 : path.c_str();
    printf("%-22s %7.1f ms  conf %3d  %s\n", base, r.ms, r.mean_conf, one_line.c_str());
    if (!out_dir.empty()) {
      std::string name = base;
      name = name.substr(0, name.rfind('.')) + ".txt";
      std::ofstream o(out_dir + "/" + name, std::ios::binary);
      o << r.text;
    }
  }
  if (!times.empty()) {
    std::sort(times.begin(), times.end());
    double sum = 0;
    for (double t : times) sum += t;
    printf("# %zu runs: mean %.1f ms, p50 %.1f ms, p95 %.1f ms, max %.1f ms\n", times.size(),
           sum / times.size(), times[times.size() / 2],
           times[std::min(times.size() - 1, size_t(times.size() * 0.95))], times.back());
  }
  return failures ? 1 : 0;
}
