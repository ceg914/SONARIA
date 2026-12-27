"""별도 Python 환경에서 도는 Basic Pitch 실행기. sonaria를 불러오지 않는다.

    python poly_runner.py --probe               버전과 모델 해시를 JSON으로 출력
    python poly_runner.py 입력.wav 출력.json     음표 [시작초, 끝초, 음높이, 세기(0~1)]
"""
import hashlib
import json
import sys


def main(argv):
    import contextlib
    from importlib.metadata import version
    from pathlib import Path

    with contextlib.redirect_stdout(sys.stderr):              # 불러오는 동안 나오는 안내가 결과에 섞이지 않게 한다
        import basic_pitch
        import onnxruntime
        model = Path(basic_pitch.__file__).parent / "saved_models" / "icassp_2022" / "nmp.onnx"
        if argv != ["--probe"]:
            from basic_pitch.inference import predict
            _, _, events = predict(argv[0], model_or_model_path=str(model))
            Path(argv[1]).write_text(json.dumps([[float(e[0]), float(e[1]), int(e[2]), float(e[3])] for e in events]), encoding="utf-8")
            return
    print(json.dumps({"basic_pitch": version("basic-pitch"), "onnxruntime": onnxruntime.__version__,
                      "model": hashlib.sha256(model.read_bytes()).hexdigest()}))


if __name__ == "__main__":
    main(sys.argv[1:])
