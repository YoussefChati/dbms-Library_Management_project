# Design engine

The response boundary is defined in schema.py and generate.py. Structured output constrains the JSON shape. validation.py checks cross-references, type compatibility, mandatory parent keys, junction uniqueness, rule links and declared read-only roles. Validation cannot infer every domain policy from prose.

storage.py writes each version and its input snapshot in a transaction. The current write format adds audit and evidence metadata to the original design JSON in separate SQLite columns. review.py retains access to version 1, labels suggestions, and applies participation corrections to a copy for display. Unknown future formats retain raw JSON access.

normalization.py, diagram.py, sql.py and export.py produce deterministic artifacts from snapshots. web.py exposes them through project-scoped routes. The example module supplies test data. The optional command line preview does not save design versions.
