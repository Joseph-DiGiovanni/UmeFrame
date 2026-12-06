#include "daemon/head_feed.h"

#include <chrono>
#include <cmath>
#include <cstring>

#include "fht/protocol.h"

namespace fht {

void HeadHistory::add(int64_t t, const Pose& p) {
    if (!h_.empty() && t <= h_.back().t) return;
    h_.push_back({t, p});
    while (!h_.empty() && t - h_.front().t > 1'000'000'000) h_.pop_front();
}

bool HeadHistory::at(int64_t t, Pose& out, int64_t max_gap) const {
    if (h_.empty()) return false;
    if (t >= h_.back().t) {
        if (t - h_.back().t > max_gap) return false;
        out = h_.back().p;
        return true;
    }
    if (t <= h_.front().t) {
        if (h_.front().t - t > max_gap) return false;
        out = h_.front().p;
        return true;
    }
    for (size_t i = h_.size() - 1; i > 0; --i) {
        const Entry& a = h_[i - 1];
        const Entry& b = h_[i];
        if (t < a.t) continue;
        if (b.t - a.t > 2 * max_gap) return false;
        float f = b.t > a.t ? static_cast<float>(double(t - a.t) / double(b.t - a.t)) : 1.0f;
        Quat qa = a.p.orientation, qb = b.p.orientation;
        if (qa.w * qb.w + qa.x * qb.x + qa.y * qb.y + qa.z * qb.z < 0) qb = {-qb.w, -qb.x, -qb.y, -qb.z};
        Quat q{qa.w + (qb.w - qa.w) * f, qa.x + (qb.x - qa.x) * f, qa.y + (qb.y - qa.y) * f, qa.z + (qb.z - qa.z) * f};
        float n = std::sqrt(q.w * q.w + q.x * q.x + q.y * q.y + q.z * q.z);
        out.orientation = {q.w / n, q.x / n, q.y / n, q.z / n};
        out.position = a.p.position + (b.p.position - a.p.position) * f;
        return true;
    }
    return false;
}

namespace {
int64_t steady_now_ns() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now().time_since_epoch())
        .count();
}
}  // namespace

bool HeadFeed::controller_pos(int side, Vec3& out) const {
    if (steady_now_ns() - held_at_.load() >= 1'000'000'000) return false;
    std::lock_guard<std::mutex> l(m_);
    if (!(ctl_valid_ & (1 << side))) return false;
    out = ctl_pos_[side];
    return true;
}

uint8_t HeadFeed::controller_held() const {
    return steady_now_ns() - held_at_.load() < 1'000'000'000 ? held_.load() : 0;
}

bool HeadFeed::start(uint16_t port, std::string& error) {
    if (!sock_.bind(port, error)) return false;
    run_ = true;
    th_ = std::thread([this] { loop(); });
    return true;
}

void HeadFeed::stop() {
    if (!run_.exchange(false)) return;
    sock_.close();
    if (th_.joinable()) th_.join();
}

bool HeadFeed::at(int64_t t, Pose& out) const {
    std::lock_guard<std::mutex> l(m_);
    return hist_.at(t, out);
}

void HeadFeed::loop() {
    char buf[256];
    while (run_) {
        int n = sock_.recv(buf, sizeof(buf), 100);
        if (n != static_cast<int>(sizeof(wire::HeadPose)) && n != static_cast<int>(wire::kHeadPoseV1Size)) continue;
        wire::HeadPose h{};
        std::memcpy(&h, buf, static_cast<size_t>(n));
        if (n == static_cast<int>(wire::kHeadPoseV1Size)) h.controller_pos_valid = 0;  // older driver: no positions
        if (h.magic != wire::kHeadMagic || h.size != n || !h.valid) continue;
        Pose p{{h.pose.px, h.pose.py, h.pose.pz}, {h.pose.qw, h.pose.qx, h.pose.qy, h.pose.qz}};
        int64_t now = steady_now_ns();
        if (last_any_ != 0 && now - last_any_ > 1'000'000'000) ++resumes_;
        last_any_ = now;
        held_ = h.controller_held;
        held_at_ = now;
        std::lock_guard<std::mutex> l(m_);
        ctl_valid_ = h.controller_pos_valid;
        for (int k = 0; k < 2; ++k) ctl_pos_[k] = {h.controller_pos[k][0], h.controller_pos[k][1], h.controller_pos[k][2]};
        hist_.add(h.timestamp_ns, p);  // the driver's CLOCK_MONOTONIC: the same clock as ours
        ++count_;
    }
}

}  // namespace fht
