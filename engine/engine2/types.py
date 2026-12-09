"""Engine v2 boundary types: TypedDict records, Literal enumerations and NewType ids for JSON-native state and protocol
payloads. Pure typing definitions with zero runtime classes; every structure remains plain JSON-serializable dicts.
"""

###############
# Imports and constants
###############

import os
from typing import Literal, NewType, NotRequired, TypedDict

CardIid = NewType("CardIid", int)    # engine-internal instance id (1..next_iid-1)
PublicId = NewType("PublicId", int)  # shuffled wire id exposed to clients (101..)
Seat = Literal[1, 2]
SeatKind = Literal["human", "ai"]
AiLevel = Literal["fast", "full"]
Zone = Literal[
    "deck", "hand", "trash", "leader", "characters", "stage", "don_deck", "cost_area", "life", "resolving",
]
Phase = Literal[
    "setup", "first_player", "start_game", "deal", "mulligan", "refresh", "refresh_b",
    "draw", "don", "main_start", "main", "end", "end_b", "end_c", "end_d", "game_over",
]
Hit = tuple[int, str, dict]  # (seat, zone, card_or_don_obj)


###############
# Core state records
###############


class CardObj(TypedDict):
    iid: int
    oid: int
    num: str
    owner: int
    rested: bool
    face_up: bool
    played: int
    attached_don: list[dict]
    opt: dict[str, int]
    kept: NotRequired[dict[str, list[list[int]]]]


class PlayerState(TypedDict):
    seat: int
    cards: int
    deck: list[dict]
    hand: list[dict]
    trash: list[dict]
    leader: list[dict]
    characters: list[dict]
    stage: list[dict]
    don_deck: list[dict]
    cost_area: list[dict]
    life: list[dict]
    resolving: list[dict]


class PendingInfo(TypedDict, total=False):
    seat: int
    kind: str
    purpose: str
    card: int
    source: int
    ability: str | None
    options: list
    count: int
    pick: int
    min: int
    max: int
    cards: list[int]
    values: list[int]
    target: int


class Action(TypedDict, total=False):
    kind: str
    iid: int
    target: int
    don: int
    from_zone: str
    ability: str
    first: bool
    yes: bool
    cards: list[int]
    order: list[int]
    top: list[int]
    bottom: list[int]
    value: int
    modes: list[int]


###############
# Protocol and replay records
###############


class ProtocolError(TypedDict):
    code: str
    message: str


class WireEnvelope(TypedDict, total=False):
    id: int | str | None
    ok: bool
    result: dict
    error: ProtocolError


class TableSeat(TypedDict):
    name: str
    leader: str
    connected: bool


class TableState(TypedDict, total=False):
    open: bool
    port: int
    addresses: list[str]
    host: TableSeat
    guest: TableSeat | None
    game: str | None


class TranscriptAction(TypedDict):
    step: int
    seat: int
    action: dict


class GameTranscript(TypedDict):
    version: int
    seed: int
    first: int | None
    decks: list[dict]
    seats: list[str]
    actions: list[TranscriptAction]


###############
# Self-check: boundary types stay pure dicts at runtime
###############

if os.environ.get("GRANDLINE_SKIP_CHECKS") != "1":
    SAMPLE_ERR: ProtocolError = {"code": "bad_request", "message": "ok"}
    SAMPLE_ENV: WireEnvelope = {"id": 1, "ok": False, "error": SAMPLE_ERR}
    assert isinstance(SAMPLE_ENV, dict) and SAMPLE_ENV["error"]["code"] == "bad_request"
    assert CardIid(1) == 1 and PublicId(101) == 101
    print("engine2.types: self-check passed; TypedDict and NewType boundaries ready")
