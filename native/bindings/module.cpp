// pybind11 바인딩. 같은 소스로 제품 모듈(sonaria_native)과 STEP 0 호환 모듈(sonaria_poc)을 만든다(모듈 이름은 CMake가 지정).
// Python 예외로 C++ 오류를 전파하고, 긴 작업은 GIL을 놓는다.
#include "../engine/device.hpp"
#include "../engine/engine.hpp"
#include "../engine/engine_handle.hpp"

#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <atomic>
#include <memory>

#ifndef SONARIA_MODULE_NAME
#define SONARIA_MODULE_NAME sonaria_native
#endif
#ifndef SONARIA_SOURCE_HASH
#define SONARIA_SOURCE_HASH "unknown"
#endif
#define SONARIA_STR2(x) #x
#define SONARIA_STR(x) SONARIA_STR2(x)

namespace py = pybind11;
using namespace sonaria;

namespace {

py::dict infoToDict(const BackendInfo& i) {
    py::dict d;
    d["engine"] = i.engine;
    d["engine_version"] = i.engineVersion;
    d["source_path"] = i.sourcePath;
    d["sample_accurate_events"] = i.sampleAccurateEvents;
    d["latency_samples"] = i.latencySamples;
    d["features"] = i.features;
    d["unknown_opcodes"] = i.unknownOpcodes;
    d["presets"] = i.presets;
    d["key_labels"] = i.keyLabels;
    return d;
}

// 소유권과 종료 순서는 EngineHandle이 맡는다. 여기서는 종료하는 동안 GIL을 놓는 일만 더한다.
// 엔진·백엔드 해제(악기 수십 개면 100 ms 이상)도 GIL 밖에서 한다. 엔진은 파이썬 객체를 갖지 않는다.
// STEP 2 S2-11h 첫 실행: 렌더가 끝날 때 GIL을 잡은 채 117 ms 동안 해제해 GUI 타이머 간격이 116.8 ms까지 벌어졌다.
class PyEngine : public EngineHandle {
public:
    using EngineHandle::EngineHandle;
    ~PyEngine() {
        try {
            shutdown(5000);
        } catch (...) {
        }
    }
    bool shutdown(int timeoutMs) {
        py::gil_scoped_release r;
        return EngineHandle::shutdown(timeoutMs);
    }
};

std::vector<TickEvent> parseEvents(const py::list& events) {
    std::vector<TickEvent> v;
    v.reserve(events.size());
    for (auto item : events) {
        auto t = item.cast<py::tuple>();
        if (t.size() < 6) throw std::invalid_argument("이벤트는 (tick, track, type, channel, data1, data2[, bend]) 형식이어야 합니다");
        TickEvent e;
        e.tick = t[0].cast<int64_t>();
        e.track = t[1].cast<int>();
        const std::string type = t[2].cast<std::string>();
        if (type == "on") e.type = EventType::NoteOn;
        else if (type == "off") e.type = EventType::NoteOff;
        else if (type == "cc") e.type = EventType::Controller;
        else if (type == "bend") e.type = EventType::PitchBend;
        else throw std::invalid_argument("알 수 없는 이벤트 타입: " + type);
        const int ch = t[3].cast<int>(), d1 = t[4].cast<int>(), d2 = t[5].cast<int>();
        if (ch < 0 || ch > 15 || d1 < 0 || d1 > 127 || d2 < 0 || d2 > 127)
            throw std::invalid_argument("MIDI 값 범위를 벗어났습니다");
        e.channel = static_cast<uint8_t>(ch);
        e.data1 = static_cast<uint8_t>(d1);
        e.data2 = static_cast<uint8_t>(d2);
        e.bend = t.size() > 6 ? t[6].cast<int32_t>() : 0;
        v.push_back(e);
    }
    return v;
}

py::dict statsToDict(const EngineStats& s) {
    py::dict d;
    d["blocks"] = s.blocks;
    d["frames"] = s.framesProcessed;
    d["dropped_events"] = s.droppedEvents;
    d["non_finite_samples"] = s.nonFiniteSamples;
    d["clipped_samples"] = s.clippedSamples;
    d["retriggers"] = s.retriggers;
    d["releases_sent"] = s.releasesSent;
    d["master_peak"] = s.masterPeak;
    d["late_dispatches"] = s.lateDispatches;
    d["pending_overflow"] = s.pendingOverflow;
    d["note_ons_sent"] = s.noteOnsSent;
    d["note_offs_sent"] = s.noteOffsSent;
    d["skipped_past_events"] = s.skippedPastEvents;
    d["timeline_swaps_playing"] = s.timelineSwapsPlaying;
    d["worker_deadline_misses"] = s.workerDeadlineMisses;
    d["track_blocks_dropped"] = s.trackBlocksDropped;
    d["worker_timeouts"] = s.workerTimeouts;
    d["held_notes"] = s.heldNotes;
    return d;
}

py::dict deviceStatsToDict(const DeviceStats& s) {
    py::dict d;
    d["backend"] = s.backend;
    d["device_name"] = s.deviceName;
    d["host_api"] = s.hostApi;
    d["requested_sample_rate"] = s.requestedSampleRate;
    d["actual_sample_rate"] = s.actualSampleRate;
    d["requested_frames"] = s.requestedFrames;
    d["min_callback_frames"] = s.minCallbackFrames;
    d["max_callback_frames"] = s.maxCallbackFrames;
    d["reported_output_latency"] = s.reportedOutputLatency;
    d["callbacks"] = s.callbacks;
    d["underflow_flags"] = s.underflowFlags;
    d["deadline_misses"] = s.deadlineMisses;
    d["max_callback_us"] = s.maxCallbackUs;
    d["p50_callback_us"] = s.p50CallbackUs;
    d["p95_callback_us"] = s.p95CallbackUs;
    d["p99_callback_us"] = s.p99CallbackUs;
    d["mean_callback_us"] = s.meanCallbackUs;
    d["budget_us"] = s.budgetUs;
    d["cpu_load"] = s.cpuLoad;
    d["running"] = s.running;
    d["stream_active"] = s.streamActive;
    d["last_error"] = s.lastError;
    d["realtime_priority_applied"] = s.realtimePriorityApplied;
    d["finished"] = s.finished;
    d["last_callback_age_ms"] = s.lastCallbackAgeMs;
    d["faults_injected"] = s.faultsInjected;
    return d;
}

py::array_t<float> toArray2(const std::vector<float>& v) {
    py::array_t<float> a({static_cast<py::ssize_t>(v.size() / 2), py::ssize_t(2)});
    if (!v.empty()) std::memcpy(a.mutable_data(), v.data(), v.size() * sizeof(float));
    return a;
}

} // namespace

PYBIND11_MODULE(SONARIA_MODULE_NAME, m) {
    m.doc() = "SONARIA 네이티브 오디오 엔진(STEP 2). sonaria_poc는 STEP 0 회귀 시험용 같은 소스 호환 모듈";
    registerBuiltinEffects(); // 모듈을 불러올 때 한 번(이펙터 타입 레지스트리, STEP 2 ADDENDUM)
    m.def("build_info", [] {
        py::dict d;
        d["module"] = SONARIA_STR(SONARIA_MODULE_NAME);
        d["source_hash"] = SONARIA_SOURCE_HASH;
        d["engine_api"] = 2;
#if defined(_MSC_VER)
        d["compiler"] = std::string("MSVC ") + std::to_string(_MSC_VER);
#elif defined(__clang__)
        d["compiler"] = std::string("clang ") + __clang_version__;
#elif defined(__GNUC__)
        d["compiler"] = std::string("gcc ") + __VERSION__;
#endif
        d["leaked_engines"] = EngineHandle::leaked().load();
        return d;
    });
    m.def("available_backends", &availableBackends);
    // ---- 이펙터 타입 레지스트리(STEP 2 ADDENDUM). 파이썬 쪽 레지스트리(core)와 이 목록이 일치하는지는
    // S2A 시험이 확인한다(엔진이 실제로 인식하는 타입만 known_effect_types에 나온다).
    m.def("known_effect_types", [] { return knownEffectTypes(); });
    m.def("effect_capabilities", [](const std::string& typeId) {
        const EffectCapabilities c = effectCapabilities(typeId);
        py::dict d;
        d["type_id"] = c.typeId;
        d["latency_samples"] = c.latencySamples;
        d["tail_policy"] = c.tail == TailPolicy::None ? "none" : c.tail == TailPolicy::Fixed ? "fixed" : "infinite";
        d["tail_samples"] = c.tailSamples;
        d["rt_safe"] = c.rtSafe;
        d["deterministic"] = c.deterministic;
        d["min_channels"] = c.minChannels;
        d["max_channels"] = c.maxChannels;
        d["known"] = hasEffectType(typeId);
        return d;
    });
    m.def("effect_param_decls", [](const std::string& typeId) {
        py::list out;
        for (const auto& p : effectParamDecls(typeId)) {
            py::dict d;
            d["name"] = p.name;
            d["default"] = p.defaultValue;
            d["min"] = p.minValue;
            d["max"] = p.maxValue;
            out.append(d);
        }
        return out;
    });
    m.def("portaudio_version", &AudioOutput::portAudioVersion);
    m.def("list_devices", [] {
        py::list out;
        for (const auto& d : AudioOutput::listDevices()) {
            py::dict x;
            x["index"] = d.index;
            x["name"] = d.name;
            x["host_api"] = d.hostApi;
            x["max_output_channels"] = d.maxOutputChannels;
            x["default_sample_rate"] = d.defaultSampleRate;
            x["default_low_latency"] = d.defaultLowLatency;
            x["default_high_latency"] = d.defaultHighLatency;
            x["is_default_output"] = d.isDefaultOutput;
            x["host_api_index"] = d.hostApiIndex;
            x["host_api_type"] = d.hostApiType;
            x["is_host_api_default_output"] = d.isHostApiDefaultOutput;
            out.append(x);
        }
        return out;
    });
    m.def("host_apis", [] {
        py::list out;
        for (const auto& h : AudioOutput::hostApis()) {
            py::dict x;
            x["index"] = h.index;
            x["type"] = h.type;
            x["name"] = h.name;
            x["default_output_device"] = h.defaultOutputDevice;
            x["device_count"] = h.deviceCount;
            out.append(x);
        }
        return out;
    });
    m.def("probe_formats", [](int index, const std::vector<double>& rates, int frames) {
        std::vector<FormatSupport> v;
        {
            py::gil_scoped_release r;
            v = AudioOutput::probeFormats(index, rates, frames);
        }
        py::list out;
        for (const auto& f : v) {
            py::dict x;
            x["sample_rate"] = f.sampleRate;
            x["supported"] = f.supported;
            x["error"] = f.error;
            out.append(x);
        }
        return out;
    }, py::arg("index"), py::arg("rates"), py::arg("frames_per_buffer") = 256);
    m.def("write_wav", [](const std::string& path, py::array_t<float, py::array::c_style | py::array::forcecast> data,
                          int sampleRate, const std::string& format) {
        if (data.ndim() != 2 || data.shape(1) != 2) throw std::invalid_argument("data는 (frames, 2) float32 배열이어야 합니다");
        std::vector<float> v(data.data(), data.data() + data.size());
        py::gil_scoped_release r;
        writeWav(path, v, 2, sampleRate, format);
    });

    // module_local: 같은 소스로 만든 두 모듈(sonaria_native·sonaria_poc)을 한 프로세스에서 불러와도 타입 등록이 겹치지 않게
    // (MSVC는 "type Engine is already registered" ImportError, STEP 2 Windows CI S2-04a)
    py::class_<PyEngine>(m, "Engine", py::module_local())
        .def(py::init<double, int, int>(), py::arg("sample_rate") = 48000.0, py::arg("max_block") = 4096,
             py::arg("ppq") = 960)
        .def_property_readonly("alive", &PyEngine::alive)
        .def_property_readonly("sample_rate", [](PyEngine& p) { return p.e()->sampleRate(); })
        .def("add_track",
             [](PyEngine& p, const std::string& name, const std::string& kind, const std::string& path, int bank,
                int program, int polyphony, bool offline, const std::string& quality) {
                 if (quality != "standard" && quality != "high")
                     throw std::invalid_argument("quality는 standard 또는 high여야 합니다");
                 BackendConfig c;
                 c.kind = kind;
                 c.path = path;
                 c.bank = bank;
                 c.program = program;
                 c.polyphony = polyphony;
                 c.offline = offline;
                 c.highQualityOffline = quality == "high";
                 py::gil_scoped_release r;
                 return p.e()->addTrack(name, c);
             },
             py::arg("name"), py::arg("kind"), py::arg("path") = "", py::arg("bank") = 0, py::arg("program") = 0,
             py::arg("polyphony") = 256, py::arg("offline") = false, py::arg("quality") = "standard")
        .def("remove_track", [](PyEngine& p, int id) { py::gil_scoped_release r; p.e()->removeTrack(id); })
        .def("tracks",
             [](PyEngine& p) {
                 py::list out;
                 for (const auto& t : p.e()->tracks()) {
                     py::dict d;
                     d["id"] = t.id;
                     d["name"] = t.name;
                     d["info"] = infoToDict(t.info);
                     d["gain_db"] = t.gainDb;
                     d["pan"] = t.pan;
                     d["mute"] = t.mute;
                     d["peak"] = t.peak;
                     d["active_voices"] = t.activeVoices;
                     py::dict sf;
                     sf["missing"] = t.sampleFailures.missing;
                     sf["unread"] = t.sampleFailures.unread;
                     sf["file"] = t.sampleFailures.file;
                     d["sample_failures"] = sf;
                     d["compensation_enabled"] = t.compensationEnabled;
                     d["compensation_max"] = t.compensationMax;
                     d["controller_shift"] = t.controllerShift;
                     out.append(d);
                 }
                 return out;
             })
        .def("set_track_gain_db", [](PyEngine& p, int id, float db) { p.e()->setTrackGainDb(id, db); })
        .def("set_track_pan", [](PyEngine& p, int id, float pan) { p.e()->setTrackPan(id, pan); })
        .def("set_track_mute", [](PyEngine& p, int id, bool m) { p.e()->setTrackMute(id, m); })
        .def("set_master_gain_db", [](PyEngine& p, float db) { p.e()->setMasterGainDb(db); })
        .def("set_track_compensation",
             [](PyEngine& p, int id, const std::vector<int32_t>& table, bool enabled, int32_t controllerShift) {
                 py::gil_scoped_release r;
                 p.e()->setTrackCompensation(id, table, enabled, controllerShift);
             },
             py::arg("track"), py::arg("table"), py::arg("enabled") = true, py::arg("controller_shift") = -1)
        // ---- 인서트 이펙터 체인(STEP 2 ADDENDUM). spec: [(type_id, instance_id), ...] 순서가 처리 순서.
        // ---- 버스·센드(STEP 8). routes: [(track, output 또는 -1, [(target, dB, 페이더 앞인가), ...]), ...]
        .def("set_routing",
             [](PyEngine& p, const std::vector<std::tuple<int, int, std::vector<std::tuple<int, float, bool>>>>& routes) {
                 std::vector<Engine::RouteSpec> v;
                 for (const auto& [track, output, sends] : routes) {
                     Engine::RouteSpec s{track, output, {}};
                     for (const auto& [target, db, pre] : sends) s.sends.push_back({target, db, pre});
                     v.push_back(std::move(s));
                 }
                 py::gil_scoped_release r;
                 p.e()->setRouting(v);
             })
        .def("set_send_level", [](PyEngine& p, int track, int target, float db) { py::gil_scoped_release r; return p.e()->setSendLevel(track, target, db); })
        .def_property_readonly("output_latency", [](PyEngine& p) { py::gil_scoped_release r; return p.e()->outputLatency(); })
        .def("track_latency", [](PyEngine& p, int id) { py::gil_scoped_release r; return p.e()->trackLatency(id); })
        .def("take_reduction", [](PyEngine& p, int id, const std::string& inst) { py::gil_scoped_release r; return p.e()->takeReduction(id, inst); })
        .def("set_effect_resource",
             [](PyEngine& p, int id, const std::string& inst, py::array_t<float, py::array::c_style | py::array::forcecast> data) {
                 if (data.ndim() != 2 || data.shape(1) != 2) throw std::invalid_argument("응답은 (프레임, 2) 모양이어야 합니다");
                 std::vector<float> v(data.data(), data.data() + data.size());
                 py::gil_scoped_release r;
                 return p.e()->setEffectResource(id, inst, v);
             })
        .def("set_track_effect_chain",
             [](PyEngine& p, int id, const std::vector<std::pair<std::string, std::string>>& spec) {
                 std::vector<EffectSpec> v;
                 v.reserve(spec.size());
                 for (const auto& s : spec) v.push_back(EffectSpec{s.first, s.second});
                 py::gil_scoped_release r;
                 p.e()->setTrackEffectChain(id, v);
             })
        .def("set_master_effect_chain",
             [](PyEngine& p, const std::vector<std::pair<std::string, std::string>>& spec) {
                 std::vector<EffectSpec> v;
                 v.reserve(spec.size());
                 for (const auto& s : spec) v.push_back(EffectSpec{s.first, s.second});
                 py::gil_scoped_release r;
                 p.e()->setMasterEffectChain(v);
             })
        .def("set_track_effect_param",
             [](PyEngine& p, int id, const std::string& inst, const std::string& param, float value) {
                 py::gil_scoped_release r;
                 return p.e()->setTrackEffectParam(id, inst, param, value);
             })
        .def("set_master_effect_param",
             [](PyEngine& p, const std::string& inst, const std::string& param, float value) {
                 py::gil_scoped_release r;
                 return p.e()->setMasterEffectParam(inst, param, value);
             })
        .def("set_track_effect_enabled",
             [](PyEngine& p, int id, const std::string& inst, bool on) {
                 py::gil_scoped_release r;
                 return p.e()->setTrackEffectEnabled(id, inst, on);
             })
        .def("set_master_effect_enabled",
             [](PyEngine& p, const std::string& inst, bool on) {
                 py::gil_scoped_release r;
                 return p.e()->setMasterEffectEnabled(inst, on);
             })
        .def("track_effect_chain",
             [](PyEngine& p, int id) {
                 py::list out;
                 for (const auto& s : p.e()->trackEffectChain(id)) out.append(py::make_tuple(s.typeId, s.instanceId));
                 return out;
             })
        .def("master_effect_chain",
             [](PyEngine& p) {
                 py::list out;
                 for (const auto& s : p.e()->masterEffectChain()) out.append(py::make_tuple(s.typeId, s.instanceId));
                 return out;
             })
        .def("track_effect_param",
             [](PyEngine& p, int id, const std::string& inst, const std::string& param) {
                 return p.e()->trackEffectParam(id, inst, param);
             })
        .def("master_effect_param",
             [](PyEngine& p, const std::string& inst, const std::string& param) {
                 return p.e()->masterEffectParam(inst, param);
             })
        .def("track_effect_enabled", [](PyEngine& p, int id, const std::string& inst) { return p.e()->trackEffectEnabled(id, inst); })
        .def("master_effect_enabled", [](PyEngine& p, const std::string& inst) { return p.e()->masterEffectEnabled(inst); })
        .def_property_readonly("preroll_samples", [](PyEngine& p) { return p.e()->prerollSamples(); })
        .def("events",
             [](PyEngine& p) {
                 py::list out;
                 for (const auto& e : p.e()->events()) {
                     const char* t = e.type == EventType::NoteOn ? "on" : e.type == EventType::NoteOff ? "off"
                                     : e.type == EventType::Controller ? "cc" : "bend";
                     out.append(py::make_tuple(e.tick, e.track, t, e.channel, e.data1, e.data2, e.bend));
                 }
                 return out;
             })
        .def("set_worker_threads", [](PyEngine& p, int n) { py::gil_scoped_release r; p.e()->setWorkerThreads(n); })
        .def_property_readonly("worker_threads", [](PyEngine& p) { return p.e()->workerThreads(); })
        .def("render_from",
             [](PyEngine& p, int64_t start, int64_t frames, int block) {
                 std::vector<float> v;
                 {
                     py::gil_scoped_release r;
                     v = p.e()->renderFrom(start, frames, block);
                 }
                 py::array_t<float> a({static_cast<py::ssize_t>(v.size() / 2), py::ssize_t(2)});
                 std::memcpy(a.mutable_data(), v.data(), v.size() * sizeof(float));
                 return a;
             },
             py::arg("start_sample"), py::arg("frames"), py::arg("block") = 512)
        .def("set_tempo_map",
             [](PyEngine& p, const std::vector<std::pair<int64_t, double>>& pts) {
                 std::vector<TempoPoint> v;
                 for (auto& x : pts) v.push_back({x.first, x.second});
                 py::gil_scoped_release r;
                 p.e()->setTempoMap(v);
             })
        .def("tick_to_sample", [](PyEngine& p, int64_t t) { return p.e()->tempoMap().tickToSample(t); })
        .def("tick_to_sample_exact", [](PyEngine& p, int64_t t) { return p.e()->tempoMap().tickToSampleExact(t); })
        .def("sample_to_tick", [](PyEngine& p, int64_t s) { return p.e()->tempoMap().sampleToTick(s); })
        .def("set_events",
             [](PyEngine& p, const py::list& events) {
                 auto v = parseEvents(events);
                 py::gil_scoped_release r;
                 p.e()->setEvents(v);
             })
        // 큰 이벤트 목록용(STEP 2): 열 배열(int64 tick, int32 track, int8 type 0=off 1=cc 2=bend 3=on, uint8 ch·d1·d2,
        // int32 bend). 파이썬 객체를 하나씩 읽지 않으므로 GIL을 짧게만 잡는다(GUI 응답성, S1-08).
        .def("set_events_arrays",
             [](PyEngine& p, py::array_t<int64_t, py::array::c_style | py::array::forcecast> tick,
                py::array_t<int32_t, py::array::c_style | py::array::forcecast> track,
                py::array_t<int8_t, py::array::c_style | py::array::forcecast> type,
                py::array_t<uint8_t, py::array::c_style | py::array::forcecast> ch,
                py::array_t<uint8_t, py::array::c_style | py::array::forcecast> d1,
                py::array_t<uint8_t, py::array::c_style | py::array::forcecast> d2,
                py::array_t<int32_t, py::array::c_style | py::array::forcecast> bend) {
                 const py::ssize_t n = tick.size();
                 if (track.size() != n || type.size() != n || ch.size() != n || d1.size() != n || d2.size() != n ||
                     bend.size() != n)
                     throw std::invalid_argument("이벤트 열 배열의 길이가 서로 다릅니다");
                 const int64_t* t = tick.data();
                 const int32_t* tr = track.data();
                 const int8_t* ty = type.data();
                 const uint8_t *c = ch.data(), *a = d1.data(), *b = d2.data();
                 const int32_t* be = bend.data();
                 py::gil_scoped_release r;
                 std::vector<TickEvent> v(static_cast<size_t>(n));
                 for (py::ssize_t i = 0; i < n; ++i) {
                     if (ty[i] < 0 || ty[i] > 3) throw std::invalid_argument("알 수 없는 이벤트 타입 번호");
                     if (c[i] > 15 || a[i] > 127 || b[i] > 127) throw std::invalid_argument("MIDI 값 범위를 벗어났습니다");
                     v[i] = TickEvent{t[i], tr[i], static_cast<EventType>(ty[i]), c[i], a[i], b[i], be[i]};
                 }
                 p.e()->setEvents(v);
             })
        .def("play",
             [](PyEngine& p, int beats, double beatSamples, int beatsPerBar, int clickTrack) {
                 if (beats <= 0) {
                     p.e()->play();
                     return;
                 }
                 Engine::CountIn ci;
                 ci.beats = beats;
                 ci.beatSamples = beatSamples;
                 ci.beatsPerBar = beatsPerBar;
                 ci.clickTrack = clickTrack;
                 p.e()->play(ci);
             },
             py::arg("count_in_beats") = 0, py::arg("beat_samples") = 0.0, py::arg("beats_per_bar") = 4,
             py::arg("click_track") = -1)
        .def("stop", [](PyEngine& p) { p.e()->stop(); })
        .def("seek_tick", [](PyEngine& p, int64_t t) { p.e()->seekTick(t); })
        .def("seek_sample", [](PyEngine& p, int64_t s) { p.e()->seekSample(s); })
        .def("set_loop_ticks", [](PyEngine& p, int64_t a, int64_t b, bool on) { p.e()->setLoopTicks(a, b, on); })
        .def("live_note",
             [](PyEngine& p, int track, int key, int vel, bool on, int64_t duration) {
                 p.e()->liveNote(track, key, vel, on, duration);
             },
             py::arg("track"), py::arg("key"), py::arg("velocity"), py::arg("on"), py::arg("duration_samples") = 0)
        .def("set_metronome", [](PyEngine& p, int track, bool on) { p.e()->setMetronome(track, on); })
        .def("clear_all", [](PyEngine& p) { py::gil_scoped_release r; p.e()->clearAll(); })
        .def("meters",
             [](PyEngine& p) {
                 auto m = p.e()->meters();
                 py::dict tracks;
                 for (int i = 0; i < kMaxTracks; ++i)
                     if (m.present[i]) tracks[py::int_(i)] = py::make_tuple(m.trackPeak[i * 2], m.trackPeak[i * 2 + 1]);
                 py::dict d;
                 d["tracks"] = tracks;
                 d["master"] = py::make_tuple(m.masterL, m.masterR);
                 py::dict rms;
                 for (int i = 0; i < kMaxTracks; ++i)
                     if (m.present[i]) rms[py::int_(i)] = m.trackRms[i];
                 d["rms"] = rms;
                 d["master_rms"] = m.masterRms;
                 d["true_peak"] = m.masterTruePeak;
                 d["loudness_blocks"] = m.loudness;
                 return d;
             })
        .def("load_audio_buffer",
             [](PyEngine& p, int id, py::array_t<float, py::array::c_style | py::array::forcecast> data) {
                 if (data.ndim() == 1) {
                     std::vector<float> v(data.data(), data.data() + data.size());
                     py::gil_scoped_release r;
                     p.e()->loadAudioBuffer(id, std::move(v), 1);
                 } else if (data.ndim() == 2 && (data.shape(1) == 1 || data.shape(1) == 2)) {
                     std::vector<float> v(data.data(), data.data() + data.size());
                     const int ch = static_cast<int>(data.shape(1));
                     py::gil_scoped_release r;
                     p.e()->loadAudioBuffer(id, std::move(v), ch);
                 } else {
                     throw std::invalid_argument("오디오 데이터는 (frames,) 또는 (frames, 1|2) float32 배열이어야 합니다");
                 }
             })
        .def("unload_audio_buffer", [](PyEngine& p, int id) { p.e()->unloadAudioBuffer(id); })
        .def("set_audio_regions",
             [](PyEngine& p, const py::list& regions) {
                 std::vector<Engine::RegionSpec> v;
                 for (auto item : regions) {
                     auto t = item.cast<py::tuple>();
                     if (t.size() != 6)
                         throw std::invalid_argument("오디오 클립은 (track, start_tick, length_samples, source_offset, gain_db, buffer_id) 형식이어야 합니다");
                     Engine::RegionSpec r;
                     r.track = t[0].cast<int>();
                     r.startTick = t[1].cast<int64_t>();
                     r.length = t[2].cast<int64_t>();
                     r.sourceOffset = t[3].cast<int64_t>();
                     r.gainDb = t[4].cast<float>();
                     r.bufferId = t[5].cast<int>();
                     v.push_back(r);
                 }
                 py::gil_scoped_release r;
                 p.e()->setAudioRegions(v);
             })
        .def("set_automation",
             [](PyEngine& p, const py::list& lanes) { // (track, "gain_db"/"pan", 직선인가, [(tick, 값)])
                 std::vector<Engine::AutomationSpec> v;
                 for (auto item : lanes) {
                     auto t = item.cast<py::tuple>();
                     if (t.size() != 4) throw std::invalid_argument("자동화는 (track, parameter, linear, points) 형식이어야 합니다");
                     const auto what = t[1].cast<std::string>();
                     Engine::AutomationSpec a;
                     if (what.starts_with("fx:")) { // "fx:<인스턴스>:<파라미터>"
                         const auto k = what.rfind(':');
                         if (k <= 3) throw std::invalid_argument("이펙터 자동화 대상이 올바르지 않습니다: " + what);
                         a.inst = what.substr(3, k - 3);
                         a.param = what.substr(k + 1);
                     } else if (what.starts_with("send:")) { // "send:<엔진 트랙 번호>"
                         a.sendTo = std::stoi(what.substr(5));
                     } else if (what != "gain_db" && what != "pan") {
                         throw std::invalid_argument("지원하지 않는 자동화 대상: " + what);
                     }
                     a.track = t[0].cast<int>();
                     a.pan = what == "pan";
                     a.linear = t[2].cast<bool>();
                     a.points = t[3].cast<std::vector<std::pair<int64_t, float>>>();
                     v.push_back(std::move(a));
                 }
                 py::gil_scoped_release r;
                 p.e()->setAutomation(v);
             })
        .def("set_deadline_policy", [](PyEngine& p, bool force, double fraction) { p.e()->setDeadlinePolicy(force, fraction); },
             py::arg("force"), py::arg("fraction") = 0.75)
        .def("set_worker_realtime", [](PyEngine& p, bool on) { p.e()->setWorkerRealtime(on); })
        .def_property_readonly("worker_realtime_applied", [](PyEngine& p) { return p.e()->workerRealtimeApplied(); })
        .def_property_readonly("ppq", [](PyEngine& p) { return p.e()->ppq(); })
        .def_property_readonly("max_block", [](PyEngine& p) { return p.e()->maxBlock(); })
        .def("render_chunk",
             [](PyEngine& p, int64_t frames, int block, const std::vector<int>& stemTracks) {
                 std::vector<float> master(static_cast<size_t>(frames) * 2);
                 std::vector<std::vector<float>> stems;
                 {
                     py::gil_scoped_release r;
                     p.e()->renderChunk(master.data(), frames, block, stemTracks, stemTracks.empty() ? nullptr : &stems);
                 }
                 py::list st;
                 for (const auto& x : stems) st.append(toArray2(x));
                 return py::make_tuple(toArray2(master), st);
             },
             py::arg("frames"), py::arg("block") = 512, py::arg("stem_tracks") = std::vector<int>{})
        .def("inject_device_fault", [](PyEngine& p, const std::string& kind, int us, int count) { p.o()->injectFault(kind, us, count); },
             py::arg("kind"), py::arg("us") = 0, py::arg("count") = 0)
        .def_property_readonly("device_open", [](PyEngine& p) { return p.o()->isOpen(); })
        .def("panic", [](PyEngine& p) { p.e()->panic(); })
        .def_property_readonly("position", [](PyEngine& p) { return p.e()->positionSamples(); })
        .def_property_readonly("playing", [](PyEngine& p) { return p.e()->isPlaying(); })
        .def("stats", [](PyEngine& p) { return statsToDict(p.e()->stats()); })
        .def("reset_stats", [](PyEngine& p) { p.e()->resetStats(); })
        .def("render",
             [](PyEngine& p, int64_t frames, int block) {
                 std::vector<float> v;
                 {
                     py::gil_scoped_release r;
                     v = p.e()->renderOffline(frames, block);
                 }
                 py::array_t<float> a({static_cast<py::ssize_t>(frames), py::ssize_t(2)});
                 std::memcpy(a.mutable_data(), v.data(), v.size() * sizeof(float));
                 return a;
             },
             py::arg("frames"), py::arg("block") = 512)
        .def("enable_capture", [](PyEngine& p, int64_t frames) { p.e()->enableCapture(frames); })
        .def("take_capture",
             [](PyEngine& p) {
                 std::vector<float> v = p.e()->takeCapture();
                 py::array_t<float> a({static_cast<py::ssize_t>(v.size() / 2), py::ssize_t(2)});
                 std::memcpy(a.mutable_data(), v.data(), v.size() * sizeof(float));
                 return a;
             })
        .def("open_device",
             [](PyEngine& p, int index, double sr, int frames, bool null, double latency, bool rt, bool autoconv) {
                 StreamConfig c;
                 c.wasapiAutoConvert = autoconv;
                 c.realtimePriority = rt;
                 c.deviceIndex = index;
                 c.sampleRate = sr;
                 c.framesPerBuffer = frames;
                 c.null = null;
                 c.suggestedLatency = latency;
                 py::gil_scoped_release r;
                 p.o()->open(c);
             },
             py::arg("index") = -1, py::arg("sample_rate") = 48000.0, py::arg("frames_per_buffer") = 256,
             py::arg("null") = false, py::arg("suggested_latency") = 0.0, py::arg("realtime_priority") = false,
             py::arg("wasapi_autoconvert") = true)
        .def("start_device", [](PyEngine& p) { py::gil_scoped_release r; p.o()->start(); })
        .def("stop_device", [](PyEngine& p) { py::gil_scoped_release r; p.o()->stop(); })
        .def("close_device", [](PyEngine& p) { py::gil_scoped_release r; p.o()->close(); })
        .def("device_stats", [](PyEngine& p, bool percentiles) { return deviceStatsToDict(p.o()->stats(percentiles)); },
             py::arg("percentiles") = true)
        .def("device_durations",
             [](PyEngine& p) {
                 auto v = p.o()->durations();
                 py::array_t<float> a(static_cast<py::ssize_t>(v.size()));
                 std::memcpy(a.mutable_data(), v.data(), v.size() * sizeof(float));
                 return a;
             })
        .def("device_cpu_durations",
             [](PyEngine& p) {
                 auto v = p.o()->cpuDurations();
                 py::array_t<float> a(static_cast<py::ssize_t>(v.size()));
                 std::memcpy(a.mutable_data(), v.data(), v.size() * sizeof(float));
                 return a;
             })
        .def("shutdown", &PyEngine::shutdown, py::arg("timeout_ms") = 5000);
}
