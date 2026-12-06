#include "common/udp.h"

#include <arpa/inet.h>
#include <netinet/in.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>

namespace fht {
namespace {
sockaddr_in loopback(uint16_t port) {
    sockaddr_in a{};
    a.sin_family = AF_INET;
    a.sin_port = htons(port);
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    return a;
}
}  // namespace

UdpSocket::~UdpSocket() { close(); }

void UdpSocket::close() {
    if (fd_ >= 0) ::close(fd_);
    fd_ = -1;
}

bool UdpSocket::bind(uint16_t port, std::string& error) {
    close();
    fd_ = ::socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, IPPROTO_UDP);
    if (fd_ < 0) {
        error = "socket() failed";
        return false;
    }
    int yes = 1;
    setsockopt(fd_, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof(yes));
    sockaddr_in addr = loopback(port);
    if (::bind(fd_, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0) {
        error = "bind() failed on UDP 127.0.0.1:" + std::to_string(port) + " (already in use?)";
        close();
        return false;
    }
    return true;
}

bool UdpSocket::connect(uint16_t port, std::string& error) {
    close();
    fd_ = ::socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, IPPROTO_UDP);
    sockaddr_in addr = loopback(port);
    if (fd_ < 0 || ::connect(fd_, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0) {
        error = "can't open UDP socket to 127.0.0.1:" + std::to_string(port);
        close();
        return false;
    }
    return true;
}

int UdpSocket::recv(void* buf, size_t len, int timeout_ms) {
    if (fd_ < 0) return -1;
    pollfd p{};
    p.fd = fd_;
    p.events = POLLIN;
    int r = ::poll(&p, 1, timeout_ms);
    if (r <= 0) return r;
    ssize_t n = ::recv(fd_, buf, len, 0);
    return n < 0 ? -1 : static_cast<int>(n);
}

bool UdpSocket::send_to(const void* buf, size_t len, uint16_t port) {
    if (fd_ < 0) {
        fd_ = ::socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, IPPROTO_UDP);
        if (fd_ < 0) return false;
    }
    sockaddr_in to = loopback(port);
    return ::sendto(fd_, buf, len, 0, reinterpret_cast<sockaddr*>(&to), sizeof(to)) == static_cast<ssize_t>(len);
}

bool UdpSocket::send(const void* buf, size_t len) {
    if (fd_ < 0) return false;
    // Never blocks: the tracker's live poses must not wait on a full socket buffer.
    return ::send(fd_, buf, len, MSG_DONTWAIT) == static_cast<ssize_t>(len);
}

}  // namespace fht
