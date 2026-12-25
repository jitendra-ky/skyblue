-- Run on the migrated database as its owner. Provision the LOGIN separately.
GRANT USAGE ON SCHEMA public TO tomato_live_eval;
GRANT USAGE ON SEQUENCE
    public.actors_id_seq, public.menu_items_id_seq, public.orders_id_seq,
    public.payment_events_id_seq, public.offers_id_seq, public.order_events_id_seq,
    public.jobs_id_seq
TO tomato_live_eval;
GRANT SELECT ON public.alembic_version TO tomato_live_eval;
GRANT SELECT, INSERT, UPDATE ON
    public.actors, public.restaurants, public.riders, public.menu_items,
    public.rider_positions, public.orders, public.order_items, public.payment_events,
    public.offers, public.order_events, public.delay_assessments, public.support_tool_calls,
    public.jobs, public.payment_reviews, public.assignments, public.tracking,
    public.rate_limit_buckets
TO tomato_live_eval;
