# ike_octave_check.py는 음이름으로 적힌 pitch_keycenter를 읽지 못한다. 도구를 고치지 않고 note_to_midi를 끼워 부른다.
import sys; sys.path.insert(0,'docs/ike/tools'); import ike_patch_probe as p; p.midi=lambda s:int(s) if str(s).lstrip('-').isdigit() else p.note_to_midi(str(s))
import ike_octave_check as o; sys.exit(o.main())
