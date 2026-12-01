// 단일 생산자/단일 소비자 무잠금 큐. 용량은 생성 시 고정(오디오 스레드에서 할당 없음).
#pragma once

#include <atomic>
#include <cstddef>
#include <vector>

namespace sonaria {

template <typename T>
class SpscQueue {
public:
    explicit SpscQueue(size_t capacityPow2) : buf_(capacityPow2), mask_(capacityPow2 - 1) {
        // capacityPow2는 2의 거듭제곱이어야 한다(생성자에서만 확인).
        if (capacityPow2 == 0 || (capacityPow2 & mask_) != 0) buf_.assign(1024, T{}), mask_ = 1023;
    }
    bool push(const T& v) {
        const size_t h = head_.load(std::memory_order_relaxed);
        const size_t t = tail_.load(std::memory_order_acquire);
        if (h - t > mask_) return false; // 가득 참
        buf_[h & mask_] = v;
        head_.store(h + 1, std::memory_order_release);
        return true;
    }
    bool pop(T& out) {
        const size_t t = tail_.load(std::memory_order_relaxed);
        const size_t h = head_.load(std::memory_order_acquire);
        if (t == h) return false;
        out = buf_[t & mask_];
        tail_.store(t + 1, std::memory_order_release);
        return true;
    }

private:
    std::vector<T> buf_;
    size_t mask_;
    alignas(64) std::atomic<size_t> head_{0};
    alignas(64) std::atomic<size_t> tail_{0};
};

} // namespace sonaria
