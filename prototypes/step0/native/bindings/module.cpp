// pybind11 바인딩: sonaria_poc 모듈. Python 예외로 C++ 오류를 전파하고, 긴 작업은 GIL을 놓는다.
#include "../engine/device.hpp"
#include "../engine/engine.hpp"

#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <memory>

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

// 엔진과 장치를 묶어 종료 순서를 보장하는 래퍼. shutdown()은 여러 번 불러도 안전하다.
class PyEngine {
public:
    PyEngine(double sr, int maxBlock, int ppq) : engine_(std::make_unique<Engine>(sr, maxBlock, ppq)) {
        out_ = std::make_unique<AudioOutput>(*engine_);
    }
    ~PyEngine() { shutdown(); }

    Engine& e() {
        if (!engine_) throw std::runtime_error("엔진이 이미 종료되었습니다");
        return *engine_;
    }
    AudioOutput& o() {
        if (!out_) throw std::runtime_error("엔진이 이미 종료되었습니다");
        return *out_;
    }
    void shutdown() {
        if (out_) {
            py::gil_scoped_release r;
            out_->close();
        }
        out_.reset();
        engine_.reset();
    }
    bool alive() const { return static_cast<bool>(engine_); }

private:
    std::unique_ptr<Engine> engine_;
    std::unique_ptr<AudioOutput> out_;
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

} // namespace

PYBIND11_MODULE(sonaria_poc, m) {
    m.doc() = "SONARIA 오디오 엔진 PoC(STEP 0/0.5, 제품 코드 아님)";
    m.def("available_backends", &availableBackends);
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
            out.append(x);
        }
        return out;
    });
    m.def("write_wav", [](const std::string& path, py::array_t<float, py::array::c_style | py::array::forcecast> data,
                          int sampleRate, const std::string& format) {
        if (data.ndim() != 2 || data.shape(1) != 2) throw std::invalid_argument("data는 (frames, 2) float32 배열이어야 합니다");
        std::vector<float> v(data.data(), data.data() + data.size());
        py::gil_scoped_release r;
        writeWav(path, v, 2, sampleRate, format);
    });

    py::class_<PyEngine>(m, "Engine")
        .def(py::init<double, int, int>(), py::arg("sample_rate") = 48000.0, py::arg("max_block") = 4096,
             py::arg("ppq") = 960)
        .def_property_readonly("alive", &PyEngine::alive)
        .def_property_readonly("sample_rate", [](PyEngine& p) { return p.e().sampleRate(); })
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
                 return p.e().addTrack(name, c);
             },
             py::arg("name"), py::arg("kind"), py::arg("path") = "", py::arg("bank") = 0, py::arg("program") = 0,
             py::arg("polyphony") = 256, py::arg("offline") = false, py::arg("quality") = "standard")
        .def("remove_track", [](PyEngine& p, int id) { py::gil_scoped_release r; p.e().removeTrack(id); })
        .def("tracks",
             [](PyEngine& p) {
                 py::list out;
                 for (const auto& t : p.e().tracks()) {
                     py::dict d;
                     d["id"] = t.id;
                     d["name"] = t.name;
                     d["info"] = infoToDict(t.info);
                     d["gain_db"] = t.gainDb;
                     d["pan"] = t.pan;
                     d["mute"] = t.mute;
                     d["peak"] = t.peak;
                     d["active_voices"] = t.activeVoices;
                     d["compensation_enabled"] = t.compensationEnabled;
                     d["compensation_max"] = t.compensationMax;
                     d["controller_shift"] = t.controllerShift;
                     out.append(d);
                 }
                 return out;
             })
        .def("set_track_gain_db", [](PyEngine& p, int id, float db) { p.e().setTrackGainDb(id, db); })
        .def("set_track_pan", [](PyEngine& p, int id, float pan) { p.e().setTrackPan(id, pan); })
        .def("set_track_mute", [](PyEngine& p, int id, bool m) { p.e().setTrackMute(id, m); })
        .def("set_master_gain_db", [](PyEngine& p, float db) { p.e().setMasterGainDb(db); })
        .def("set_track_compensation",
             [](PyEngine& p, int id, const std::vector<int32_t>& table, bool enabled, int32_t controllerShift) {
                 py::gil_scoped_release r;
                 p.e().setTrackCompensation(id, table, enabled, controllerShift);
             },
             py::arg("track"), py::arg("table"), py::arg("enabled") = true, py::arg("controller_shift") = -1)
        .def_property_readonly("preroll_samples", [](PyEngine& p) { return p.e().prerollSamples(); })
        .def("events",
             [](PyEngine& p) {
                 py::list out;
                 for (const auto& e : p.e().events()) {
                     const char* t = e.type == EventType::NoteOn ? "on" : e.type == EventType::NoteOff ? "off"
                                     : e.type == EventType::Controller ? "cc" : "bend";
                     out.append(py::make_tuple(e.tick, e.track, t, e.channel, e.data1, e.data2, e.bend));
                 }
                 return out;
             })
        .def("set_worker_threads", [](PyEngine& p, int n) { py::gil_scoped_release r; p.e().setWorkerThreads(n); })
        .def_property_readonly("worker_threads", [](PyEngine& p) { return p.e().workerThreads(); })
        .def("render_from",
             [](PyEngine& p, int64_t start, int64_t frames, int block) {
                 std::vector<float> v;
                 {
                     py::gil_scoped_release r;
                     v = p.e().renderFrom(start, frames, block);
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
                 p.e().setTempoMap(v);
             })
        .def("tick_to_sample", [](PyEngine& p, int64_t t) { return p.e().tempoMap().tickToSample(t); })
        .def("tick_to_sample_exact", [](PyEngine& p, int64_t t) { return p.e().tempoMap().tickToSampleExact(t); })
        .def("sample_to_tick", [](PyEngine& p, int64_t s) { return p.e().tempoMap().sampleToTick(s); })
        .def("set_events",
             [](PyEngine& p, const py::list& events) {
                 auto v = parseEvents(events);
                 py::gil_scoped_release r;
                 p.e().setEvents(v);
             })
        .def("play", [](PyEngine& p) { p.e().play(); })
        .def("stop", [](PyEngine& p) { p.e().stop(); })
        .def("seek_tick", [](PyEngine& p, int64_t t) { p.e().seekTick(t); })
        .def("seek_sample", [](PyEngine& p, int64_t s) { p.e().seekSample(s); })
        .def("set_loop_ticks", [](PyEngine& p, int64_t a, int64_t b, bool on) { p.e().setLoopTicks(a, b, on); })
        .def("live_note", [](PyEngine& p, int track, int key, int vel, bool on) { p.e().liveNote(track, key, vel, on); })
        .def("panic", [](PyEngine& p) { p.e().panic(); })
        .def_property_readonly("position", [](PyEngine& p) { return p.e().positionSamples(); })
        .def_property_readonly("playing", [](PyEngine& p) { return p.e().isPlaying(); })
        .def("stats",
             [](PyEngine& p) {
                 auto s = p.e().stats();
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
                 return d;
             })
        .def("reset_stats", [](PyEngine& p) { p.e().resetStats(); })
        .def("render",
             [](PyEngine& p, int64_t frames, int block) {
                 std::vector<float> v;
                 {
                     py::gil_scoped_release r;
                     v = p.e().renderOffline(frames, block);
                 }
                 py::array_t<float> a({static_cast<py::ssize_t>(frames), py::ssize_t(2)});
                 std::memcpy(a.mutable_data(), v.data(), v.size() * sizeof(float));
                 return a;
             },
             py::arg("frames"), py::arg("block") = 512)
        .def("enable_capture", [](PyEngine& p, int64_t frames) { p.e().enableCapture(frames); })
        .def("take_capture",
             [](PyEngine& p) {
                 std::vector<float> v = p.e().takeCapture();
                 py::array_t<float> a({static_cast<py::ssize_t>(v.size() / 2), py::ssize_t(2)});
                 std::memcpy(a.mutable_data(), v.data(), v.size() * sizeof(float));
                 return a;
             })
        .def("open_device",
             [](PyEngine& p, int index, double sr, int frames, bool null, double latency, bool rt) {
                 StreamConfig c;
                 c.realtimePriority = rt;
                 c.deviceIndex = index;
                 c.sampleRate = sr;
                 c.framesPerBuffer = frames;
                 c.null = null;
                 c.suggestedLatency = latency;
                 py::gil_scoped_release r;
                 p.o().open(c);
             },
             py::arg("index") = -1, py::arg("sample_rate") = 48000.0, py::arg("frames_per_buffer") = 256,
             py::arg("null") = false, py::arg("suggested_latency") = 0.0, py::arg("realtime_priority") = false)
        .def("start_device", [](PyEngine& p) { py::gil_scoped_release r; p.o().start(); })
        .def("stop_device", [](PyEngine& p) { py::gil_scoped_release r; p.o().stop(); })
        .def("close_device", [](PyEngine& p) { py::gil_scoped_release r; p.o().close(); })
        .def("device_stats",
             [](PyEngine& p) {
                 auto s = p.o().stats();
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
                 d["p95_callback_us"] = s.p95CallbackUs;
                 d["p99_callback_us"] = s.p99CallbackUs;
                 d["mean_callback_us"] = s.meanCallbackUs;
                 d["budget_us"] = s.budgetUs;
                 d["cpu_load"] = s.cpuLoad;
                 d["running"] = s.running;
                 d["stream_active"] = s.streamActive;
                 d["last_error"] = s.lastError;
                 d["realtime_priority_applied"] = s.realtimePriorityApplied;
                 return d;
             })
        .def("device_durations",
             [](PyEngine& p) {
                 auto v = p.o().durations();
                 py::array_t<float> a(static_cast<py::ssize_t>(v.size()));
                 std::memcpy(a.mutable_data(), v.data(), v.size() * sizeof(float));
                 return a;
             })
        .def("device_cpu_durations",
             [](PyEngine& p) {
                 auto v = p.o().cpuDurations();
                 py::array_t<float> a(static_cast<py::ssize_t>(v.size()));
                 std::memcpy(a.mutable_data(), v.data(), v.size() * sizeof(float));
                 return a;
             })
        .def("shutdown", &PyEngine::shutdown);
}
