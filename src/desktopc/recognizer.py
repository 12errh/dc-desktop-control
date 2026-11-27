from __future__ import annotations

import time
from typing import Optional

import cv2
import mediapipe as mp
from mediapipe.tasks.python import vision as mp_vision
from mediapipe.tasks import python as mp_python
import numpy as np

from .gestures import HandObservation, Landmark, classify_hand_shape


class HandRecognizer:
    def __init__(self, model_path: str, config):
        self.model_path = model_path
        self.config = config
        self._recognizer = None
        self._last_timestamp_ms = 0

    def open(self) -> bool:
        if self._recognizer is not None:
            return True
        base = mp_python.BaseOptions(model_asset_path=self.model_path)
        options = mp_vision.GestureRecognizerOptions(
            base_options=base,
            running_mode=mp_vision.RunningMode.VIDEO,
            num_hands=2,
            min_hand_detection_confidence=0.4,
            min_hand_presence_confidence=0.4,
            min_tracking_confidence=0.4,
        )
        self._recognizer = mp_vision.GestureRecognizer.create_from_options(options)
        return True

    def close(self) -> None:
        if self._recognizer is not None:
            self._recognizer.close()
            self._recognizer = None

    def process(self, frame_bgr: np.ndarray) -> Optional[HandObservation]:
        hands = self.process_hands(frame_bgr)
        return hands[0] if hands else None

    def process_hands(self, frame_bgr: np.ndarray) -> list[HandObservation]:
        if self._recognizer is None:
            self.open()
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        now_ms = int(time.perf_counter() * 1000)
        if now_ms <= self._last_timestamp_ms:
            now_ms = self._last_timestamp_ms + 1
        self._last_timestamp_ms = now_ms
        result = self._recognizer.recognize_for_video(image, now_ms)
        return [
            self._observation(result, index, now_ms / 1000.0)
            for index in range(len(result.hand_landmarks))
        ]

    def _observation(self, result, index: int, timestamp: float) -> HandObservation:
        landmarks = [
            Landmark(float(lm.x), float(lm.y), float(lm.z))
            for lm in result.hand_landmarks[index]
        ]

        gesture = "None"
        score = 0.0
        if index < len(result.gestures) and result.gestures[index]:
            category = result.gestures[index][0]
            gesture = category.category_name
            score = float(category.score)

        # The canned classifier is the reference when confident, but geometry
        # is steadier under poor lighting and unusual hand angles.
        geo_gesture, geo_score = classify_hand_shape(landmarks)
        if geo_gesture in {"Open_Palm", "Closed_Fist"} and (score < 0.85 or gesture != geo_gesture):
            gesture = geo_gesture
            score = max(score, geo_score)

        handedness = "Unknown"
        if index < len(result.handedness) and result.handedness[index]:
            handedness = result.handedness[index][0].category_name

        return HandObservation(
            landmarks=landmarks,
            gesture=gesture,
            score=score,
            handedness=handedness,
            timestamp=timestamp,
        )
