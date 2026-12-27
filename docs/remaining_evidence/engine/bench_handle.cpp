// EngineHandle 잠금 비용: e()를 잡았다 놓는 시간. 경쟁 스레드 0·1·3개. 표본 하나 = 호출 1회(steady_clock 두 번 포함).
#include "engine_handle.hpp"
#include <cstdio>
#include <thread>
#include <vector>
using clk = std::chrono::steady_clock;
static void report(const char* name, std::vector<double>& v) {
    std::sort(v.begin(), v.end());
    auto q = [&](double p) { return v[static_cast<size_t>(p * (v.size() - 1))]; };
    std::printf("{\"case\":\"%s\",\"n\":%zu,\"p50_ns\":%.0f,\"p95_ns\":%.0f,\"p99_ns\":%.0f,\"max_ns\":%.0f}\n", name, v.size(), q(.5), q(.95), q(.99), v.back());
}
int main() {
    const size_t N = 1000000;
    std::vector<double> v(N);
    auto ns = [](clk::duration d) { return std::chrono::duration<double, std::nano>(d).count(); };
    for (size_t i = 0; i < N; ++i) { auto a = clk::now(); v[i] = ns(clk::now() - a); }
    report("clock_only", v);
    for (int others : {0, 1, 3}) {
        sonaria::EngineHandle h(48000.0, 4096, 960);
        std::atomic<bool> stop{false};
        std::vector<std::thread> th;
        for (int k = 0; k < others; ++k) th.emplace_back([&] { while (!stop) { auto c = h.e(); (void)c; } });
        for (size_t i = 0; i < N; ++i) { auto a = clk::now(); { auto c = h.e(); (void)c; } v[i] = ns(clk::now() - a); }
        stop = true; for (auto& t : th) t.join();
        char nm[32]; std::snprintf(nm, sizeof nm, "contenders_%d", others); report(nm, v);
        h.shutdown(5000);
    }
}
