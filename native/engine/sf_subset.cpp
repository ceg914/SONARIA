#include "sf_subset.hpp"

#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>

namespace sonaria {
namespace {

constexpr size_t kPhdr = 38, kBag = 4, kMod = 10, kGen = 4, kInst = 22, kShdr = 46;
constexpr int kGenInstrument = 41, kGenSampleId = 53;

uint16_t u16(const uint8_t* p) { return static_cast<uint16_t>(p[0] | (p[1] << 8)); }
uint32_t u32(const uint8_t* p) { return p[0] | (p[1] << 8) | (p[2] << 16) | (static_cast<uint32_t>(p[3]) << 24); }
void put16(uint8_t* p, size_t v) {
    p[0] = static_cast<uint8_t>(v & 0xff);
    p[1] = static_cast<uint8_t>((v >> 8) & 0xff);
}
void put32(uint8_t* p, size_t v) {
    put16(p, v & 0xffff);
    put16(p + 2, (v >> 16) & 0xffff);
}

struct Table {
    const uint8_t* data = nullptr;
    size_t count = 0, width = 1;
    const uint8_t* operator[](size_t i) const { return data + i * width; }
};

using Bytes = std::vector<uint8_t>;
void append(Bytes& b, const uint8_t* p, size_t n) { b.insert(b.end(), p, p + n); }

// 모듈레이터가 바꿀 생성기 번호. FluidSynth는 규격(60)을 넘는 번호를 검사하지 않고 배열 밖에 쓴다. 0x8000은 다른 모듈레이터로 잇는 표시다
bool badTarget(const uint8_t* mod) {
    const uint16_t dest = u16(mod + 2);
    return dest > 60 && dest < 0x8000;
}

// 프리셋이나 악기 하나의 존을 옮긴다. link는 oper 생성기의 값(악기 또는 샘플 번호)을 새 번호로 바꾼다.
template <class F>
bool copyZones(const Table& bag, const Table& mod, const Table& gen, size_t b0, size_t b1, int oper, F link, Bytes& obag, Bytes& omod, Bytes& ogen) {
    if (b0 > b1 || b1 >= bag.count) return false;
    for (size_t b = b0; b < b1; ++b) {
        const size_t g0 = u16(bag[b]), g1 = u16(bag[b + 1]), m0 = u16(bag[b] + 2), m1 = u16(bag[b + 1] + 2);
        if (g0 > g1 || g1 >= gen.count || m0 > m1 || m1 >= mod.count) return false;
        uint8_t head[kBag];
        put16(head, ogen.size() / kGen);
        put16(head + 2, omod.size() / kMod);
        append(obag, head, kBag);
        for (size_t m = m0; m < m1; ++m) {
            uint8_t x[kMod];
            std::memcpy(x, mod[m], kMod);
            if (badTarget(x)) { // 순번이 밀리지 않도록 자리는 두고 아무 일도 하지 않게 한다
                put16(x + 2, 60);
                put16(x + 4, 0);
            }
            append(omod, x, kMod);
        }
        for (size_t g = g0; g < g1; ++g) {
            uint8_t x[kGen];
            std::memcpy(x, gen[g], kGen);
            if (u16(x) == oper) {
                const long to = link(u16(x + 2));
                if (to < 0) return false;
                put16(x + 2, static_cast<size_t>(to));
            }
            append(ogen, x, kGen);
        }
    }
    return true;
}

void endZones(Bytes& bag, Bytes& mod, Bytes& gen) { // 표마다 끝을 알리는 항목
    uint8_t head[kBag];
    put16(head, gen.size() / kGen);
    put16(head + 2, mod.size() / kMod);
    append(bag, head, kBag);
    mod.insert(mod.end(), kMod, 0);
    gen.insert(gen.end(), kGen, 0);
}

bool build(const Bytes& src, int bank, int program, SfSubset& out) {
    static const char* const names[9] = {"phdr", "pbag", "pmod", "pgen", "inst", "ibag", "imod", "igen", "shdr"};
    static const size_t widths[9] = {kPhdr, kBag, kMod, kGen, kInst, kBag, kMod, kGen, kShdr};
    Table t[9];
    size_t pos = 12;
    for (int i = 0; i < 9; ++i) {
        if (pos + 8 > src.size() || std::memcmp(&src[pos], names[i], 4) != 0) return false;
        const size_t n = u32(&src[pos + 4]);
        if (n % widths[i] != 0 || n < widths[i] || n > src.size() - pos - 8) return false;
        t[i].data = &src[pos + 8];
        t[i].width = widths[i];
        t[i].count = n / widths[i];
        pos += 8 + n;
    }
    for (int i : {2, 6})
        for (size_t m = 0; m < t[i].count; ++m) out.unsafe = out.unsafe || badTarget(t[i][m]);
    const Table &phdr = t[0], &inst = t[4], &shdr = t[8];
    for (size_t p = 0; p + 1 < phdr.count; ++p) {
        const char* s = reinterpret_cast<const char*>(phdr[p]);
        size_t len = 0;
        while (len < 20 && s[len]) ++len;
        out.presets.emplace_back(u16(phdr[p] + 22) * 128 + u16(phdr[p] + 20), std::string(s, len));
    }

    std::map<size_t, size_t> instNew, sampNew;
    std::vector<size_t> insts, samps;
    auto number = [](std::map<size_t, size_t>& m, std::vector<size_t>& order, size_t limit) {
        return [&m, &order, limit](size_t old) -> long {
            if (old + 1 >= limit) return -1;
            const auto r = m.emplace(old, order.size());
            if (r.second) order.push_back(old);
            return static_cast<long>(r.first->second);
        };
    };
    Bytes o[9];
    for (size_t p = 0; p + 1 < phdr.count; ++p) {
        if (u16(phdr[p] + 20) != program || u16(phdr[p] + 22) != bank) continue;
        uint8_t h[kPhdr];
        std::memcpy(h, phdr[p], kPhdr);
        put16(h + 24, o[1].size() / kBag);
        append(o[0], h, kPhdr);
        if (!copyZones(t[1], t[2], t[3], u16(phdr[p] + 24), u16(phdr[p + 1] + 24), kGenInstrument, number(instNew, insts, inst.count), o[1], o[2], o[3])) return false;
    }
    if (o[0].empty()) return false;
    uint8_t h[kPhdr];
    std::memcpy(h, phdr[phdr.count - 1], kPhdr);
    put16(h + 24, o[1].size() / kBag);
    append(o[0], h, kPhdr);
    endZones(o[1], o[2], o[3]);

    for (size_t k = 0; k <= insts.size(); ++k) {
        const size_t i = k < insts.size() ? insts[k] : inst.count - 1;
        uint8_t x[kInst];
        std::memcpy(x, inst[i], kInst);
        put16(x + 20, o[5].size() / kBag);
        append(o[4], x, kInst);
        if (k < insts.size() &&
            !copyZones(t[5], t[6], t[7], u16(inst[i] + 20), u16(inst[i + 1] + 20), kGenSampleId, number(sampNew, samps, shdr.count), o[5], o[6], o[7])) return false;
    }
    endZones(o[5], o[6], o[7]);

    for (size_t k = 0; k <= samps.size(); ++k) {
        uint8_t x[kShdr];
        std::memcpy(x, shdr[k < samps.size() ? samps[k] : shdr.count - 1], kShdr);
        const auto to = sampNew.find(u16(x + 42)); // 스테레오 짝. 남지 않은 샘플이면 0(FluidSynth는 이 값을 소리에 쓰지 않는다)
        put16(x + 42, to == sampNew.end() ? 0 : to->second);
        append(o[8], x, kShdr);
    }

    Bytes& b = out.tail;
    append(b, src.data(), 12);
    for (int i = 0; i < 9; ++i) {
        uint8_t n[4];
        put32(n, o[i].size());
        append(b, reinterpret_cast<const uint8_t*>(names[i]), 4);
        append(b, n, 4);
        append(b, o[i].data(), o[i].size());
    }
    put32(&b[4], b.size() - 8);
    return true;
}

} // namespace

SfSubset makeSfSubset(const std::string& path, int bank, int program) {
    SfSubset out;
    out.path = path;
    std::ifstream f(std::filesystem::u8path(path), std::ios::binary | std::ios::ate);
    const int64_t size = f ? static_cast<int64_t>(f.tellg()) : -1;
    uint8_t h[12];
    auto at = [&](int64_t pos) {
        f.seekg(pos);
        return static_cast<bool>(f.read(reinterpret_cast<char*>(h), 12));
    };
    if (size < 12 || !at(0) || std::memcmp(h, "RIFF", 4) != 0 || std::memcmp(h + 8, "sfbk", 4) != 0) return out;
    // FluidSynth처럼 INFO, sdta, pdta가 빈틈없이 이어진 파일만 다룬다
    int64_t pos = 12;
    for (const char* want : {"INFO", "sdta", "pdta"}) {
        if (!at(pos) || std::memcmp(h, "LIST", 4) != 0 || std::memcmp(h + 8, want, 4) != 0) return out;
        const int64_t n = 8 + static_cast<int64_t>(u32(h + 4));
        if (n < 12 || n > size - pos) return out;
        if (want[0] != 'p') {
            pos += n;
            continue;
        }
        Bytes src(static_cast<size_t>(n));
        f.seekg(pos);
        if (!f.read(reinterpret_cast<char*>(src.data()), n)) return out;
        out.tailPos = pos;
        if (!build(src, bank, program, out)) out.tail.clear();
    }
    return out;
}

} // namespace sonaria
