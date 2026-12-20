import numpy
import pytest

BDSP_SCENES = (
    ("bdsp_tbox", "bdsp_tbox_scene"),
    ("bdsp_run", "bdsp_run_scene"),
    ("route_202", "route_202_scene"),
    ("roamer", "bdsp_roamer_scene"),
    ("bdsp_bag", "bdsp_bag_scene"),
)


def test_game_gate_holds_unknown_blips_but_not_confirmed_changes():
    from cycv.cv import GameGate

    gate = GameGate()
    assert gate.read(None, 0) is None
    assert gate.read("Pokémon Brilliant Diamond", 1) == "Pokémon Brilliant Diamond"
    assert gate.read("", 1.1) == "Pokémon Brilliant Diamond"
    assert gate.read("garbled OCR", 1.5) == "Pokémon Brilliant Diamond"
    assert gate.read(None, 2.1) is None
    assert gate.read("Pokémon Sword", 2.2) == "Pokémon Sword"


@pytest.mark.parametrize("game", [None, "Pokémon FireRed Version", "Pokémon Sword"])
def test_bdsp_comparisons_never_run_in_other_or_unknown_games(monkeypatch, game):
    from cycv.cv import CV, _score_scenes

    def forbidden(*args, **kwargs):
        pytest.fail("BDSP SSIM ran outside BDSP")

    for _, attribute in BDSP_SCENES:
        monkeypatch.setattr(getattr(CV, attribute), "ssim_match", forbidden)
    scores, _ = _score_scenes(
        numpy.zeros((1080, 1920, 3), dtype=numpy.uint8), 0, game=game
    )
    assert all(name not in scores for name, _ in BDSP_SCENES)
    assert "home" in scores and "boot" in scores


@pytest.mark.parametrize("game", ["Pokémon Brilliant Diamond", "Pokémon Shining Pearl"])
@pytest.mark.parametrize("name,attribute", BDSP_SCENES)
def test_bdsp_scenes_still_match_in_both_bdsp_games(game, name, attribute):
    from cycv.cv import CV, _score_scenes

    scene = getattr(CV, attribute)
    frame = numpy.zeros((1080, 1920, 3), dtype=numpy.uint8)
    frame[scene.y : scene.y + scene.h, scene.x : scene.x + scene.w] = scene.buffer
    scores, _ = _score_scenes(frame, 0, game=game)
    assert scores[name] > 0.98


@pytest.mark.parametrize("name", ["change_grip_order", "afk_change_grip_order"])
def test_change_grip_order_is_scored_without_matching_other_screens(monkeypatch, name):
    from cycv.cv import CV, _score_scenes

    scene = getattr(CV, f"{name}_scene")
    monkeypatch.setattr(scene, "_last", None, raising=False)
    frame = numpy.zeros((1080, 1920, 3), dtype=numpy.uint8)
    frame[scene.y : scene.y + scene.h, scene.x : scene.x + scene.w] = scene.buffer
    scores, _ = _score_scenes(frame, 0)
    assert scores[name] > 0.98
    frame[:] = 0
    scores, _ = _score_scenes(frame, 1_000_000_000)
    assert scores[name] < 0.98


@pytest.mark.parametrize("name", ["home", "afk_home"])
def test_home_detection_does_not_reuse_a_match_after_leaving(monkeypatch, name):
    from cycv.cv import CV, _score_scenes

    scene = getattr(CV, f"{name}_screen_scene")
    monkeypatch.setattr(scene, "_last", None, raising=False)
    frame = numpy.zeros((1080, 1920, 3), dtype=numpy.uint8)
    frame[scene.y : scene.y + scene.h, scene.x : scene.x + scene.w] = scene.buffer

    scores, _ = _score_scenes(frame, 0)
    assert scores[name] > 0.9

    scores, _ = _score_scenes(numpy.zeros_like(frame), 100_000_000)
    assert scores[name] < 0.9


def test_quick_settings_scene_matches_template():
    from cycv.cv import CV

    scene = CV.quick_settings_scene
    frame = numpy.zeros((scene.y + scene.h, scene.x + scene.w, 3), dtype=numpy.uint8)
    frame[scene.y : scene.y + scene.h, scene.x : scene.x + scene.w] = scene.buffer
    assert scene.ssim_match(frame) > CV.QUICK_SETTINGS_THRESHOLD

    frame[scene.y : scene.y + scene.h, scene.x : scene.x + scene.w] = 255
    assert scene.ssim_match(frame) <= CV.QUICK_SETTINGS_THRESHOLD


def test_scrape_text_crops_columns_as_well_as_rows(monkeypatch):
    from cycv.cv import CV

    seen = []
    monkeypatch.setattr(CV, "_recognize", lambda gray: seen.append(gray.shape) or "x")
    CV.scrape_text(numpy.zeros((1080, 1920, 3), dtype=numpy.uint8), y=870, h=260, w=860)

    assert seen == [(210, 860)]


def test_fast_ssim_matches_skimage():
    from skimage.metrics import structural_similarity

    from cycv.cv import _window_stats, fast_ssim

    rng = numpy.random.default_rng(0)
    ref = rng.integers(0, 255, (90, 120, 3), dtype=numpy.uint8)
    other = numpy.clip(ref + rng.normal(0, 20, ref.shape), 0, 255).astype(numpy.uint8)
    ref_f = ref.astype(numpy.float32)
    got = fast_ssim(ref_f, _window_stats(ref_f), other)
    assert abs(got - structural_similarity(ref, other, channel_axis=-1)) < 1e-4


def test_scene_reuses_score_within_interval_and_rejects_far_frames():
    from cycv.cv import Scene

    ref = numpy.full((64, 64, 3), 100, dtype=numpy.uint8)
    scene = Scene(ref, w=64, h=64, scale=1.0, interval=1.0, reject=30)
    assert scene.ssim_match(ref, 1.0, now_ns=0) > 0.99
    white = numpy.full_like(ref, 255)
    assert scene.ssim_match(white, 1.0, now_ns=5e8) > 0.99  # cached
    assert scene.ssim_match(white, 1.0, now_ns=2e9) == 0.0  # rejected


@pytest.mark.parametrize("final_scene", ["elgato_no_signal", "change_grip_order"])
def test_cv_worker_preserves_encounter_state_and_releases_frames(
    monkeypatch, tmp_path, final_scene
):
    """Exercise the real worker orchestration without OCR, capture, or a child process."""
    import io
    from types import SimpleNamespace

    from cynthia.utils.drive import Drive

    from cycv import cv

    def initialize(self, dman, *args, **kwargs):
        """Replace process-backed namespaces with local test state."""
        self.ns = SimpleNamespace(run=True)
        self.uns = dman.uns

    monkeypatch.setattr(cv.Daemon, "__init__", initialize)
    monkeypatch.setattr(cv.CVDaemon, "start", lambda self: None)
    monkeypatch.setattr(cv, "get_ocr", lambda: None)
    monkeypatch.setattr(cv.os, "nice", lambda value: None)
    monkeypatch.setattr(
        cv.UVC, "frame_to_buffer", lambda frame: io.BytesIO(cv.PNG_SIGNATURE + b"png")
    )
    monkeypatch.setattr(cv.CV, "scrape_text", lambda *a, **k: "Pokémon Shining Pearl")
    scores = iter(("home", "home", "bdsp_tbox", "bdsp_tbox", final_scene))
    texts = iter(("A wild Pokémon appeared!", ""))

    def score(frame, stamp, **kwargs):
        """Feed deterministic scenes and the encounter-start OCR text."""
        scene = next(scores)
        if scene == "home" and stamp == 6_000_000_000:
            monkeypatch.setattr(cv.CV, "scrape_text", lambda *a, **k: " \t")
        if scene == "bdsp_tbox":
            text = next(texts)
            monkeypatch.setattr(cv.CV, "scrape_text", lambda *a, **k: text)
        return {scene: 1.0}, None

    monkeypatch.setattr(cv, "_score_scenes", score)
    dman = SimpleNamespace(
        uns=SimpleNamespace(),
        drive=Drive(tmp_path),
        context=SimpleNamespace(args=SimpleNamespace(hunt="Cresselia")),
    )
    daemon = cv.CVDaemon(dman)
    events = []

    async def request(peer, operation, **kwargs):
        events.append((peer, operation, kwargs))

    daemon.context = SimpleNamespace(request=request)
    claims = []

    class Ring:
        """Supply five accepted frames and then end the worker."""

        seq = 0

        def wait_frame(self, last_seq, timeout):
            """Return the next timestamped frame or request shutdown."""
            if last_seq == 5:
                import time

                time.sleep(0.2)
                daemon.ns.run = False
                return None
            claim = SimpleNamespace(
                seq=last_seq + 1,
                time_ns=(last_seq + 1) * 3_000_000_000,
                frame=numpy.zeros(cv.FB0.shape(), dtype=numpy.uint8),
                released=False,
            )
            claim.release = lambda: setattr(claim, "released", True)
            claims.append(claim)
            return claim

    drive = dman.drive
    daemon.loop(daemon.ns, daemon.uns, Ring(), drive)
    assert all(claim.released for claim in claims)
    assert daemon.ns.game == "Pokémon Shining Pearl"
    assert not daemon.ns.home and not daemon.ns.playing
    encounter = [event for event in events if event[0] == "NXBTDaemon"]
    assert len(encounter) == 1
    peer, operation, event = encounter[0]
    assert (peer, operation, event["active"]) == ("NXBTDaemon", "encounter", True)
    assert event["event_id"]
    assert daemon.uns.last_encounter_time is not None
    assert daemon._cv_state["preview"]["png"] == cv.PNG_SIGNATURE + b"png"
    log = drive.path(daemon.ns.encounter_log).read_text()
    assert ",Pokémon Shining Pearl,3000.000000" in log
