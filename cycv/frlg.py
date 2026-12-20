"""Species-independent sparkle detection within FRLG hunt encounter windows."""

import math
from dataclasses import dataclass

import cv2
import numpy

FRLG_TITLES = {"Pokémon FireRed Version", "Pokémon LeafGreen Version"}


def game_frame(frame):
    """Reduce the supplied 1080p GBA viewport to native resolution."""
    return cv2.resize(frame[5:1045, 180:1740], (240, 160), interpolation=cv2.INTER_AREA)


def _star_template():
    points = []
    for index in range(10):
        angle = -math.pi / 2 + index * math.pi / 5
        radius = 15 if index % 2 == 0 else 6.5
        points.append(
            (round(15 + radius * math.cos(angle)), round(15 + radius * math.sin(angle)))
        )
    template = numpy.zeros((31, 31), dtype=numpy.uint8)
    cv2.fillPoly(template, [numpy.array(points)], 1)
    x, y, w, h = cv2.boundingRect(template)
    return cv2.resize(
        template[y : y + h, x : x + w], (31, 31), interpolation=cv2.INTER_NEAREST
    )


STAR = _star_template()


def sparkle_candidates(frame, previous):
    """Find newly visible five-point stars, excluding persistent sprite colors."""
    hsv = cv2.cvtColor(frame[:100, 125:235], cv2.COLOR_BGR2HSV)
    hue, saturation, value = cv2.split(hsv)
    mask = ((hue >= 18) & (hue <= 40) & (saturation >= 80) & (value >= 200)).astype(
        numpy.uint8
    )
    candidates = []
    if previous is not None:
        _, labels, stats, centers = cv2.connectedComponentsWithStats(mask)
        for label, (x, y, w, h, area) in enumerate(stats[1:], 1):
            if not (8 <= w <= 20 and 8 <= h <= 20 and area >= 30):
                continue
            component = (labels[y : y + h, x : x + w] == label).astype(numpy.uint8)
            new = (component & (previous[y : y + h, x : x + w] == 0)).sum()
            if new / area <= 0.6:
                continue
            normalized = cv2.resize(
                component, (31, 31), interpolation=cv2.INTER_NEAREST
            )
            dice = 2 * (normalized & STAR).sum() / (normalized.sum() + STAR.sum())
            if dice >= 0.78:
                candidates.append(tuple(centers[label]))
    return mask, candidates


@dataclass(frozen=True)
class Encounter:
    elapsed_ms: float
    shiny: bool


class SparkleEncounter:
    def __init__(self, battle_box, blank_box, enemy_panel):
        self.battle_box = battle_box
        self.blank_box = blank_box
        self.enemy_panel = enemy_panel
        self.last_ns = None
        self.key = None
        self.reset()

    def reset(self):
        self.started_ns = None
        self.last_box_ns = None
        self.previous = None
        self.sightings = []
        self.shiny = False
        self.completed = False
        self.scores = {}

    def update(self, frame, now_ns, *, game, hunt, active):
        """Search only an active FRLG hunt's blank-to-first-text interval."""
        armed = self.started_ns is not None and not self.completed
        if armed and self.key is not None and hunt == self.key[1]:
            if not game:
                game = self.key[0]
            if active is None:
                active = True
        key = (game, hunt)
        if game not in FRLG_TITLES or not hunt or active is not True:
            self.reset()
            self.key = None
            self.last_ns = now_ns
            return None
        if key != self.key:
            self.reset()
            self.key = key
            self.last_ns = None
        if self.last_ns is not None:
            if now_ns <= self.last_ns:
                return None
            if now_ns - self.last_ns > 500_000_000 and self.started_ns is not None:
                # Missing animation frames cannot justify a normal or shiny verdict.
                self.completed = True
                self.started_ns = None
                self.previous = None
        self.last_ns = now_ns
        self.scores = {
            "frlg_battle_box": self.battle_box.ssim_match(frame),
            "frlg_battle_text_empty": self.blank_box.ssim_match(frame),
        }
        if self.scores["frlg_battle_box"] <= 0.9:
            self.previous = None
            if self.last_box_ns is not None and now_ns - self.last_box_ns > 300_000_000:
                self.reset()
            return None
        self.last_box_ns = now_ns
        if self.completed:
            return None
        if self.started_ns is not None and now_ns - self.started_ns > 10_000_000_000:
            self.completed = True
            self.previous = None
            return None
        empty = self.scores["frlg_battle_text_empty"] > 0.92
        if not empty:
            text = cv2.cvtColor(frame[122:138, 8:140], cv2.COLOR_BGR2HSV)
            if ((text[:, :, 1] < 100) & (text[:, :, 2] >= 180)).sum() < 8:
                self.previous = None
                return None
        if self.started_ns is None:
            if not empty or self.enemy_panel.ssim_match(frame) > 0.8:
                self.completed = True
                return None
            self.started_ns = now_ns
        if not empty:
            if now_ns - self.started_ns < 500_000_000:
                self.completed = True
                self.previous = None
                return None
            result = Encounter((now_ns - self.started_ns) / 1_000_000, self.shiny)
            self.completed = True
            self.previous = None
            return result
        if not self.shiny:
            self.previous, candidates = sparkle_candidates(frame, self.previous)
            self.sightings = [
                item for item in self.sightings if now_ns - item[0] <= 600_000_000
            ]
            for center in candidates:
                if any(
                    now_ns > stamp and math.dist(center, earlier) >= 12
                    for stamp, earlier in self.sightings
                ):
                    self.shiny = True
                self.sightings.append((now_ns, center))
        return None
