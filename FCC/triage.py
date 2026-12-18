"""Reproduce the synthetic fraud complaint triage study with Python 3 and SQLite."""
import json
import random
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEED = 8213
CAPACITIES = range(25, 101)
DEVELOPMENT_CAPACITY = 50
CANDIDATES_PER_WEEK = 740
COPIES_PER_WEEK = 130
ADDITIONAL_SOURCES_PER_WEEK = 130
ALLEGATIONS = ('Impersonation', 'Advance-fee scam', 'Fake storefront')


def generate_week(week, rng):
    """Simulate underlying case facts, then partial evidence visible at intake."""
    latent = []
    reports = []
    for index in range(CANDIDATES_PER_WEEK):
        entity = f'W{week}-E{index + 1:03d}'
        allegation = rng.choice(ALLEGATIONS)
        concern = rng.random() < 0.17
        # Follow-up can validate a real concern or leave it unresolved.
        follow_up = rng.random() < 0.90
        latent.append(((week, entity, allegation), concern and follow_up))

        minutes = rng.randrange(7 * 24 * 60 - 60)
        sources = 1 + (rng.random() < (0.58 if concern else 0.25))
        sources += rng.random() < (0.26 if concern else 0.09)
        for source in range(sources):
            # A genuine lead can arrive with sparse evidence. Routine cases can look strong.
            identifier = rng.random() < (0.64 if concern else 0.34)
            document = rng.random() < (0.50 if concern else 0.20)
            reports.append((week, entity, allegation, f'{entity}-S{source}',
                            f'{entity}-D{source}', minutes + source * 10,
                            int(identifier), int(document)))

    # Limit the intake to 1,000 reports including mirror copies. Keep first items
    # for every candidate, then sample corroborating items and syndicated copies.
    first = [report for report in reports if report[3].endswith('-S0')]
    extra = [report for report in reports if not report[3].endswith('-S0')]
    unique_count = CANDIDATES_PER_WEEK + ADDITIONAL_SOURCES_PER_WEEK
    originals = first + rng.sample(extra, unique_count - len(first))
    copies = [(*report[:5], report[5] + rng.randrange(1, 21), *report[6:])
              for report in rng.sample(originals, COPIES_PER_WEEK)]
    return originals + copies, dict(latent)


def score(row, weights):
    identifier, supporting_record, corroboration = weights
    return (identifier * row['identifier_match'] + supporting_record * row['supporting_record']
            + corroboration * min(row['sources'] - 1, 2))


def count_leads(rows, capacity, outcomes):
    return sum(outcomes[(row['week'], row['entity_id'], row['allegation'])]
               for row in rows[:capacity])


def analyse():
    rng = random.Random(SEED)
    dev_reports, dev_outcomes = generate_week(1, rng)
    test_reports, test_outcomes = generate_week(2, rng)
    with sqlite3.connect(':memory:') as db:
        db.row_factory = sqlite3.Row
        db.execute('''CREATE TABLE reports (
            report_id INTEGER PRIMARY KEY, week INTEGER, entity_id TEXT, allegation TEXT,
            source_id TEXT, evidence_id TEXT, received_at INTEGER,
            identifier_match INTEGER, supporting_record INTEGER
        )''')
        db.executemany('INSERT INTO reports VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                       ((i, *row) for i, row in enumerate(dev_reports + test_reports, 1)))
        candidates = list(db.execute((HERE / 'triage.sql').read_text()))

    dev = [row for row in candidates if row['week'] == 1]
    fifo = [row for row in candidates if row['week'] == 2]
    options = [(1, 1, 1), (2, 3, 2), (3, 2, 1), (1, 2, 3)]

    def rank(rows, weights):
        # Python's stable sort keeps arrival order for tied scores.
        return sorted(rows, key=lambda row: score(row, weights), reverse=True)

    dev_scores = [count_leads(rank(dev, weights), DEVELOPMENT_CAPACITY, dev_outcomes)
                  for weights in options]
    chosen = max(range(len(options)), key=dev_scores.__getitem__)
    weights = options[chosen]
    ranked = rank(fifo, weights)
    ranks = {row['entity_id']: position for position, row in enumerate(ranked, 1)}

    result = {
        'reports': len(test_reports),
        'candidates': len(fifo),
        'duplicates': len(test_reports) - len({row[4] for row in test_reports}),
        'reviewWorthy': sum(test_outcomes.values()),
        'weights': weights,
        'developmentTry': [{'weights': option, 'found': found}
                           for option, found in zip(options, dev_scores)],
        'comparison': [{
            'capacity': k,
            'fifo': count_leads(fifo, k, test_outcomes),
            'ranked': count_leads(ranked, k, test_outcomes),
        } for k in CAPACITIES],
        'audit': [{
            'id': row['entity_id'], 'allegation': row['allegation'],
            'fifoRank': position, 'scoreRank': ranks[row['entity_id']],
            'score': score(row, weights), 'sources': row['sources'],
            'reportCount': row['report_count'],
            'identifierMatch': bool(row['identifier_match']),
            'supportingRecord': bool(row['supporting_record']),
        } for position, row in enumerate(fifo, 1)
            if test_outcomes[(row['week'], row['entity_id'], row['allegation'])]],
    }
    assert all(item['fifo'] <= item['capacity'] and item['ranked'] <= item['capacity']
               for item in result['comparison'])
    assert len(test_reports) == 1000 and len(fifo) == CANDIDATES_PER_WEEK
    return result


if __name__ == '__main__':
    print(json.dumps(analyse(), indent=2))
