// SONARIA 엔진 벤치마크: 트랙 수·버퍼·동시 발음·작업 스레드 수에 따른 블록 처리 시간과 마감 초과.
// 사용: sonaria_bench <mode offline|null> <tracks> <block> <density> <threads> <seconds> <sf2> <sf3> <harp.sfz> <flute.sfz>
//   density: 트랙마다 한 박에 누르는 화음 음 수(음은 2박 지속 → 트랙당 활성 발음 ≈ 2×density + 릴리스 꼬리)
// 결과: 한 줄 JSON(stdout).
#include "device.hpp"
#include "engine.hpp"

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <thread>
#include <vector>

#if defined(__linux__)
#include <sys/resource.h>
#endif

using namespace sonaria;

namespace {
struct Patch {
    const char* kind;
    int pathIndex; // 0 sf2, 1 sf3, 2 harp, 3 flute
    int program;
    const char* label;
};
const Patch kPatches[] = {{"fluidsynth", 0, 0, "fluidr3_piano"},   {"fluidsynth", 0, 48, "fluidr3_strings"},
                          {"fluidsynth", 0, 19, "fluidr3_organ"},  {"fluidsynth", 1, 48, "musescore_strings_sf3"},
                          {"sfizz", 2, 0, "vsco_harp_sfizz"},      {"sfizz", 3, 0, "vsco_flute_sfizz"},
                          {"liquidsfz", 2, 0, "vsco_harp_liquidsfz"}, {"liquidsfz", 3, 0, "vsco_flute_liquidsfz"}};

double pct(std::vector<double> v, double p) {
    if (v.empty()) return 0.0;
    std::sort(v.begin(), v.end());
    return v[static_cast<size_t>(p * (v.size() - 1))];
}
double maxRssMb() {
#if defined(__linux__)
    rusage ru{};
    getrusage(RUSAGE_SELF, &ru);
    return ru.ru_maxrss / 1024.0;
#else
    return -1.0;
#endif
}
double cpuSeconds() {
#if defined(__linux__)
    rusage ru{};
    getrusage(RUSAGE_SELF, &ru);
    return ru.ru_utime.tv_sec + ru.ru_utime.tv_usec / 1e6 + ru.ru_stime.tv_sec + ru.ru_stime.tv_usec / 1e6;
#else
    return -1.0;
#endif
}
} // namespace

int main(int argc, char** argv) {
    if (argc < 11) {
        std::fprintf(stderr, "usage: %s <offline|null> <tracks> <block> <density> <threads> <seconds> <sf2> <sf3> <harp.sfz> <flute.sfz>\n", argv[0]);
        return 2;
    }
    const std::string mode = argv[1];
    const int tracks = std::atoi(argv[2]);
    const int block = std::atoi(argv[3]);
    const int density = std::atoi(argv[4]);
    const int threads = std::atoi(argv[5]);
    const double seconds = std::atof(argv[6]);
    const std::string paths[4] = {argv[7], argv[8], argv[9], argv[10]};

    const double rss0 = maxRssMb();
    const auto tLoad0 = std::chrono::steady_clock::now();
    Engine e(48000.0, 4096, 960);
    if (threads > 1) e.setWorkerThreads(threads);
    std::vector<TickEvent> ev;
    const int loopTicks = 960 * 4 * 8; // 8마디(16초 @120BPM) 반복
    // liquidsfz를 빌드하지 못한 환경(Windows MSVC)에서는 같은 SFZ를 sfizz로 대신 올리고 결과에 표시한다
    const auto avail = availableBackends();
    const bool hasLiquid = std::find(avail.begin(), avail.end(), "liquidsfz") != avail.end();
    int substituted = 0;
    for (int k = 0; k < tracks; ++k) {
        const Patch& p = kPatches[k % 8];
        BackendConfig c;
        c.kind = p.kind;
        if (c.kind == "liquidsfz" && !hasLiquid) {
            c.kind = "sfizz";
            ++substituted;
        }
        c.path = paths[p.pathIndex];
        c.program = p.program;
        c.polyphony = 256;
        c.offline = mode == "offline";
        const int t = e.addTrack(p.label, c);
        e.setTrackGainDb(t, -18.0f);
        const int base = (p.pathIndex == 3) ? 72 : (p.pathIndex == 2 ? 55 : 48); // 플루트는 음역 안에서
        for (int beat = 0; beat < 32; ++beat) {
            const int64_t tick = beat * 960 + (k * 13) % 97;
            for (int n = 0; n < density; ++n) {
                const int key = base + ((beat * 5 + n * 4 + k * 3) % (p.pathIndex == 3 ? 20 : 30));
                ev.push_back({tick, t, EventType::NoteOn, 0, static_cast<uint8_t>(key), static_cast<uint8_t>(60 + (beat * 7 + n * 11) % 60), 0});
                ev.push_back({tick + 1900, t, EventType::NoteOff, 0, static_cast<uint8_t>(key), 0, 0});
            }
        }
    }
    e.setEvents(ev);
    e.setLoopTicks(0, loopTicks, true);
    const double loadSec = std::chrono::duration<double>(std::chrono::steady_clock::now() - tLoad0).count();
    e.play();

    const double budgetUs = 1e6 * block / 48000.0;
    std::vector<double> us;
    int maxVoices = 0;
    double sumVoices = 0;
    int voiceSamples = 0;
    uint64_t over = 0;
    const double cpu0 = cpuSeconds();
    const auto w0 = std::chrono::steady_clock::now();
    DeviceStats ds;
    if (mode == "offline") {
        std::vector<float> l(block), r(block);
        const int64_t blocks = static_cast<int64_t>(seconds * 48000 / block);
        us.reserve(blocks);
        for (int64_t b = 0; b < blocks; ++b) {
            const auto t0 = std::chrono::steady_clock::now();
            e.process(l.data(), r.data(), block);
            const double d = std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now() - t0).count();
            us.push_back(d);
            if (d > budgetUs) ++over;
            if (b % std::max<int64_t>(1, 48000 / block) == 0) { // 약 1초마다 발음 수
                int v = 0;
                for (const auto& tr : e.tracks()) v += tr.activeVoices;
                maxVoices = std::max(maxVoices, v);
                sumVoices += v;
                ++voiceSamples;
            }
        }
    } else {
        AudioOutput out(e);
        StreamConfig sc;
        sc.null = true;
        sc.framesPerBuffer = block;
        sc.realtimePriority = true;
        out.open(sc);
        out.start();
        const auto end = std::chrono::steady_clock::now() + std::chrono::duration<double>(seconds);
        while (std::chrono::steady_clock::now() < end) {
            std::this_thread::sleep_for(std::chrono::seconds(1));
            int v = 0;
            for (const auto& tr : e.tracks()) v += tr.activeVoices;
            maxVoices = std::max(maxVoices, v);
            sumVoices += v;
            ++voiceSamples;
        }
        out.stop();
        ds = out.stats();
        for (float d : out.durations()) us.push_back(d);
        over = ds.deadlineMisses;
        out.close();
    }
    const double wall = std::chrono::duration<double>(std::chrono::steady_clock::now() - w0).count();
    const double cpu = cpuSeconds() - cpu0;
    const double audioSec = mode == "offline" ? (us.size() * static_cast<double>(block) / 48000.0) : seconds;
    double sum = 0;
    for (double d : us) sum += d;
    const auto st = e.stats();
    std::printf("{\"mode\":\"%s\",\"tracks\":%d,\"block\":%d,\"density\":%d,\"threads\":%d,\"seconds\":%.1f,"
                "\"load_seconds\":%.2f,\"blocks\":%zu,\"budget_us\":%.1f,\"mean_us\":%.1f,\"p50_us\":%.1f,\"p95_us\":%.1f,"
                "\"p99_us\":%.1f,\"max_us\":%.1f,\"over_budget_blocks\":%llu,\"realtime_factor\":%.3f,"
                "\"cpu_seconds\":%.2f,\"cpu_percent_one_core\":%.1f,\"max_voices\":%d,\"mean_voices\":%.1f,"
                "\"rss_start_mb\":%.1f,\"max_rss_mb\":%.1f,\"late_wakeups\":%llu,\"nonfinite\":%llu,\"dropped\":%llu,\"liquidsfz_tracks_as_sfizz\":%d}\n",
                mode.c_str(), tracks, block, density, threads, seconds, loadSec, us.size(), budgetUs,
                us.empty() ? 0.0 : sum / us.size(), pct(us, 0.5), pct(us, 0.95), pct(us, 0.99), pct(us, 1.0),
                static_cast<unsigned long long>(over), mode == "offline" ? (sum / 1e6) / audioSec : -1.0, cpu,
                100.0 * cpu / wall, maxVoices, voiceSamples ? sumVoices / voiceSamples : 0.0, rss0, maxRssMb(),
                static_cast<unsigned long long>(ds.underflowFlags), static_cast<unsigned long long>(st.nonFiniteSamples),
                static_cast<unsigned long long>(st.droppedEvents), substituted);
    return 0;
}
