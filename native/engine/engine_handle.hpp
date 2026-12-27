// 엔진과 장치의 소유권과 종료 순서. pybind11을 쓰지 않아 C++ 시험과 sanitizer가 바인딩과 같은 코드를 볼 수 있다.
#pragma once
#include <atomic>
#include <memory>
#include <stdexcept>

#include "device.hpp"
#include "engine.hpp"

namespace sonaria {

class EngineHandle {
public:
    EngineHandle(double sr, int maxBlock, int ppq) : engine_(std::make_unique<Engine>(sr, maxBlock, ppq)) {
        out_ = std::make_unique<AudioOutput>(*engine_);
    }
    ~EngineHandle() {
        try {
            shutdown(5000);
        } catch (...) {
        }
    }
    EngineHandle(const EngineHandle&) = delete;
    EngineHandle& operator=(const EngineHandle&) = delete;

    Engine* e() {
        if (!engine_) throw std::runtime_error("엔진이 이미 종료되었습니다");
        return engine_.get();
    }
    AudioOutput* o() {
        if (!out_) throw std::runtime_error("엔진이 이미 종료되었습니다");
        return out_.get();
    }
    bool shutdown(int timeoutMs) {
        bool clean = true;
        if (out_) out_->close();
        out_.reset();
        if (engine_) {
            clean = engine_->shutdown(timeoutMs);
            if (clean) engine_.reset();
            else {
                (void)engine_.release(); // 의도적 누수: 렌더 중인 작업 스레드가 엔진 메모리를 쓰고 있다
                leaked().fetch_add(1);
            }
        }
        return clean;
    }
    bool alive() const { return static_cast<bool>(engine_); }
    static std::atomic<int>& leaked() {
        static std::atomic<int> n{0};
        return n;
    }

private:
    std::unique_ptr<Engine> engine_;
    std::unique_ptr<AudioOutput> out_;
};

} // namespace sonaria
