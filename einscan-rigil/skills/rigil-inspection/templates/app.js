'use strict';
const $=id=>document.getElementById(id),all=(s,c=document)=>[...c.querySelectorAll(s)],pad=n=>String(n).padStart(2,'0');
const paths={go:'M6 18 18 6M7 6h11v11',download:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',down:'m6 9 6 6 6-6',back:'m15 5-7 7 7 7',forward:'m9 5 7 7-7 7',sheet:'M6 3h8l5 5v13H5V3h1m8 0v6h5M9 13h6m-6 4h6',plus:'M5 12h14M12 5v14',minus:'M5 12h14',expand:'M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5',collapse:'M4 9h5V4m11 5h-5V4M4 15h5v5m11-5h-5v5',search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6',x:'m6 6 12 12M6 18 18 6'};
function icon(k){return '<svg width="17" height="17" viewBox="0 0 24 24" aria-hidden="true"><path d="'+paths[k]+'" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linejoin="round" stroke-linecap="round"/></svg>'}
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const statusOf=r=>r.formatted?.state||(r.measured==null?'Missing':r.lower_limit==null||r.upper_limit==null?'Reference':
 (r.measured<r.lower_limit||r.measured>r.upper_limit)?'Outside':'Within');
const flagged=r=>!!r.callout||statusOf(r)==='Outside';
const stateName={Within:'Within',Outside:'Outside',Missing:'No reading',Reference:'No limits',All:'All'};
const result=r=>{
 const state=statusOf(r);
 if(state!=='Outside')return stateName[state];
 const below=r.measured<r.lower_limit;
 if(r.formatted)return (below?'↓ ':'↑ ')+esc(r.formatted.comparison.split(' ')[0]);
 const amount=below?r.lower_limit-r.measured:r.measured-r.upper_limit;
 const digits=r.unit==='deg'?3:4;
 return (below?'↓ ':'↑ ')+(Number(amount.toFixed(digits))?amount.toFixed(digits):'&lt;'+(10**-digits).toFixed(digits));
};
const tone=r=>statusOf(r)==='Missing'?'Reference':statusOf(r);
const value=(n,unit,signed=false)=>{
 if(n==null)return '—';
 const digits=unit==='deg'?3:Math.abs(n*10000-Math.round(n*10000))>1e-8&&Math.abs(n*100000-Math.round(n*100000))<1e-8?5:4;
 const label=Math.abs(n).toFixed(digits);
 return (Number(label)===0?'':n<0?'−':signed?'+':'')+label+(unit==='deg'?'°':'');
};
const limits=r=>r.lower_limit==null||r.upper_limit==null?'—':value(r.lower_limit,r.unit)+' – '+value(r.upper_limit,r.unit);
const feature=r=>r.formatted?.label||r.feature;
let pageIndex={},pages=[],pageNo=-1,scanData=null,drawingLinks={},list=[],record=null,current=0,active='',mode='both',filter='All',query='',scale=1,request=0,sheets={},loaded=new Map();
const baseTag=r=>r.drawing_tag||r.tag.split('.')[0];
const selectedRow=()=>record?.measurements.find(r=>r.tag===active);
const selectedEnd=()=>pages[pageNo]?.paired?.find(view=>view.tags.includes(active));
const pageRows=()=>pages[pageNo]?.tags.map(t=>record.measurements.find(r=>r.tag===t)).filter(Boolean)||[];
const inScope=()=>record.measurements;
function setPage(index){
 const page=pages[index];
 if(!page)return;
 pageNo=index;
 $('pagePick').value=String(index);
 $('pagePick').title=page.title;
 $('previousPage').disabled=!index;$('nextPage').disabled=index===pages.length-1;
 $('sheet').value=page.sheet;
 const pair=page.paired?.length===2?page.paired:null;
 $('scanPairView').hidden=!pair;
 $('views').classList.toggle('paired-view',!!pair);
 document.querySelector('.workspace').classList.toggle('paired-page',!!pair);
 for(const [i,view] of (pair||[page]).entries()){
  const name=$(i?'scanPairName':'scanName'),stage=$(i?'scanPairStage':'scanStage');
  name.textContent=pair?'Scan · '+view.title:page.scan_title?'Scan · '+page.scan_title:'Scan';
  const ownPage=pair?{...page,...view}:page;
  stage.innerHTML=makeScan(record,scanData,ownPage,pageRows().filter(r=>ownPage.tags.includes(r.tag)));
 }
 if(!pair)$('scanPairStage').replaceChildren();
 for(const pane of all('#scanView,#scanPairView'))pane.classList.remove('selected-end');
 const [a,b,c,d]=page.box,aspect=(c-a)/(d-b);
 $('views').classList.toggle('wide-view',!pair&&aspect>2.15);
 if(mode!=='iso')zoom(1);
}
function goPage(index){
 if(!pages[index])return;
 if(mode==='iso')showMode('both');
 filter='All';query=$('query').value='';
 setPage(index);
 const rows=pageRows(),r=rows.find(v=>v.measured!=null&&linearAxis(v)>=0)||rows.find(v=>v.measured!=null)||rows[0];
 $('tablebox').scrollTop=0;
 if(r)selectTag(r.tag,'page');
 else{active='';showSheet();table();$('selection').replaceChildren()}
}
function showSheet(){
 const page=pages[pageNo],name=page.sheet;
 if(!sheets[name]){
  $('drawingName').textContent='Drawing';
  $('drawingStage').innerHTML='<div class="unavailable">Drawing unavailable</div>';return;
 }
 const title=name==='assembly'?record.part_number:name.split('_')[0];
 $('drawingName').textContent=name==='assembly'?'Drawing':'Drawing · '+title;
 const key=name==='assembly'?record.part_number+'_'+record.revision:name;
 const links=drawingLinks[key]||{},row=selectedRow();
 if(row&&links[active]?.text){
  let display=String(row.display_text||row.nominal||'').replace(/%%c/gi,'Ø').replace(/\s+/g,' ').trim();
  if(row.kind==='bend'||row.source_kind==='bend')
   display=row.unit==='deg'?display.replace(/\s+R\s*.*$/i,''):display.replace(/^.*?°\s*/,'');
  const note=document.createElement('span');
  note.className='active-dimension';note.textContent=row.tag+' · '+display;
  $('drawingName').append(note);
 }
 if(!loaded.has(pageNo)){
  const subset=Object.fromEntries(page.tags.filter(t=>links[t]).map(t=>[t,links[t]]));
  loaded.set(pageNo,makeSheet(sheets[name],pageRows(),active,subset,page));
 }
 const svg=loaded.get(pageNo);
 if($('drawingStage').firstElementChild!==svg)$('drawingStage').replaceChildren(svg);
 markSheet(svg,active);
}
function filters(){
 const rows=inScope();
 $('filters').innerHTML=['All','Within','Outside','Reference','Missing'].map(k=>{
  const n=k==='All'?rows.length:rows.filter(r=>statusOf(r)===k).length;
  if(!n&&k==='Reference')return '';
  return '<button data-filter="'+k+'" class="'+(k==='Missing'?'Reference':k)+'" aria-pressed="'+(k===filter)+'">'+(k==='All'?'':'<i class="dot"></i>')+stateName[k]+' <sup>'+n+'</sup></button>'
 }).join('');
}
function matches(r){
 return (filter==='All'||statusOf(r)===filter)&&(!query||[r.tag,r.feature,feature(r),r.source_part,r.display_text,r.reason].join(' ').toLowerCase().includes(query))
}
function table(){
 filters();
 const scope=inScope(),rows=scope.filter(matches);
 $('num').textContent=scope.length;
 $('toEvidence').hidden=!rows.length;
 $('toEvidence').textContent=active?'View '+active+' ↓':'Evidence ↓';
 $('rows').innerHTML=rows.map(r=>{
  const on=active===r.tag,field=r.source_part?'<small class="partRef">'+esc(r.source_part.split('_')[0])+' '+icon('go')+'</small>':'';
  return '<tr class="'+tone(r)+(flagged(r)?' flagged':'')+(on?' active selected':'')+'" data-row data-tag="'+esc(r.tag)+'" aria-selected="'+on+'" tabindex="0" title="'+esc([r.feature,r.callout,r.reason,r.limit_sensitive?'Check with gauge':''].filter(Boolean).join(' · '))+'">'+
   '<td><span class="entry">'+esc(r.tag)+'</span></td><td>'+esc(feature(r))+field+'</td><td>'+value(r.nominal,r.unit)+'</td><td>'+(r.formatted?esc(r.formatted.measured)+(r.unit==='deg'&&r.measured!=null?'°':''):value(r.measured,r.unit))+'</td><td>'+(r.formatted?esc(r.formatted.deviation):value(r.deviation??(r.measured!=null&&r.nominal!=null?r.measured-r.nominal:null),r.unit,true))+'</td><td>'+result(r)+'</td></tr>'
 }).join('');
 $('empty').hidden=!!rows.length;
 $('statusLine').textContent=(query||filter!=='All'?rows.length+' of '+scope.length+' shown':scope.filter(r=>r.measured!=null).length+' of '+scope.length+' measured');
 $('starNote').textContent=record.review_state?'Review · '+record.review_state:'';
 const found=new Set(rows.map(r=>r.tag));
 all('.scan-tag').forEach(el=>el.classList.toggle('faded',!found.has(el.dataset.tag)));
 all('.drawing-tag').forEach(el=>el.classList.toggle('faded',!(el.dataset.members||el.dataset.tag).split(' ').some(k=>found.has(k))));
}
function renderSelection(r){
 const kind=stateName[statusOf(r)];
 const related=pageRows().filter(v=>baseTag(v)===baseTag(r));
 const more=related.length>1?'<span class="siblings">'+related.map(v=>'<button data-select="'+esc(v.tag)+'" aria-pressed="'+(v.tag===r.tag)+'">'+esc(v.tag)+'</button>').join('')+'</span>':'';
 const ref=r.source_part?'<span class="part-number">'+esc(r.source_part.split('_')[0])+'</span>':'';
 const end=pages[pageNo]?.paired?.find(view=>view.tags.includes(r.tag));
 const endName=end&&r.end?'<span class="end-reference">'+esc(end.title)+'</span>':'';
 const line=r.measured==null?r.reason:r.end?r.scope_note?.split(' · ').slice(1).join(' · '):r.scope_note;
 $('selection').innerHTML='<div class="selectionTitle '+tone(r)+'"><span class="chosen">'+esc(r.tag)+'</span><span>'+esc(feature(r))+'</span>'+ref+endName+more+'<span class="push"></span><span class="call">'+kind+'</span></div>'+
   '<div class="bounds"><span>Limits</span> '+limits(r)+(r.unit==='in'&&r.lower_limit!=null&&r.upper_limit!=null?' in':'')+
   (flagged(r)?'<strong class="exception">'+esc(statusOf(r)!=='Outside'?(typeof r.callout==='string'?r.callout:'Callout'):r.measured<r.lower_limit?'Below minimum':'Above maximum')+'</strong>':'')+'</div>'+
   ([r.limit_sensitive?'Check with gauge':'',line].filter(Boolean).map(v=>'<div class="note">'+esc(v)+'</div>').join(''));


}
function selectTag(key,from='scan'){
 if(!record)return;
 const rows=record.measurements;
 let r=rows.find(row=>row.tag===key);
 if(!r){
  const group=pageRows().filter(row=>baseTag(row)===key);
  r=group.find(row=>row.tag===active)||group.find(row=>selectedEnd()?.tags.includes(row.tag))||group.find(row=>row.measured!=null)||group[0];
 }
 if(!r)return;
 active=r.tag;
 $('toEvidence').textContent='View '+active+' ↓';
 const reset=!matches(r);
 if(reset){filter='All';query=$('query').value=''}
 const target=pages.findIndex(p=>p.tags.includes(active)),changed=target!==pageNo;
 if(changed)setPage(target);
 showSheet();
 if(reset||from==='page'||from==='initial'||changed)table();
 all('#rows tr').forEach(tr=>{
  const on=tr.dataset.tag===active;
  tr.classList.toggle('active',on);tr.classList.toggle('selected',on);
  tr.setAttribute('aria-selected',String(on))
 });
 highlightScan(active);
 if(mode==='iso')iso.refresh(from);
 renderSelection(r);
 if(from!=='row'||changed){
  const tr=all('#rows tr.selected')[0];
  if(tr){const box=$('tablebox'),a=tr.getBoundingClientRect(),b=box.getBoundingClientRect();
   if(a.top<b.top+38||a.bottom>b.bottom)box.scrollTop+=a.top-b.top-b.height*.35}
 }
 if(scale>1)requestAnimationFrame(focusTags);
}
function showMode(m){
 if(m!=='iso')iso.stopMeasure();
 $('isoMeasure').hidden=m!=='iso';
 $('pageNav').hidden=m==='iso';
 mode=m;$('views').hidden=m==='iso';$('isoPanel').hidden=m!=='iso';
 document.querySelector('.workspace').dataset.view=mode;
 if(m==='both'&&$('drawingStage').firstElementChild?.matches('svg'))
  markSheet($('drawingStage').firstElementChild,active);
 all('[data-mode]').forEach(el=>el.setAttribute('aria-pressed',String(el.dataset.mode===m)));
 zoom(1);if(m==='iso')iso.open();
}
function focusTags(){
 if(scale===1)return;
 for(const v of all('.viewport')){
  const badge=v.querySelector('.dimension-highlight .dimension-label')||v.querySelector('.scan-tag.active text,.drawing-tag.active .sheet-label');
  if(!badge||!v.clientWidth)continue;
  const b=badge.getBoundingClientRect(),c=v.getBoundingClientRect();
  v.scrollLeft+=(b.x+b.width/2)-(c.x+c.width/2);
  v.scrollTop+=(b.y+b.height/2)-(c.y+c.height/2);
 }
}
function zoom(z,keep){
 scale=Math.min(8,Math.max(1,z));
 $('views').classList.toggle('zoomed',scale>1);
 $('fit').textContent=scale===1?'Fit':Math.round(100*scale)+'%';
 $('minus').disabled=scale===1;$('plus').disabled=scale===8;
 all('.stage').forEach(e=>e.style.width=e.style.height=scale*100+'%');
 if(!keep)requestAnimationFrame(focusTags);
}
function enlarge(){
 const big=document.querySelector('.workspace').classList.toggle('big');
 if(big)document.querySelector('.visual').append($('selection'));
 else document.querySelector('.ledger').insertBefore($('selection'),$('statusLine').parentElement);
 $('enlarge').innerHTML=icon(big?'collapse':'expand');
 $('enlarge').setAttribute('aria-label',$('enlarge').title=big?'Restore measurement table':'Expand figure area');
 requestAnimationFrame(focusTags);
}
const loadJSON=async path=>{const res=await fetch(path);if(!res.ok)throw Error('Unable to open '+path);return res.json()};
async function choose(i){
 if(i<0||i>=list.length)return;
 const id=++request,item=list[i];
 $('loading').hidden=false;$('loading').textContent='Opening inspection…';
 try{
  const data=await loadJSON(item.record);
  const files={assembly:data.drawing_asset,...data.component_drawings};
  const [scan,prepared]=await Promise.all([loadJSON(item.views),Promise.all(Object.entries(files).filter(([,s])=>s?.url).map(async ([key,s])=>{
    const res=await fetch(s.url);if(!res.ok)throw Error('Drawing unavailable');return [key,await res.text()]
  }))]);
  if(request!==id)return;
  for(const row of data.measurements)row.formatted=item.formatted?.[row.tag];
  record=data;current=i;sheets=Object.fromEntries(prepared);loaded=new Map();
  const title=[data.part_number,data.revision?'Rev '+data.revision:'',item.part_name].filter(Boolean).join('   /   ');
  document.title=data.part_number+' · '+data.scan_id+' · Dimensional inspection';
  $('partTitle').textContent=title;
  $('inspector').textContent=data.inspector;
  $('date').textContent=new Date(data.date+'T12:00:00Z').toLocaleDateString('en-US',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});
  $('scan').value=String(i);
  $('index').textContent=pad(i+1)+' / '+pad(list.length);
  $('prev').disabled=i===0;$('next').disabled=i===list.length-1;
  $('scanPdf').href='pdf/'+data.scan_id+'.pdf';$('exportLabel').textContent=data.part_number+' · '+data.scan_id;
  $('sheet').innerHTML=Object.keys(sheets).map(k=>'<option value="'+esc(k)+'">'+(k==='assembly'?'Assembly · '+esc(data.part_number):esc(k.replace('_',' · ')))+'</option>').join('');
  $('componentPick').hidden=prepared.length<=1;
  pages=pageIndex[data.scan_id];scanData=scan;
  if(!pages?.length)throw Error('Missing inspection pages');
  pageNo=-1;active='';filter='All';query=$('query').value='';
  $('pagePick').innerHTML=pages.map((p,j)=>{
   const component=p.sheet==='assembly'?'':p.sheet.split('_')[0]+' · ';
   return '<option value="'+j+'">'+(j+1)+' / '+pages.length+' &nbsp; '+esc(component+p.title)+'</option>';
  }).join('');
  $('drawingStage').replaceChildren();$('tablebox').scrollTop=0;
  const prevMode=mode;
  setPage(0);
  const first=pageRows().find(r=>r.measured!=null&&linearAxis(r)>=0)||pageRows().find(r=>r.measured!=null)||pageRows()[0];
  if(first)selectTag(first.tag,'initial');else{showSheet();table();$('selection').replaceChildren()}
  document.querySelector('[data-mode=iso]').hidden=!item.coverage;
  $('open3d').hidden=!data.point_asset;
  showMode(item.coverage?prevMode:'both');
  history.replaceState(null,'','#'+data.scan_id);
  $('loading').hidden=true;
 }catch(e){if(id===request){$('loading').textContent='Could not open the inspection. '+e.message;console.error(e)}}
}
function exportMenu(on){$('pdfMenu').hidden=!on;$('export').setAttribute('aria-expanded',String(on))}
function connect(){
 all('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon));
 $('toRows').onclick=()=>document.querySelector('.ledger').scrollIntoView({block:'start'});
 $('toEvidence').onclick=()=>document.querySelector('.visual').scrollIntoView({block:'start'});
 $('scan').onchange=e=>choose(+e.target.value);
 $('prev').onclick=()=>choose(current-1);$('next').onclick=()=>choose(current+1);
 function applyFilter(){
  table();
  const rows=inScope().filter(matches);
  if(rows.length&&!rows.some(r=>r.tag===active))selectTag(rows[0].tag,'filter');
  if(!rows.length)$('selection').replaceChildren();
  else if(selectedRow())renderSelection(selectedRow());
 }
 $('query').oninput=e=>{query=e.target.value.toLowerCase().trim();applyFilter()};
 $('reset').onclick=()=>{filter='All';query=$('query').value='';applyFilter()};
 $('filters').onclick=e=>{const b=e.target.closest('[data-filter]');if(b){filter=b.dataset.filter;applyFilter()}};
 $('overview').onclick=()=>{$('summaryDialog').showModal()};
 $('closeSummary').onclick=()=>$('summaryDialog').close();
 $('summaryRows').onclick=async event=>{
  const pick=event.target.closest('[data-scan]');
  if(!pick)return;
  $('summaryDialog').close();
  await choose(+pick.dataset.scan);
  if(record&&current===+pick.dataset.scan){filter=pick.dataset.state||'All';applyFilter()}
 };
 $('sheet').onchange=e=>goPage(pages.findIndex(p=>p.sheet===e.target.value));
 $('pagePick').onchange=e=>goPage(+e.target.value);
 $('previousPage').onclick=()=>goPage(pageNo-1);
 $('nextPage').onclick=()=>goPage(pageNo+1);

 $('export').onclick=()=>exportMenu($('pdfMenu').hidden);
 document.addEventListener('click',e=>{
   if(!e.target.closest('#export'))exportMenu(false);
   const ink=e.target.closest('[data-ink-tags]');
   if(ink){
    const keys=ink.dataset.inkTags.split(' ');
    const end=selectedEnd();
    const row=record.measurements.find(r=>keys.includes(r.tag)&&end?.tags.includes(r.tag))||record.measurements.find(r=>keys.includes(r.tag)&&r.measured!=null);
    selectTag(keys.includes(active)?active:row?.tag||keys[0],'map');return;
   }
   const t=e.target.closest('[data-select],.scan-tag,.drawing-tag,tr[data-row]');
   if(t)selectTag(t.dataset.tag||t.dataset.select,t.matches('tr')?'row':'map');
 });
 document.addEventListener('keydown',e=>{
  if($('summaryDialog').open)return;
  if(e.key==='Escape'){
   if(mode==='iso'&&!$('modal').open&&$('pdfMenu').hidden&&iso.stopMeasure())return;
   exportMenu(false);if(!$('modal').open&&document.querySelector('.workspace.big'))enlarge()}
  if(e.target.matches('input,select,button,a,canvas')||$('modal').open||$('summaryDialog').open)return;
  if(e.key==='Enter'||e.key===' '){const t=e.target.closest('.scan-tag,.drawing-tag,tr[data-row]');if(t){e.preventDefault();selectTag(t.dataset.tag)}}
  if((e.key==='PageDown'||e.key==='PageUp')&&mode==='both'){
   e.preventDefault();goPage(pageNo+(e.key==='PageDown'?1:-1));return;
  }
  if(e.key==='ArrowDown'||e.key==='ArrowUp'){
   const rows=inScope().filter(matches),j=rows.findIndex(v=>v.tag===active)+(e.key==='ArrowDown'?1:-1);
   if(rows[j]){e.preventDefault();selectTag(rows[j].tag)}
  }
 });
 all('[data-mode]').forEach(el=>el.onclick=()=>showMode(el.dataset.mode));
 $('plus').onclick=()=>mode==='iso'?iso.zoomBy(1.3):zoom(scale*1.3);
 $('minus').onclick=()=>mode==='iso'?iso.zoomBy(1/1.3):zoom(scale/1.3);
 $('fit').onclick=()=>mode==='iso'?iso.fit():zoom(1);
 $('enlarge').onclick=enlarge;
 all('.viewport').forEach(v=>{
  let drag=null;
  v.onpointerdown=e=>{
   if(e.pointerType==='touch'||scale===1||e.button!==0||e.target.closest('[data-tag],[data-ink-tags]'))return;
   drag=[v.scrollLeft+e.clientX,v.scrollTop+e.clientY];v.setPointerCapture(e.pointerId);v.classList.add('drag');e.preventDefault()
  };
  v.onpointermove=e=>{if(drag){v.scrollLeft=drag[0]-e.clientX;v.scrollTop=drag[1]-e.clientY}};
  v.onpointerup=v.onlostpointercapture=v.onpointercancel=()=>{drag=null;v.classList.remove('drag')};
  v.addEventListener('wheel',e=>{
   if(e.ctrlKey||e.shiftKey)return;
   e.preventDefault();
   const c=v.getBoundingClientRect(),x=e.clientX-c.left,y=e.clientY-c.top,z=scale;
   zoom(scale*(e.deltaY>0?.84:1.19),true);
   v.scrollLeft=(v.scrollLeft+x)*scale/z-x;v.scrollTop=(v.scrollTop+y)*scale/z-y;
  },{passive:false});
 });
 installOrbit();iso.bind();
}
function overview(manifest){
 const keys=['Within','Outside','Missing','Reference'];
 const counts=keys.map(key=>list.reduce((sum,r)=>sum+(r.counts?.[key]||0),0));
 if(!counts[3])keys.pop();
 const total=counts.reduce((a,b)=>a+b,0);
 $('totalBar').innerHTML=keys.map((key,i)=>'<span class="'+key+'" style="flex:'+counts[i]+'"></span>').join('');
 $('totals').innerHTML=keys.map((key,i)=>'<div class="'+key+'"><b>'+counts[i]+'</b> '+stateName[key]+'</div>').join('');
 $('summaryHead').innerHTML='<tr><th>Scan</th><th>Part / Rev</th>'+keys.map(key=>'<th>'+stateName[key]+'</th>').join('')+'</tr>';
 $('summaryRows').innerHTML=list.map((item,i)=>'<tr><td><button data-scan="'+i+'">'+esc(item.scan_id)+'</button></td><td>'+
  esc([item.part_number,item.revision].filter(Boolean).join(' / '))+'</td>'+keys.map(key=>{
   const n=item.counts?.[key]||0;
   return '<td class="'+key+'">'+(n?'<button data-scan="'+i+'" data-state="'+key+'" aria-label="'+esc(item.scan_id+' '+stateName[key])+'">'+n+'</button>':'0')+'</td>'
  }).join('')+'</tr>').join('');
 $('overview').hidden=!total;
 if(manifest.logo){
  $('brandLogo').src=manifest.logo;$('brandLogo').alt=manifest.company||'';$('brandLogo').hidden=false;
 }
}
async function start(){
 connect();
 const manifest=await loadJSON('index.json');
 list=manifest.scans;pageIndex=manifest.pages;drawingLinks=manifest.drawing_links||{};
 overview(manifest);
 $('scan').innerHTML=list.map((r,i)=>'<option value="'+i+'">'+'Scan '+esc(r.scan_id)+'</option>').join('');
 $('exportCount').textContent=list.length+' inspection records';
 await choose(Math.max(0,list.findIndex(s=>s.scan_id===location.hash.slice(1))));
}
start().catch(e=>{$('loading').textContent=e.message;console.error(e)});
