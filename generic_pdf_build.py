#!/usr/bin/env python3
"""Build and render the seven-page synthetic data/operations portfolio.

Reads project outputs only. Writes this PDF, previews and its verification report.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
from datetime import date
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader
import pypdfium2 as pdfium
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph


ROOT = Path(__file__).resolve().parent
PROJECTS = ROOT.parent / "projects"
OUT = ROOT / "deliverables" / "Synthetic_Data_Operations_Showcase.pdf"
PREVIEWS = ROOT / "previews"
VERIFY = ROOT.parent / "public_demo_pdf_qa.json"
W, H = landscape(A4)
NAVY = colors.HexColor("#152B3C")
TEAL = colors.HexColor("#087F8C")
ORANGE = colors.HexColor("#F49D37")
PAPER = colors.HexColor("#F6F8FA")
INK = colors.HexColor("#243B4B")
MUTED = colors.HexColor("#5F7180")
LINE = colors.HexColor("#D5E0E5")
PALE_TEAL = colors.HexColor("#E4F2F3")
PALE_ORANGE = colors.HexColor("#FFF1DF")
WHITE = colors.white
TEXT_BOUNDS = []


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def csv_rows(path):
    with Path(path).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def txt(c, x, y, value, size=10, bold=False, colour=INK):
    value = str(value)
    assert all(ord(ch) < 128 for ch in value), f"Unexpected non-ASCII text: {value}"
    font = "Helvetica-Bold" if bold else "Helvetica"
    width = pdfmetrics.stringWidth(value, font, size)
    assert 0 <= x < W and x + width <= W - 15, (value, x, width)
    assert 12 <= y <= H - 8, (value, y)
    TEXT_BOUNDS.append((x, y-size*0.25, width, size*1.25))
    c.setFont(font, size)
    c.setFillColor(colour)
    c.drawString(x, y, value)


def right(c, x, y, value, size=10, bold=False, colour=INK):
    font = "Helvetica-Bold" if bold else "Helvetica"
    width = pdfmetrics.stringWidth(str(value), font, size)
    txt(c, x-width, y, value, size, bold, colour)


def para(c, value, x, top, width, max_height=100, size=10, leading=13, colour=INK, bold=False):
    style = ParagraphStyle("p", fontName="Helvetica-Bold" if bold else "Helvetica", fontSize=size,
                           leading=leading, textColor=colour, spaceAfter=0)
    p = Paragraph(escape(value).replace("\n", "<br/>"), style)
    _, height = p.wrap(width, 10000)
    assert height <= max_height + 0.1, (value, height, max_height)
    assert x >= 20 and x+width <= W-20 and top-height >= 28, (value, x,top,height)
    p.drawOn(c, x, top-height)
    TEXT_BOUNDS.append((x, top-height, width, height))
    return top-height


def panel(c, x, y, width, height, fill=WHITE, radius=8, border=False):
    c.setFillColor(fill)
    c.setStrokeColor(LINE)
    c.roundRect(x, y, width, height, radius, fill=1, stroke=1 if border else 0)


def header(c, page, number, outcome, title):
    c.setFillColor(PAPER)
    c.rect(0, 0, W, H, fill=1, stroke=0)
    c.setFillColor(NAVY)
    c.rect(0, H-87, W, 87, fill=1, stroke=0)
    txt(c, 32, H-25, f"{number}  {outcome.upper()}", 10, True, colors.HexColor("#8ED7DC"))
    right(c, W-32, H-25, "SYNTHETIC DEMONSTRATION", 10, True, WHITE)
    txt(c, 32, H-65, title, 27, True, WHITE)
    footer(c,page)


def footer(c,page):
    c.setStrokeColor(LINE)
    c.line(32, 34, W-32, 34)
    txt(c, 32, 20, "Generated examples. No client work or savings claims.", 8, False, MUTED)
    right(c, W-32, 20, f"{page} / 7", 8, False, MUTED)


def metrics(c, values):
    gap = 14
    width = (W-64-gap*2)/3
    for i,(value,label,accent) in enumerate(values):
        x = 32+i*(width+gap)
        panel(c,x,430,width,61,WHITE)
        txt(c,x+14,460,value,23,True,ORANGE if accent else TEAL)
        txt(c,x+14,442,label,10,False,MUTED)


def story(c, blocks):
    x, top, width = 544, 402, W-576
    for label, value in blocks:
        txt(c,x,top,label.upper(),9.2,True,TEAL)
        top = para(c,value,x,top-10,width,max_height=70,size=9.8,leading=13)-17
    assert top >= 92, f"Story too long; ends {top}"


def base_note(c, check, deliverable):
    panel(c,32,47,W-64,62,PALE_TEAL)
    txt(c,44,90,"CHECKED RESULT",8.6,True,TEAL)
    para(c,check,44,82,W-88,max_height=14,size=9.3,leading=12)
    txt(c,44,61,deliverable,8.6,False,MUTED)


def table(c, x, top, widths, headers, rows, row_height=34, size=10):
    total = sum(widths)
    c.setFillColor(NAVY)
    c.rect(x,top-row_height,total,row_height,fill=1,stroke=0)
    xx=x
    for width,label in zip(widths,headers):
        para(c,label,xx+8,top-10,width-16,max_height=row_height-8,size=9.2,leading=11,colour=WHITE,bold=True)
        xx+=width
    y=top-row_height
    for ri,row in enumerate(rows):
        c.setFillColor(WHITE if ri%2==0 else colors.HexColor("#EAF0F3"))
        c.rect(x,y-row_height,total,row_height,fill=1,stroke=0)
        xx=x
        for width,value in zip(widths,row):
            para(c,str(value),xx+8,y-10,width-16,max_height=row_height-8,size=size,leading=12)
            xx+=width
        y-=row_height
    return y


def picture(c, path, x, y, width, height):
    with Image.open(path) as im:
        iw, ih = im.size
    scale = min(width/iw,height/ih)
    dw,dh=iw*scale,ih*scale
    c.drawImage(str(path),x+(width-dw)/2,y+(height-dh)/2,dw,dh,mask="auto")


def overview(c, data):
    c.setFillColor(PAPER);c.rect(0,0,W,H,fill=1,stroke=0)
    c.setFillColor(NAVY);c.rect(0,H-141,W,141,fill=1,stroke=0)
    txt(c,32,H-30,"DATA & OPERATIONS",11,True,colors.HexColor("#8ED7DC"))
    right(c,W-32,H-30,"SYNTHETIC DEMONSTRATION",10,True,WHITE)
    txt(c,32,H-77,"Data & Operations Synthetic Showcase",32,True,WHITE)
    para(c,"Five distinct client outcomes. Editable examples, measured checks and a reproducible local workflow.",32,H-98,W-64,30,12,16,WHITE)
    gap=14; cw=(W-64-2*gap)/3
    cards=[
        ("01","Clean records","Product catalogue cleanup","Validated CSV candidates and a review queue",f"{data['cat']['import_candidates']:,} candidates; {data['cat']['exception_records']} review"),
        ("02","Understand history","Retail sales and inventory","Descriptive dashboard with traceable returns",f"AUD {Decimal(data['dash']['net_revenue_aud']):,.2f} net revenue"),
        ("03","Forecast demand","Service-desk weekly counts","Four-week forecast with baseline comparison",f"{data['forecast']['forecast_total_next_four_weeks']:,} next-four-week tickets"),
        ("04","Digitise documents","Two text invoice layouts","Structured tables and an exception queue",f"{data['extract']['validated_invoices']} validated; {data['extract']['review_invoices']} review"),
        ("05","Route work","Purchase-request simulation","MOCK tasks with an idempotent event log",f"{data['route']['mock_tasks_created']} MOCK tasks; {data['route']['exceptions_queued']} exceptions"),
    ]
    for i,(number,outcome,title,deliverable,metric) in enumerate(cards):
        col=i%3;row=i//3;x=32+col*(cw+gap);y=252 if row==0 else 63
        panel(c,x,y,cw,173,WHITE)
        txt(c,x+15,y+148,number,12,True,TEAL)
        txt(c,x+15,y+119,outcome,19,True,NAVY)
        txt(c,x+15,y+97,title,10.2,True,INK)
        para(c,deliverable,x+15,y+77,cw-30,40,10.5,14,MUTED)
        txt(c,x+15,y+18,metric,11.3,True,TEAL)
    x=32+2*(cw+gap)
    panel(c,x,63,cw,173,PALE_TEAL)
    txt(c,x+15,211,"Inspect the work",15,True,NAVY)
    para(c,"Each case includes editable data, a workbook, a local script and recorded verification. These examples demonstrate selected data and operations services, not every freelance service.",x+15,191,cw-30,102,10.4,14)
    footer(c,1);c.showPage()


def catalogue(c,data):
    m=data['cat']; d=PROJECTS/'01_catalogue'
    header(c,2,"01","Clean records","Product catalogue cleanup")
    metrics(c,[(f"{m['source_records']:,}","synthetic source rows",False),(f"{m['import_candidates']:,}","demo-schema candidates",False),(str(m['exception_records']),"rows held for review",True)])
    raw=csv_rows(d/'inputs/raw_catalogue.csv');prepared={r['raw_row_id']:r for r in csv_rows(d/'outputs/prepared_catalogue.csv')}
    specs=[('SKU','sku',lambda r:r['raw_row_id']=='ROW0001','sku'),('Cost','cost',lambda r:r['cost']=='AUD $11.50','cost_aud'),('Weight','weight',lambda r:r['weight']=='400 g','weight_kg'),('Category','category',lambda r:r['category'].strip().lower()=='homeware','category'),('Weight','weight',lambda r:r['weight']=='12 oz','weight_kg'),('Cost','cost',lambda r:r['cost']=='$12.50','cost_aud')]
    rows=[]
    for field,key,predicate,output in specs:
        source=next(r for r in raw if predicate(r));p=prepared[source['raw_row_id']]
        src=repr(source[key]) if field=='SKU' else source[key]
        val=p[output]
        if not val: val='Blank + review'
        elif field=='Cost': val=f"{val} AUD"
        elif field=='Weight': val=f"{val} kg"
        rows.append((field,src,val))
    txt(c,32,402,"ACTUAL BEFORE / AFTER EXAMPLES",10,True,TEAL)
    table(c,32,386,[80,190,210],['Field','Source value','Prepared value'],rows,36,10.4)
    para(c,"Only exact repeats are removed; conflicting keys stay in the review queue.",32,126,480,14,9.3,12,MUTED)
    story(c,[('Problem','Prepare inconsistent product records for a defined structured-file handover.'),('Method','Normalise explicit values across 1,000 synthetic records, preserve raw provenance and log every field change.'),('Result',f"{m['exact_record_repeats_removed']} exact repeats removed. {m['field_change_log_entries']} field-change log entries; uncertain values remain unfilled."),('Excluded','Included demo CSV schema only. No enrichment, exchange-rate inference or live import; a real SAP target needs its own tested schema.')])
    base_note(c,f"1,000 source = 988 prepared + 12 repeats. 988 prepared = 963 candidates + 25 review.","Editable handover: 01_Catalogue_Review.xlsx; source, candidates, change log and exceptions CSVs.")
    c.showPage()


def dashboard(c,data):
    m=data['dash'];d=PROJECTS/'02_dashboard';summary=load_json(d/'summary.json')
    header(c,3,"02","Understand history","Retail sales and stock dashboard")
    metrics(c,[(f"AUD {Decimal(m['net_revenue_aud']):,.0f}","net revenue after returns",False),(f"AUD {Decimal(m['gross_profit_aud']):,.2f}","gross profit before expenses",False),(str(m['closing_stock_units']),"closing units at end of week 4",False)])
    txt(c,32,402,"HISTORICAL NET REVENUE BY WEEK (AUD)",10,True,TEAL)
    chartx,charty,chartw,charth=68,226,414,143
    ymax=3000
    for tick in [0,1000,2000,3000]:
        yy=charty+tick/ymax*charth;c.setStrokeColor(LINE);c.line(chartx,yy,chartx+chartw,yy)
        right(c,chartx-8,yy-3,f"{tick:,}",8.5,False,MUTED)
    for i,row in enumerate(summary['weekly']):
        val=float(row['net_revenue_aud']);barh=val/ymax*charth;x=chartx+22+i*100
        c.setFillColor(TEAL);c.roundRect(x,charty,55,barh,3,fill=1,stroke=0)
        txt(c,x-3,charty+barh+9,f"{val:,.2f}",9.1,True,NAVY)
        txt(c,x+8,charty-18,f"Week {row['week']}",9,False,MUTED)
    panel(c,32,123,480,69,WHITE)
    txt(c,46,171,"STOCK ROLLFORWARD (UNITS)",9,True,TEAL)
    txt(c,46,149,f"790 opening + 140 receipts - 500 sold + 8 returns = 438",11.5,True,NAVY)
    txt(c,46,132,"One end-of-week-4 snapshot; all 20 SKU balances reconcile.",9,False,MUTED)
    story(c,[('Problem','Explain four weeks of sales, gross profit and ending stock without hiding returns.'),('Method','Track 200 sales and 20 SKUs. Link eight one-unit returns to their original sales and reverse the exact selling price and cost.'),('Result','AUD 9,825 gross sales less AUD 161 refunds = AUD 9,664 net revenue. Gross margin is 40.0%.'),('Excluded','Historical reporting only. No forecast or reorder advice. No GST or operating expenses; all returns are assumed resalable.')])
    count=data['_verification']['dash']['checks_passed']
    base_note(c,f"Net revenue 9,664.00 - net COGS 5,798.40 = gross profit 3,865.60 AUD; {count} domain checks passed.","Editable handover: 02_Retail_Dashboard.xlsx; source sales, return ledger and grouped summaries.")
    c.showPage()


def forecast(c,data):
    m=data['forecast'];d=PROJECTS/'03_forecast'
    header(c,4,"03","Forecast demand","Service-desk demand forecast")
    baseline=m['final_holdout']['last_value_naive'];candidate=m['final_holdout']['trend_annual_regression']
    metrics(c,[(str(m['history_weeks']),"generated weekly observations",False),(f"{baseline['wape']*100:.2f}%","baseline WAPE on four held-out weeks",False),(f"{m['forecast_total_next_four_weeks']:,}","next-four-week baseline point forecast",False)])
    txt(c,32,402,"RECENT HISTORY AND FOUR-WEEK FORECAST",10,True,TEAL)
    history=csv_rows(d/'weekly_demand.csv')[-36:];future=csv_rows(d/'next_four_weeks.csv');holdout=csv_rows(d/'holdout_predictions.csv')
    chartx,charty,chartw,charth=66,250,425,123
    xs=lambda i:chartx+i/(len(history)+len(future)-1)*chartw
    ys=lambda value:charty+(float(value)-200)/180*charth
    c.setFillColor(PALE_ORANGE);c.rect(xs(len(history)-4)-3,charty,xs(len(history)-1)-xs(len(history)-4)+7,charth,fill=1,stroke=0)
    c.setFillColor(PALE_TEAL);c.rect(xs(len(history)-1)+3,charty,xs(len(history)+len(future)-1)-xs(len(history)-1)+2,charth,fill=1,stroke=0)
    for tick in [200,250,300,350]:
        yy=ys(tick);c.setStrokeColor(LINE);c.line(chartx,yy,chartx+chartw,yy);right(c,chartx-7,yy-3,str(tick),8.5,False,MUTED)
    def line(points,colour,width=2):
        c.setStrokeColor(colour);c.setLineWidth(width);path=c.beginPath();path.moveTo(*points[0]);[path.lineTo(*point) for point in points[1:]];c.drawPath(path)
    line([(xs(i),ys(row['tickets'])) for i,row in enumerate(history)],NAVY)
    line([(xs(len(history)-4+i),ys(row['last_value_naive'])) for i,row in enumerate(holdout)],ORANGE)
    line([(xs(len(history)-1),ys(history[-1]['tickets']))]+[(xs(len(history)+i),ys(row['predicted_tickets'])) for i,row in enumerate(future)],TEAL)
    for i in [0,12,24,len(history)-1,len(history)+3]:
        datevalue=(history+future)[i]['week_start'];label=date.fromisoformat(datevalue).strftime('%d %b')
        txt(c,xs(i)-11,charty-17,label,8,False,MUTED)
    for x,label,colour in [(40,'Observed',NAVY),(173,'Holdout baseline',ORANGE),(353,'Next four weeks',TEAL)]:
        c.setStrokeColor(colour);c.setLineWidth(2);c.line(x,220,x+17,220);txt(c,x+23,217,label,8.8,False,MUTED)
    table(c,32,198,[220,120,140],['Four-week holdout','MAE tickets','WAPE'],[
        ['Last-value baseline',f"{baseline['mae_tickets']:.2f}",f"{baseline['wape']*100:.2f}%"],
        ['Validation-selected model',f"{candidate['mae_tickets']:.2f}",f"{candidate['wape']*100:.2f}%"],
    ],27,9.7)
    story(c,[('Problem','Estimate near-term weekly ticket demand and test whether a simple model improves on repeat rules.'),('Method','Use five chronological validation folds to choose among two baselines and a trend/annual regression. Compare once on four held-out weeks.'),('Result','The candidate lost on holdout. Retain last-value naive: 322 tickets in each future week, total 1,288.'),('Limit','Retention used the holdout comparison. Those scores are not an unbiased evaluation of the final decision; future accuracy is unknown.')])
    base_note(c,"Validation selection excludes holdout errors. No candidate tuning; two synthetic years and a four-week holdout are limited evidence.","Editable handover: 03_Demand_Forecast.xlsx; history, all predictions, metrics and reproducible local model.")
    c.showPage()


def extraction(c,data):
    m=data['extract'];d=PROJECTS/'04_extraction'
    header(c,5,"04","Digitise documents","Text invoices to structured data")
    metrics(c,[(str(m['source_pdf_count']),"fictional text PDFs in two layouts",False),(str(m['line_item_count']),"source-linked line items captured",False),(f"{m['validated_invoices']} / {m['review_invoices']}","validated invoices / review invoices",True)])
    txt(c,32,402,"TWO TEXT SOURCES, ONE REVIEWABLE OUTPUT",10,True,TEAL)
    picture(c,d/'previews/layout_a.png',32,205,119,181)
    picture(c,d/'previews/layout_b.png',155,205,119,181)
    txt(c,45,191,"Layout A",9,True,MUTED);txt(c,169,191,"Layout B",9,True,MUTED)
    table(c,286,383,[104,122],['Invoice','Total USD'],[
        ['0001','76.37'],['0002','150.50'],['0003',next(r['total'] for r in csv_rows(d/'outputs/extracted_headers.csv') if r['invoice_id']=='SYN-INV-0003')]
    ],29,10)
    txt(c,286,251,"Source ID prefix: SYN-INV-",8.6,False,MUTED)
    panel(c,32,123,480,48,PALE_ORANGE)
    txt(c,44,153,"FOUR REVIEW CASES",9,True,NAVY)
    txt(c,44,135,"Missing supplier | total mismatch | invalid date | nonnumeric tax",9.6,False,INK)
    story(c,[('Problem','Capture recurring invoice fields while isolating documents that need human review.'),('Method','Extract actual text from 15 PDFs per layout. Preserve raw values, compare with known ground truth and reconcile Decimal amounts.'),('Result','26 invoices validate; four remain queued. All 90 item calculations and 30 subtotals reconcile.'),('Excluded','Two controlled text layouts only. No OCR, scans, handwriting, unseen-layout guarantee, tax judgement or payment authorisation.')])
    base_note(c,"28 of 29 eligible invoice totals reconcile; one mismatch is flagged and one tax value leaves that check unavailable.","Editable handover: 04_Invoice_Extraction.xlsx; 30 PDF sources, ground truth, captured tables and exception queue.")
    c.showPage()


def routing(c,data):
    m=data['route']
    header(c,6,"05","Route work","Purchase-request routing")
    metrics(c,[(str(m['requests_processed']),"already structured synthetic requests",False),(str(m['mock_tasks_created']),"MOCK review tasks created",False),(str(m['exceptions_queued']),"missing-owner exceptions",True)])
    txt(c,32,402,"LOCAL ROUTING WITH REPEATABLE RECOVERY",10,True,TEAL)
    boxes=[('Structured','request'),('Fictional','rule'),('Atomic','checkpoint'),('MOCK task','or exception')]
    for i,(a,b) in enumerate(boxes):
        x=32+i*123;panel(c,x,310,110,65,WHITE)
        txt(c,x+10,350,a,11,True,NAVY);txt(c,x+10,332,b,10.5,False,MUTED)
        if i<3:
            c.setStrokeColor(ORANGE);c.setLineWidth(2);c.line(x+113,342,x+120,342)
            c.line(x+117,345,x+120,342);c.line(x+117,339,x+120,342)
    panel(c,32,177,480,114,WHITE)
    for i,(label,key) in enumerate([('Team lead: <= USD500','LEAD'),('Manager: >500 to 2,000','MANAGER'),('Director: > USD2,000','DIRECTOR')]):
        yy=263-i*30;txt(c,46,yy,label,10.2,False,INK)
        c.setFillColor(TEAL);c.roundRect(279,yy-4,m['tasks_by_band'][key]/20*168,12,3,fill=1,stroke=0)
        txt(c,460,yy,str(m['tasks_by_band'][key]),10.2,True,NAVY)
    txt(c,42,148,"Identical rerun: 0 new outcomes. Interrupted after 17 commits;",10.4,True,TEAL)
    txt(c,42,132,"resume adds 33 and matches the clean run byte-for-byte.",10.4,True,TEAL)
    story(c,[('Problem','Send structured purchase requests to a defined review role without losing requests or creating duplicates.'),('Method','Apply editable fictional bands and owner mappings. Save each outcome and event together in one atomic local checkpoint.'),('Result','45 MOCK tasks and five exceptions account for all 50 source IDs. Missing owners never fall through to an invented approver.'),('Excluded','No actual approvals, messages or purchases. Single-process local workflow; no cloud integration or production concurrency guarantees.')])
    base_note(c,"USD66,850 routed request value + USD3,800 exception value = USD70,650 source value. USD0 spent.","Editable handover: 05_Request_Routing.xlsx; requests, fictional policy, MOCK queue, event log and Python CLI.")
    c.showPage()


def guide(c,data):
    header(c,7,"REPRODUCE","Inspect the evidence","Files, checks and boundaries")
    para(c,"Start with README.txt in the bundle. Work in a copy: the example builders regenerate their own synthetic outputs. Editable workbooks sit beside the showcase; scripts, CSVs and detailed checks sit in projects/.",32,485,W-64,43,11,15)
    rows=[
        ['01 Clean records','01_Catalogue_Review.xlsx','01_catalogue/generate_and_clean.py',f"{data['_verification']['cat']['checks_passed']} checks; row coverage and schema"],
        ['02 Understand history','02_Retail_Dashboard.xlsx','02_dashboard/reproduce.py',f"{data['_verification']['dash']['checks_passed']} checks; cents and 20 SKU balances"],
        ['03 Forecast demand','03_Demand_Forecast.xlsx','03_forecast/reproduce.py','Chronology, metrics and deterministic rerun'],
        ['04 Digitise documents','04_Invoice_Extraction.xlsx','04_extraction/generate_and_extract.py','12 checks + 17-check independent audit'],
        ['05 Route work','05_Request_Routing.xlsx','05_routing/build_demo.py',f"{data['_verification']['route']['checks_passed']} checks; boundaries, rerun and retry"],
    ]
    table(c,32,426,[125,188,242,223],['Outcome','Editable workbook','Local script under projects/','Verification evidence'],rows,39,9.1)
    panel(c,32,93,376,75,WHITE)
    txt(c,45,148,"Run locally",11,True,TEAL)
    para(c,"From the bundle folder, run python3 followed by a script path above. Consult that project's README.txt first. The routing CLI is route_requests.py; a repeat run adds no duplicate outcomes.",45,135,350,48,9.6,12.5)
    panel(c,424,93,W-456,75,PALE_TEAL)
    txt(c,437,148,"Practical review",11,True,TEAL)
    para(c,"Open each verification.json and compare its metrics with the CSVs. Use the workbook for editable review. Real work needs a representative sample, agreed schema/rules and human validation.",437,135,W-482,48,9.6,12.5)
    para(c,"Runtime dependencies: Python 3, NumPy, Pillow, ReportLab, pdfplumber and pypdfium2. See included environment notes. All examples use generated data; no client data, paid API, credentials, external messages, real approvals or purchases are required.",32,75,W-64,30,9,12,MUTED)
    c.showPage()


def validate_inputs():
    names={'cat':'01_catalogue','dash':'02_dashboard','forecast':'03_forecast','extract':'04_extraction','route':'05_routing'}
    data={key:load_json(PROJECTS/name/'metrics.json') for key,name in names.items()}
    checks={key:load_json(PROJECTS/name/'verification.json') for key,name in names.items()}
    assert checks['cat']['all_passed'] and checks['cat']['checks_passed']>0
    assert checks['dash']['all_passed'] and checks['dash']['checks_passed']>0
    assert checks['forecast']['status']=='passed'
    assert checks['extract']['result']=='PASS'
    assert checks['route']['all_passed'] and checks['route']['checks_passed']>0
    data['_verification']=checks
    assert data['cat']['source_records']==1000 and data['cat']['import_candidates']==963 and data['cat']['exception_records']==25
    assert Decimal(data['dash']['net_revenue_aud'])==Decimal('9664.00') and data['dash']['closing_stock_units']==438
    assert data['forecast']['primary_forecast_model']=='last_value_naive' and data['forecast']['forecast_total_next_four_weeks']==1288
    assert data['forecast']['final_holdout']['last_value_naive']['mae_tickets']==13.75
    assert data['forecast']['final_holdout']['trend_annual_regression']['mae_tickets']==23.25
    assert data['extract']['validated_invoices']==26 and data['extract']['review_invoices']==4
    assert data['route']['mock_tasks_created']==45 and data['route']['exceptions_queued']==5
    # Existing previews are part of source visual review; the PDF uses vector tables/charts
    # for legibility and embeds the actual invoice-page renders as source examples.
    visual_sources=[PROJECTS/'01_catalogue/catalogue_preview.png',PROJECTS/'02_dashboard/dashboard_preview.png',PROJECTS/'03_forecast/forecast_overview.png',PROJECTS/'03_forecast/evaluation.png',PROJECTS/'04_extraction/previews/layout_a.png',PROJECTS/'04_extraction/previews/layout_b.png',PROJECTS/'05_routing/routing_preview.png']
    for path in visual_sources:
        with Image.open(path) as image: assert image.width>500 and image.height>300
    return data,names,visual_sources


def render_and_check(names,visual_sources):
    reader=PdfReader(OUT)
    assert len(reader.pages)==7
    texts=[p.extract_text() or '' for p in reader.pages]
    assert all('SYNTHETIC DEMONSTRATION' in t for t in texts)
    required_by_page={
        0:['Clean records','Understand history','Forecast demand','Digitise documents','Route work'],
        1:['Product catalogue cleanup','963','25','1,000 source = 988 prepared + 12 repeats'],
        2:['Retail sales and stock dashboard','9,664','3,865.60','438'],
        3:['Service-desk demand forecast','13.75','23.25','4.25%','7.18%','1,288','not an unbiased'],
        4:['Text invoices to structured data','30','90','26 / 4','No OCR'],
        5:['Purchase-request routing','45','50','17','33','USD0 spent'],
        6:['01_Catalogue_Review.xlsx','02_Retail_Dashboard.xlsx','03_Demand_Forecast.xlsx','04_Invoice_Extraction.xlsx','05_Request_Routing.xlsx'],
    }
    for page,terms in required_by_page.items():
        for term in terms: assert term in texts[page],(page+1,term)
    assert not any(term in '\n'.join(texts) for term in ['Power BI dashboard','client testimonial','hours saved','universally SAP-ready'])
    PREVIEWS.mkdir(parents=True,exist_ok=True)
    doc=pdfium.PdfDocument(str(OUT))
    rendered=[]
    for i in range(len(doc)):
        page=doc[i];image=page.render(scale=1.6).to_pil();path=PREVIEWS/f'generic_page_{i+1:02d}.png';image.save(path);rendered.append(path);page.close()
    doc.close()
    tilew=660;tileh=round(tilew*H/W);pad=25;label=24
    sheet=Image.new('RGB',(3*tilew+4*pad,3*(tileh+label)+4*pad),'#E5EBEF')
    draw=ImageDraw.Draw(sheet);font=ImageFont.load_default(size=17)
    for i,path in enumerate(rendered):
        im=Image.open(path).convert('RGB');im.thumbnail((tilew,tileh),Image.Resampling.LANCZOS)
        x=pad+(i%3)*(tilew+pad);y=pad+(i//3)*(tileh+label+pad)
        sheet.paste(im,(x,y));draw.text((x,y+tileh+4),f'Page {i+1}',font=font,fill='#152B3C')
    sheet.save(PREVIEWS/'generic_contact_sheet.png')
    result={
        'synthetic':True,'pdf_path':OUT.relative_to(ROOT).as_posix(),'page_count':7,'page_size':'A4 landscape',
        'rendered_pages':len(rendered),'synthetic_label_pages':7,'required_text_checks_passed':sum(map(len,required_by_page.values())),
        'recorded_text_regions':len(TEXT_BOUNDS),'text_region_bounds_checked':True,
        'project_metrics_read_from_actual_files':True,'project_verification_inputs_passed':True,
        'pdf_sha256':hashlib.sha256(OUT.read_bytes()).hexdigest(),
        'source_metric_sha256':{name:hashlib.sha256((PROJECTS/name/'metrics.json').read_bytes()).hexdigest() for name in names.values()},
        'source_preview_files':[p.relative_to(PROJECTS.parent).as_posix() for p in visual_sources],
        'page_preview_files':[str(p.relative_to(ROOT)) for p in rendered],
        'visual_review':'Pending visual inspection of all rendered pages; update only after viewing.',
        'limitations':'Forecast retention used the holdout; extraction supports only two generated text layouts; routing is MOCK and local. Workbooks authored and verified separately.'
    }
    VERIFY.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


def main():
    data,names,visual_sources=validate_inputs()
    OUT.parent.mkdir(parents=True,exist_ok=True)
    c=canvas.Canvas(str(OUT),pagesize=(W,H),invariant=1)
    c.setTitle('Data & Operations Synthetic Showcase')
    c.setAuthor('Synthetic Demonstration')
    c.setSubject('Five distinct synthetic data and operations showcases with reproducible evidence')
    c.setCreator('Synthetic Showcase Builder')
    c.setProducer('Synthetic Showcase Builder')
    overview(c,data);catalogue(c,data);dashboard(c,data);forecast(c,data);extraction(c,data);routing(c,data);guide(c,data)
    c.save();render_and_check(names,visual_sources)


if __name__=='__main__':
    main()
