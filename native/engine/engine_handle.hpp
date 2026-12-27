// 엔진과 장치의 소유권과 종료 순서. pybind11을 쓰지 않아 C++ 시험과 sanitizer가 바인딩과 같은 코드를 볼 수 있다.
// 동시 호출 계약은 docs/ENGINE_CONCURRENCY_CONTRACT.md에 있다.
#pragma once
#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <memory>
#include <mutex>
#include <stdexcept>

#include "device.hpp"
#include "engine.hpp"

namespace sonaria {

// e()와 o()가 주는 Call이 살아 있는 동안은 엔진과 장치를 해제하지 않는다. shutdown()은 새 호출을 거절하고, 진행 중인
// 호출이 모두 돌아온 뒤에 장치 → 작업 스레드 → 엔진 순서로 정리한다(TD-81). 여러 스레드에서 불러도 된다.
// 잠금은 제어 경로에만 있다. 오디오 콜백과 process()는 이 클래스를 거치지 않는다.
class EngineHandle {
public:
    // 진행 중인 호출 하나. 임시 객체로 쓰고 보관하지 않는다: h.e()->renderChunk(...)
    template <class T>
    class Call {
    public:
        Call(EngineHandle& h, T* p) noexcept : h_(h), p_(p) {}
        ~Call() { h_.endCall(); }
        Call(const Call&) = delete;
        Call& operator=(const Call&) = delete;
        T* operator->() const noexcept { return p_; }
        T& operator*() const noexcept { return *p_; }

    private:
        EngineHandle& h_;
        T* p_;
    };

    EngineHandle(double sr, int maxBlock, int ppq) : engine_(std::make_unique<Engine>(sr, maxBlock, ppq)) {
        out_ = std::make_unique<AudioOutput>(*engine_);
    }
    // 다른 스레드가 이 객체의 메서드 안에 있는 동안 해제하면 안 된다(파이썬에서는 호출이 self 참조를 쥐어 지켜진다).
    ~EngineHandle() {
        bool clean = false;
        try {
            clean = shutdown(stopRequested_ ? 0 : 5000); // 이미 실패한 종료는 다시 기다리지 않고 끝났는지만 본다
        } catch (...) {
        }
        if (!clean) { // 의도적 누수: 작업 스레드가 아직 엔진 메모리를 쓰고 있다
            (void)out_.release();
            (void)engine_.release();
            leaked().fetch_add(1);
        }
    }
    EngineHandle(const EngineHandle&) = delete;
    EngineHandle& operator=(const EngineHandle&) = delete;

    Call<Engine> e() {
        beginCall();
        return Call<Engine>(*this, engine_.get());
    }
    Call<AudioOutput> o() {
        beginCall();
        return Call<AudioOutput>(*this, out_.get());
    }

    // 반환: 모두 멈추고 해제했으면 true. 제한 시간 안에 못 끝냈으면 false이고 아무것도 해제하지 않는다. false 뒤에도 새
    // 호출은 거절하며, 다시 불러 이어서 끝낼 수 있다. 겹쳐 부르면 한 번만 해제하고 나머지는 그 결과를 기다린다.
    bool shutdown(int timeoutMs) {
        const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(timeoutMs);
        std::unique_lock<std::mutex> lk(m_);
        if (closed_) return true;
        if (!stopRequested_) {
            stopRequested_ = true;
            engine_->requestStop(); // 오프라인 렌더를 다음 블록 앞에서 멈춘다
        }
        if (!cv_.wait_until(lk, deadline, [&] { return closed_ || (!closing_ && calls_ == 0); })) return false;
        if (closed_) return true;
        closing_ = true;
        lk.unlock();
        bool clean = false;
        try {
            if (out_) out_->close();
            out_.reset();
            const auto left = std::chrono::duration_cast<std::chrono::milliseconds>(deadline - std::chrono::steady_clock::now());
            clean = engine_->shutdown(static_cast<int>(std::max<long long>(0, left.count())));
            if (clean) engine_.reset();
        } catch (...) {
            finishClosing(false);
            throw;
        }
        finishClosing(clean);
        return clean;
    }
    // 종료를 요청받지 않았으면 true
    bool alive() const {
        std::lock_guard<std::mutex> lk(m_);
        return !stopRequested_;
    }
    static std::atomic<int>& leaked() {
        static std::atomic<int> n{0};
        return n;
    }

private:
    void beginCall() {
        std::lock_guard<std::mutex> lk(m_);
        if (stopRequested_) throw std::runtime_error("엔진이 이미 종료되었습니다");
        ++calls_;
    }
    void endCall() noexcept {
        std::lock_guard<std::mutex> lk(m_);
        if (--calls_ == 0 && stopRequested_) cv_.notify_all();
    }
    void finishClosing(bool clean) noexcept {
        std::lock_guard<std::mutex> lk(m_);
        closing_ = false;
        closed_ = clean;
        cv_.notify_all();
    }

    mutable std::mutex m_;
    std::condition_variable cv_;
    int calls_ = 0;              // 진행 중인 호출 수
    bool stopRequested_ = false; // 새 호출을 거절한다. 되돌리지 않는다
    bool closing_ = false;       // 한 스레드가 해제하는 중
    bool closed_ = false;        // 해제를 마침
    std::unique_ptr<Engine> engine_;
    std::unique_ptr<AudioOutput> out_;
};

} // namespace sonaria
