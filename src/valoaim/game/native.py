"""Convert authoritative game actors into detections and merge them with CV.

The game is the authority for identity, team, visibility and head projection. A
CV detection that matches a native actor inherits those fields; an unmatched CV
detection keeps ``is_enemy=None`` (unknown team), never an invented enemy status.
"""

from __future__ import annotations

from valoaim.contracts import BBox, Detection, HeadEstimate, HeadMethod, Point
from valoaim.coordinates import ViewportTransform
from valoaim.detection.model_registry import VALORANT_CLASSES
from valoaim.game.protocol import GameActor, GameState

_CLASS_INDEX = {name: index for index, name in enumerate(VALORANT_CLASSES)}


def _class_fields(name: str) -> tuple[int, str]:
    normalized = (name or "").strip().lower()
    if normalized in _CLASS_INDEX:
        return _CLASS_INDEX[normalized], normalized
    return -1, "unknown"


def _transform(state: GameState, frame_size: tuple[int, int] | None) -> ViewportTransform | None:
    if frame_size is None:
        return None
    return ViewportTransform(
        viewport_width=state.camera.width,
        viewport_height=state.camera.height,
        frame_width=int(frame_size[0]),
        frame_height=int(frame_size[1]),
    )


def _native_head(actor: GameActor, transform: ViewportTransform | None) -> HeadEstimate:
    head = transform.viewport_to_frame(actor.head_screen) if transform else actor.head_screen
    return HeadEstimate(
        x=head.x,
        y=head.y,
        confidence=actor.head_confidence,
        method=HeadMethod.NATIVE if actor.head_authoritative else HeadMethod.ANATOMICAL,
        authoritative=actor.head_authoritative,
    )


def actor_to_detection(
    actor: GameActor, state: GameState, frame_size: tuple[int, int] | None = None
) -> Detection | None:
    box = actor.screen_box
    try:
        clipped = box.clipped(state.camera.width, state.camera.height)
    except Exception:
        return None
    transform = _transform(state, frame_size)
    if transform is not None:
        clipped = transform.box_to_frame(clipped)
    class_id, class_name = _class_fields(actor.class_name)
    native_head = _native_head(actor, transform)
    return Detection(
        frame_id=state.seq,
        t_capture=state.timestamp,
        class_id=class_id,
        class_name=class_name,
        confidence=0.99 if actor.visible else 0.50,
        bbox=clipped,
        native_actor_id=actor.actor_id,
        is_enemy=actor.is_enemy,
        is_bot=actor.is_bot,
        alive=actor.alive,
        visible=actor.visible,
        distance_m=actor.distance_m,
        native_head=native_head,
    )


def detections_from_state(
    state: GameState, frame_size: tuple[int, int] | None = None
) -> list[Detection]:
    """Native-only mode: every actor with an on-screen box becomes a detection."""
    out: list[Detection] = []
    for actor in state.actors:
        detection = actor_to_detection(actor, state, frame_size)
        if detection is not None:
            out.append(detection)
    return out


def merge_native(
    detections: list[Detection], state: GameState, frame_size: tuple[int, int] | None = None
) -> list[Detection]:
    """Attach native identity/team/head to CV detections by best IoU match.

    ``frame_size`` maps viewport coordinates to the captured frame. Without it,
    the two coordinate spaces are assumed identical.
    """
    if not state.actors:
        return detections
    transform = _transform(state, frame_size)
    available = list(state.actors)
    merged: list[Detection] = []
    for detection in detections:
        best: GameActor | None = None
        best_iou = 0.0
        for actor in available:
            try:
                raw_box = actor.screen_box.clipped(state.camera.width, state.camera.height)
                actor_box = transform.box_to_frame(raw_box) if transform else raw_box
                overlap = detection.bbox.iou(actor_box)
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
            # The game is authoritative: do not replace an unsupported native
            # character with the CV model's nearest supported class.
            class_id, class_name = -1, "unknown"
        native_head = _native_head(best, transform)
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
                is_bot=best.is_bot,
                alive=best.alive,
                visible=best.visible,
                distance_m=best.distance_m,
                native_head=native_head,
            )
        )
    # The game is authoritative: a visible actor must still be represented when
    # the CV model misses it. Matched actors were removed from ``available``.
    for actor in available:
        if not actor.visible or not actor.alive:
            continue
        detection = actor_to_detection(actor, state, frame_size)
        if detection is not None:
            merged.append(detection)
    return merged
