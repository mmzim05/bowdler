from bowdler.remux import build_command, extract_cover_art_command


def test_build_command_without_cover_art_maps_audio_only():
    command = build_command("filtered.m4b", None, "out.m4b", "ipod")
    assert command.count("-i") == 1
    assert "0:a" in command
    assert "1:v?" not in command
    assert "-disposition:v" not in command


def test_build_command_with_cover_art_maps_video_from_second_input():
    command = build_command("filtered.m4b", "cover.jpg", "out.m4b", "ipod")
    assert command[command.index("-i") + 1] == "filtered.m4b"
    assert "cover.jpg" in command
    assert "1:0" in command
    assert command[command.index("-disposition:v") + 1] == "attached_pic"


def test_build_command_uses_stream_copy_for_audio_and_video():
    command = build_command("filtered.m4b", "cover.jpg", "out.m4b", "ipod")
    assert command[command.index("-c:a") + 1] == "copy"
    assert command[command.index("-c:v") + 1] == "copy"


def test_build_command_carries_metadata_and_chapters_from_filtered_audio():
    command = build_command("filtered.m4b", "cover.jpg", "out.m4b", "ipod")
    assert command[command.index("-map_metadata") + 1] == "0"
    assert command[command.index("-map_chapters") + 1] == "0"


def test_build_command_omits_format_flag_when_none():
    command = build_command("filtered.mp3", None, "out.mp3", None)
    assert "-f" not in command


def test_extract_cover_art_command_grabs_single_frame():
    command = extract_cover_art_command("source.m4b", "cover.jpg")
    assert command[command.index("-i") + 1] == "source.m4b"
    assert command[-1] == "cover.jpg"
    assert "-frames:v" in command
