# Sample data

These files are a **human-readable reference copy** of the fixtures defined
in [`src/shared/bike_data.py`](../src/shared/bike_data.py), which is the
single source of truth the running apps actually import.

- `bikes.json` -- registered bikes.
- `repair_jobs.json` -- repair tickets and their status, keyed by `job_id`.

Regenerate them after editing `src/shared/bike_data.py` with:

```bash
python3 -c "
import sys, json
sys.path.insert(0, 'src')
from dataclasses import asdict
from shared.bike_data import BIKES, REPAIR_JOBS

bikes = [asdict(b) for b in BIKES.values()]
for b in bikes:
    b['purchase_date'] = b['purchase_date'].isoformat()

jobs = [asdict(j) for j in REPAIR_JOBS.values()]
for j in jobs:
    j['created_on'] = j['created_on'].isoformat()
    j['estimated_completion'] = j['estimated_completion'].isoformat() if j['estimated_completion'] else None

json.dump(bikes, open('data/bikes.json', 'w'), indent=2)
json.dump(jobs, open('data/repair_jobs.json', 'w'), indent=2)
"
```
