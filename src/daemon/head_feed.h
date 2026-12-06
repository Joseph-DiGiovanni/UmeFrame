// Head poses from the fht SteamVR driver on the Frame (localhost UDP), kept for a second so the tracker can ask
// "where was the head when this camera frame was taken". Lets UmeTrack track in room space: turning your head then
// doesn't look like the hand moving.
#pragma once
#include <atomic>
#include <cstdint>
#include <deque>
#include <mutex>
#include <string>
#include <thread>

#include "common/udp.h"
#include "fht/math.h"

namespace fht {

class HeadHistory {
public:
    void add(int64_t t_ns, const Pose& world_from_head);
    // Interpolated pose at t (CLOCK_MONOTONIC). False if no pose within `max_gap_ns` of t.
    bool at(int64_t t_ns, Pose& out, int64_t max_gap_ns = 50'000'000) const;
    size_t size() const { return h_.size(); }
    bool empty() const { return h_.empty(); }
    void clear() { h_.clear(); }

private:
    struct Entry {
        int64_t t;
        Pose p;
    };
    std::deque<Entry> h_;
};

class HeadFeed {
public:
    ~HeadFeed() { stop(); }
    bool start(uint16_t port, std::string& error);
    void stop();
    bool at(int64_t t_ns, Pose& out) const;
    // Poses received since the last call.
    uint64_t take_count() { return count_.exchange(0); }
    // How many times poses came back after a pause of over 1 s (headset woke up, SteamVR restarted).
    int resumes() const { return resumes_.load(); }
    // Hands holding a controller, as the Frame's own driver sees it (bit 0 left, bit 1 right); 0 if it went quiet.
    uint8_t controller_held() const;
    // Where that controller is (world, as head poses), if the driver sent it; false if unknown or gone quiet.
    bool controller_pos(int side, Vec3& out) const;

private:
    void loop();
    UdpSocket sock_;
    std::thread th_;
    std::atomic<bool> run_{false};
    std::atomic<uint64_t> count_{0};
    std::atomic<int> resumes_{0};
    std::atomic<uint8_t> held_{0};
    std::atomic<int64_t> held_at_{0};
    Vec3 ctl_pos_[2]{};
    uint8_t ctl_valid_ = 0;  // guarded by m_
    int64_t last_any_ = 0;
    mutable std::mutex m_;
    HeadHistory hist_;
};

}  // namespace fht
