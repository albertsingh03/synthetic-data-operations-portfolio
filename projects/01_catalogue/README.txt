PRODUCT MASTER DATA CLEANUP
SYNTHETIC DEMONSTRATION - fictional records, not client work.

Primary outcome
A prepared structured product catalogue, a candidate CSV that satisfies a defined
demo schema, and an explicit owner-review queue. This project cleans records;
it does not report historical performance, predict demand, extract documents or
route approvals.

Problem
A retail source contains inconsistent identifiers, category aliases, mixed g/kg
units, missing values and duplicate records. The supplied 113-row synthetic
example is preserved and extended with 887 deterministic fictional records.
The 1,000-row source deliberately includes both removable exact repeats and
non-identical records that must remain visible for review.

Method
1. Preserve every source field and assign a physical raw_row_id for traceability.
2. Remove a record only when all six source fields exactly repeat an earlier row.
3. Trim identifiers/descriptions, uppercase SKUs, and map only explicit category
   aliases. Parse declared AUD costs and convert explicit g/kg units with Decimal.
4. Hold missing or invalid values, ambiguous/foreign currency, unmapped categories,
   duplicate source IDs and duplicate SKUs. Never fill unknown values by guessing.
5. Split retained records into schema-valid candidates and owner-review rows.

Measured result from this generated source
1,000 source rows = 988 prepared records + 12 confirmed exact repeats removed.
988 prepared records = 963 schema-valid candidates + 25 rows held for review.
587 retained records have a recorded field transformation, with 795 field-change
entries. The 12 removal entries are separate from those field changes.

Review queue
6 missing descriptions; 4 missing SKUs; 3 negative costs; 3 weight issues;
2 records with a conflicting source ID; 2 records with a duplicate SKU;
1 missing source ID; 1 missing cost; 1 unknown category; 1 unsupported currency;
1 ambiguous currency symbol. Each of the 25 rows has one seeded issue here.
In a real source a single record may have several issues, so issue occurrences
must not be confused with the number of affected records.

Currency and unit contract
The synthetic source contract declares bare numeric cost values to be AUD.
Explicit AUD prefixes are also accepted. A bare "$" symbol is ambiguous and
USD is not converted. Unsupported or missing weight units produce no guessed
kilogram value. schema_rules.json records the exact contract and field rules.

Files
inputs/original_catalogue_demo.json  Original demonstration retained unchanged.
inputs/raw_catalogue.csv            The 1,000-row generated source.
outputs/prepared_catalogue.csv      Every retained record, including review rows.
outputs/import_candidates.csv       963 rows satisfying only demo-csv-v1.
outputs/exceptions.csv              Full retained rows and explicit review codes.
outputs/removed_exact_duplicates.csv Removed-row to retained-row mapping.
outputs/change_log.csv              Field-level transformations and removals.
schema_rules.json                  Editable contract, aliases and rules.
metrics.json                       Recomputed counts and issue summaries.
verification.json                  22 executed checks and artifact SHA-256 hashes.
workbook_data.json                 Integration data for the editable showcase.
catalogue_preview.png              Before/after examples and exception breakdown.
generate_and_clean.py              Reproduction and cleanup implementation.

Reproduce
Requires Python 3.10+ and Pillow for the preview. No network, credentials,
spreadsheet application or paid API is used.

From this project directory:
  python3 generate_and_clean.py

This regenerates the fixed source and all outputs, executes 22 checks, and writes
verification.json. All 22 checks passed in the delivered run. The normalisation
second pass made zero changes to canonical values and review decisions; repeat
generation produced identical JSON/CSV bytes.

To inspect edits to a copy of the synthetic raw CSV without regenerating it:
  python3 generate_and_clean.py --input inputs/raw_catalogue.csv --output-dir review_run
Custom-input mode produces fresh output/counts but does not claim that the fixed
synthetic-fixture tests cover those edits. Keep the required source columns and
nonblank unique raw_row_id values. It does not carry original-reuse counts into
custom mode. Run and review additional controls before using an altered source.

Verification coverage
Original records and 101 prior canonical records retained; source-to-output row
coverage; exact-repeat identity; conflicting key retention; candidate field and
key rules; missing values not invented; unsupported currencies/units held;
exact decimal/unit examples; normalisation idempotence; CSV identifier roundtrip;
deterministic reproduction and exception partition.

Limits and exclusions
This is a compact, deterministic demonstration with deliberately seeded issues,
not a benchmark on unknown client files. The candidate CSV satisfies an explicit
demo schema, not a universally SAP-ready or production-ready interface. An actual
import needs a named target schema, client-approved mappings and a tested trial
import. No enrichment, exchange-rate conversion, product rewriting, production
upload or automated resolution of disputed records is implemented. CSV files
do not enforce spreadsheet cell types: import IDs/SKUs as Text. The reviewer checks
exceptions and confirms any real source/target requirements before release.

PORTFOLIO TITLE READY FOR REVIEW
Product catalogue cleanup with a traceable exception queue

PORTFOLIO DESCRIPTION READY FOR REVIEW
Synthetic demonstration: I prepared a 1,000-row fictional retail catalogue using
explicit identifier, category, currency and unit rules. The run retained 988
records after removing 12 confirmed exact repeats; 963 met the demo CSV schema
and 25 were held for owner review. Deliverables include source/prepared CSVs,
an exception queue, a field-level change log and a reproducible Python script
with 22 executed checks. This showcases structured record cleanup. It does not
represent client work, a production SAP import or measured client savings.
