import sys; sys.path.insert(0,sys.argv[1]); sys.path.insert(1, str(__import__('pathlib').Path(__file__).resolve().parents[2]))
import sonaria_native as m
from tests.step8.test_s8_mixing import largest_step
for _ in range(3): print(sys.argv[1][-12:], largest_step(m))
