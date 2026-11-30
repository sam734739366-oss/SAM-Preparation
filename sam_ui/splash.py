"""Non-blocking cinematic splash with deterministic gold particles."""

from dataclasses import dataclass
from pathlib import Path
import math
import random

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import QColor, QConicalGradient, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from sam_ui.styles import GOLD, GOLD_DARK, GOLD_LIGHT, NAVY, arabic_font_family


@dataclass
class Particle:
    x: float
    y: float
    radius: float
    speed: float
    drift: float
    phase: float


class SplashScreen(QWidget):
    finished = Signal()

    def __init__(self, parent=None, duration_ms=3200, sound_path=None, reduced_motion=False):
        super().__init__(parent)
        self.duration_ms = max(40, int(duration_ms))
        self.reduced_motion = reduced_motion
        self.setWindowTitle("SAM Preparation")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumSize(820, 520)
        self.setObjectName("splash-screen")
        self._elapsed = 0
        self._started = False
        self._finished = False
        self._sound = None
        self._particles = []
        randomizer = random.Random(2026)
        for _ in range(64):
            self._particles.append(Particle(
                randomizer.random(), randomizer.random(), randomizer.uniform(0.7, 2.5),
                randomizer.uniform(0.00008, 0.00032), randomizer.uniform(-0.00008, 0.00008),
                randomizer.uniform(0, math.tau),
            ))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(70, 72, 70, 60)
        layout.addStretch(2)
        self.letter_labels = []
        letters = QHBoxLayout()
        letters.setSpacing(17)
        for letter in "SAM":
            label = QLabel(letter)
            label.setObjectName("splash-letter")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setStyleSheet(
                f"color: {GOLD_LIGHT}; background: transparent; font-size: 82px; "
                f"font-family: '{arabic_font_family()}', Tahoma; font-weight: 800;"
            )
            label.hide()
            self.letter_labels.append(label)
            letters.addWidget(label)
        layout.addLayout(letters)
        self.preparation_label = QLabel("PREPARATION")
        self.preparation_label.setObjectName("splash-preparation")
        self.preparation_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preparation_label.setStyleSheet(
            f"color: {GOLD}; background: transparent; font-size: 22px; letter-spacing: 7px; font-weight: 600;"
        )
        self.preparation_label.hide()
        layout.addWidget(self.preparation_label)
        self.tagline_label = QLabel("نظام إدارة الحضور والانصراف")
        self.tagline_label.setObjectName("splash-tagline")
        self.tagline_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tagline_label.setStyleSheet(
            f"color: #F4F1E8; background: transparent; font-size: 20px; "
            f"font-family: '{arabic_font_family()}', Tahoma;"
        )
        self.tagline_label.hide()
        layout.addWidget(self.tagline_label)
        self.progress_label = QLabel("جارٍ تجهيز مساحة العمل...")
        self.progress_label.setObjectName("splash-progress")
        self.progress_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.progress_label.setStyleSheet(f"color: #AAB8C9; background: transparent; font-size: 12px;")
        layout.addWidget(self.progress_label)
        layout.addStretch(3)
        self._timer = QTimer(self)
        self._timer.setInterval(16 if not reduced_motion else 30)
        self._timer.timeout.connect(self._tick)
        self._setup_sound(sound_path)

    def _setup_sound(self, sound_path):
        if sound_path is None:
            try:
                try:
                    from sam_core import config
                except ImportError:
                    import config
                sound_path = config.resource_path("audio/splash.wav")
            except (ImportError, AttributeError):
                return
        path = Path(str(sound_path))
        if not path.is_file() or path.suffix.lower() != ".wav":
            return
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtMultimedia import QSoundEffect
            self._sound = QSoundEffect(self)
            self._sound.setSource(QUrl.fromLocalFile(str(path)))
            self._sound.setVolume(0.35)
            self._sound.setLoopCount(1)
        except (ImportError, OSError, RuntimeError):
            self._sound = None

    def start(self, duration_ms=None):
        if self._started:
            return
        if duration_ms is not None:
            self.duration_ms = max(40, int(duration_ms))
        self._started = True
        self._elapsed = 0
        self._timer.start()
        if self._sound is not None:
            try:
                self._sound.play()
            except RuntimeError:
                pass
        self.update()

    def _tick(self):
        self._elapsed += self._timer.interval()
        progress = min(1.0, self._elapsed / self.duration_ms)
        thresholds = (0.08, 0.20, 0.32)
        for label, threshold in zip(self.letter_labels, thresholds):
            label.setVisible(progress >= threshold)
        self.preparation_label.setVisible(progress >= 0.52)
        self.tagline_label.setVisible(progress >= 0.70)
        if not self.reduced_motion:
            for particle in self._particles:
                particle.y -= particle.speed * self._timer.interval()
                particle.x += particle.drift * self._timer.interval()
                if particle.y < -0.03:
                    particle.y = 1.03
                    particle.x = random.Random(particle.phase + self._elapsed).random()
                if particle.x < -0.03:
                    particle.x = 1.03
                elif particle.x > 1.03:
                    particle.x = -0.03
        self.update()
        if progress >= 1.0:
            self._finish()

    def _finish(self):
        if self._finished:
            return
        self._finished = True
        self._timer.stop()
        if self._sound is not None:
            self._sound.stop()
        for label in self.letter_labels:
            label.show()
        self.preparation_label.show()
        self.tagline_label.show()
        self.finished.emit()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect()
        background = QLinearGradient(rect.topLeft(), rect.bottomRight())
        background.setColorAt(0.0, QColor("#050D1A"))
        background.setColorAt(0.48, QColor(NAVY))
        background.setColorAt(1.0, QColor("#10233B"))
        painter.fillRect(rect, background)
        glow = QConicalGradient(rect.center(), 35)
        glow.setColorAt(0.0, QColor(49, 42, 27, 75))
        glow.setColorAt(0.25, QColor(8, 20, 38, 0))
        glow.setColorAt(0.5, QColor(49, 42, 27, 75))
        glow.setColorAt(0.75, QColor(8, 20, 38, 0))
        glow.setColorAt(1.0, QColor(49, 42, 27, 75))
        painter.fillRect(rect.adjusted(22, 22, -22, -22), glow)
        frame = rect.adjusted(25, 25, -25, -25)
        painter.setPen(QPen(QColor(GOLD_DARK), 2))
        painter.drawRoundedRect(frame, 18, 18)
        painter.setPen(QPen(QColor(GOLD), 1))
        painter.drawRoundedRect(frame.adjusted(7, 7, -7, -7), 13, 13)
        for particle in self._particles:
            x = particle.x * rect.width()
            y = particle.y * rect.height()
            pulse = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(particle.phase + self._elapsed / 700))
            color = QColor(GOLD_LIGHT)
            color.setAlphaF(pulse * 0.65)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(int(x), int(y), particle.radius * 2, particle.radius * 2)
        painter.end()
