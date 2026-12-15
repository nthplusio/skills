**Do saved layouts survive a local reset?**

- **Context:** a local reset rebuilds the database from the stored baseline.
- **Sources checked:** `ADR-0007:147-157`.
- **Recommendation:** no; promote the ones that matter into the baseline.
- **Why:** that is the existing baseline rule for definitions. **Tradeoff:** existing saved collections need a one-time export first.
- **Holding up:** `lane 1 reset script`.
