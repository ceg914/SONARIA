"""제품 서비스에 제어 없이 부하를 준다: GUI 흉내 스레드가 미터·위치를 읽는 동안 샘플레이트를 번갈아 바꾼다.
사용법: SONARIA_BUILD=<빌드 폴더> python service_stress.py <초>"""
import sys, threading, time, faulthandler
faulthandler.enable()
from sonaria.engine import native
from sonaria.audio.service import AudioEngineService, DeviceSettings
from sonaria.audio.devices import NULL_DEVICE
sys.setswitchinterval(0.001)  # 앱과 같은 값
m, st = native.load()
svc = AudioEngineService(m, worker_threads=2, search_dirs=[])
errs, calls, stop = {}, [0], threading.Event()
def gui():
    while not stop.is_set():
        for f in (svc.meters, svc.position_samples, svc.stats):
            calls[0] += 1
            try: f()
            except Exception as ex: errs[repr(ex)[:80]] = errs.get(repr(ex)[:80], 0) + 1
ts = [threading.Thread(target=gui, daemon=True) for _ in range(2)]
[t.start() for t in ts]
end, n = time.monotonic() + float(sys.argv[1]), 0
while time.monotonic() < end:
    svc.open_device(DeviceSettings("", NULL_DEVICE, (44100, 48000)[n % 2], 256)).result(30); n += 1
stop.set(); [t.join(10) for t in ts]
print("재구성", n, "호출", calls[0], "예외", errs, "종료", svc.shutdown())
