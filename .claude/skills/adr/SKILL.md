---
name: adr
description: Write the next architecture decision record for a significant decision, with its measured numbers, and add its row to docs/adr/README.md. Use when a change would be costly to reverse or someone would reasonably question it.
argument-hint: "<the decision in a few words>"
---

# Write an ADR

1. **Number:** the next free one in `docs/adr/` (`ls docs/adr | tail -3`).
2. **File:** `docs/adr/NNNN-short-title.md`, in the shape of the latest ADRs:
   - `# NNNN. Title`, then Status, Date (today) and Step;
   - **Context:** the problem, with the number that showed it;
   - **Decision:** what was chosen, in short bullets;
   - **Measured:** a before → after table, every number from a results file or command named next to it, small samples called hints;
   - **Alternatives:** what else was considered and why not;
   - **Consequences:** costs, what is not checked yet, the trigger to revisit.
3. **Index:** add a row to `docs/adr/README.md` after the last one: link, one-line decision with the headline number, status.
4. If the change is a Camillo step, add its row to the results table in `camillo/README.md` too.
5. Earlier ADRs are history: don't edit them, except their status line when superseded.
