#include "http_server.hpp"

#include <arpa/inet.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>

#include <cerrno>
#include <csignal>
#include <cstring>

namespace tqnx {

namespace {

const char *status_text(int s) {
  switch (s) {
    case 200: return "OK";
    case 204: return "No Content";
    case 400: return "Bad Request";
    case 404: return "Not Found";
    case 405: return "Method Not Allowed";
    default: return "Error";
  }
}

bool send_all(int fd, const char *p, size_t n) {
  while (n > 0) {
    ssize_t w = send(fd, p, n, 0);
    if (w < 0) {
      if (errno == EINTR) continue;
      return false;
    }
    p += w;
    n -= static_cast<size_t>(w);
  }
  return true;
}

std::string url_decode(const std::string &s) {
  std::string o;
  for (size_t i = 0; i < s.size(); ++i) {
    if (s[i] == '+') {
      o += ' ';
    } else if (s[i] == '%' && i + 2 < s.size()) {
      o += static_cast<char>(std::stoi(s.substr(i + 1, 2), nullptr, 16));
      i += 2;
    } else {
      o += s[i];
    }
  }
  return o;
}

void set_timeouts(int fd, int ms) {
  timeval tv{};
  tv.tv_sec = ms / 1000;
  tv.tv_usec = (ms % 1000) * 1000;
  setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
  setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
}

}  // namespace

bool HttpServer::start(int port, std::string *err) {
  // A browser closing a stream must not kill the process.
  signal(SIGPIPE, SIG_IGN);
  listen_fd_ = socket(AF_INET, SOCK_STREAM, 0);
  if (listen_fd_ < 0) {
    if (err) *err = std::string("socket: ") + strerror(errno);
    return false;
  }
  int one = 1;
  setsockopt(listen_fd_, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
  sockaddr_in addr{};
  addr.sin_family = AF_INET;
  addr.sin_addr.s_addr = htonl(INADDR_ANY);
  addr.sin_port = htons(static_cast<uint16_t>(port));
  if (bind(listen_fd_, reinterpret_cast<sockaddr *>(&addr), sizeof addr) < 0 ||
      listen(listen_fd_, 16) < 0) {
    if (err) *err = "bind/listen on port " + std::to_string(port) + ": " + strerror(errno);
    close(listen_fd_);
    listen_fd_ = -1;
    return false;
  }
  running_ = true;
  accept_thr_ = std::thread(&HttpServer::accept_loop, this);
  bcast_thr_ = std::thread(&HttpServer::broadcast_loop, this);
  return true;
}

void HttpServer::stop() {
  if (!running_.exchange(false)) return;
  shutdown(listen_fd_, SHUT_RDWR);
  close(listen_fd_);
  cv_.notify_all();
  if (accept_thr_.joinable()) accept_thr_.join();
  if (bcast_thr_.joinable()) bcast_thr_.join();
  std::lock_guard<std::mutex> lk(mu_);
  for (int fd : sse_fds_) close(fd);
  sse_fds_.clear();
}

size_t HttpServer::clients() {
  std::lock_guard<std::mutex> lk(mu_);
  return sse_fds_.size();
}

void HttpServer::broadcast(std::string json) {
  {
    std::lock_guard<std::mutex> lk(mu_);
    if (sse_fds_.empty()) return;
    if (queue_.size() > 2000) queue_.pop_front();  // slow clients: drop oldest
    queue_.push_back(std::move(json));
  }
  cv_.notify_one();
}

void HttpServer::broadcast_loop() {
  while (running_) {
    std::deque<std::string> batch;
    std::vector<int> fds;
    {
      std::unique_lock<std::mutex> lk(mu_);
      cv_.wait(lk, [&] { return !queue_.empty() || !running_; });
      batch.swap(queue_);
      fds = sse_fds_;
    }
    std::string out;
    for (auto &j : batch) {
      out += "data: ";
      out += j;
      out += "\n\n";
    }
    std::vector<int> dead;
    for (int fd : fds) {
      if (!send_all(fd, out.data(), out.size())) dead.push_back(fd);
    }
    if (!dead.empty()) {
      std::lock_guard<std::mutex> lk(mu_);
      for (int fd : dead) {
        for (auto it = sse_fds_.begin(); it != sse_fds_.end(); ++it) {
          if (*it == fd) {
            sse_fds_.erase(it);
            break;
          }
        }
        close(fd);
      }
    }
  }
}

void HttpServer::accept_loop() {
  while (running_) {
    int fd = accept(listen_fd_, nullptr, nullptr);
    if (fd < 0) {
      if (errno == EINTR) continue;
      if (!running_) break;
      usleep(10000);
      continue;
    }
    int one = 1;
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
    set_timeouts(fd, 2000);
    serve(fd);
  }
}

void HttpServer::serve(int fd) {
  std::string req;
  char buf[2048];
  while (req.find("\r\n\r\n") == std::string::npos && req.size() < 16384) {
    ssize_t n = recv(fd, buf, sizeof buf, 0);
    if (n <= 0) {
      close(fd);
      return;
    }
    req.append(buf, static_cast<size_t>(n));
  }
  HttpRequest r;
  {
    size_t sp1 = req.find(' ');
    size_t sp2 = req.find(' ', sp1 + 1);
    if (sp1 == std::string::npos || sp2 == std::string::npos) {
      close(fd);
      return;
    }
    r.method = req.substr(0, sp1);
    std::string target = req.substr(sp1 + 1, sp2 - sp1 - 1);
    size_t q = target.find('?');
    r.path = url_decode(target.substr(0, q));
    if (q != std::string::npos) {
      std::string qs = target.substr(q + 1);
      size_t pos = 0;
      while (pos <= qs.size()) {
        size_t amp = qs.find('&', pos);
        std::string kv = qs.substr(pos, amp == std::string::npos ? std::string::npos : amp - pos);
        size_t eq = kv.find('=');
        if (!kv.empty()) {
          r.query[url_decode(kv.substr(0, eq))] =
              eq == std::string::npos ? "" : url_decode(kv.substr(eq + 1));
        }
        if (amp == std::string::npos) break;
        pos = amp + 1;
      }
    }
  }

  HttpResponse resp;
  handler_(r, resp);

  if (resp.sse) {
    std::string head =
        "HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nCache-Control: no-cache\r\n"
        "Connection: keep-alive\r\nAccess-Control-Allow-Origin: *\r\n\r\n";
    if (hello_) head += "data: " + hello_() + "\n\n";
    if (!send_all(fd, head.data(), head.size())) {
      close(fd);
      return;
    }
    set_timeouts(fd, 250);  // a stalled browser must not block the broadcaster for long
    std::lock_guard<std::mutex> lk(mu_);
    sse_fds_.push_back(fd);
    return;
  }

  std::string head = "HTTP/1.1 " + std::to_string(resp.status) + " " + status_text(resp.status) +
                     "\r\nContent-Type: " + resp.content_type +
                     "\r\nContent-Length: " + std::to_string(resp.body.size()) +
                     "\r\nCache-Control: no-cache\r\nAccess-Control-Allow-Origin: *"
                     "\r\nConnection: close\r\n\r\n";
  if (send_all(fd, head.data(), head.size()) && r.method != "HEAD") {
    send_all(fd, resp.body.data(), resp.body.size());
  }
  close(fd);
}

}  // namespace tqnx
