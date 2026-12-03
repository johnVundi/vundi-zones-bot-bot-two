# plans/

One file per forex day you want to trade: `YYYY-MM-DD.json` (the day that ends at New York 17:00,
so a plan for Thursday's London session is the Thursday date). Bot 2 reads it on every poll;
edits take effect at the next M30 close. Format: see `src/vundi_zones/plans.py`.

Copy `example.json`, change the date and the zones. Rules of thumb:
- near = the edge price reaches first; far = the other edge; target is required.
- 1-3 zones per symbol is plenty. Write them before London opens (~06:00 UTC, 14:00 China).
- A zone whose target is under 2R from the entry is skipped, so give it room.
