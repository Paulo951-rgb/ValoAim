"""Convert authoritative game actors into detections and merge them with CV.

The game is the authority for identity, team, visibility and head projection. A
CV detection that matches a native actor inherits those fields; an unmatched CV
detection keeps ``is_enemy=None`` (unknown team), never an invented enemy status.
"""

from __future__ import annotations

from valoaim.contracts import BBox, Detection, HeadEstimate, HeadMethod, Point
from valoaim.detection.model_registry import VALORANT_CLASSES
from valoaim.game.protocol import GameActor, GameState

_CLASS_INDEX = {name: index for index, name in enumerate(VALORANT_CLASSES)}


def _class_fields(name: str) -> tuple[int, str]:
    normalized = (name or "").strip().lower()
    if normalized in _CLASS_INDEX:
        return _CLASS_INDEX[normalized], normalized
    return -1, "unknown"


def actor_to_detection(actor: GameActor, state: GameState) -> Detection | None:
    box = actor.screen_box
    try:
        clipped = box.clipped(state.camera.width, state.camera.height)
    except Exception:
        return None
    class_id, class_name = _class_fields(actor.class_name)
    native_head = None
    if actor.head_confidence > 0.0:
        native_head = HeadEstimate(
            x=actor.head_screen.x,
            y=actor.head_screen.y,
            confidence=actor.head_confidence,
            method=HeadMethod.NATIVE,
            authoritative=True,
        )
    return Detection(
        frame_id=state.seq,
        t_capture=state.timestamp,
        class_id=class_id,
        class_name=class_name,
        confidence=0.99 if actor.visible else 0.50,
        bbox=clipped,
        native_actor_id=actor.actor_id,
        is_enemy=actor.is_enemy,
        alive=actor.alive,
        visible=actor.visible,
        distance_m=actor.distance_m,
        native_head=native_head,
    )


def detections_from_state(state: GameState) -> list[Detection]:
    """Native-only mode: every actor with an on-screen box becomes a detection."""
    out: list[Detection] = []
    for actor in state.actors:
        detection = actor_to_detection(actor, state)
        if detection is not None:
            out.append(detection)
    return out


def merge_native(detections: list[Detection], state: GameState) -> list[Detection]:
    """Attach native identity/team/head to CV detections by best IoU match."""
    if not state.actors:
        return detections
    available = list(state.actors)
    merged: list[Detection] = []
    for detection in detections:
        best: GameActor | None = None
        best_iou = 0.0
        for actor in available:
            try:
                overlap = detection.bbox.iou(actor.screen_box)
            except Exception:
                continue
            if overlap > best_iou:
                best_iou = overlap
                best = actor
        if best is None or best_iou < 0.15:
            merged.append(detection)
            continue
        available.remove(best)
        class_id, class_name = _class_fields(best.class_name)
        if class_id < 0:
            class_id, class_name = detection.class_id, detection.class_name
        native_head = None
        if best.head_confidence > 0.0:
            native_head = HeadEstimate(
                x=best.head_screen.x,
                y=best.head_screen.y,
                confidence=best.head_confidence,
                method=HeadMethod.NATIVE,
                authoritative=True,
            )
        merged.append(
            Detection(
                frame_id=detection.frame_id,
                t_capture=detection.t_capture,
                class_id=class_id,
                class_name=class_name,
                confidence=detection.confidence,
                bbox=detection.bbox,
                keypoints=detection.keypoints,
                native_actor_id=best.actor_id,
                is_enemy=best.is_enemy,
                alive=best.alive,
                visible=best.visible,
                distance_m=best.distance_m,
                native_head=native_head,
            )
        )
    return merged
