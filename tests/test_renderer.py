import io

from PIL import Image

from sentinel.ingestion import MAX_BATCH_FRAMES, create_mission, step
from sentinel.renderer import SIZE, RenderCache, render_frame


def _frames(repo, sid):
    mid = create_mission(repo, sid).mission_id
    while not step(repo, mid, MAX_BATCH_FRAMES).done:
        pass
    return repo.query_frames(mid, limit=100)[0]


def test_renders_960x540_png_day_and_night(repo):
    day = _frames(repo, "D1")[0]
    night = _frames(repo, "D3")[0]
    a = Image.open(io.BytesIO(render_frame(day, "Asia/Kolkata")))
    b = Image.open(io.BytesIO(render_frame(night, "Asia/Kolkata")))
    assert a.size == b.size == SIZE and a.format == "PNG"
    assert a.getpixel((940, 300)) != b.getpixel((940, 300))  # day vs night background


def test_unknown_telemetry_still_renders(repo):
    frames = {f.frame_id: f for f in _frames(repo, "D4")}
    img = Image.open(io.BytesIO(render_frame(frames["D4-1207-100430"], "Asia/Kolkata")))
    assert img.size == SIZE


def test_cache_hit_and_bound(repo, tmp_path, monkeypatch):
    frames = _frames(repo, "D1")[:4]
    cache = RenderCache(tmp_path / "cache", max_files=3)
    calls = []
    import sentinel.renderer as r

    real = r.render_frame
    monkeypatch.setattr(r, "render_frame", lambda f, tz: calls.append(f.frame_id) or real(f, tz))
    first = cache.get_or_render("D1", 1, frames[0], "Asia/Kolkata")
    assert cache.get_or_render("D1", 1, frames[0], "Asia/Kolkata") == first
    assert calls == [frames[0].frame_id]
    for f in frames[1:]:
        cache.get_or_render("D1", 1, f, "Asia/Kolkata")
    assert len(list((tmp_path / "cache").rglob("*.png"))) == 3
