from pathlib import Path

import cv2
import numpy
import pytest

from cycv import frlg
from cycv.cv import CV

FIXTURES = Path(__file__).parent / "fixtures"
GAME = "Pokémon FireRed Version"


def detector():
    return frlg.SparkleEncounter(
        CV.frlg_battle_box_scene,
        CV.frlg_battle_text_empty_scene,
        CV.frlg_enemy_panel_scene,
    )


def clip(name):
    with numpy.load(FIXTURES / f"frlg_{name}.npz") as data:
        return data["frames"], data["stamps"]


def replay(instance, frames, stamps, **kwargs):
    options = {"game": GAME, "hunt": "any species", "active": True, **kwargs}
    results = []
    for frame, stamp in zip(frames, stamps):
        result = instance.update(frame, int(stamp), **options)
        if result is not None:
            results.append(result)
    return results


@pytest.mark.parametrize("species", ["deoxys", "lugia", "mewtwo"])
def test_real_shiny_animation_is_detected_without_species_or_palette_checks(species):
    frames, stamps = clip(f"{species}_sparkles")
    game = "Pokémon LeafGreen Version" if species == "lugia" else GAME
    results = replay(detector(), frames, stamps, game=game)
    assert len(results) == 1
    assert results[0].shiny
    assert results[0].elapsed_ms > 0


def test_complete_live_normal_encounter_has_no_shiny_signal():
    frames, stamps = clip("normal_capture")
    results = replay(detector(), frames, stamps)
    assert len(results) == 1
    assert not results[0].shiny


@pytest.mark.parametrize(
    "options",
    [
        {"game": ""},
        {"game": "Pokémon Brilliant Diamond"},
        {"hunt": None},
        {"hunt": ""},
        {"active": False},
    ],
)
def test_disabled_gates_do_not_even_compare_frlg_scenes(monkeypatch, options):
    instance = detector()

    def forbidden(*args, **kwargs):
        pytest.fail("FRLG comparison ran outside the game/hunt gate")

    monkeypatch.setattr(instance.battle_box, "ssim_match", forbidden)
    frames, stamps = clip("mewtwo_sparkles")
    assert not replay(instance, frames, stamps, **options)


def test_sparkle_search_runs_only_inside_the_blank_text_window(monkeypatch):
    frames, stamps = clip("mewtwo_sparkles")
    instance = detector()
    search = frlg.sparkle_candidates
    calls = []

    def bounded(frame, previous):
        assert instance.started_ns is not None
        assert instance.scores["frlg_battle_box"] > 0.9
        assert instance.scores["frlg_battle_text_empty"] > 0.92
        calls.append(1)
        return search(frame, previous)

    monkeypatch.setattr(frlg, "sparkle_candidates", bounded)
    assert replay(instance, frames, stamps)[0].shiny
    count = len(calls)
    tail = numpy.arange(1, 6) * 33_333_333 + stamps[-1]
    assert not replay(instance, [frames[-1]] * len(tail), tail)
    assert len(calls) == count


def test_persistent_gold_and_one_star_are_not_an_animation():
    frame = numpy.zeros((160, 240, 3), dtype=numpy.uint8)
    color = cv2.cvtColor(numpy.uint8([[[27, 180, 255]]]), cv2.COLOR_HSV2BGR)[0, 0]
    star = cv2.resize(frlg.STAR, (15, 15), interpolation=cv2.INTER_NEAREST).astype(bool)
    frame[20:35, 140:155][star] = color
    previous, found = frlg.sparkle_candidates(frame, None)
    assert not found
    for _ in range(5):
        previous, found = frlg.sparkle_candidates(frame, previous)
        assert not found


def test_one_transient_star_is_not_enough_to_report_a_shiny():
    frames, _ = clip("mewtwo_sparkles")
    baseline = frames[0].copy()
    single = baseline.copy()
    color = cv2.cvtColor(numpy.uint8([[[27, 180, 255]]]), cv2.COLOR_HSV2BGR)[0, 0]
    star = cv2.resize(frlg.STAR, (15, 15), interpolation=cv2.INTER_NEAREST).astype(bool)
    single[20:35, 140:155][star] = color
    results = replay(
        detector(),
        [baseline, single, baseline, baseline, frames[-1]],
        [0, 33_333_333, 66_666_666, 300_000_000, 600_000_000],
    )
    assert len(results) == 1
    assert not results[0].shiny


@pytest.mark.parametrize("name", ["mewtwo_partial_normal", "lugia_partial_normal"])
def test_partial_normal_footage_never_reports_a_shiny(name):
    frames, stamps = clip(name)
    assert not any(result.shiny for result in replay(detector(), frames, stamps))


def test_capture_gap_or_hunt_change_cancels_pending_animation():
    frames, stamps = clip("mewtwo_sparkles")
    instance = detector()
    assert not replay(instance, frames[:2], stamps[:2])
    interrupted = stamps[2:] + 1_000_000_000
    assert not replay(instance, frames[2:], interrupted)
    instance = detector()
    assert not replay(instance, frames[:2], stamps[:2])
    assert not replay(instance, frames[2:], stamps[2:], active=False)
    assert instance.started_ns is None
    assert instance.previous is None


def test_duplicate_timestamps_cannot_produce_extra_evidence():
    frames, stamps = clip("mewtwo_sparkles")
    repeated_frames = numpy.repeat(frames, 2, axis=0)
    repeated_stamps = numpy.repeat(stamps, 2)
    results = replay(detector(), repeated_frames, repeated_stamps)
    assert len(results) == 1
    assert results[0].shiny


@pytest.mark.parametrize("kind", ["game", "status", "both"])
def test_unknown_gate_hiccup_preserves_confirmed_sparkles(kind):
    frames, stamps = clip("deoxys_sparkles")
    instance = detector()
    results = []
    hiccup = False
    for frame, stamp in zip(frames, stamps):
        drop = instance.shiny and not hiccup
        if drop:
            hiccup = True
        result = instance.update(
            frame,
            int(stamp),
            game=None if drop and kind in ("game", "both") else GAME,
            hunt="any species",
            active=None if drop and kind in ("status", "both") else True,
        )
        if result:
            results.append(result)
    assert hiccup
    assert len(results) == 1 and results[0].shiny


@pytest.mark.parametrize("kind", ["pause", "game_change", "hunt_clear", "hunt_change"])
def test_confirmed_stop_or_change_still_cancels_an_armed_check(kind):
    frames, stamps = clip("deoxys_sparkles")
    instance = detector()
    results = []
    changed = False
    for frame, stamp in zip(frames, stamps):
        drop = instance.shiny and not changed
        if drop:
            changed = True
        result = instance.update(
            frame,
            int(stamp),
            game=(
                "Pokémon Brilliant Diamond" if drop and kind == "game_change" else GAME
            ),
            hunt=(
                None
                if drop and kind == "hunt_clear"
                else "new hunt" if drop and kind == "hunt_change" else "any species"
            ),
            active=False if drop and kind == "pause" else True,
        )
        if result:
            results.append(result)
    assert changed
    assert not results


def test_unknown_status_cannot_extend_an_armed_window_forever():
    frames, _ = clip("deoxys_sparkles")
    ambiguous = frames[0].copy()
    ambiguous[122:138, 8:140] = 0
    instance = detector()
    for index in range(61):
        assert (
            instance.update(
                frames[0] if index == 0 else ambiguous,
                index * 200_000_000,
                game=GAME if index == 0 else None,
                hunt="any species",
                active=True if index == 0 else None,
            )
            is None
        )
        if index == 25:
            assert instance.started_ns == 0 and not instance.completed
        if index == 51:
            assert instance.completed
    assert instance.started_ns is None


def test_enemy_hp_panel_prevents_mid_battle_rearming():
    frames, stamps = clip("mewtwo_sparkles")
    middle = frames[-1].copy()
    blank = frames[0]
    middle[122:138, 8:140] = blank[122:138, 8:140]
    assert CV.frlg_enemy_panel_scene.ssim_match(middle) > 0.8
    assert not replay(detector(), [middle] * 3, stamps[:3])


@pytest.mark.parametrize(
    "mode",
    [
        "active",
        "paused",
        "unavailable",
        "stopped",
        "hiccup",
        "scene_hiccup",
        "controller_stop",
    ],
)
def test_worker_uses_fresh_controller_hunt_state_and_existing_stop_notice_path(
    monkeypatch, tmp_path, mode
):
    import io
    import time
    from types import SimpleNamespace

    from cynthia.utils.drive import Drive

    from cycv import cv

    def initialize(self, dman, *args, **kwargs):
        self.ns = SimpleNamespace(run=True)
        self.uns = dman.uns

    monkeypatch.setattr(cv.Daemon, "__init__", initialize)
    monkeypatch.setattr(cv.CVDaemon, "start", lambda self: None)
    monkeypatch.setattr(cv, "get_ocr", lambda: None)
    monkeypatch.setattr(cv.os, "nice", lambda value: None)
    monkeypatch.setattr(
        cv.UVC, "frame_to_buffer", lambda frame: io.BytesIO(cv.PNG_SIGNATURE + b"png")
    )
    score_count = 0

    def score(*args, **kwargs):
        nonlocal score_count
        score_count += 1
        return {
            "home": 1.0 if mode == "scene_hiccup" and score_count == 30 else 0.1
        }, None

    monkeypatch.setattr(cv, "_score_scenes", score)
    monkeypatch.setattr(cv.CV, "scrape_text", lambda *a, **k: "")
    dman = SimpleNamespace(
        uns=SimpleNamespace(),
        drive=Drive(tmp_path),
        context=SimpleNamespace(args=SimpleNamespace(hunt="any species")),
    )
    daemon = cv.CVDaemon(dman)
    daemon.ns.game = GAME
    daemon.uns.nxbt_daemon_stop = mode == "stopped"
    calls = []
    status_count = 0

    async def request(peer, operation, **kwargs):
        nonlocal status_count
        calls.append((peer, operation, kwargs))
        if operation == "status":
            status_count += 1
            if mode == "unavailable" or mode == "hiccup" and status_count == 2:
                raise RuntimeError("Controller status is unavailable")
            return {
                "worker_running": not (mode == "controller_stop" and score_count >= 20),
                "connected": True,
                "looping": mode != "paused",
                "paused": mode == "paused",
                "restarting": False,
            }

    daemon.context = SimpleNamespace(request=request)
    frames, stamps = clip("mewtwo_sparkles")

    class Ring:
        seq = 0

        def wait_frame(self, last_seq, timeout):
            if last_seq == len(frames):
                time.sleep(0.3)
                daemon.ns.run = False
                return None
            if mode == "controller_stop" and last_seq == 20:
                time.sleep(0.3)
            time.sleep(0.01)
            frame = numpy.zeros((1080, 1920, 3), dtype=numpy.uint8)
            frame[5:1045, 180:1740] = cv2.resize(
                frames[last_seq], (1560, 1040), interpolation=cv2.INTER_NEAREST
            )
            claim = SimpleNamespace(
                seq=last_seq + 1,
                time_ns=int(stamps[last_seq]),
                frame=frame,
                release=lambda: None,
            )
            return claim

    daemon.loop(daemon.ns, daemon.uns, Ring(), dman.drive)
    encounters = [call for call in calls if call[:2] == ("NXBTDaemon", "encounter")]
    notices = [call for call in calls if call[:2] == ("Bot", "notify")]
    expected = mode in ("active", "hiccup", "scene_hiccup")
    assert len(encounters) == int(expected)
    assert len(notices) == int(expected)
    if mode in ("hiccup", "controller_stop"):
        assert status_count >= 2
    if mode == "scene_hiccup":
        assert score_count >= 30
    if expected:
        assert encounters[0][2]["active"] is True
        assert notices[0][2]["text"]["kind"] == "cv.shiny"
        assert notices[0][2]["text"]["event_id"] == encounters[0][2]["event_id"]
        assert daemon.uns.encounter_count == 1
