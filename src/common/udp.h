// Minimal UDP socket, loopback only: every program here runs on the Frame and talks to the others on 127.0.0.1.
#pragma once
#include <cstddef>
#include <cstdint>
#include <string>

namespace fht {

class UdpSocket {
public:
    UdpSocket() = default;
    ~UdpSocket();
    UdpSocket(const UdpSocket&) = delete;
    UdpSocket& operator=(const UdpSocket&) = delete;

    // Receiver: listen on 127.0.0.1:port.
    bool bind(uint16_t port, std::string& error);
    // Sender: fix the destination 127.0.0.1:port.
    bool connect(uint16_t port, std::string& error);

    // Returns bytes received, 0 on timeout, -1 on error.
    int recv(void* buf, size_t len, int timeout_ms);
    bool send(const void* buf, size_t len);
    // Unconnected send to 127.0.0.1:port; opens a socket on first use.
    bool send_to(const void* buf, size_t len, uint16_t port);
    void close();

private:
    int fd_ = -1;
};

}  // namespace fht
