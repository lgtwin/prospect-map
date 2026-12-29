-- Derived figures. Nothing here is stored; every number is recomputed from
-- the base tables so it always agrees with them.

DROP VIEW IF EXISTS donor_totals;
CREATE VIEW donor_totals AS
SELECT
    d.id                              AS donor_id,
    d.name,
    d.stage,
    COALESCE(SUM(g.amount_usd), 0)    AS lifetime_usd,
    COUNT(g.id)                       AS gift_count,
    MAX(g.received_on)                AS last_gift_on
FROM donor d
LEFT JOIN gift g ON g.donor_id = d.id
GROUP BY d.id;

DROP VIEW IF EXISTS donor_campaign_totals;
CREATE VIEW donor_campaign_totals AS
SELECT
    g.donor_id,
    g.campaign_id,
    SUM(g.amount_usd) AS campaign_usd,
    COUNT(*)          AS gift_count
FROM gift g
WHERE g.campaign_id IS NOT NULL
GROUP BY g.donor_id, g.campaign_id;

DROP VIEW IF EXISTS campaign_progress;
CREATE VIEW campaign_progress AS
SELECT
    c.id                                   AS campaign_id,
    c.name,
    c.goal_usd,
    COALESCE(SUM(g.amount_usd), 0)         AS raised_usd,
    ROUND(100.0 * COALESCE(SUM(g.amount_usd), 0) / c.goal_usd, 1) AS pct_of_goal
FROM campaign c
LEFT JOIN gift g ON g.campaign_id = c.id
GROUP BY c.id;

-- A funder's giving to a topic's peer organisations, per tax year.
-- Only confirmed matches count.
DROP VIEW IF EXISTS funder_topic_giving;
CREATE VIEW funder_topic_giving AS
SELECT
    tp.topic_id,
    gr.funder_org_id,
    gr.tax_year,
    SUM(gr.amount_usd)                  AS amount_usd,
    COUNT(DISTINCT gr.recipient_org_id) AS peers_funded
FROM grant_record gr
JOIN topic_peer tp ON tp.org_id = gr.recipient_org_id
WHERE gr.confirmed = 1
GROUP BY tp.topic_id, gr.funder_org_id, gr.tax_year;

-- Funders that support more than one peer organisation in a topic.
DROP VIEW IF EXISTS funder_overlap;
CREATE VIEW funder_overlap AS
SELECT
    tp.topic_id,
    gr.funder_org_id,
    COUNT(DISTINCT gr.recipient_org_id) AS peers_funded,
    SUM(gr.amount_usd)                  AS amount_usd
FROM grant_record gr
JOIN topic_peer tp ON tp.org_id = gr.recipient_org_id
WHERE gr.confirmed = 1
GROUP BY tp.topic_id, gr.funder_org_id;
