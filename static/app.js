const $ = id => document.getElementById(id);
let categories = [], currentPolicy = null, currentDocs = [], pendingPolicyFiles = [];
const fields = ["category","policy_number","policy_name","insurer","broker","insured_name","insured_entity","branch","description","status","sum_insured","currency","premium","gst","total_premium","payment_date","payment_reference","inception_date","expiry_date","renewal_reminder_days","coverage","exclusions","deductible","sub_limits","warranties","special_clauses","claim_notification","other_conditions"];
const money = (v,c="INR") => { try { return new Intl.NumberFormat("en-IN",{style:"currency",currency:c,maximumFractionDigits:2}).format(Number(v||0)); } catch { return `${c} ${Number(v||0).toLocaleString("en-IN")}`; } };
const esc = s => String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
async function api(url, opts={}) {
  const r = await fetch(url, opts);
  if (!r.ok) { let msg = "Request failed"; try { const j=await r.json(); msg=j.detail||msg; } catch {} throw new Error(msg); }
  const ct=r.headers.get("content-type")||""; return ct.includes("application/json") ? r.json() : r;
}
function toast(msg){const t=$("toast");t.textContent=msg;t.classList.add("show");setTimeout(()=>t.classList.remove("show"),2600)}
function statusPill(p){
  if(p.archived) return '<span class="pill">Archived</span>';
  if(p.expiry_date && p.expiry_date < new Date().toISOString().slice(0,10)) return '<span class="pill red">Expired</span>';
  if(p.status==="Cancelled") return '<span class="pill red">Cancelled</span>';
  if(p.status==="Pending") return '<span class="pill amber">Pending</span>';
  return '<span class="pill green">Active</span>';
}
function fmtDate(s){if(!s)return "—";const d=new Date(s+"T00:00:00");return isNaN(d)?"—":d.toLocaleDateString("en-IN",{day:"2-digit",month:"short",year:"numeric"});}
async function init(){
  categories=await api("/api/categories");
  $("categoryNav").innerHTML=categories.map(c=>`<button class="nav category-nav" data-category="${esc(c)}"><span>▧</span>${esc(c)}</button>`).join("");
  $("category").innerHTML=categories.map(c=>`<option>${esc(c)}</option>`).join("");
  document.querySelectorAll(".nav[data-page]").forEach(b=>b.onclick=()=>showPage(b.dataset.page));
  document.querySelectorAll(".category-nav").forEach(b=>b.onclick=()=>showPolicies(b.dataset.category));
  $("addPolicyBtn").onclick=$("addPolicyBtn2").onclick=()=>openForm();
  $("closeModal").onclick=$("cancelModal").onclick=closeForm;
  $("closeDetail").onclick=closeDetail;
  $("policyForm").onsubmit=savePolicy;
  $("uploadPolicyBtn").onclick=()=>$("newPolicyFileInput").click();
  $("newPolicyFileInput").onchange=queuePolicyFiles;
  $("searchInput").oninput=()=>loadPolicies(window.currentCategory||"");
  $("statusFilter").onchange=()=>loadPolicies(window.currentCategory||"");
  $("viewAllBtn").onclick=()=>showPage("policies");
  $("backupBtn").onclick=downloadBackup;
  $("restoreFile").onchange=restoreBackup;
  $("docUpload").onchange=uploadDoc;
  $("uploadDocBtn").onclick=triggerDocUpload;
  $("archiveBtn").onclick=archiveCurrent;
  $("deletePolicyBtn").onclick=deleteCurrent;
  $("dataDirBtn").onclick=openDataDir;
  $("closeDataDir").onclick=$("cancelDataDir").onclick=closeDataDir;
  $("saveDataDir").onclick=saveDataDir;
  $("editFromDetail").onclick=()=>{closeDetail();openForm(currentPolicy)};
  document.querySelectorAll(".detail-tab").forEach(b=>b.onclick=()=>switchDetailTab(b.dataset.tab));
  await loadDashboard();
}
function showPage(page){
  $("dashboardPage").classList.toggle("hidden",page!=="dashboard");
  $("policiesPage").classList.toggle("hidden",page!=="policies");
  $("pageTitle").textContent=page==="dashboard"?"Dashboard":"Policy Register";
  document.querySelectorAll(".nav").forEach(n=>n.classList.toggle("active",n.dataset.page===page));
  window.currentCategory="";
  if(page==="policies")loadPolicies("");
}
function showPolicies(category){
  showPage("policies");window.currentCategory=category||"";
  $("pageTitle").textContent=category||"All Policies";
  document.querySelectorAll(".nav").forEach(n=>n.classList.toggle("active",n.dataset.category===category));
  loadPolicies(category||"");
}
async function loadDashboard(){
  const d=await api("/api/dashboard");
  $("totalCount").textContent=d.total_policies;$("activeCount").textContent=d.active_policies;
  $("upcomingCount").textContent=d.upcoming_count;$("expiredCount").textContent=d.expired_policies;
  $("premiumTotal").textContent=money(d.total_premium);
  $("renewalsTable").innerHTML=d.upcoming.length?`<table><thead><tr><th>POLICY</th><th>EXPIRY DATE</th><th>REMAINING</th></tr></thead><tbody>${d.upcoming.map(p=>`<tr><td><button class="policy-link" onclick="openDetail(${p.id})">${esc(p.policy_number)}</button><span class="subline">${esc(p.insurer||p.category)}</span></td><td>${fmtDate(p.expiry_date)}</td><td>${p.days_remaining} days</td></tr>`).join("")}</tbody></table>`:'<div class="empty">No upcoming renewals in the configured reminder window.</div>';
  const counts=await api("/api/policies");
  $("categoryCards").innerHTML=categories.map(c=>{const n=counts.filter(p=>p.category===c).length;return `<button class="category-card" onclick="showPolicies('${esc(c).replace(/'/g,"\\'")}')"><b>${esc(c)}</b><span>${n} ${n===1?"policy":"policies"} →</span></button>`}).join("");
}
async function loadPolicies(category=""){
  const q=encodeURIComponent($("searchInput").value||"");
  const status=$("statusFilter").value;
  const data=await api(`/api/policies?q=${q}&category=${encodeURIComponent(category)}&status=${status}&include_archived=${status==="archived"}`);
  $("policyRows").innerHTML=data.length?data.map(p=>`<tr>
    <td><button class="policy-link" onclick="openDetail(${p.id})">${esc(p.policy_number)}</button><span class="subline">${esc(p.policy_name||p.internal_id)}</span></td>
    <td>${esc(p.category)}</td><td>${esc(p.insurer||"—")}</td>
    <td>${money(p.sum_insured,p.currency)}</td>
    <td>${fmtDate(p.inception_date)} – ${fmtDate(p.expiry_date)}</td><td>${statusPill(p)}</td>
    <td><button class="mini-btn" onclick="openDetail(${p.id})">Open</button></td></tr>`).join(""):'<tr><td colspan="7"><div class="empty">No policies found. Add your first policy to get started.</div></td></tr>';
  $("policyCountLabel").textContent=`${data.length} ${data.length===1?"policy":"policies"}${category?" in "+category:""}`;
}
function openForm(p=null){
  $("policyForm").reset();$("policyId").value=p?.id||"";
  $("modalTitle").textContent=p?"Edit policy":"Add policy";
  pendingPolicyFiles=[];
  $("uploadPolicySection").classList.toggle("hidden",!!p);
  $("newPolicyFilesLabel").textContent="Attach a PDF now; it will be saved with this policy.";
  fields.forEach(k=>{const el=$(k);if(el)el.value=p?.[k]??(k==="status"?"Active":k==="renewal_reminder_days"?60:k==="currency"?"INR":"")});
  $("policyModal").classList.remove("hidden");
}
function closeForm(){$("policyModal").classList.add("hidden");pendingPolicyFiles=[]}
function queuePolicyFiles(e){
  const incoming=[...e.target.files];e.target.value="";
  for(const file of incoming){
    if(!pendingPolicyFiles.some(x=>x.name===file.name&&x.size===file.size&&x.lastModified===file.lastModified))pendingPolicyFiles.push(file);
  }
  $("newPolicyFilesLabel").textContent=pendingPolicyFiles.length?`${pendingPolicyFiles.length} PDF${pendingPolicyFiles.length===1?"":"s"} selected: ${pendingPolicyFiles.map(x=>x.name).join(", ")}`:"No PDF selected yet.";
}
async function savePolicy(e){
  e.preventDefault();const payload={};
  fields.forEach(k=>{const el=$(k);payload[k]=el.value;if(["sum_insured","premium","gst","total_premium","renewal_reminder_days"].includes(k))payload[k]=el.value===""?0:Number(el.value)});
  const id=$("policyId").value;
  const files=id?[]:[...pendingPolicyFiles];
  const saveButton=$("savePolicyBtn");saveButton.disabled=true;
  let p;
  try{
    p=await api(id?`/api/policies/${id}`:"/api/policies",{method:id?"PUT":"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
  }catch(err){saveButton.disabled=false;toast(err.message);return}

  let uploadError=null;
  if(files.length){
    $("newPolicyFilesLabel").textContent=`Saving policy and uploading ${files.length} PDF${files.length===1?"":"s"}…`;
    try{for(const file of files)await attachDocument(p.id,file,"Policy document")}
    catch(err){uploadError=err}
  }
  closeForm();saveButton.disabled=false;
  await loadDashboard();await loadPolicies(window.currentCategory||"");
  if(id){toast("Policy updated");if(currentPolicy?.id===p.id)openDetail(p.id)}
  else if(files.length){
    await openDetail(p.id);switchDetailTab("documents");
    toast(uploadError?`Policy saved; PDF upload failed: ${uploadError.message}`:"Policy created with PDF attached");
  }else toast("Policy created");
}
async function openDetail(id){
  currentPolicy=await api(`/api/policies?q=${encodeURIComponent("")}`);
  currentPolicy=currentPolicy.find(p=>p.id===id);
  if(!currentPolicy){const all=await api(`/api/policies?include_archived=true`);currentPolicy=all.find(p=>p.id===id)}
  if(!currentPolicy)return;
  $("detailTitle").textContent=currentPolicy.policy_name||currentPolicy.category;
  $("detailCategory").textContent=currentPolicy.category.toUpperCase();
  $("detailNumber").textContent=currentPolicy.policy_number;
  $("detailSummary").innerHTML=[
    ["Insurer",currentPolicy.insurer||"—"],["Sum insured",money(currentPolicy.sum_insured,currentPolicy.currency)],
    ["Expiry",fmtDate(currentPolicy.expiry_date)]
  ].map(x=>`<div class="summary-item"><span>${x[0]}</span><b>${esc(x[1])}</b></div>`).join("");
  $("detailOverview").innerHTML=`<div class="info-grid">${[
    ["Policy number",currentPolicy.policy_number],["Status",currentPolicy.status],["Insured name",currentPolicy.insured_name],
    ["Insured entity",currentPolicy.insured_entity],["Branch / location",currentPolicy.branch],["Broker",currentPolicy.broker],
    ["Inception date",fmtDate(currentPolicy.inception_date)],["Expiry date",fmtDate(currentPolicy.expiry_date)],
    ["Basic premium",money(currentPolicy.premium,currentPolicy.currency)],["GST",money(currentPolicy.gst,currentPolicy.currency)],
    ["Total premium",money(currentPolicy.total_premium,currentPolicy.currency)],["Payment date",fmtDate(currentPolicy.payment_date)],
    ["Payment reference",currentPolicy.payment_reference],["Renewal reminder",`${currentPolicy.renewal_reminder_days||60} days`],
    ["Description",currentPolicy.description]
  ].map(x=>`<div class="info-item"><span>${x[0]}</span><b>${esc(x[1]||"—")}</b></div>`).join("")}</div>`;
  $("detailTerms").innerHTML=[["Coverage",currentPolicy.coverage],["Exclusions",currentPolicy.exclusions],["Deductible / excess",currentPolicy.deductible],["Sub-limits",currentPolicy.sub_limits],["Warranties",currentPolicy.warranties],["Special clauses",currentPolicy.special_clauses],["Claim notification",currentPolicy.claim_notification],["Other conditions",currentPolicy.other_conditions]].map(x=>`<div class="term-block"><span>${x[0]}</span><p>${esc(x[1]||"Not recorded")}</p></div>`).join("");
  $("archiveBtn").textContent=currentPolicy.archived?"Restore policy":"Archive policy";
  $("detailModal").classList.remove("hidden");switchDetailTab("overview");await loadDocuments();
}
function switchDetailTab(tab){
  document.querySelectorAll(".detail-tab").forEach(b=>b.classList.toggle("active",b.dataset.tab===tab));
  ["overview","terms","documents"].forEach(t=>$("detail"+t[0].toUpperCase()+t.slice(1)).classList.toggle("hidden",t!==tab));
}
function closeDetail(){$("detailModal").classList.add("hidden");$("pdfFrame").src="about:blank";$("pdfEmpty").style.display="flex"}
async function loadDocuments(){
  currentDocs=await api(`/api/policies/${currentPolicy.id}/documents`);
  const rows=currentDocs.length?currentDocs.map(d=>{const canPreview=/\.(pdf|png|jpe?g|gif|webp)$/i.test(d.filename);return `<div class="doc-row"><div><b>${esc(d.filename)}</b><small>${esc(d.document_type)} · ${fmtDate((d.uploaded_at||"").slice(0,10))}</small></div><div class="doc-actions"><button class="mini-btn" onclick="viewDoc(${d.id},'${esc(d.filename).replace(/'/g,"\\'")}')">${canPreview?"View":"Download"}</button><button class="mini-btn" onclick="removeDoc(${d.id})">Delete</button></div></div>`}).join(""):'<div class="empty">No documents uploaded yet. Add the policy PDF or supporting files here.</div>';
  $("detailDocuments").innerHTML=`<div class="document-heading"><div><h3>Policy documents</h3><p>Upload the policy PDF and supporting files.</p></div><button type="button" class="btn primary upload-document-action" id="uploadDocTabBtn">＋ Upload policy PDF</button></div>${rows}`;
  $("uploadDocTabBtn").onclick=triggerDocUpload;
}
function triggerDocUpload(){$("docUpload").click()}
function viewDoc(id,name){
  if(!/\.(pdf|png|jpe?g|gif|webp)$/i.test(name)){window.open(`/api/documents/${id}/view?download=1`,"_blank","noopener");return}
  $("pdfFrame").src=`/api/documents/${id}/view`; $("pdfFilename").textContent=name;$("pdfEmpty").style.display="none";
}
async function uploadDoc(e){
  const files=[...e.target.files];e.target.value="";if(!files.length||!currentPolicy)return;
  try{for(let i=0;i<files.length;i++){const file=files[i];$("uploadStatus").textContent=`Uploading ${i+1} of ${files.length}: ${file.name}`;const type=file.name.toLowerCase().includes("endorsement")?"Endorsement":file.name.toLowerCase().includes("receipt")?"Premium receipt":file.name.toLowerCase().includes("policy")?"Policy document":"Supporting document";await attachDocument(currentPolicy.id,file,type)}toast(files.length===1?"Document uploaded":`${files.length} documents uploaded`);switchDetailTab("documents");await loadDocuments()}catch(err){toast(err.message)}finally{$("uploadStatus").textContent=""}
}
async function attachDocument(policyId,file,documentType){
  const fd=new FormData();fd.append("file",file);fd.append("document_type",documentType);
  return api(`/api/policies/${policyId}/documents`,{method:"POST",body:fd});
}
async function removeDoc(id){if(!confirm("Delete this document from the application and its storage folder?"))return;try{await api(`/api/documents/${id}`,{method:"DELETE"});await loadDocuments();$("pdfFrame").src="about:blank";$("pdfEmpty").style.display="flex";toast("Document deleted")}catch(e){toast(e.message)}}
async function archiveCurrent(){
  const archived=!!currentPolicy.archived;
  if(!confirm(archived?"Restore this policy to the active register?":"Archive this policy? Its documents will be retained."))return;
  try{await api(`/api/policies/${currentPolicy.id}/${archived?"unarchive":"archive"}`,{method:"POST"});closeDetail();toast(archived?"Policy restored":"Policy archived");await loadDashboard();await loadPolicies(window.currentCategory||"")}catch(e){toast(e.message)}
}
async function deleteCurrent(){
  if(!currentPolicy)return;
  const identity=`${currentPolicy.policy_number} (${currentPolicy.category})`;
  if(!confirm(`Permanently delete policy ${identity} and all attached documents? This cannot be undone. Create a backup first if you may need this record later.`))return;
  const code=currentPolicy.internal_id||currentPolicy.policy_number;
  if(prompt(`Type ${code} to confirm permanent deletion:`)!==code){toast("Deletion cancelled: confirmation did not match.");return}
  try{await api(`/api/policies/${currentPolicy.id}`,{method:"DELETE"});closeDetail();toast("Policy and attached documents permanently deleted");await loadDashboard();await loadPolicies(window.currentCategory||"")}catch(e){toast(e.message)}
}
async function openDataDir(){
  try{const d=await api("/api/settings/data-directory");$("dataDirPath").value=d.path;$("dataDirCurrent").textContent=`Current location: ${d.path}`;$("dataDirPath").disabled=!d.configurable;$("saveDataDir").disabled=!d.configurable;$("dataDirModal").classList.remove("hidden")}catch(e){toast(e.message)}
}
function closeDataDir(){$("dataDirModal").classList.add("hidden")}
async function saveDataDir(){
  const path=$("dataDirPath").value.trim();if(!path)return toast("Enter a folder path.");
  if(!confirm(`Copy all current application data to ${path} and use it from now on? Existing files at the current location will be retained.`))return;
  try{const result=await api("/api/settings/data-directory",{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({path})});toast(result.message);closeDataDir();setTimeout(()=>location.reload(),900)}catch(e){toast(e.message)}
}
async function downloadBackup(){
  try{const r=await fetch("/api/backup");if(!r.ok)throw new Error("Backup failed");const b=await r.blob();const a=document.createElement("a");a.href=URL.createObjectURL(b);a.download="Insurance_Portfolio_Backup.zip";a.click();URL.revokeObjectURL(a.href);toast("Backup created")}catch(e){toast(e.message)}
}
async function restoreBackup(e){
  const file=e.target.files[0];e.target.value="";if(!file)return;
  if(!confirm("Restore this backup? Current data will be replaced. A pre-restore safety backup will be created."))return;
  const fd=new FormData();fd.append("file",file);
  try{const r=await api("/api/restore",{method:"POST",body:fd});toast(r.message);setTimeout(()=>location.reload(),1800)}catch(err){toast(err.message)}
}
init().catch(e=>{console.error(e);toast("Could not start application: "+e.message)});
