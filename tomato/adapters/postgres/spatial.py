from typing import LiteralString


def within_radius(point: LiteralString, pickup: LiteralString) -> str:
    """Only column expressions from static SQL templates may be supplied.

    PostGIS can resolve the exact boundary differently in ST_DWithin and
    ST_Distance. Use a 1 mm margin only for the indexed candidate filter.
    The same spheroid distance used for ranking enforces the 3 km cutoff.
    """
    return f"(ST_DWithin({point},{pickup},3000.001) AND ST_Distance({point},{pickup})<=3000)"
