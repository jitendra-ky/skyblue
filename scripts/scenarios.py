from enum import StrEnum


class Scenario(StrEnum):
    BURST = "burst"
    CONTENTION = "contention"
    COOPERATIVE = "cooperative"
    SUSTAIN = "sustain"
    STREAMS = "streams"
    EXPIRY = "expiry"
    DEMO = "demo"
    SMOKE = "smoke"


LIMIT_MS = {
    "P1": 250,
    "P2": 500,
    "P3": 500,
    "P4": 2000,
    "P5": 2000,
    "P6": 5000,
    "P7": 2000,
    "P8": 1000,
    "P9": 5000,
}
