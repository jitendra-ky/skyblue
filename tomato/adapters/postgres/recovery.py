"""Rebuild scheduling from durable state, never from a cached worker snapshot."""

from __future__ import annotations

import logging

from tomato.adapters.postgres.unit_of_work import SqlUnitOfWork

log = logging.getLogger(__name__)


async def restore_missing(work: SqlUnitOfWork) -> None:
    # Never recreate completed timers for an unchanged source version.
    await work.execute("""
    WITH needed(queue,kind,oid,rid,key,due,args) AS (
       SELECT 'DEADLINES','CheckPayment',o.id,NULL::bigint,'unpaid/'||o.id,
            o.placed_at+interval '10 min','{}'::jsonb
       FROM orders o WHERE status='PLACED' AND NOT EXISTS (
            SELECT FROM payment_events p WHERE p.order_id=o.id AND outcome='APPLIED')
       UNION ALL
       SELECT 'DEADLINES','CheckRestaurant',o.id,NULL,'accept/'||p.id,
            p.decided_at+interval '5 min',jsonb_build_object('receipt_id',p.id)
       FROM orders o JOIN payment_events p ON o.id=p.order_id AND outcome='APPLIED' WHERE status='PLACED'
       UNION ALL
       SELECT 'DISPATCH','FindRider',o.id,NULL,'search/'||o.id,coalesce(next_search_at,now()),'{}'
       FROM orders o WHERE status='READY' AND NOT EXISTS (SELECT FROM assignments WHERE order_id=o.id AND ended_at IS NULL)
            AND NOT EXISTS (SELECT FROM offers WHERE order_id=o.id AND state='OPEN')
       UNION ALL
       SELECT 'DEADLINES','CheckDispatchWait',o.id,NULL,'waiting/'||o.id,ready_at+interval '2 min','{}'
       FROM orders o WHERE status='READY' AND NOT EXISTS (SELECT FROM assignments WHERE order_id=o.id AND ended_at IS NULL)
       UNION ALL
       SELECT 'DEADLINES','ExpireOffer',order_id,NULL,'expire-offer/'||id,expires_at,jsonb_build_object('offer_id',id)
       FROM offers WHERE state='OPEN'
       UNION ALL
       SELECT 'DEADLINES','CheckPresence',NULL,rider_id,'presence/'||rider_id||'/'||revision,received_at+interval '60 s',
        jsonb_build_object('position_revision',revision,'epoch',online_epoch) FROM rider_positions
       UNION ALL
       SELECT 'ETA','RefreshEta',a.order_id,NULL,'eta/'||a.order_id,now(),'{}' FROM assignments a
       JOIN rider_positions p ON p.rider_id=a.rider_id LEFT JOIN tracking t ON t.order_id=a.order_id
       WHERE ended_at IS NULL AND (t.position_revision IS DISTINCT FROM p.revision OR t.assignment_offer_id IS DISTINCT FROM a.offer_id)
       UNION ALL
       SELECT 'DEADLINES','CheckFreshness',a.order_id,NULL,
           'fresh/'||a.order_id||'/'||a.offer_id||'/'||p.revision||'/'||age,p.usable_at+age*interval '1 second',
           jsonb_build_object('offer_id',a.offer_id,'position_revision',p.revision,'age',age)
       FROM assignments a JOIN rider_positions p ON p.rider_id=a.rider_id CROSS JOIN (VALUES (15),(60)) AS ages(age)
       WHERE ended_at IS NULL
       UNION ALL
       SELECT 'DEADLINES','CheckPickup',t.order_id,NULL,'pickup/'||assignment_offer_id,expected_pickup_at,
          jsonb_build_object('offer_id',assignment_offer_id) FROM tracking t JOIN orders o ON o.id=t.order_id
       WHERE status='READY' AND expected_pickup_at IS NOT NULL AND assignment_offer_id IS NOT NULL
    )
    INSERT INTO jobs(queue,kind,order_id,rider_id,work_key,due_at,inputs)
    SELECT * FROM needed n WHERE NOT EXISTS(
        SELECT FROM jobs j WHERE j.queue=n.queue AND j.work_key=n.key
          AND (j.state IN ('PENDING','RUNNING','FAILED') OR n.queue='DEADLINES'))
    ORDER BY queue,key ON CONFLICT DO NOTHING
    """)
    drift = await work.all("""SELECT r.id FROM riders r LEFT JOIN assignments a ON a.rider_id=r.id
        AND a.ended_at IS NULL GROUP BY r.id HAVING count(a.offer_id)<>r.active_load""")
    if drift:
        log.error("assignment load mismatch count=%s", len(drift))
