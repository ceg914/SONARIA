// 최소 재현: C++20 atomic<T>::wait/notify_all만으로 생산자-소비자 동기화. TSan이 이 동기화를
// happens-before로 인식하는지 확인(인식하지 못하면 known gap, 엔진 코드의 실제 결함이 아님).
#include <atomic>
#include <cstdio>
#include <thread>
#include <vector>

std::atomic<uint32_t> gen{0};
int shared_data = 0; // 보호 대상(순수 평범한 int, atomic 아님)

int main() {
    std::atomic<bool> stop{false};
    std::thread worker([&] {
        uint32_t seen = gen.load(std::memory_order_acquire);
        while (true) {
            gen.wait(seen, std::memory_order_acquire);
            seen = gen.load(std::memory_order_acquire);
            if (stop.load(std::memory_order_acquire)) break;
            volatile int x = shared_data; // 읽기(쓰기 스레드가 release 직전에 쓴 값을 본다고 기대)
            (void)x;
        }
    });
    for (int i = 0; i < 20000; ++i) {
        shared_data = i; // 쓰기
        gen.fetch_add(1, std::memory_order_release);
        gen.notify_all();
    }
    stop.store(true, std::memory_order_release);
    gen.fetch_add(1, std::memory_order_release);
    gen.notify_all();
    worker.join();
    std::printf("done, shared_data=%d\n", shared_data);
    return 0;
}
