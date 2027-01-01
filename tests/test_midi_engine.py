import mido, numpy as np, pytest
from app.audio.midi_engine import load_midi, MidiSource, MidiLoadError

def make_kar(path):
    m = mido.MidiFile(ticks_per_beat=480); t = mido.MidiTrack(); m.tracks.append(t)
    t.append(mido.MetaMessage("text", text="@KMIDI KARAOKE FILE", time=0))
    t.append(mido.MetaMessage("text", text="@TMy Song", time=0))
    t.append(mido.Message("program_change", program=5, time=0))
    t.append(mido.Message("note_on", note=60, velocity=90, time=0))
    t.append(mido.MetaMessage("text", text="Hel", time=0))
    t.append(mido.MetaMessage("text", text="lo\r", time=480))
    t.append(mido.Message("note_off", note=60, time=0))
    t.append(mido.MetaMessage("text", text="/World", time=480))
    m.save(path)

class FakeSynth:
    def __init__(self): self.sent = []; self.cleared = 0
    def send(self, msg): self.sent.append(msg)
    def render(self, n): return np.zeros((n, 2), np.float32)
    def all_sounds_off(self): self.cleared += 1
    def reset_programs(self): self.program_resets = getattr(self, "program_resets", 0) + 1

def test_load_kar(tmp_path):
    p = tmp_path / "a.kar"; make_kar(str(p)); s = load_midi(str(p))
    assert s.title == "My Song" and s.has_lyrics
    assert [l.text for l in s.lyrics] == ["Hel", "lo", "World"]
    assert s.lyrics[2].new_line and abs(s.lyrics[1].time - 0.5) < 1e-6
    assert s.programs[0] == 5

def test_nonstandard_drum_channel_is_routed_to_percussion(tmp_path):
    p = tmp_path / "drums.mid"
    midi = mido.MidiFile(ticks_per_beat=480)
    track = mido.MidiTrack()
    midi.tracks.append(track)
    for note in (36, 42, 38, 42):
        track.append(mido.Message("note_on", channel=0, note=note, velocity=90, time=0))
        track.append(mido.Message("note_off", channel=0, note=note, time=120))
    midi.save(p)

    song = load_midi(str(p))
    assert song.percussion_channels == {0}
    synth = FakeSynth()
    MidiSource(song, synth).read(44100)
    assert synth.sent
    assert all(msg.channel == 9 for msg in synth.sent)

def test_nonstandard_drum_channel_without_kick_is_routed_to_percussion(tmp_path):
    p = tmp_path / "snare_hats.mid"
    midi = mido.MidiFile(ticks_per_beat=480)
    track = mido.MidiTrack()
    midi.tracks.append(track)
    for note in (42, 38, 42, 42, 82):
        track.append(mido.Message("note_on", channel=0, note=note, velocity=90, time=0))
        track.append(mido.Message("note_off", channel=0, note=note, time=120))
    midi.save(p)

    song = load_midi(str(p))
    assert song.percussion_channels == {0}
    synth = FakeSynth()
    MidiSource(song, synth).read(44100)
    assert all(msg.channel == 9 for msg in synth.sent)

def test_nonstandard_tom_only_channel_is_routed_to_percussion(tmp_path):
    p = tmp_path / "toms.kar"
    midi = mido.MidiFile(ticks_per_beat=480)
    track = mido.MidiTrack()
    midi.tracks.append(track)
    track.append(mido.MetaMessage("track_name", name="Toms", time=0))
    for note in (41, 43, 45, 47, 43):
        track.append(mido.Message("note_on", channel=0, note=note, velocity=90, time=0))
        track.append(mido.Message("note_off", channel=0, note=note, time=120))
    midi.save(p)

    song = load_midi(str(p))
    assert song.percussion_channels == {0}
    synth = FakeSynth()
    MidiSource(song, synth).read(44100)
    assert all(msg.channel == 9 for msg in synth.sent)

def test_low_register_melody_is_not_routed_to_percussion(tmp_path):
    p = tmp_path / "low_melody.mid"
    midi = mido.MidiFile(ticks_per_beat=480)
    track = mido.MidiTrack()
    midi.tracks.append(track)
    for note in (60, 62, 64, 67, 69):
        track.append(mido.Message("note_on", channel=0, note=note, velocity=90, time=0))
        track.append(mido.Message("note_off", channel=0, note=note, time=120))
    midi.save(p)

    song = load_midi(str(p))
    assert song.percussion_channels == set()
    synth = FakeSynth()
    MidiSource(song, synth).read(44100)
    assert all(msg.channel == 0 for msg in synth.sent)

def test_melodic_channel_is_not_routed_to_percussion(tmp_path):
    p = tmp_path / "melody.mid"
    midi = mido.MidiFile()
    track = mido.MidiTrack()
    midi.tracks.append(track)
    track.append(mido.Message("note_on", channel=0, note=60, velocity=90, time=0))
    midi.save(p)

    song = load_midi(str(p))
    assert song.percussion_channels == set()
    synth = FakeSynth()
    MidiSource(song, synth).read(1)
    assert synth.sent[0].channel == 0


def test_bass_and_timpani_channels_are_not_routed_to_percussion(tmp_path):
    p = tmp_path / "bass_and_drums.mid"
    midi = mido.MidiFile(ticks_per_beat=480)

    bass = mido.MidiTrack()
    midi.tracks.append(bass)
    bass.append(mido.Message("program_change", channel=6, program=47, time=0))
    for note in (36, 38, 40, 41, 43, 45, 48):
        bass.append(mido.Message("note_on", channel=6, note=note, velocity=90, time=0))
        bass.append(mido.Message("note_off", channel=6, note=note, time=120))

    drums = mido.MidiTrack()
    midi.tracks.append(drums)
    drums.append(mido.Message("note_on", channel=9, note=55, velocity=100, time=0))
    drums.append(mido.Message("note_off", channel=9, note=55, time=120))
    midi.save(p)

    song = load_midi(str(p))
    assert song.percussion_channels == set()


def test_secondary_drum_channel_kick_snare_is_routed_to_percussion(tmp_path):
    p = tmp_path / "secondary_drums.mid"
    midi = mido.MidiFile(ticks_per_beat=480)

    ch9 = mido.MidiTrack()
    midi.tracks.append(ch9)
    ch9.append(mido.Message("note_on", channel=9, note=42, velocity=90, time=0))
    ch9.append(mido.Message("note_off", channel=9, note=42, time=120))

    kick = mido.MidiTrack()
    midi.tracks.append(kick)
    kick.append(mido.MetaMessage("track_name", name=" 35 Kick 2 ", time=0))
    kick.append(mido.Message("program_change", channel=10, program=25, time=0))
    kick.append(mido.Message("note_on", channel=10, note=35, velocity=100, time=0))
    kick.append(mido.Message("note_off", channel=10, note=35, time=120))
    midi.save(p)

    song = load_midi(str(p))
    assert song.percussion_channels == {10}
    synth = FakeSynth()
    MidiSource(song, synth).read(44100)
    assert all(msg.channel == 9 for msg in synth.sent)


def test_xg_and_gm2_drum_bank_select_is_routed_to_percussion(tmp_path):
    p = tmp_path / "xg_drums.mid"
    midi = mido.MidiFile(ticks_per_beat=480)
    tr = midi.add_track("Bottom Synth")
    tr.append(mido.Message("control_change", channel=11, control=0, value=127, time=0))
    tr.append(mido.Message("program_change", channel=11, program=25, time=0))
    tr.append(mido.Message("note_on", channel=11, note=36, velocity=100, time=0))
    tr.append(mido.Message("note_off", channel=11, note=36, time=120))
    midi.save(p)

    song = load_midi(str(p))
    assert song.percussion_channels == {11}


def test_gs_sysex_rhythm_part_is_routed_to_percussion(tmp_path):
    p = tmp_path / "gs_drums.mid"
    midi = mido.MidiFile(ticks_per_beat=480)
    tr = midi.add_track("Part 11")
    tr.append(mido.Message("sysex", data=(0x41, 0x10, 0x42, 0x12, 0x40, 0x1A, 0x15, 0x02, 0x00), time=0))
    tr.append(mido.Message("note_on", channel=10, note=36, velocity=100, time=0))
    tr.append(mido.Message("note_off", channel=10, note=36, time=120))
    midi.save(p)

    song = load_midi(str(p))
    assert song.percussion_channels == {10}


def test_word_boundary_prevents_false_percussion_match(tmp_path):
    p = tmp_path / "bottom_bass.mid"
    midi = mido.MidiFile(ticks_per_beat=480)
    tr = midi.add_track("Bottom Bass")
    tr.append(mido.Message("program_change", channel=2, program=33, time=0))
    tr.append(mido.Message("note_on", channel=2, note=36, velocity=100, time=0))
    tr.append(mido.Message("note_off", channel=2, note=36, time=120))
    midi.save(p)

    song = load_midi(str(p))
    assert song.percussion_channels == set()

def test_bad_file(tmp_path):
    p = tmp_path / "bad.mid"; p.write_bytes(b"nope")
    with pytest.raises(MidiLoadError): load_midi(str(p))

def test_sequencer_timing_and_speed(tmp_path):
    p = tmp_path / "a.mid"; make_kar(str(p)); s = load_midi(str(p))
    src = MidiSource(s, FakeSynth(), 44100)
    src.read(22050 - 1); assert not any(m.type == "note_off" for m in src.synth.sent)
    src.read(2); assert any(m.type == "note_off" for m in src.synth.sent)
    fast = MidiSource(s, FakeSynth(), 44100); fast.set_speed(2.0)
    fast.read(11025 + 2); assert any(m.type == "note_off" for m in fast.synth.sent)

def test_seek_and_finish(tmp_path):
    p = tmp_path / "a.mid"; make_kar(str(p)); s = load_midi(str(p))
    src = MidiSource(s, FakeSynth(), 44100); src.seek(0.75)
    assert src.synth.cleared == 1 and all(m.type != "note_on" for m in src.synth.sent)
    assert src.synth.program_resets == 2
    done = False
    for _ in range(200):
        _, done = src.read(1024)
        if done: break
    assert done
