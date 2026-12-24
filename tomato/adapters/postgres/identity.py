from __future__ import annotations

from tomato.adapters.postgres.unit_of_work import SqlUnitOfWork
from tomato.shared.types import Row


class SqlIdentityRepository(SqlUnitOfWork):
    async def enabled_actor(self, actor_id: int) -> Row | None:
        return await self.one("SELECT id,role FROM actors WHERE enabled AND id=:uid", uid=actor_id)

    async def create_profiles(self, request: Row) -> Row:
        groups = {}
        for group in ("riders", "restaurants", "customers"):
            rows = await self.all(
                """INSERT INTO actors(role) SELECT :role FROM generate_series(1,:n)
                RETURNING id,role""",
                role=group[:-1].upper(),
                n=request[group],
            )
            groups[group] = sorted(rows, key=lambda r: r["id"])
            ids = [a["id"] for a in rows]
            if not ids:
                continue
            if group == "riders":
                await self.execute(
                    """INSERT INTO riders(id,capacity) SELECT unnest(cast(:ids as bigint[])),:capacity""",
                    ids=ids,
                    capacity=request["rider_capacity"],
                )
            elif group == "restaurants":
                await self.execute(
                    """WITH kitchens AS (
                     INSERT INTO restaurants(id,name,pickup)
                     SELECT i,'Kitchen '||i,ST_SetSRID(ST_MakePoint(:lng,:lat),4326)
                     FROM unnest(cast(:ids as bigint[])) AS i RETURNING id
                    ) INSERT INTO menu_items(id,restaurant_id,name,price_minor)
                    SELECT id*10+item,id,label,price FROM kitchens CROSS JOIN
                    (VALUES(1,'Lunch',1250),(2,'Tea',250)) AS items(item,label,price)
                """,
                    ids=ids,
                    **request["near"],
                )
        return groups
