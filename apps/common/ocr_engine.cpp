#include "ocr_engine.hpp"

#include <leptonica/allheaders.h>
#include <tesseract/baseapi.h>
#include <tesseract/resultiterator.h>

#include <cstdio>
#include <ctime>

namespace tqnx {

double now_ms() {
  timespec ts{};
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return ts.tv_sec * 1e3 + ts.tv_nsec / 1e6;
}

OcrEngine::OcrEngine() : api_(new tesseract::TessBaseAPI()) {}

OcrEngine::~OcrEngine() {
  if (api_) api_->End();
}

std::string OcrEngine::version() { return tesseract::TessBaseAPI::Version(); }

bool OcrEngine::init(const char *datapath, const char *lang, int psm, std::string *err) {
  // LSTM engine only: the tessdata_fast models do not contain the legacy engine.
  if (api_->Init(datapath, lang, tesseract::OEM_LSTM_ONLY) != 0) {
    if (err) {
      *err = std::string("cannot load '") + lang + "' model from " +
             (datapath ? datapath : "$TESSDATA_PREFIX");
    }
    return false;
  }
  api_->SetPageSegMode(static_cast<tesseract::PageSegMode>(psm));
  // Labels carry codes, not dictionary words: don't bias toward English words.
  api_->SetVariable("load_system_dawg", "0");
  api_->SetVariable("load_freq_dawg", "0");
  // Tesseract prints "Estimating resolution as ..." for images without DPI.
  api_->SetVariable("user_defined_dpi", "300");
  api_->SetVariable("debug_file", "/dev/null");
  return true;
}

OcrResult OcrEngine::recognize(const uint8_t *data, size_t len, const float *roi) {
  const double t0 = now_ms();
  Pix *pix = pixReadMem(data, len);
  if (!pix) {
    OcrResult r;
    r.error = "cannot decode image";
    return r;
  }
  api_->SetImage(pix);
  if (roi) {
    const int W = pixGetWidth(pix), H = pixGetHeight(pix);
    api_->SetRectangle(static_cast<int>(roi[0] * W), static_cast<int>(roi[1] * H),
                       static_cast<int>(roi[2] * W), static_cast<int>(roi[3] * H));
  }
  OcrResult r = run(t0);
  r.width = pixGetWidth(pix);
  r.height = pixGetHeight(pix);
  pixDestroy(&pix);
  return r;
}

OcrResult OcrEngine::recognize_raw(const uint8_t *pixels, int width, int height,
                                   int bytes_per_pixel, int bytes_per_line) {
  const double t0 = now_ms();
  api_->SetImage(pixels, width, height, bytes_per_pixel, bytes_per_line);
  OcrResult r = run(t0);
  r.width = width;
  r.height = height;
  return r;
}

OcrResult OcrEngine::run(double t0) {
  OcrResult r;
  if (api_->Recognize(nullptr) != 0) {
    r.error = "recognition failed";
    api_->Clear();
    return r;
  }
  if (char *txt = api_->GetUTF8Text()) {
    r.text = txt;
    delete[] txt;
  }
  r.mean_conf = api_->MeanTextConf();
  std::unique_ptr<tesseract::ResultIterator> it(api_->GetIterator());
  if (it) {
    const auto level = tesseract::RIL_WORD;
    do {
      std::unique_ptr<char[]> w(it->GetUTF8Text(level));
      if (!w) continue;
      OcrWord word;
      word.text = w.get();
      word.conf = it->Confidence(level);
      int x1, y1, x2, y2;
      if (it->BoundingBox(level, &x1, &y1, &x2, &y2)) {
        word.x = x1;
        word.y = y1;
        word.w = x2 - x1;
        word.h = y2 - y1;
      }
      r.words.push_back(std::move(word));
    } while (it->Next(level));
  }
  api_->Clear();
  r.ok = true;
  r.ms = now_ms() - t0;
  return r;
}

std::string json_escape(const std::string &s) {
  std::string o;
  o.reserve(s.size() + 8);
  for (unsigned char c : s) {
    switch (c) {
      case '"': o += "\\\""; break;
      case '\\': o += "\\\\"; break;
      case '\n': o += "\\n"; break;
      case '\r': o += "\\r"; break;
      case '\t': o += "\\t"; break;
      default:
        if (c < 0x20) {
          char b[8];
          snprintf(b, sizeof b, "\\u%04x", c);
          o += b;
        } else {
          o += static_cast<char>(c);
        }
    }
  }
  return o;
}

std::string to_json(const OcrResult &r) {
  std::string o = "{\"ok\":";
  o += r.ok ? "true" : "false";
  if (!r.ok) {
    o += ",\"error\":\"" + json_escape(r.error) + "\"}";
    return o;
  }
  char num[96];
  snprintf(num, sizeof num, ",\"ms\":%.1f,\"mean_conf\":%d,\"width\":%d,\"height\":%d", r.ms,
           r.mean_conf, r.width, r.height);
  o += num;
  o += ",\"text\":\"" + json_escape(r.text) + "\",\"words\":[";
  for (size_t i = 0; i < r.words.size(); ++i) {
    const auto &w = r.words[i];
    snprintf(num, sizeof num, "%s{\"x\":%d,\"y\":%d,\"w\":%d,\"h\":%d,\"conf\":%.0f,", i ? "," : "",
             w.x, w.y, w.w, w.h, w.conf);
    o += num;
    o += "\"t\":\"" + json_escape(w.text) + "\"}";
  }
  o += "]}";
  return o;
}

}  // namespace tqnx

// ---------------------------------------------------------------------------
// C API, for the resource manager (written in C like the QNX resmgr examples).
#include "ocr_c.h"

#include <cstdlib>
#include <cstring>

struct ocr_engine {
  tqnx::OcrEngine engine;
  bool has_roi = false;
  float roi[4] = {0, 0, 1, 1};
};

extern "C" ocr_engine *ocr_create(const char *datapath, const char *lang, int psm, char *err,
                                  size_t errlen) {
  auto *e = new ocr_engine;
  std::string msg;
  if (!e->engine.init(datapath, lang, psm, &msg)) {
    if (err && errlen) snprintf(err, errlen, "%s", msg.c_str());
    delete e;
    return nullptr;
  }
  return e;
}

extern "C" int ocr_run(ocr_engine *e, const unsigned char *data, size_t len, int as_json,
                       char **out, size_t *outlen, double *ms) {
  tqnx::OcrResult r = e->engine.recognize(data, len, e->has_roi ? e->roi : nullptr);
  std::string s = as_json ? tqnx::to_json(r) + "\n" : (r.ok ? r.text : "error: " + r.error + "\n");
  *out = static_cast<char *>(malloc(s.size() + 1));
  if (!*out) return -1;
  memcpy(*out, s.c_str(), s.size() + 1);
  *outlen = s.size();
  if (ms) *ms = r.ms;
  return r.ok ? 0 : -1;
}

extern "C" void ocr_set_roi(ocr_engine *e, const float roi[4]) {
  e->has_roi = roi != nullptr;
  if (roi) memcpy(e->roi, roi, sizeof e->roi);
}

extern "C" void ocr_destroy(ocr_engine *e) { delete e; }

extern "C" const char *ocr_version(void) {
  static std::string v = tqnx::OcrEngine::version();
  return v.c_str();
}
