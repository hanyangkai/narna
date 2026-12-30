"""Cut and join a shop's own footage: plan rules, uploads, a real render, publishing."""

from __future__ import annotations

import shutil
import subprocess
import time

import pytest
from app.shop.video import ffmpeg, plan, service, storage, transcribe, worker
from app.shop.video.models import ShopVideoAsset, ShopVideoEdit

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


def has_filter(name: str) -> bool:
    """Whether this ffmpeg was built with a filter. Plain Homebrew ffmpeg has no libass, so no `ass`/`subtitles`."""
    if not shutil.which("ffmpeg"):
        return False
    out = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True, timeout=30).stdout
    return any(line.split()[1:2] == [name] for line in out.splitlines())


needs_subtitles = pytest.mark.skipif(
    not has_filter("ass"),
    reason="this ffmpeg has no `ass`/`subtitles` filter (built without libass), so text cannot be drawn on a video")


# --------------------------------------------------------------------------- plan
def test_validate_clamps_and_drops_unknown_clips():
    p, _ = plan.validate({"aspect": "3:7", "speed": 99, "target_s": "x", "clips": [
        {"video": 1, "start": -5, "end": 999}, {"video": 9, "start": 0, "end": 3}, {"video": 1, "start": 4, "end": 4}]},
        [10.0], "")
    assert p["clips"] == [{"video": 1, "start": 0.0, "end": 10.0}]
    assert (p["aspect"], p["speed"], p["target_s"]) == ("9:16", 2.0, 0.0)


def test_validate_garbage_gives_whole_clips():
    p, _ = plan.validate(None, [3.0, 4.0], "")
    assert [c["video"] for c in p["clips"]] == [1, 2]


def test_invented_price_is_dropped_and_real_one_kept():
    texts = [{"text": "Chỉ 99k"}, {"text": "Chỉ 159.000đ"}, {"text": "Áo len mới"}]
    p, warnings = plan.validate({"texts": texts}, [5.0], "ghi giá 159k giúp mình")
    assert [t["text"] for t in p["texts"]] == ["Chỉ 159.000đ", "Áo len mới"]
    assert len(warnings) == 1 and "99k" in warnings[0]


@pytest.mark.parametrize(("text", "key", "value"), [
    ("cắt còn 30 giây", "target_s", 30), ("làm video 1 phút", "target_s", 60),
    ("bỏ khoảng lặng", "remove_silence", True), ("thêm phụ đề", "captions", True),
    ("không cần phụ đề", "captions", False), ("khung ngang", "aspect", "16:9"),
    ("khung vuông", "aspect", "1:1"), ("tắt tiếng", "mute", True),
])
def test_fallback_reads_common_requests(text, key, value):
    assert plan.fallback(text)[key] == value


def test_fallback_followup_keeps_previous_plan():
    prev = {"aspect": "9:16", "captions": True, "clips": [{"video": 1, "start": 1, "end": 2}]}
    assert plan.fallback("bỏ phụ đề", previous=prev) == {**prev, "captions": False, "reply": ""}


def test_cut_silence_and_fit_length():
    assert ffmpeg.cut_silence(0, 10, [(3, 6)]) == [(0, 3.12), (5.88, 10)]
    segs = [{"clip": 0, "video": 1, "start": 0.0, "end": 20.0}, {"clip": 1, "video": 2, "start": 0.0, "end": 4.0}]
    fitted = ffmpeg.fit_length(segs, 10)
    assert [s["end"] for s in fitted] == [6.0, 4.0]


def test_captions_follow_the_cut():
    segs = [{"video": 1, "start": 0.0, "end": 2.0}, {"video": 1, "start": 5.0, "end": 8.0}]
    lines = ffmpeg.captions({1: [{"start": 0.5, "end": 1.5, "text": "xin chào"}, {"start": 3, "end": 4, "text": "đã cắt"},
                                 {"start": 5.5, "end": 7.5, "text": "một hai ba bốn năm sáu bảy tám"}]}, segs, 1.0)
    assert [c["text"] for c in lines] == ["xin chào", "một hai ba bốn", "năm sáu bảy tám"]
    assert lines[1]["start"] == pytest.approx(2.5)


def test_ass_text_cannot_carry_commands(tmp_path):
    ffmpeg.write_ass(tmp_path / "a.ass", (1080, 1920),
                     [{"text": r"{\fs900}x\N", "position": "top", "style": "title", "start": 0, "end": None}], [], 5)
    assert r"(/fs900)x/N" in (tmp_path / "a.ass").read_text()


# --------------------------------------------------------------------------- HTTP
@pytest.fixture()
def roomy(monkeypatch):
    monkeypatch.setenv("NANA_VIDEO_MIN_FREE_DISK_MB", "1")
    yield
    transcribe.set_transcriber(None)


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    """8 s landscape: tone, 3 s of silence, tone."""
    out = tmp_path_factory.mktemp("clip") / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=8", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=8", "-af", "volume=enable='between(t,3,6)':volume=0", "-c:v", "libx264",
                    "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out)], check=True)
    return out.read_bytes()


def upload(client, headers, shop_id, data, name="áo len.mp4", chunk=200_000):
    base = f"/v1/shop/shops/{shop_id}/videos/uploads"
    asset = client.post(base, headers=headers, json={"name": name, "size": len(data)})
    assert asset.status_code == 200, asset.text
    asset_id = asset.json()["id"]
    for i in range(0, len(data), chunk):
        r = client.put(f"{base}/{asset_id}?offset={i}", headers=headers, content=data[i:i + chunk])
        assert r.status_code == 200, r.text
    return asset_id, client.post(f"{base}/{asset_id}/finish", headers=headers)


@needs_ffmpeg
@needs_subtitles
def test_upload_cut_followup_and_publish(client, owner, other_owner, make_shop, db, graph, clip, roomy):
    sid = make_shop().id
    base = f"/v1/shop/shops/{sid}/videos"
    asset_id, done = upload(client, owner["headers"], sid, clip)
    assert done.status_code == 200, done.text
    assert done.json()["video"]["width"] == 640 and done.json()["video"]["has_audio"]

    heard = []
    transcribe.set_transcriber(lambda p, d: heard.append(1) or [
        {"start": 0.5, "end": 2.5, "text": "Áo len mùa đông"}, {"start": 6.2, "end": 7.8, "text": "Ấm và nhẹ"}])
    r = client.post(f"{base}/edits", headers=owner["headers"],
                    json={"request": 'khung dọc, bỏ khoảng lặng, phụ đề, ghi "Áo len" giá 159k', "asset_ids": [asset_id]})
    assert r.status_code == 200, r.text
    first = r.json()["edit"]["id"]
    assert worker.run_once() and not worker.run_once()
    edit = client.get(f"{base}/edits/{first}", headers=owner["headers"]).json()["edit"]
    assert edit["status"] == "done", edit
    out = edit["output"]
    assert (out["width"], out["height"]) == (1080, 1920)
    assert 4.8 < out["duration"] < 6.0  # 8 s minus most of the 3 s silence
    assert [t["text"] for t in edit["plan"]["texts"]] == ["Áo len", "Chỉ 159k"]

    # The signed link plays without a key, supports seeking, and cannot be forged.
    part = client.get(out["url"], headers={"Range": "bytes=0-99"})
    assert part.status_code == 206 and len(part.content) == 100
    assert client.get("/v1/shop/media/abc.mp4").status_code == 404

    r = client.post(f"{base}/edits", headers=owner["headers"], json={"request": "đổi sang khung vuông", "parent_id": first})
    assert worker.run_once()
    second = client.get(f"{base}/edits/{r.json()['edit']['id']}", headers=owner["headers"]).json()["edit"]
    assert (second["output"]["width"], second["output"]["height"]) == (1080, 1080)
    assert second["plan"]["texts"] == edit["plan"]["texts"] and len(heard) == 1  # price kept, speech not paid twice

    assert client.get(f"{base}/edits/{first}", headers=other_owner["headers"]).status_code == 404


@needs_ffmpeg
def test_renamed_playlist_is_refused(client, owner, make_shop, roomy):
    sid = make_shop().id
    evil = b"#EXTM3U\n#EXTINF:1,\nfile:///etc/passwd\n#EXT-X-ENDLIST\n"
    asset_id, done = upload(client, owner["headers"], sid, evil, "a.mp4")
    assert done.status_code == 422


@needs_ffmpeg
def test_upload_limits(client, owner, make_shop, roomy):
    sid = make_shop().id
    base = f"/v1/shop/shops/{sid}/videos/uploads"
    assert client.post(base, headers=owner["headers"], json={"size": 999 * storage.MB}).status_code == 413
    asset_id = client.post(base, headers=owner["headers"], json={"size": 10}).json()["id"]
    assert client.put(f"{base}/{asset_id}?offset=0", headers=owner["headers"], content=b"12345").json()["received"] == 5
    # A repeated piece is ignored and reports where to continue.
    assert client.put(f"{base}/{asset_id}?offset=0", headers=owner["headers"], content=b"12345").json()["received"] == 5
    assert client.put(f"{base}/{asset_id}?offset=5", headers=owner["headers"], content=b"123456").status_code == 400
    assert client.post(f"{base}/{asset_id}/finish", headers=owner["headers"]).status_code == 409


def _ready(db, shop_id, kind="upload"):
    a = ShopVideoAsset(shop_id=shop_id, kind=kind, status="ready", name="x.mp4", size=3, duration=2, width=10, height=10)
    db.add(a)
    db.commit()
    storage.asset_path(a).write_bytes(b"abc")
    return a


def test_month_limit_queue_limit_and_restart(client, owner, make_shop, db, roomy):
    shop = make_shop()
    shop.set_plan(db, "free")
    sid = shop.id
    asset = _ready(db, sid)
    url, body = f"/v1/shop/shops/{sid}/videos/edits", {"request": "cắt", "asset_ids": [asset.id]}
    for _ in range(service.MAX_WAITING):
        assert client.post(url, headers=owner["headers"], json=body).status_code == 200
    assert client.post(url, headers=owner["headers"], json=body).status_code == 429
    edits = db.query(ShopVideoEdit).filter_by(shop_id=sid).all()
    edits[0].status, edits[0].attempts = "running", 1
    edits[1].status, edits[1].attempts = "running", 2
    edits[2].status = "done"
    db.commit()
    service.requeue_interrupted(db)
    assert [e.status for e in edits] == ["queued", "failed", "done"]
    db.query(ShopVideoEdit).filter_by(shop_id=sid).update({"status": "done"})
    db.add_all([ShopVideoEdit(shop_id=sid, status="done") for _ in range(5)])
    db.commit()
    assert client.post(url, headers=owner["headers"], json=body).status_code == 402


def test_publish_video_to_facebook(client, owner, make_shop, db, graph, roomy):
    shop = make_shop()
    shop.connect_page("111")
    sid = shop.id
    out = _ready(db, sid, "output")
    edit = ShopVideoEdit(shop_id=sid, status="done", output_id=out.id)
    db.add(edit)
    db.commit()
    r = client.post(f"/v1/shop/shops/{sid}/videos/edits/{edit.id}/publish", headers=owner["headers"],
                    json={"channel": "facebook", "text": "Áo len mới"})
    assert r.status_code == 200, r.text
    post = r.json()["post"]
    assert post["status"] == "processing" and post["kind"] == "video"
    call = graph.of("publish_video")[0]
    assert "/v1/shop/media/" in str(call) and "Áo len mới" in str(call)
    r = client.post(f"/v1/shop/shops/{sid}/channels/posts/{post['id']}/refresh", headers=owner["headers"])
    assert r.status_code == 200 and r.json()["post"]["status"] == "published"


def test_expired_link_and_cleanup(client, owner, make_shop, db, roomy, monkeypatch):
    from datetime import datetime, timedelta, timezone

    sid = make_shop().id
    a = _ready(db, sid)
    url = storage.signed_path(a, 60)
    assert client.get(url).status_code == 200
    real = time.time
    monkeypatch.setattr(storage.time, "time", lambda: real() + 120)
    assert client.get(url).status_code == 404
    monkeypatch.undo()
    a.created_at = datetime.now(timezone.utc) - timedelta(days=8)
    db.commit()
    orphan = storage.media_root() / "99999999"
    orphan.mkdir()
    service.cleanup(db)
    db.refresh(a)
    assert a.status == "deleted" and not storage.asset_path(a).exists() and not orphan.exists()


def test_facebook_refusing_a_video_is_a_channel_error(monkeypatch):
    """The error class was never imported, so a refused video stopped the publisher with a NameError."""
    from app.shop.channels import facebook
    from app.shop.channels.base import ChannelError
    from app.shop.services.facebook.graph import GraphError

    class Refuses:
        def publish_video(self, *_args):
            raise GraphError("no permission")

    monkeypatch.setattr(facebook, "get_graph", lambda: Refuses())
    with pytest.raises(ChannelError):
        facebook._graph_call("publish_video", "token", "page", "https://example.com/v.mp4", "text")
