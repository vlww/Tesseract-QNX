// Minimal HTTP/1.1 server with Server-Sent Events, POSIX sockets only.
// Enough to serve the linecheck dashboard from the QNX target itself.
#pragma once

#include <atomic>
#include <condition_variable>
#include <deque>
#include <functional>
#include <map>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace tqnx {

struct HttpRequest {
  std::string method;
  std::string path;                          // without query string
  std::map<std::string, std::string> query;  // decoded ?a=b&c=d
};

struct HttpResponse {
  int status = 200;
  std::string content_type = "text/plain; charset=utf-8";
  std::string body;
  bool sse = false;  // keep the connection open as an event stream
};

class HttpServer {
 public:
  using Handler = std::function<void(const HttpRequest &, HttpResponse &)>;
  using SseHello = std::function<std::string()>;  // first event for new clients

  explicit HttpServer(Handler h) : handler_(std::move(h)) {}
  ~HttpServer() { stop(); }

  // Binds and starts the accept and broadcast threads. Returns false on error.
  bool start(int port, std::string *err);
  void stop();

  // Queue one SSE "data:" event (a JSON object) for all stream clients.
  void broadcast(std::string json);
  void set_sse_hello(SseHello f) { hello_ = std::move(f); }
  size_t clients();

  // Thread handles, so the caller can set their scheduling priority.
  std::thread &accept_thread() { return accept_thr_; }
  std::thread &broadcast_thread() { return bcast_thr_; }

 private:
  void accept_loop();
  void broadcast_loop();
  void serve(int fd);

  Handler handler_;
  SseHello hello_;
  int listen_fd_ = -1;
  std::atomic<bool> running_{false};
  std::thread accept_thr_, bcast_thr_;

  std::mutex mu_;
  std::condition_variable cv_;
  std::deque<std::string> queue_;
  std::vector<int> sse_fds_;
};

}  // namespace tqnx
