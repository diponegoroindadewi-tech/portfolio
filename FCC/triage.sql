-- A candidate is a verified entity plus an allegation category.
-- Keep the earliest copy of a source item within each candidate and week.
WITH copies AS (
    SELECT *,
           ROW_NUMBER() OVER (
               PARTITION BY week, entity_id, allegation, evidence_id
               ORDER BY received_at, report_id
           ) AS copy_number
    FROM reports
)
SELECT week, entity_id, allegation,
       MIN(received_at) AS first_seen,
       COUNT(*) AS report_count,
       COUNT(DISTINCT CASE WHEN copy_number = 1 THEN source_id END) AS sources,
       MAX(CASE WHEN copy_number = 1 THEN identifier_match ELSE 0 END) AS identifier_match,
       MAX(CASE WHEN copy_number = 1 THEN supporting_record ELSE 0 END) AS supporting_record
FROM copies
GROUP BY week, entity_id, allegation
ORDER BY week, first_seen, entity_id, allegation;
