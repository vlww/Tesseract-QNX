// Thin wrapper around the Tesseract API used by the demo apps.
// One OcrEngine per thread: a tesseract::TessBaseAPI instance is not
// thread-safe, but separate instances can run in parallel.
#pragma once

#include <cstddef>
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

namespace tesseract {
class TessBaseAPI;
}

namespace tqnx {

struct OcrWord {
  std::string text;
  float conf = 0;  // 0..100
  int x = 0, y = 0, w = 0, h = 0;
};

struct OcrResult {
  bool ok = false;
  std::string error;
  std::string text;           // full UTF-8 text
  std::vector<OcrWord> words;
  int mean_conf = 0;          // 0..100
  int width = 0, height = 0;  // input image size
  double ms = 0;              // wall time for decode + recognition
};

class OcrEngine {
 public:
  OcrEngine();
  ~OcrEngine();
  OcrEngine(const OcrEngine &) = delete;
  OcrEngine &operator=(const OcrEngine &) = delete;

  // datapath: directory holding <lang>.traineddata (nullptr: TESSDATA_PREFIX)
  // psm: Tesseract page segmentation mode (6 = one uniform block of text)
  bool init(const char *datapath, const char *lang, int psm, std::string *err);

  // Recognize an encoded image (PNG recommended: Leptonica decodes PNG straight
  // from memory, with no temporary file). If roi is given, only that region
  // (x, y, w, h as fractions 0..1 of the image) is read; word boxes are still
  // reported in full-image pixel coordinates.
  OcrResult recognize(const uint8_t *data, size_t len, const float *roi = nullptr);

  // Recognize raw pixels (bytes_per_pixel 1, 3 or 4).
  OcrResult recognize_raw(const uint8_t *pixels, int width, int height,
                          int bytes_per_pixel, int bytes_per_line);

  static std::string version();

 private:
  OcrResult run(double t0);
  std::unique_ptr<tesseract::TessBaseAPI> api_;
};

// Monotonic time in milliseconds.
double now_ms();

// JSON helpers shared by the apps.
std::string json_escape(const std::string &s);
std::string to_json(const OcrResult &r);

}  // namespace tqnx
