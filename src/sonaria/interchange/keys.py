"""조표와 조성의 표. MIDI와 악보가 함께 쓴다."""
MAJOR = ("B", "Gb", "Db", "Ab", "Eb", "Bb", "F", "C", "G", "D", "A", "E", "B", "F#", "C#")   # 조표 -7~7. -7(Cb)은 B로 적는다
MINOR = ("Ab", "Eb", "Bb", "F", "C", "G", "D", "A", "E", "B", "F#", "C#", "G#", "D#", "A#")
SHARPS = {"C": 0, "C#": 7, "Db": -5, "D": 2, "D#": -3, "Eb": -3, "E": 4, "F": -1, "F#": 6, "Gb": -6, "G": 1, "G#": -4, "Ab": -4,
          "A": 3, "A#": -2, "Bb": -2, "B": 5}
MODE_SHIFT = {"major": 0, "lydian": 1, "mixolydian": -1, "dorian": -2, "minor": -3, "aeolian": -3, "phrygian": -4, "locrian": -5}
