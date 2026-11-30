"""Dłoń z kamery: 21 punktów MediaPipe i podstawowa geometria.

Ten plik trafia też do zestawu dla studentów (lab/kit), dlatego komentarze są
po polsku, a kod działa na Pythonie 3.9+ bez dodatkowych bibliotek.

Punkty (landmarki) MediaPipe, numeracja od nadgarstka do czubków palców:

    0  nadgarstek (WRIST)
    kciuk:      1 CMC,  2 MCP,  3 IP,   4 TIP
    wskazujący: 5 MCP,  6 PIP,  7 DIP,  8 TIP
    środkowy:   9 MCP, 10 PIP, 11 DIP, 12 TIP
    serdeczny: 13 MCP, 14 PIP, 15 DIP, 16 TIP
    mały:      17 MCP, 18 PIP, 19 DIP, 20 TIP

MCP to knykieć (nasada palca), PIP i DIP to kolejne stawy, TIP to czubek.
Kamera wysyła x i y od 0 do 1 (ułamek szerokości i wysokości obrazu, y rośnie
w dół) oraz z (głębokość względem nadgarstka, mniej dokładna). Klasa Hand
przelicza x i y na piksele, żeby odległości nie zależały od proporcji obrazu.
Obraz jest odbity lustrzanie, jak w lusterku albo podglądzie z kamerki.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

WRIST = 0
FINGERS = ("thumb", "index", "middle", "ring", "pinky")
JOINTS: Dict[str, Tuple[int, int, int, int]] = {
    "thumb": (1, 2, 3, 4),  # CMC, MCP, IP, TIP
    "index": (5, 6, 7, 8),  # MCP, PIP, DIP, TIP
    "middle": (9, 10, 11, 12),
    "ring": (13, 14, 15, 16),
    "pinky": (17, 18, 19, 20),
}
FINGER_NAMES_PL = {
    "thumb": "kciuk",
    "index": "wskazujący",
    "middle": "środkowy",
    "ring": "serdeczny",
    "pinky": "mały",
}


class Hand:
    """Jedna dłoń z jednej klatki kamery.

    hand.gesture   gest rozpoznany przez MediaPipe, np. "Thumb_Up", albo "None"
    hand.score     pewność tego gestu, od 0 do 1
    hand.side      "Left" albo "Right" (która to dłoń, według MediaPipe)
    hand.frame     numer klatki (serwer po nim sprawdza wasze zgłoszenia)
    """

    def __init__(
        self,
        points: Sequence[Sequence[float]],
        width: int = 640,
        height: int = 480,
        side: Optional[str] = None,
        gesture: str = "None",
        score: float = 0.0,
        frame: Optional[int] = None,
        run: Optional[str] = None,
    ) -> None:
        if len(points) != 21:
            raise ValueError("dłoń ma 21 punktów, dostałem %d" % len(points))
        self.raw = [tuple(p) for p in points]
        self.width = width
        self.height = height
        self.side = side
        self.gesture = gesture or "None"
        self.score = score
        self.frame = frame
        self.run = run

    @classmethod
    def from_message(cls, msg: Dict[str, Any]) -> Optional["Hand"]:
        """Dłoń z wiadomości gestmq/detector/hand; None, gdy w kadrze nie ma dłoni."""
        points = msg.get("lm")
        if not points:
            return None
        return cls(
            points,
            width=msg.get("w", 640),
            height=msg.get("h", 480),
            side=msg.get("hand"),
            gesture=msg.get("gesture") or "None",
            score=msg.get("score") or 0.0,
            frame=msg.get("frame"),
            run=msg.get("run"),
        )

    def point(self, index: int) -> Tuple[float, float]:
        """(x, y) punktu w pikselach; x w prawo, y w dół."""
        x, y = self.raw[index][0], self.raw[index][1]
        return x * self.width, y * self.height

    def distance(self, a: int, b: int) -> float:
        """Odległość dwóch punktów w pikselach."""
        (ax, ay), (bx, by) = self.point(a), self.point(b)
        return math.hypot(ax - bx, ay - by)

    def joints(self, finger: str) -> Tuple[int, int, int, int]:
        """Numery czterech punktów palca, od nasady do czubka, np. joints("index") == (5, 6, 7, 8)."""
        return JOINTS[finger]

    def tip(self, finger: str) -> int:
        """Numer punktu na czubku palca."""
        return JOINTS[finger][3]

    def palm_size(self) -> float:
        """Wielkość dłoni: odległość nadgarstka od knykcia środkowego palca.

        Przydaje się do progów niezależnych od tego, jak daleko od kamery jest dłoń.
        """
        return self.distance(WRIST, 9) or 1.0

    def pinch(self) -> float:
        """Odległość czubka kciuka od czubka palca wskazującego, w wielkościach dłoni.

        Około 0,1 przy zetkniętych palcach, około 1 przy rozwartych.
        """
        return self.distance(4, 8) / self.palm_size()

    def __repr__(self) -> str:
        return "Hand(frame=%s, side=%s, gesture=%s)" % (self.frame, self.side, self.gesture)
