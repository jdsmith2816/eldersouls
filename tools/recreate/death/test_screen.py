from pathlib import Path
import struct
import zlib

from PIL import Image

import pytest

import build_screen as screen


def assets() -> bytes:
    image = Image.new("RGBA", (1024, 1024))
    image.putpixel((0, 0), (200, 100, 50, 128))
    image.putpixel((1, 0), (255, 0, 0, 255))
    return screen.bitmap_assets(image)


def movie(actions: bytes, extra: bytes = b"") -> bytes:
    header, _ = screen.unpack_movie(screen.shell())
    body = header + screen.tag(69, bytes(4)) + assets() + screen.tag(12, actions) + extra + screen.tag(1) + screen.tag(0)
    return b"FWS\x08" + struct.pack("<I", len(body) + 8) + body


def api_actions() -> bytes:
    return b"".join(symbol.encode() + b"\0" for symbol in screen.SYMBOLS)


def test_shell_is_asset_free_as2():
    header, tags = screen.unpack_movie(screen.shell())
    assert [code for code, _ in tags] == [69, 12, 1, 0]
    assert tags[0][1] == bytes(4)
    assert struct.unpack_from("<HH", header, len(header) - 4) == (7680, 1)


def test_structure_accepts_expected_contract(tmp_path: Path):
    target = tmp_path / "screen.swf"
    target.write_bytes(movie(api_actions()))
    result = screen.verify_movie(target)
    assert result["stage"] == [1280, 720]
    assert result["embeddedAssets"] == 1
    assert result["swfVersion"] == 8


def test_structure_rejects_a_second_bitmap(tmp_path: Path):
    target = tmp_path / "screen.swf"
    target.write_bytes(movie(api_actions(), screen.tag(36, b"bitmap")))
    with pytest.raises(ValueError, match="exactly one embedded bitmap"):
        screen.verify_movie(target)


def test_structure_rejects_missing_api(tmp_path: Path):
    target = tmp_path / "screen.swf"
    target.write_bytes(movie(b"setLayer\0"))
    with pytest.raises(ValueError, match="Missing compiled API"):
        screen.verify_movie(target)


def test_rejects_truncated_movie():
    with pytest.raises(ValueError, match="length mismatch"):
        screen.unpack_movie(screen.shell()[:-1])


def test_build_rejects_unpinned_compiler(tmp_path: Path):
    compiler = tmp_path / "ffdec.jar"
    compiler.write_bytes(b"not the compiler")
    with pytest.raises(ValueError, match="pinned FFDec"):
        screen.build(compiler, tmp_path / "missing.zip", tmp_path / "stage", tmp_path / "export")


def test_explicit_archive_never_fetches(tmp_path: Path):
    archive = tmp_path / "local.zip"
    assert screen.resolve_archive(archive) == archive


def test_bitmap_preserves_alpha_and_premultiplies_color():
    tags = screen.unpack_movie(screen.shell(assets()))[1]
    bitmap = next(payload for code, payload in tags if code == 36)
    pixels = zlib.decompress(bitmap[7:])
    assert pixels[:12] == bytes([128, 100, 50, 25, 255, 255, 0, 0, 0, 0, 0, 0])


def test_structure_rejects_runtime_texture_loading(tmp_path: Path):
    target = tmp_path / "screen.swf"
    target.write_bytes(movie(api_actions() + b"img://old.dds\0"))
    with pytest.raises(ValueError, match="external texture"):
        screen.verify_movie(target)
