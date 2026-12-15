**Which ID does a document's object link hold?**

- **Context:** the local column points at the Object, but the current system writes the ID of the object's source record instead.
  - An Object is the shared item used by documents, deliveries and jobs. A source record is the original imported row.
  - Local schema: the column references the Object (`baseline/schema.sql:5010`); lane 2's registration code follows it (`stores/registration.ts:110-125`).
  - Current system: writes the source-record ID (`services/dimensions/write/node.py:2166-2177`).
- **Sources checked:** meetings and the design reference don't address the column; the local schema and registration code; the existing API; the development database (2 of 32 documents linked). ([research](https://example.org/threads/T-research-k10))
- **Options:** A: keep the column pointing at the Object, and add a separate reference to the source record. B: change the column to hold the source-record ID, and update its key and every reader.
- **Recommendation:** A: keep the document linked to the shared Object and store the original source record in a separate column.
- **Why:** the Object link is what Document, delivery and Job references need. **Tradeoff:** one more column to fill on write.
- **Holding up:** `lane 2 write-back`, lane 2's write-back step. The rest of that piece is being built.
