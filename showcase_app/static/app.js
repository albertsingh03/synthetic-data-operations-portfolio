"use strict";

const PROJECTS = {
  "01": {slug:"catalogue", title:"Product catalogue cleanup", outcome:"Clean structured records", description:"Inspect prepared catalogue rows, exact duplicate handling and exceptions that still need human review."},
  "02": {slug:"retail", title:"Retail sales and inventory", outcome:"Understand historical performance", description:"Filter four historical weeks and trace net revenue, gross profit and one closing-stock snapshot to the included records."},
  "03": {slug:"forecast", title:"Service-desk demand forecast", outcome:"Forecast future demand", description:"Compare a frozen validation choice with simple baselines, inspect the final holdout and see the forecast actually retained."},
  "04": {slug:"invoices", title:"Text-based invoice extraction", outcome:"Digitise documents", description:"Inspect captured fields, original fictional PDFs and an explicit review queue across two supported text layouts."},
  "05": {slug:"routing", title:"Purchase-request routing sandbox", outcome:"Route structured work", description:"Execute the local mock workflow: create a disposable session, interrupt after 17 commits, resume and rerun without duplicate outcomes."}
};
const state = {
  id:"01", token:0, projects:new Map(), data:{},
  catalogue:{status:"all",q:""}, retail:{week:"all"},
  forecast:{comparison:"holdout",method:null}, invoices:{status:"all",detailId:null},
  routing:{sessionId:null,scenario:"standard",result:null,busy:false,error:null,message:null,uncertain:false,kind:"tasks",q:""}
};
const panel = document.querySelector("#project-panel");
const globalMessage = document.querySelector("#global-message");
const codeDialog = document.querySelector("#code-dialog");
const h = value => String(value ?? "").replace(/[&<>"']/g, char => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[char]));
const num = value => value === null || value === undefined || value === "" || !Number.isFinite(Number(value)) ? null : Number(value);
const count = value => num(value) === null ? "—" : new Intl.NumberFormat("en-AU",{maximumFractionDigits:0}).format(Number(value));
const decimal = (value, places=2) => num(value) === null ? "—" : new Intl.NumberFormat("en-AU",{minimumFractionDigits:places,maximumFractionDigits:places}).format(Number(value));
const aud = value => num(value) === null ? "—" : new Intl.NumberFormat("en-AU",{style:"currency",currency:"AUD",minimumFractionDigits:2}).format(Number(value));
const pct = value => num(value) === null ? "—" : new Intl.NumberFormat("en-AU",{style:"percent",minimumFractionDigits:1,maximumFractionDigits:2}).format(Number(value));

class ApiError extends Error {
  constructor(message, status=0, details=null, uncertain=false) { super(message); this.status=status; this.details=details; this.uncertain=uncertain; }
}
async function request(path, {method="GET",body,timeout=12000}={}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const response = await fetch(path, {method,credentials:"omit",cache:"no-store",signal:controller.signal,headers:{Accept:"application/json",...(body !== undefined ? {"Content-Type":"application/json"} : {})},...(body !== undefined ? {body:JSON.stringify(body)} : {})});
    let result;
    try { result=await response.json(); } catch { throw new ApiError("The local API returned an unreadable response.", response.status, null, method !== "GET"); }
    if (!response.ok) throw new ApiError(result.error || `Request failed (${response.status}).`,response.status,result.details || null,method !== "GET" && response.status>=500);
    return result;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error.name === "AbortError") throw new ApiError("The local API did not respond within 12 seconds.",0,null,method !== "GET");
    throw new ApiError("Cannot reach the local API. Check that the local showcase server is running.",0,null,method !== "GET");
  } finally { clearTimeout(timer); }
}
function safeUrl(value) {
  if (typeof value !== "string" || value.startsWith("//")) return null;
  if (value.startsWith("/files/") || value.startsWith("/api/code/") || value.startsWith("/api/routing/export?")) return value;
  return null;
}
function metricCards(cards) {
  return `<dl class="metrics">${cards.map(([label,value,note])=>`<div class="metric"><dt>${h(label)}</dt><dd>${h(value)}</dd>${note?`<small>${h(note)}</small>`:""}</div>`).join("")}</dl>`;
}
function statusPill(value) {
  const cls = ["REVIEW","EXCEPTION","MISSING_OWNER"].includes(String(value)) ? "review" : ["CANDIDATE","VALIDATED"].includes(String(value)) ? "good" : "";
  return `<span class="pill ${cls}">${h(value || "—")}</span>`;
}
function table(rows, columns, caption, empty="No rows match these filters.") {
  if (!rows.length) return `<div class="empty-state"><strong>No matching rows</strong><p>${h(empty)}</p></div>`;
  return `<div class="table-wrap" tabindex="0" aria-label="${h(caption)}; scroll horizontally if needed"><table><caption>${h(caption)}</caption><thead><tr>${columns.map(c=>`<th scope="col"${c.numeric?' class="numeric"':""}>${h(c.label)}</th>`).join("")}</tr></thead><tbody>${rows.map(row=>`<tr>${columns.map(c=>`<td${c.numeric?' class="numeric"':""}>${c.render?c.render(row[c.key],row):h(row[c.key] === null || row[c.key] === undefined || row[c.key] === "" ? "—" : row[c.key])}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}
function limitsHtml(id) {
  const project=state.projects.get(id);
  const limits=Array.isArray(project?.limits)?project.limits:[];
  return limits.length?`<details class="limit-note"><summary>Scope and limitations</summary><ul>${limits.map(text=>`<li>${h(text)}</li>`).join("")}</ul></details>`:"";
}
function fileLinks(id) {
  const project=state.projects.get(id);
  const downloads=Array.isArray(project?.downloads)?project.downloads:[];
  const list=[...(project?.files?.readme ? [{label:"Reproduction guide",url:project.files.readme}] : []),...downloads];
  const seen=new Set();
  const links=list.filter(item=>safeUrl(item.url) && !seen.has(item.url) && seen.add(item.url));
  return links.length?`<details class="limit-note"><summary>Included editable files and reproduction guide</summary><div class="file-links">${links.map(item=>`<a href="${h(safeUrl(item.url))}" target="_blank" rel="noopener">${h(item.label)}</a>`).join("")}</div></details>`:"";
}
function projectFrame(id, body) {
  const project=state.projects.get(id) || PROJECTS[id];
  const workbook=safeUrl(project.files?.workbook);
  return `<div class="project-top"><div><span class="mode-label ${id==="05"?"live":""}">${id==="05"?"LIVE LOCAL MOCK SIMULATION":"CAPTURED PIPELINE OUTPUTS"}</span><p class="eyebrow">${h(PROJECTS[id].outcome)}</p><h2 id="project-heading" tabindex="-1">${h(project.title || PROJECTS[id].title)}</h2><p class="description">${h(project.description || PROJECTS[id].description)}</p></div><div class="project-actions">${workbook?`<a class="button secondary" href="${h(workbook)}" target="_blank" rel="noopener">Editable workbook</a>`:""}<button class="button secondary" type="button" data-code="${id}">View code</button></div></div>${body}${fileLinks(id)}${limitsHtml(id)}`;
}
function errorHtml(error, retry=true) {
  return `<div class="message error" role="alert"><strong>${h(error.message || error)}</strong>${error.details?`<pre>${h(typeof error.details==="string"?error.details:JSON.stringify(error.details,null,2))}</pre>`:""}${retry?'<div><button class="button secondary" type="button" id="retry-project">Retry this request</button></div>':""}</div>`;
}
function setGlobal(text, isError=false) {
  globalMessage.hidden=!text; globalMessage.className=`message${isError?" error":""}`; globalMessage.textContent=text || "";
}
function updateNavigation(id) {
  document.querySelectorAll("[data-project]").forEach(button=>{ const selected=button.dataset.project===id;button.classList.toggle("active",selected);button.setAttribute("aria-pressed",String(selected)); });
}
function refreshNavMetrics() {
  for (const [id,project] of state.projects) {
    const m=project.metrics || {};
    const text={"01":`${count(m.source_records)} source rows · ${count(m.exception_records)} held`,"02":`${count(m.sale_transactions)} sales · ${count(m.sku_count)} SKUs`,"03":`${count(m.history_weeks)} weeks · honest baseline`,"04":`${count(m.invoice_count)} PDFs · ${count(m.review_invoices)} in review`,"05":`${count(m.requests_processed)} requests · executable sandbox`}[id];
    const target=document.querySelector(`#nav-metric-${id}`);if(target && text)target.textContent=text;
  }
}
async function loadSummary() {
  const result=await request("/api/summary");
  state.projects=new Map((result.projects || []).map(project=>[String(project.id).padStart(2,"0"),project]));
  refreshNavMetrics();
}
async function showProject(id, focus=false) {
  if (!PROJECTS[id]) id="01";
  state.id=id;const token=++state.token;updateNavigation(id);
  history.replaceState(null,"",`#${PROJECTS[id].slug}`);
  panel.setAttribute("aria-busy","true");
  panel.innerHTML='<div class="loading-state"><span class="loading-dot" aria-hidden="true"></span><p>Reading the included data…</p></div>';
  try {
    let result;
    if(id==="01")result=await request(`/api/catalogue?status=${encodeURIComponent(state.catalogue.status)}&q=${encodeURIComponent(state.catalogue.q)}`);
    if(id==="02")result=await request(`/api/retail?week=${encodeURIComponent(state.retail.week)}`);
    if(id==="03")result=await request("/api/forecast");
    if(id==="04")result=await request(`/api/invoices?status=${encodeURIComponent(state.invoices.status)}`);
    if(token!==state.token)return;
    if(result)state.data[id]=result;
    if(id==="01")renderCatalogue(result);
    if(id==="02")renderRetail(result);
    if(id==="03")renderForecast(result);
    if(id==="04")renderInvoices(result);
    if(id==="05")renderRouting();
    if(focus)document.querySelector("#project-heading")?.focus({preventScroll:true});
  } catch(error) {
    if(token!==state.token)return;
    panel.innerHTML=projectFrame(id,errorHtml(error));
    document.querySelector("#retry-project")?.addEventListener("click",()=>showProject(id));
  } finally {
    if(token===state.token)panel.setAttribute("aria-busy",String(state.id==="05" && state.routing.busy));
  }
}

function renderCatalogue(data) {
  const m=data.metrics || {};
  const columns=[{key:"source_id",label:"Source ID"},{key:"sku",label:"SKU"},{key:"description",label:"Description"},{key:"category",label:"Category"},{key:"cost_aud",label:"Cost (AUD)",numeric:true,render:v=>num(v)===null?h(v||"—"):decimal(v)},{key:"weight_kg",label:"Weight (kg)",numeric:true,render:v=>num(v)===null?"—":decimal(v,3)},{key:"status",label:"Status",render:statusPill},{key:"issues",label:"Review reasons"}];
  panel.innerHTML=projectFrame("01",`${metricCards([["Source records",count(m.source_records)],["Prepared records",count(data.total),"After exact repeats are removed"],["Import candidates",count(m.import_candidates)],["Records held for review",count(m.exception_records)]])}<div class="notice">Candidates meet the <strong>demo CSV schema</strong>. They are not a universally SAP-ready import. Ambiguous records stay in the review queue.</div><form class="toolbar" id="catalogue-form"><div class="field grow"><label for="catalogue-query">Search product rows</label><input type="search" id="catalogue-query" value="${h(state.catalogue.q)}" placeholder="SKU, description, source ID or issue"></div><div class="field"><label for="catalogue-status">Record status</label><select id="catalogue-status"><option value="all"${state.catalogue.status==="all"?" selected":""}>All prepared records</option><option value="CANDIDATE"${state.catalogue.status==="CANDIDATE"?" selected":""}>Import candidates</option><option value="REVIEW"${state.catalogue.status==="REVIEW"?" selected":""}>Human review required</option></select></div><button class="button" type="submit">Apply filters</button><button class="button quiet" type="button" id="clear-catalogue">Clear</button></form><div class="table-meta"><span>${count(data.filtered)} matched of ${count(data.total)} prepared records</span><span>Showing ${count((data.rows||[]).length)} rows; display limit ${count(data.limit||100)}</span></div>${table(data.rows||[],columns,"Prepared catalogue records","Try a different search or clear the status filter.")}`);
  document.querySelector("#catalogue-form").addEventListener("submit",async event=>{event.preventDefault();state.catalogue.q=document.querySelector("#catalogue-query").value.trim();state.catalogue.status=document.querySelector("#catalogue-status").value;await showProject("01");document.querySelector("#catalogue-query")?.focus({preventScroll:true});});
  document.querySelector("#clear-catalogue").addEventListener("click",()=>{state.catalogue={q:"",status:"all"};showProject("01");});
}
function barChart(rows, key, labelKey, chartLabel, currency=false) {
  if(!rows.length)return '<p class="muted small">No chart data for this selection.</p>';
  const w=640,hg=265,left=50,right=25,top=35,bottom=210;
  const maximum=Math.max(...rows.map(row=>num(row[key])||0),1);
  const slot=(w-left-right)/rows.length;const bar=Math.min(90,slot*.62);
  const desc=rows.map(row=>`${row[labelKey]}: ${row[key]}`).join("; ");
  let content=`<title>${h(chartLabel)}</title><desc>${h(desc)}</desc><line x1="${left}" y1="${bottom}" x2="${w-right}" y2="${bottom}" stroke="#b9ccd5"/>`;
  rows.forEach((row,i)=>{const value=num(row[key])||0,x=left+slot*i+(slot-bar)/2,y=bottom-(value/maximum)*(bottom-top);content+=`<rect x="${x}" y="${y}" width="${bar}" height="${bottom-y}" rx="4" fill="#087f8c"/><text x="${x+bar/2}" y="${Math.max(y-10,15)}" text-anchor="middle" fill="#152b3c" font-size="14" font-weight="700">${h(currency?`$${count(value)}`:count(value))}</text><text x="${x+bar/2}" y="235" text-anchor="middle" fill="#5d6e7b" font-size="13">${h(labelKey==="week"?`Week ${row[labelKey]}`:row[labelKey])}</text>`;});
  return `<svg class="chart" viewBox="0 0 ${w} ${hg}" role="img" aria-label="${h(chartLabel)}">${content}</svg>`;
}
function lineChart(rows, series, labelKey, chartLabel) {
  if(!rows.length)return '<p class="muted small">No chart data for this comparison.</p>';
  const w=640,hg=260,left=48,right=24,top=30,bottom=200;
  const values=rows.flatMap(row=>series.map(s=>num(row[s.key]))).filter(v=>v!==null);
  if(!values.length)return '<p class="muted small">The selected series has no numeric values.</p>';
  const minimum=Math.max(0,Math.min(...values)-20),maximum=Math.max(...values)+20;
  const xx=i=>left+(rows.length===1?(w-left-right)/2:i*(w-left-right)/(rows.length-1));
  const yy=v=>bottom-(v-minimum)/(maximum-minimum||1)*(bottom-top);
  let content=`<title>${h(chartLabel)}</title><desc>Exact numeric values are available in the adjacent data table.</desc>`;
  for(let i=0;i<3;i++){let v=minimum+(maximum-minimum)*i/2,y=yy(v);content+=`<line x1="${left}" x2="${w-right}" y1="${y}" y2="${y}" stroke="#e1e9ed"/><text x="${left-9}" y="${y+4}" text-anchor="end" fill="#5d6e7b" font-size="11">${h(count(v))}</text>`;}
  series.forEach(s=>{const points=rows.map((row,i)=>num(row[s.key])===null?null:`${xx(i)},${yy(Number(row[s.key]))}`).filter(Boolean);content+=`<polyline points="${points.join(" ")}" fill="none" stroke="${s.color}" stroke-width="3" stroke-linejoin="round"/>`;rows.forEach((row,i)=>{if(num(row[s.key])!==null)content+=`<circle cx="${xx(i)}" cy="${yy(Number(row[s.key]))}" r="3.5" fill="${s.color}"/>`;});});
  [...new Set([0,Math.floor((rows.length-1)/2),rows.length-1])].forEach(i=>{content+=`<text x="${xx(i)}" y="231" text-anchor="middle" fill="#5d6e7b" font-size="12">${h(rows[i][labelKey])}</text>`;});
  return `<svg class="chart" viewBox="0 0 ${w} ${hg}" role="img" aria-label="${h(chartLabel)}">${content}</svg>`;
}
function renderRetail(data) {
  const m=data.metrics||{}, rows=data.weekly||[];
  const stock=m.closing_stock_units===null?"Not available":count(m.closing_stock_units);
  const columns=[{key:"week",label:"Week"},{key:"gross_sales_aud",label:"Gross sales (AUD)",numeric:true,render:v=>decimal(v)},{key:"refunds_aud",label:"Refunds (AUD)",numeric:true,render:v=>decimal(v)},{key:"net_revenue_aud",label:"Net revenue (AUD)",numeric:true,render:v=>decimal(v)},{key:"net_cogs_aud",label:"Net COGS (AUD)",numeric:true,render:v=>decimal(v)},{key:"gross_profit_aud",label:"Gross profit (AUD)",numeric:true,render:v=>decimal(v)},{key:"net_units_sold",label:"Net units",numeric:true,render:count}];
  const category=data.category||[];
  panel.innerHTML=projectFrame("02",`<form class="toolbar" id="retail-form"><div class="field"><label for="retail-week">Historical period</label><select id="retail-week"><option value="all"${state.retail.week==="all"?" selected":""}>All four weeks</option>${[1,2,3,4].map(w=>`<option value="${w}"${state.retail.week===String(w)?" selected":""}>Week ${w}</option>`).join("")}</select></div><button class="button" type="submit">Update view</button><p class="small muted no-margin">Flow amounts are recalculated from included sales and returns.</p></form>${metricCards([["Net revenue (AUD)",aud(m.net_revenue_aud)],["Gross profit (AUD)",aud(m.gross_profit_aud),"Before GST and operating expenses"],["Net units sold",count(m.net_units_sold)],["Closing stock units",stock,m.closing_stock_units===null?"No snapshot for this week":"End of synthetic week 4 only"]])}<div class="notice"><strong>Stock is a snapshot.</strong> Only the end-of-week-4 balance is available. Weeks 1–3 do not have a closing-stock figure. This historical view does not forecast demand or recommend purchases.</div><div class="split"><div class="surface"><h3>Net revenue by week</h3>${barChart(rows,"net_revenue_aud","week","Historical net revenue by week",true)}<p class="chart-footnote">Chart labels are rounded to whole AUD. The table retains cents. Refunds belong to the return week.</p></div><div class="surface"><h3>Selected-period category totals</h3>${table(category,[{key:"category",label:"Category"},{key:"net_revenue_aud",label:"Net revenue (AUD)",numeric:true,render:v=>decimal(v)},{key:"gross_profit_aud",label:"Gross profit (AUD)",numeric:true,render:v=>decimal(v)}],"Selected-period category performance")}<p class="chart-footnote">Gross margin: ${pct(m.gross_margin_fraction)}. All eight synthetic returned units are assumed resalable.</p></div></div>${table(rows,columns,"Weekly financial reconciliation")}<p class="small muted">${count(m.sale_transactions)} sale transactions and ${count(m.returned_units)} returned units in this selection. Source period labels do not represent a supplied real calendar.</p>`);
  document.querySelector("#retail-form").addEventListener("submit",async event=>{event.preventDefault();state.retail.week=document.querySelector("#retail-week").value;await showProject("02");document.querySelector("#retail-week")?.focus({preventScroll:true});});
}

const METHOD_LABELS={last_value_naive:"Last-value naive",seasonal_naive_52:"Seasonal naive (52 weeks)",trend_annual_regression:"Trend + annual regression"};
function renderForecast(data) {
  const m=data.metrics||{};
  const models=Object.keys(m.methods || METHOD_LABELS);
  if(!models.includes(state.forecast.method))state.forecast.method=m.primary_forecast_model || models[0];
  const method=state.forecast.method, comparison=state.forecast.comparison;
  const scores=comparison==="holdout"?(m.final_holdout||{}):(m.validation||{});
  const scoreRows=models.map(model=>({model,label:METHOD_LABELS[model]||model,...(scores[model]||{})}));
  const plotRows=comparison==="holdout"?(data.holdout||[]).map(row=>({date:row.week_start,actual:num(row.actual_tickets),predicted:num(row[method])})):(data.validation||[]).filter(row=>row.model===method).map(row=>({date:row.target_week,actual:num(row.actual_tickets),predicted:num(row.predicted_tickets)})).sort((a,b)=>String(a.date).localeCompare(String(b.date)));
  const future=data.next_four_weeks || [];
  panel.innerHTML=projectFrame("03",`${metricCards([["Generated history",`${count(m.history_weeks)} weeks`],["Final holdout",`${count(m.holdout_weeks)} weeks`,"Too small to establish real-world performance"],["Retained four-week forecast",`${count(m.forecast_total_next_four_weeks)} tickets`,m.primary_forecast_model_label||METHOD_LABELS[m.primary_forecast_model]],["Retained baseline holdout MAE",decimal(m.final_holdout?.[m.primary_forecast_model]?.mae_tickets),"Tickets per week; not a future guarantee"]])}<div class="notice"><strong>A simple baseline is retained.</strong> The regression won chronological validation, but last-value naive had lower error on this four-week holdout. The holdout informed that retention decision; it is not a fresh unbiased test of the final choice.</div><div class="split"><div class="surface"><fieldset class="segmented"><legend>Comparison period</legend><button type="button" data-comparison="holdout" aria-pressed="${comparison==="holdout"}">Final holdout</button><button type="button" data-comparison="validation" aria-pressed="${comparison==="validation"}">Chronological validation</button></fieldset><div class="field spaced-field"><label for="forecast-method">Prediction series to inspect</label><select id="forecast-method">${models.map(model=>`<option value="${h(model)}"${method===model?" selected":""}>${h(METHOD_LABELS[model]||model)}</option>`).join("")}</select></div><div class="legend"><span class="legend-item"><span class="legend-swatch navy"></span>Generated actual count</span><span class="legend-item"><span class="legend-swatch"></span>${h(METHOD_LABELS[method]||method)}</span></div>${lineChart(plotRows,[{key:"actual",color:"#152b3c"},{key:"predicted",color:"#087f8c"}],"date",`${comparison==="holdout"?"Final holdout":"Validation"}: actual tickets and ${METHOD_LABELS[method]||method}`)}<p class="chart-footnote">${comparison==="holdout"?"Four untouched target weeks were scored after freezing the validation choice.":"Five expanding chronological origins, four weeks each: 20 targets per method, 60 comparison rows."} This control changes the inspected captured series, not the model fit.</p></div><div class="surface"><h3>${comparison==="holdout"?"Holdout":"Validation"} method comparison</h3>${table(scoreRows,[{key:"label",label:"Method"},{key:"mae_tickets",label:"MAE (tickets)",numeric:true,render:v=>decimal(v)},{key:"wape",label:"WAPE",numeric:true,render:pct},{key:"model",label:"Role",render:v=>`${v===m.primary_forecast_model?'<span class="pill good">Retained forecast</span>':""}${v===m.selected_model?'<span class="pill">Validation choice</span>':""}`}],"Actual aggregate scores from the included predictions")}<p class="small muted">MAE is mean absolute error. WAPE is total absolute error divided by total actual tickets. Lower is better on this generated evaluation.</p></div></div><div class="section-heading"><h3>Next four weeks: retained forecast</h3><span class="pill">${h(m.primary_forecast_model_label||METHOD_LABELS[m.primary_forecast_model])}</span></div>${table(future,[{key:"week_start",label:"Week starting"},{key:"predicted_tickets",label:"Retained tickets",numeric:true,render:count},{key:"candidate_comparison_tickets",label:"Regression comparison",numeric:true,render:count},{key:"interval",label:"Prediction interval"}],"Captured forecasts after evaluation; future accuracy is unknown")}<details class="limit-note"><summary>Evaluation and method boundaries</summary><p>${h(m.selection_rule||"")}</p><p>${h(m.retention_evaluation_limit||"")}</p><ul>${Object.entries(m.methods||{}).map(([key,text])=>`<li><strong>${h(METHOD_LABELS[key]||key)}:</strong> ${h(text)}</li>`).join("")}</ul><p>No calibrated prediction intervals, staffing decisions, causal claims or live service-desk integration.</p></details>${table(plotRows,[{key:"date",label:"Target week"},{key:"actual",label:"Generated actual tickets",numeric:true,render:count},{key:"predicted",label:"Inspected prediction",numeric:true,render:count}],"Exact data behind the selected comparison chart")}`);
  document.querySelectorAll("[data-comparison]").forEach(button=>button.addEventListener("click",()=>{state.forecast.comparison=button.dataset.comparison;renderForecast(data);}));
  document.querySelector("#forecast-method").addEventListener("change",event=>{state.forecast.method=event.target.value;renderForecast(data);document.querySelector("#forecast-method")?.focus();});
}

function renderInvoices(data) {
  const m=data.metrics||{};
  panel.innerHTML=projectFrame("04",`${metricCards([["Text-based source PDFs",count(m.source_pdf_count)],["Captured line items",count(m.line_item_count)],["Validated invoices",count(m.validated_invoices)],["Invoices requiring review",count(m.review_invoices)]])}<div class="notice"><strong>Capture is not correctness.</strong> Known-ground-truth field matches include deliberately invalid source values. This extractor supports two generated text-PDF layouts; it does not implement scanned-document or handwriting OCR.</div><form class="toolbar" id="invoice-form"><div class="field"><label for="invoice-status">Invoice review status</label><select id="invoice-status"><option value="all"${state.invoices.status==="all"?" selected":""}>All invoices</option><option value="VALIDATED"${state.invoices.status==="VALIDATED"?" selected":""}>Validated</option><option value="REVIEW"${state.invoices.status==="REVIEW"?" selected":""}>Review required</option></select></div><button class="button" type="submit">Apply filter</button></form><div class="table-meta"><span>${count(data.filtered)} matched of ${count(data.total)} invoices</span><span>Open a row to inspect the actual source PDF and exception details.</span></div>${table(data.rows||[],[{key:"invoice_id",label:"Invoice"},{key:"layout",label:"Layout"},{key:"invoice_date",label:"Source date"},{key:"supplier",label:"Source supplier"},{key:"currency",label:"Currency"},{key:"total",label:"Declared total",numeric:true,render:v=>num(v)===null?h(v||"—"):decimal(v)},{key:"review_status",label:"Status",render:(v,row)=>statusPill(v||row.status)},{key:"invoice_id",label:"Inspect",render:v=>`<button type="button" class="small-button" data-invoice="${h(v)}" aria-label="Inspect ${h(v)}">View source</button>`}],"Captured invoice headers")}<div id="invoice-detail" aria-live="polite"></div>`);
  document.querySelector("#invoice-form").addEventListener("submit",async event=>{event.preventDefault();state.invoices.status=document.querySelector("#invoice-status").value;state.invoices.detailId=null;await showProject("04");document.querySelector("#invoice-status")?.focus({preventScroll:true});});
  document.querySelectorAll("[data-invoice]").forEach(button=>button.addEventListener("click",()=>showInvoice(button.dataset.invoice,button)));
}
async function showInvoice(id, button) {
  const target=document.querySelector("#invoice-detail");if(!target)return;
  state.invoices.detailId=id;button.disabled=true;
  target.innerHTML='<div class="message" role="status">Reading the captured invoice detail…</div>';
  try {
    const detail=await request(`/api/invoices/${encodeURIComponent(id)}`);
    if(state.id!=="04" || state.invoices.detailId!==id)return;
    const header=detail.header||{}, lines=detail.lines||[], exceptions=detail.exceptions||[], pdf=safeUrl(detail.pdf_url);
    const relevant=Object.entries(header).filter(([key])=>!["pdf_url","demo","source_file"].includes(key));
    const lineColumns=Object.keys(lines[0]||{}).filter(key=>!["demo","source_file","invoice_id"].includes(key)).map(key=>({key,label:key.replaceAll("_"," "),numeric:/quantity|price|amount|total/.test(key),render:v=>h(v===null||v===""?"—":v)}));
    target.innerHTML=`<section class="invoice-detail" aria-labelledby="invoice-detail-heading"><div class="section-heading"><h3 id="invoice-detail-heading" tabindex="-1">${h(id)}: source and review</h3><button class="button quiet" type="button" id="close-invoice">Close detail</button></div><div class="split"><div><dl class="definition-list">${relevant.map(([key,value])=>`<div><dt>${h(key.replaceAll("_"," "))}</dt><dd>${h(value===null||value===""?"(blank in source)":value)}</dd></div>`).join("")}</dl><div class="section-heading"><h3>Exception queue</h3></div>${exceptions.length?`<ul class="exception-list">${exceptions.map(item=>`<li><strong>${h(item.code||item.field||"Review required")}</strong><br>${h(item.detail||item.message||item.action||JSON.stringify(item))}${item.source_value!==undefined?`<br><span class="muted">Source value: ${h(item.source_value===""?"(blank)":item.source_value)}</span>`:""}</li>`).join("")}</ul>`:'<p class="small muted">No exceptions are recorded for this invoice in the captured output.</p>'}</div><div>${pdf?`<p><a class="button secondary" href="${h(pdf)}" target="_blank" rel="noopener">Open actual fictional source PDF</a></p><iframe class="invoice-pdf" title="Synthetic source PDF for ${h(id)}" src="${h(pdf)}"></iframe>`:'<p class="notice">No approved source PDF link was returned.</p>'}</div></div>${table(lines,lineColumns,"Captured line items; source values retained")}</section>`;
    document.querySelector("#close-invoice").addEventListener("click",()=>{state.invoices.detailId=null;target.innerHTML="";document.querySelector(`[data-invoice="${CSS.escape(id)}"]`)?.focus();});
    document.querySelector("#invoice-detail-heading")?.focus({preventScroll:true});
    target.scrollIntoView({behavior:"smooth",block:"start"});
  } catch(error) {
    if(state.id==="04" && state.invoices.detailId===id){target.innerHTML=errorHtml(error,false)+`<button class="button secondary" id="retry-invoice" type="button">Retry invoice detail</button>`;document.querySelector("#retry-invoice").addEventListener("click",()=>showInvoice(id,button));}
  } finally {button.disabled=false;}
}

function routingResult() {
  return state.routing.result || {new_outcomes:0,already_processed:0,total_processed:0,tasks:[],exceptions:[],events:[],interrupted:false,can_resume:false};
}
function routingMessage() {
  const r=state.routing;
  if(r.error)return errorHtml(r.error,false)+(r.uncertain?'<div class="notice"><strong>The request outcome is unknown.</strong> Do not repeat the 17-commit interruption. Use “Recover by safe rerun” to complete the same fixture through its stable IDs, or reset this disposable memory session.</div>':"");
  return r.message?`<div class="message" role="status">${h(r.message)}</div>`:"";
}
function renderRouting() {
  const r=state.routing, result=routingResult(), total=num(result.total_processed)||0;
  const hasSession=Boolean(r.sessionId), locked=total>0 || r.uncertain, partial=Boolean(result.can_resume), complete=total>0&&!partial;
  const scenarioLabels={standard:"Standard: 50 structured requests",boundaries:"Threshold boundary fixture",duplicate:"Duplicate-ID validation example",malformed:"Malformed-amount validation example"};
  const runLabels={standard:"Run 50 requests",boundaries:"Run boundary fixture",duplicate:"Test duplicate fixture",malformed:"Test malformed fixture"};
  const disable=condition=>condition?' disabled':"";
  const rows=Array.isArray(result[r.kind])?result[r.kind]:[];
  const query=r.q.trim().toLowerCase();
  const filtered=rows.filter(row=>!query||Object.values(row).some(value=>String(value??"").toLowerCase().includes(query)));
  let columns;
  if(r.kind==="tasks")columns=[{key:"task_id",label:"MOCK task"},{key:"request_id",label:"Source ID"},{key:"department",label:"Department"},{key:"amount_usd",label:"Request value (USD)",numeric:true,render:v=>decimal(v)},{key:"band_id",label:"Band"},{key:"owner_mock",label:"MOCK owner"},{key:"status",label:"Status"}];
  if(r.kind==="exceptions")columns=[{key:"exception_id",label:"Exception"},{key:"request_id",label:"Source ID"},{key:"department",label:"Department"},{key:"amount_usd",label:"Request value (USD)",numeric:true,render:v=>decimal(v)},{key:"reason",label:"Reason",render:statusPill},{key:"status",label:"Status"}];
  if(r.kind==="events")columns=[{key:"sequence",label:"Sequence",numeric:true,render:count},{key:"event_type",label:"Event"},{key:"request_id",label:"Source ID"},{key:"output_id",label:"MOCK output"},{key:"simulated_at",label:"Simulated source time"}];
  panel.innerHTML=projectFrame("05",`<div class="notice"><strong>This sandbox executes the routing code.</strong> It creates MOCK review tasks and exceptions in this local process only. It never approves a request, sends a message or makes a purchase. Reset clears only your disposable memory session.</div><div class="routing-layout"><div class="surface"><h3>Run an isolated workflow</h3><div class="field"><label for="routing-scenario">Included synthetic fixture</label><select id="routing-scenario"${disable(r.busy||locked)}>${Object.entries(scenarioLabels).map(([key,label])=>`<option value="${key}"${r.scenario===key?" selected":""}>${h(label)}</option>`).join("")}</select></div><div class="sandbox-controls"><button class="button${hasSession?" secondary":""}" type="button" id="create-session"${disable(r.busy||hasSession)}>Create sandbox</button><button class="button" type="button" id="run-routing"${disable(r.busy||!hasSession||partial||complete||r.uncertain)}>${h(runLabels[r.scenario])}</button><button class="button secondary" type="button" id="interrupt-routing"${disable(r.busy||!hasSession||total>0||r.scenario!=="standard"||r.uncertain)}>Interrupt after 17</button><button class="button" type="button" id="resume-routing"${disable(r.busy||!hasSession||(!partial&&!r.uncertain))}>${r.uncertain?"Recover by safe rerun":"Resume pending"}</button><button class="button secondary" type="button" id="rerun-routing"${disable(r.busy||!hasSession||!complete||r.uncertain)}>Rerun unchanged</button><button class="button danger" type="button" id="reset-routing"${disable(r.busy||!hasSession)}>Reset sandbox</button></div><p class="sandbox-info">${locked?"The fixture is locked after commits. Reset this session before testing another input.":"Choose standard or boundary requests, or select an invalid fixture to see actual server validation."} ${r.busy?"A local request is running; controls restore when it settles.":""}<span class="session-id">${hasSession?`Session: ${h(r.sessionId)}`:"No session created yet."}</span></p></div><aside class="surface"><h3>Fictional rules, real control flow</h3><ul class="rule-list"><li><span>Up to US$500</span><strong>Team lead</strong></li><li><span>Over US$500 to US$2,000</span><strong>Manager</strong></li><li><span>Over US$2,000</span><strong>Director</strong></li><li><span>Missing configured owner</span><strong>Exception queue</strong></li></ul><p class="small muted policy-note">Stable request IDs and atomic in-memory commits prevent duplicate outcomes. Changed inputs are rejected for a committed session. This is single-process demo state, not production infrastructure.</p></aside></div><div id="routing-message" aria-live="polite">${routingMessage()}</div>${metricCards([["Committed outcomes",count(result.total_processed),"Tasks plus exceptions"],["MOCK review tasks",count((result.tasks||[]).length)],["Owner exceptions",count((result.exceptions||[]).length)],["New in the last run",count(result.new_outcomes),`${count(result.already_processed)} already processed`]])}<p class="result-note">${result.interrupted?"Intentional interruption recorded. The committed outcomes remain available; Resume processes only the remaining requests.":complete?"The latest result is from the actual local session. Rerun unchanged should create zero new outcomes.":"Run a fixture to populate this session’s actual task queue and event log."}</p><div class="toolbar"><div class="field"><label for="routing-kind">Inspect output</label><select id="routing-kind"><option value="tasks"${r.kind==="tasks"?" selected":""}>MOCK tasks</option><option value="exceptions"${r.kind==="exceptions"?" selected":""}>Exceptions</option><option value="events"${r.kind==="events"?" selected":""}>Event log</option></select></div><div class="field grow"><label for="routing-query">Filter current queue</label><input id="routing-query" type="search" value="${h(r.q)}" placeholder="Request ID, owner, band or event"></div><button class="button quiet" type="button" id="filter-routing">Apply filter</button><button class="button quiet" type="button" id="clear-routing-filter">Clear filter</button></div><div class="table-meta"><span>${count(filtered.length)} matched of ${count(rows.length)} ${h(r.kind)}</span><span>All amounts are fictional request values, not spending.</span></div>${table(filtered.slice(0,100),columns,`Actual session ${r.kind}`,hasSession?"This queue is empty or no rows match the current filter.":"Create a sandbox and run a fixture first.")}<div class="file-links" aria-label="Download current session CSV files">${["tasks","exceptions","events"].map(kind=>hasSession?`<a class="button secondary" href="/api/routing/export?session_id=${encodeURIComponent(r.sessionId)}&kind=${kind}" download>Export ${kind} CSV</a>`:`<span class="button quiet" aria-disabled="true">Export ${kind} CSV</span>`).join("")}</div><p class="small muted export-note">Exports come from the actual memory session, with spreadsheet-formula-leading text neutralized by the API. Restarting the server removes these sessions.</p>`);
  panel.setAttribute("aria-busy",String(r.busy));
  document.querySelector("#routing-scenario").addEventListener("change",event=>{r.scenario=event.target.value;r.error=null;r.message=null;renderRouting();});
  document.querySelector("#create-session").addEventListener("click",()=>routingAction("create"));
  document.querySelector("#run-routing").addEventListener("click",()=>routingAction("run"));
  document.querySelector("#interrupt-routing").addEventListener("click",()=>routingAction("interrupt"));
  document.querySelector("#resume-routing").addEventListener("click",()=>routingAction("resume"));
  document.querySelector("#rerun-routing").addEventListener("click",()=>routingAction("rerun"));
  document.querySelector("#reset-routing").addEventListener("click",()=>routingAction("reset"));
  document.querySelector("#routing-kind").addEventListener("change",event=>{r.kind=event.target.value;renderRouting();document.querySelector("#routing-kind")?.focus();});
  const apply=()=>{r.q=document.querySelector("#routing-query").value;renderRouting();document.querySelector("#routing-query")?.focus();};
  document.querySelector("#filter-routing").addEventListener("click",apply);
  document.querySelector("#routing-query").addEventListener("keydown",event=>{if(event.key==="Enter"){event.preventDefault();apply();}});
  document.querySelector("#clear-routing-filter").addEventListener("click",()=>{r.q="";renderRouting();});
}
async function routingAction(action) {
  const r=state.routing;if(r.busy)return;
  r.busy=true;r.error=null;r.message=null;
  if(state.id==="05")renderRouting();
  try {
    if(action==="create") {
      const response=await request("/api/routing/session",{method:"POST",body:{}});
      r.sessionId=response.session_id;r.result=null;r.uncertain=false;
      r.message="Disposable sandbox created. Choose a fixture and run it; no requests have been processed yet.";
    } else if(action==="reset") {
      const response=await request("/api/routing/reset",{method:"POST",body:{session_id:r.sessionId}});
      r.sessionId=response.session_id;r.result=null;r.uncertain=false;r.q="";r.kind="tasks";r.scenario="standard";
      r.message="This disposable session has been reset. Included source files and captured portfolio outputs were not changed.";
    } else {
      const result=await request("/api/routing/run",{method:"POST",body:{session_id:r.sessionId,scenario:r.scenario,stop_after:action==="interrupt"?17:null}});
      r.result=result;r.sessionId=result.session_id||r.sessionId;r.uncertain=false;
      r.message=result.interrupted?`Intentional interruption: ${count(result.total_processed)} outcomes committed. Resume continues from this state.`:`Run complete: ${count(result.new_outcomes)} new outcomes; ${count(result.already_processed)} already processed; ${count(result.total_processed)} total committed.`;
    }
  } catch(error) {
    r.error=error;r.uncertain=Boolean(error.uncertain && r.sessionId);
    if(error.status===422)r.message=null;
    if(error.status===404){r.sessionId=null;r.result=null;r.uncertain=false;r.error=new ApiError("This disposable session is no longer available. Create a new sandbox; captured source files are unchanged.",404,error.details);}
  } finally {
    r.busy=false;
    if(state.id==="05"){
      renderRouting();
      const focusId=r.error?(r.sessionId?"routing-scenario":"create-session"):action==="interrupt"?"resume-routing":action==="create"||action==="reset"?"run-routing":"rerun-routing";
      const focusTarget=document.querySelector(`#${focusId}`);
      if(focusTarget && !focusTarget.disabled)focusTarget.focus({preventScroll:true});
    }
  }
}

async function openCode(id, button) {
  button.disabled=true;setGlobal("");
  try {
    const result=await request(`/api/code/${encodeURIComponent(id)}`);
    document.querySelector("#code-filename").textContent=result.filename || "Included source";
    document.querySelector("#code-source").textContent=result.source || "No source text returned.";
    codeDialog.showModal();document.querySelector("#close-code").focus();
  } catch(error) {setGlobal(error.message,true);}
  finally {button.disabled=false;}
}
document.querySelector("#close-code").addEventListener("click",()=>codeDialog.close());
document.addEventListener("click",event=>{const button=event.target.closest("[data-code]");if(button)openCode(button.dataset.code,button);});
document.querySelectorAll("[data-project]").forEach(button=>button.addEventListener("click",()=>showProject(button.dataset.project,true)));
window.addEventListener("hashchange",()=>{const id=Object.keys(PROJECTS).find(key=>PROJECTS[key].slug===location.hash.slice(1))||"01";if(id!==state.id)showProject(id,true);});

(async function initialize(){
  try {await loadSummary();} catch(error) {setGlobal(`${error.message} The individual demonstration requests can still be retried.`,true);}
  const id=Object.keys(PROJECTS).find(key=>PROJECTS[key].slug===location.hash.slice(1))||"01";
  await showProject(id);
})();
