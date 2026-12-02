#!/usr/bin/env python3
"""Deterministic, local-only synthetic product-master cleanup demonstration."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
RAW_FIELDS = ["source_id", "sku", "description", "category", "cost", "weight"]
CANONICAL_FIELDS = ["source_id", "sku", "description", "category", "cost_aud", "weight_kg"]
PREPARED_FIELDS = ["raw_row_id", *CANONICAL_FIELDS, "source_cost", "source_weight", "status", "issues"]
CATEGORIES = ["Home", "Kitchen", "Stationery", "Storage"]
ALIASES = {"home": "Home", "homeware": "Home", "kitchen": "Kitchen", "kitchenware": "Kitchen", "stationery": "Stationery", "office": "Stationery", "storage": "Storage", "storage & organisation": "Storage"}
SCHEMA = {
    "label": "SYNTHETIC DEMONSTRATION - not client work",
    "target": "Demo CSV schema v1; not a tested SAP or other production import interface",
    "source_contract": {"numeric_cost_currency": "AUD", "currency_rule": "Bare numeric values are AUD under this synthetic source contract; only explicit AUD prefixes are accepted. An unqualified dollar symbol or another currency is held for review.", "weight_units": ["g", "kg"]},
    "required_fields": CANONICAL_FIELDS,
    "field_rules": {"source_id": "Nonblank text; conflicting duplicate source IDs are held", "sku": "Text matching SKU- followed by four digits; duplicate SKUs are held", "description": "Nonblank text; trim only", "category": "One of Home, Kitchen, Stationery, Storage using the explicit alias map", "cost_aud": "Decimal AUD amount, no more than 2 decimal places, nonnegative", "weight_kg": "Positive decimal kilograms, converted only from explicit g or kg"},
    "category_aliases": ALIASES,
    "deduplication": "Remove only a repeat of the complete six-field source record. Preserve all non-identical records, including duplicate source IDs and conflicting SKUs.",
    "review_policy": "Prepared output retains every non-identical source record. Only zero-issue rows enter import_candidates.csv. No missing values, exchange rates or category matches are guessed.",
    "csv_import_note": "Import source_id, sku and raw_row_id as text in spreadsheet software. CSV does not enforce spreadsheet cell types.",
}


def json_bytes(value):
    return (json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()


def csv_bytes(rows, fields):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=fields, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


def decimal_text(value, places=None):
    if value is None:
        return ""
    if places is not None:
        return format(value, f".{places}f")
    return format(value.normalize(), "f")


def generate_source(original):
    rows = [{k: str(row.get(k, "")) for k in RAW_FIELDS} for row in original["raw"]]
    for offset in range(887):
        i = 101 + offset
        category = CATEGORIES[offset % 4]
        cents = 350 + (i * 137) % 9650
        grams = 100 + ((i * 37) % 30) * 50
        row = {"source_id": f"E{i:04d}", "sku": f"SKU-{i:04d}", "description": f"Synthetic {category.lower()} product {i:04d}", "category": category, "cost": f"{Decimal(cents) / 100:.2f}", "weight": f"{Decimal(grams) / 1000} kg"}
        if offset % 7 == 0:
            row["sku"] = f" {row['sku'].lower()} "
        if offset % 5 == 0:
            row["cost"] = "AUD $" + row["cost"]
        if offset % 3 == 0:
            row["weight"] = f"{grams} g"
        if offset % 13 == 0:
            row["description"] = " " + row["description"] + " "
        if offset < 8:
            row["category"] = [" homeware ", "KITCHENWARE", "office", "Storage & Organisation"][offset % 4]
        elif offset % 11 == 0:
            row["category"] = " " + category.upper() + " "
        # Deliberately unresolved values: each one has an explicit review rule.
        if offset == 10:
            row["weight"] = "12 oz"
        elif offset == 11:
            row["weight"] = "250"
        elif offset == 12:
            row["weight"] = "0 kg"
        elif offset == 13:
            row["category"] = "Outdoor"
        elif offset == 14:
            row["description"] = ""
        elif offset == 15:
            row["sku"] = ""
        elif offset == 16:
            row["cost"] = "USD 12.50"
        elif offset == 17:
            row["cost"] = "$12.50"
        elif offset == 18:
            row["cost"] = ""
        elif offset == 19:
            row["cost"] = "-3.00"
        elif offset == 20:
            row["source_id"] = ""
        if offset == 101:
            row["source_id"] = "E0200"  # Same source ID, different product: keep both.
        rows.append(row)
    return [{"raw_row_id": f"ROW{i:04d}", **row} for i, row in enumerate(rows, 1)]


def parse_cost(text):
    value = text.strip()
    if not value:
        return None, "MISSING_COST"
    if value.startswith("$"):
        return None, "AMBIGUOUS_CURRENCY"
    if re.match(r"^[A-Za-z]{3}", value) and not value.upper().startswith("AUD"):
        return None, "UNSUPPORTED_CURRENCY"
    value = re.sub(r"^AUD\s*\$?\s*", "", value, flags=re.I)
    if not re.fullmatch(r"-?\d+(?:\.\d{1,2})?", value):
        return None, "INVALID_COST"
    try:
        number = Decimal(value)
    except InvalidOperation:
        return None, "INVALID_COST"
    return number, "NEGATIVE_COST" if number < 0 else None


def parse_weight(text):
    match = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*(g|kg)\s*", text, flags=re.I)
    if not match:
        return None, "UNSUPPORTED_WEIGHT_UNIT"
    number = Decimal(match.group(1)) / (1000 if match.group(2).lower() == "g" else 1)
    return number, "NONPOSITIVE_WEIGHT" if number <= 0 else None


def clean(rows):
    seen = {}
    kept, removed, changes = [], [], []
    for row in rows:
        payload = tuple(str(row.get(k, "")) for k in RAW_FIELDS)
        if payload in seen:
            removed.append({"raw_row_id": row["raw_row_id"], "source_id": row["source_id"], "kept_raw_row_id": seen[payload], "reason": "EXACT_RECORD_REPEAT"})
            changes.append({"raw_row_id": row["raw_row_id"], "source_id": row["source_id"], "field": "record", "before": row["raw_row_id"], "after": seen[payload], "action": "remove exact repeated source record", "rule_id": "D01"})
            continue
        seen[payload] = row["raw_row_id"]
        issues = []
        source_id = str(row["source_id"]).strip()
        sku = str(row["sku"]).strip().upper()
        description = str(row["description"]).strip()
        category_raw = str(row["category"]).strip()
        category = ALIASES.get(category_raw.casefold(), category_raw)
        cost, cost_issue = parse_cost(str(row["cost"]))
        weight, weight_issue = parse_weight(str(row["weight"]))
        if not source_id:
            issues.append("MISSING_SOURCE_ID")
        if not sku:
            issues.append("MISSING_SKU")
        elif not re.fullmatch(r"SKU-\d{4}", sku):
            issues.append("INVALID_SKU_FORMAT")
        if not description:
            issues.append("MISSING_DESCRIPTION")
        if category not in CATEGORIES:
            issues.append("UNKNOWN_CATEGORY")
        if cost_issue:
            issues.append(cost_issue)
        if weight_issue:
            issues.append(weight_issue)
        prepared = {"raw_row_id": row["raw_row_id"], "source_id": source_id, "sku": sku, "description": description, "category": category, "cost_aud": decimal_text(cost, 2), "weight_kg": decimal_text(weight), "source_cost": str(row["cost"]), "source_weight": str(row["weight"]), "status": "", "issues": issues}
        for field, after, rule_id in [("source_id", source_id, "N01"), ("sku", sku, "N02"), ("description", description, "N03"), ("category", category, "N04")]:
            if str(row[field]) != after:
                changes.append({"raw_row_id": row["raw_row_id"], "source_id": source_id, "field": field, "before": str(row[field]), "after": after, "action": "normalize whitespace/case or explicit alias", "rule_id": rule_id})
        if cost is not None and str(row["cost"]).strip() != prepared["cost_aud"]:
            changes.append({"raw_row_id": row["raw_row_id"], "source_id": source_id, "field": "cost_aud", "before": str(row["cost"]), "after": prepared["cost_aud"], "action": "parse source-contract AUD amount", "rule_id": "N05"})
        if weight is not None and str(row["weight"]).strip() != f"{prepared['weight_kg']} kg":
            changes.append({"raw_row_id": row["raw_row_id"], "source_id": source_id, "field": "weight_kg", "before": str(row["weight"]), "after": f"{prepared['weight_kg']} kg", "action": "convert explicit g/kg to kilograms", "rule_id": "N06"})
        kept.append(prepared)
    for field, issue in [("source_id", "CONFLICTING_SOURCE_ID"), ("sku", "DUPLICATE_SKU_REVIEW")]:
        groups = defaultdict(list)
        for row in kept:
            if row[field]:
                groups[row[field]].append(row)
        for group in groups.values():
            if len(group) > 1:
                for row in group:
                    row["issues"].append(issue)
    for row in kept:
        row["issues"] = sorted(set(row["issues"]))
        row["status"] = "REVIEW" if row["issues"] else "CANDIDATE"
    return kept, removed, changes


def export_row(row):
    return {**row, "issues": "; ".join(row["issues"])}


def build_payload(raw, original_reused=113):
    prepared, removed, changes = clean(raw)
    exceptions = [r for r in prepared if r["issues"]]
    candidates = [r for r in prepared if not r["issues"]]
    issue_counts = dict(sorted(Counter(issue for r in prepared for issue in r["issues"]).items()))
    duplicate_groups = {}
    for key in ['source_id','sku']:
        counts = Counter(r[key] for r in prepared if r[key])
        duplicate_groups[key] = sum(n > 1 for n in counts.values())
    metrics = {"label": SCHEMA["label"], "primary_outcome": "Clean structured product records", "source_records": len(raw), "original_source_records_reused": original_reused, "added_synthetic_records": len(raw) - original_reused if original_reused is not None else None, "exact_record_repeats_removed": len(removed), "prepared_records": len(prepared), "import_candidates": len(candidates), "exception_records": len(exceptions), "issue_occurrences": sum(issue_counts.values()), "issue_counts": issue_counts, "changed_retained_records": len({c['raw_row_id'] for c in changes if c['field'] != 'record'}), "field_change_log_entries": sum(c['field'] != 'record' for c in changes), "duplicate_source_id_groups_held": duplicate_groups['source_id'], "duplicate_sku_groups_held": duplicate_groups['sku'], "source_currency": "AUD", "schema_version": "demo-csv-v1"}
    files = {
        "inputs/raw_catalogue.csv": csv_bytes(raw, ["raw_row_id", *RAW_FIELDS]),
        "outputs/prepared_catalogue.csv": csv_bytes([export_row(r) for r in prepared], PREPARED_FIELDS),
        "outputs/import_candidates.csv": csv_bytes(candidates, CANONICAL_FIELDS),
        "outputs/exceptions.csv": csv_bytes([export_row(r) for r in exceptions], PREPARED_FIELDS),
        "outputs/removed_exact_duplicates.csv": csv_bytes(removed, ["raw_row_id", "source_id", "kept_raw_row_id", "reason"]),
        "outputs/change_log.csv": csv_bytes(changes, ["raw_row_id", "source_id", "field", "before", "after", "action", "rule_id"]),
        "schema_rules.json": json_bytes(SCHEMA),
        "metrics.json": json_bytes(metrics),
    }
    workbook = {"label": SCHEMA["label"], "raw": raw, "prepared": [export_row(r) for r in prepared], "import_candidates": candidates, "exceptions": [export_row(r) for r in exceptions], "removed_exact_duplicates": removed, "change_log": changes, "metrics": metrics}
    files["workbook_data.json"] = json_bytes(workbook)
    return prepared, removed, changes, metrics, files


def verify(raw, original, prepared, removed, changes, metrics, files):
    checks = []
    def check(name, condition, detail):
        checks.append({"test": name, "passed": bool(condition), "detail": detail})
    p = {r["raw_row_id"]: r for r in prepared}
    source = {r["raw_row_id"]: r for r in raw}
    check("source_count", len(raw) == 1000, "Exactly 1,000 physical source rows")
    check("original_rows_preserved", [{k:r[k] for k in RAW_FIELDS} for r in raw[:113]] == original["raw"], "Original 113 rows remain in original order and with original values")
    check("known_exact_repeats", len(removed) == 12, "Only 12 complete-record repeats are removed")
    check("row_count_reconciliation", len(raw) == len(prepared) + len(removed), "1,000 = 988 prepared + 12 removed")
    check("physical_row_coverage", set(source) == set(p) | {r['raw_row_id'] for r in removed} and not(set(p) & {r['raw_row_id'] for r in removed}), "Every physical row is either retained once or accounted for as an exact repeat")
    check("unique_prepared_row_ids", len(p) == len(prepared), "Prepared raw_row_id values are unique")
    check("removed_payload_is_identical", all(tuple(source[r['raw_row_id']][k] for k in RAW_FIELDS) == tuple(source[r['kept_raw_row_id']][k] for k in RAW_FIELDS) for r in removed), "Each removed payload equals its named retained original")
    sku_group = [r for r in prepared if r['sku'] == 'SKU-0071']
    check("conflicting_sku_preserved", len(sku_group) == 2 and {r['cost_aud'] for r in sku_group} == {'5.50','99.00'} and all('DUPLICATE_SKU_REVIEW' in r['issues'] for r in sku_group), "Both conflicting SKU-0071 values are retained and held")
    source_group = [r for r in prepared if r['source_id'] == 'E0200']
    check("conflicting_source_id_preserved", len(source_group) == 2 and all('CONFLICTING_SOURCE_ID' in r['issues'] for r in source_group), "Non-identical records with duplicate source ID are held, never deduplicated")
    candidates = [r for r in prepared if not r['issues']]
    check("candidate_schema", all(r['source_id'] and re.fullmatch(r'SKU-\d{4}',r['sku']) and r['description'] and r['category'] in CATEGORIES and Decimal(r['cost_aud']) >= 0 and Decimal(r['weight_kg']) > 0 for r in candidates), "All candidate rows satisfy the explicit demo schema")
    check("candidate_key_uniqueness", len({r['source_id'] for r in candidates}) == len(candidates) and len({r['sku'] for r in candidates}) == len(candidates), "Candidate source IDs and SKUs are unique")
    check("missing_description_not_invented", all(not r['description'] and 'MISSING_DESCRIPTION' in r['issues'] for r in prepared if r['source_id'] in {'R041','R042','R043','R044','R045'}), "Original blank descriptions stay blank and are held")
    check("unsupported_unit_not_converted", all(r['weight_kg'] == '' and r['status'] == 'REVIEW' for r in prepared if r['source_weight'] in {'12 oz','250'}), "Unknown or absent units never produce guessed kilograms")
    check("foreign_and_ambiguous_currency_held", all(r['cost_aud'] == '' and r['status'] == 'REVIEW' for r in prepared if r['source_cost'] in {'USD 12.50','$12.50'}), "No currency conversion or dollar-symbol inference")
    check("exact_cost_parse", next(r for r in prepared if r['source_id']=='R011')['cost_aud']=='11.50', "Explicit AUD $11.50 is parsed exactly")
    check("exact_weight_conversion", next(r for r in prepared if r['source_id']=='R021')['weight_kg']=='0.4', "400 g / 1,000 = 0.4 kg")
    check("unmapped_category_not_guessed", all(r['category']=='Outdoor' and 'UNKNOWN_CATEGORY' in r['issues'] for r in prepared if r['category']=='Outdoor'), "Outdoor remains unmapped for review")
    rehydrated = [{"raw_row_id": r['raw_row_id'], "source_id": r['source_id'], "sku": r['sku'], "description": r['description'], "category": r['category'], "cost": r['cost_aud'] if r['cost_aud'] else r['source_cost'], "weight": (r['weight_kg']+' kg') if r['weight_kg'] else r['source_weight']} for r in prepared]
    second, second_removed, second_changes = clean(rehydrated)
    compare_fields = [*CANONICAL_FIELDS, 'status', 'issues']
    check("normalization_idempotent", [{k:r[k] for k in compare_fields} for r in prepared] == [{k:r[k] for k in compare_fields} for r in second] and not second_removed and not second_changes, "Canonical fields and review decisions unchanged; second pass makes 0 changes")
    roundtrip = list(csv.DictReader(io.StringIO(files['outputs/import_candidates.csv'].decode())))
    check("csv_text_identifiers_preserved", len(roundtrip)==len(candidates) and all(a['source_id']==b['source_id'] and a['sku']==b['sku'] for a,b in zip(roundtrip,candidates)), "CSV re-read preserves identifier strings; spreadsheet import must explicitly use Text")
    check("deterministic_reproduction", files == build_payload(raw)[-1], "Every generated JSON/CSV byte matches an independent repeat build")
    check("exception_partition", len(candidates)==963 and metrics['exception_records']==25 and len(candidates)+metrics['exception_records']==len(prepared), "963 candidates + 25 review rows = 988 prepared")
    for old in original['cleaned']:
        match = next(r for r in prepared if r['source_id']==old['source_id'])
        assert all(match[k] == old[k] for k in ['sku','description','category'])
        assert Decimal(match['cost_aud']) == Decimal(str(old['cost_aud']))
        assert Decimal(match['weight_kg']) == Decimal(str(old['weight_kg']))
    check("original_prepared_values_retained", True, "Original 101 prepared records retain their earlier canonical values")
    result = {"label": SCHEMA['label'], "checks_passed": sum(c['passed'] for c in checks), "checks_total": len(checks), "all_passed": all(c['passed'] for c in checks), "tests": checks, "artifact_sha256": {name:hashlib.sha256(value).hexdigest() for name,value in sorted(files.items())}}
    if not result['all_passed']:
        raise AssertionError(json.dumps([c for c in checks if not c['passed']]))
    return result


def font(size, bold=False):
    path = Path('fonts') / ('Arial Bold.ttf' if bold else 'Arial.ttf')
    return ImageFont.truetype(str(path), size) if path.exists() else ImageFont.load_default(size=size)


def preview(path, metrics):
    navy, teal, orange, paper, ink, muted = '#152B3C','#087F8C','#F49D37','#F6F8FA','#233847','#647684'
    im = Image.new('RGB',(1800,1200),paper)
    d = ImageDraw.Draw(im)
    d.rectangle((0,0,1800,14),fill=teal)
    d.text((70,55),'01  /  CLEAN STRUCTURED RECORDS',font=font(24,True),fill=teal)
    d.text((70,105),'Product master data cleanup',font=font(56,True),fill=navy)
    d.text((70,181),'SYNTHETIC DEMONSTRATION  |  Fictional retail records. No client work.',font=font(25),fill=muted)
    cards=[('1,000','source rows'),('12','exact repeats removed'),(f"{metrics['import_candidates']:,}",'schema-valid candidates'),(str(metrics['exception_records']),'rows held for review')]
    for j,(value,label) in enumerate(cards):
        x=70+j*425
        d.rounded_rectangle((x,245,x+390,390),radius=13,fill='white',outline='#DFE7EB',width=2)
        d.text((x+24,265),value,font=font(50,True),fill=orange if j==3 else navy)
        d.text((x+24,333),label,font=font(23),fill=muted)
    d.text((70,440),'BEFORE / AFTER',font=font(24,True),fill=teal)
    xs=[70,275,610,940]
    widths=[205,335,330,250]
    headers=['Field','Source value','Prepared value','Decision']
    for x,w,h in zip(xs,widths,headers):
        d.rectangle((x,490,x+w,548),fill=navy)
        d.text((x+17,504),h,font=font(23,True),fill='white')
    sample=[('SKU',' sku-0001 ','SKU-0001','Normalize'),('Cost','AUD $11.50','11.50 AUD','Parse contract'),('Weight','400 g','0.4 kg','Explicit unit'),('Category',' homeware ','Home','Mapped alias'),('Weight','12 oz','Blank + review','Do not guess'),('Cost','$12.50','Blank + review','Do not infer')]
    for i,row in enumerate(sample):
        y=548+i*69
        d.rectangle((70,y,1190,y+69),fill='white' if i%2==0 else '#EEF3F5')
        for x,text in zip(xs,row):d.text((x+17,y+20),text,font=font(22),fill=orange if i>=4 and x==940 else ink)
    d.text((1250,440),'REVIEW QUEUE',font=font(24,True),fill=teal)
    reasons=[('6','missing descriptions'),('4','missing SKUs'),('3','negative costs'),('3','weight issues'),('2','duplicate SKUs'),('2','source ID conflicts'),('5','other unresolved values')]
    for i,(count,desc) in enumerate(reasons):
        y=500+i*62
        d.text((1250,y),count,font=font(28,True),fill=orange)
        d.text((1305,y+3),desc,font=font(23),fill=ink)
    d.line((70,1014,1730,1014),fill='#CBD8DF',width=2)
    d.text((70,1052),'ROW RECONCILIATION',font=font(23,True),fill=teal)
    d.text((70,1094),'1,000 source = 988 prepared + 12 exact repeats.  988 prepared = 963 candidates + 25 review.',font=font(25),fill=navy)
    d.text((70,1147),'Demo CSV schema only. No production import, enrichment, exchange-rate conversion or missing-value invention.',font=font(22),fill=muted)
    im.save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',type=Path,help='Optional raw CSV in the documented schema; default regenerates the fixed 1,000-row synthetic source')
    parser.add_argument('--output-dir',type=Path,default=HERE)
    args=parser.parse_args()
    base=args.output_dir.resolve()
    (base/'inputs').mkdir(parents=True,exist_ok=True)
    (base/'outputs').mkdir(parents=True,exist_ok=True)
    original_path=HERE/'inputs/original_catalogue_demo.json'
    if not original_path.exists():
        original_path.write_bytes((HERE.parent.parent/'reused_assets/catalogue_demo.json').read_bytes())
    original=json.loads(original_path.read_text())
    if args.input:
        with args.input.open(newline='') as stream:raw=list(csv.DictReader(stream))
        for i,row in enumerate(raw,1):
            if not all(k in row for k in RAW_FIELDS):
                raise ValueError('Input is missing a required source column')
            row.setdefault('raw_row_id',f'ROW{i:04d}')
        if any(not r['raw_row_id'] for r in raw) or len({r['raw_row_id'] for r in raw}) != len(raw):
            raise ValueError('Input raw_row_id values must be nonblank and unique')
    else:
        raw=generate_source(original)
    prepared,removed,changes,metrics,files=build_payload(raw,113 if not args.input else None)
    for name,value in files.items():
        target=base/name
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(value)
    if not args.input:
        verification=verify(raw,original,prepared,removed,changes,metrics,files)
        (base/'verification.json').write_bytes(json_bytes(verification))
        preview(base/'catalogue_preview.png',metrics)
    print(json.dumps(metrics,indent=2,sort_keys=True))


if __name__=='__main__':
    main()
