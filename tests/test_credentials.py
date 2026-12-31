"""`core.credentials.ensure_token`: a token file made once, mode 600, and
never rewritten."""

import os
import stat

from core import credentials


def test_a_missing_token_file_is_made_mode_600_and_read_back_unchanged(tmp_path):
    path = tmp_path / "token"
    token = credentials.ensure_token(path)
    assert len(token) >= 32 and path.read_text() == token + "\n"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    before = path.stat().st_mtime_ns
    assert credentials.ensure_token(str(path)) == token
    assert path.stat().st_mtime_ns == before
    assert [p.name for p in tmp_path.iterdir()] == ["token"]


def test_a_name_taken_at_link_time_keeps_what_is_there(tmp_path, monkeypatch):
    path = tmp_path / "token"
    link = os.link

    def raced(src, dst):
        path.write_text("theirs\n")
        link(src, dst)

    monkeypatch.setattr(credentials.os, "link", raced)
    assert credentials.ensure_token(path) == "theirs"
    assert path.read_text() == "theirs\n" and [p.name for p in tmp_path.iterdir()] == ["token"]
