'use strict';
const $ = id => document.getElementById(id);
let report = null, state = null, exportUrl = null, initialized = false, busy = false;
function rows(id, values){const body=$(id);body.replaceChildren();for(const valuesRow of values){const tr=document.createElement('tr');for(const value of valuesRow){const td=document.createElement('td');td.textContent=value;tr.append(td);}body.append(tr);}}
function controls(){const running=Boolean(state?.running);$('running').textContent=running?'ACTIF':'ARRÊTÉ';$('configure').disabled=busy||running;$('start').disabled=busy||running||!state?.directory;$('stop').disabled=busy||!running;for(const id of ['directory','baseline','period','create'])$(id).disabled=busy||running;}
async function control(action,payload){busy=true;controls();try{const res=await fetch('/api/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Sentinel-Control':'1'},body:JSON.stringify(payload)});const data=await res.json();if(!res.ok)throw Error(data.error||'HTTP '+res.status);update(data);$('control-message').textContent='Opération réussie.';}catch(e){$('control-message').textContent=e.message;}finally{busy=false;controls();}}
$('config').addEventListener('submit',e=>{e.preventDefault();if($('create').checked&&!confirm('Créer une référence à partir de cet état supposé sain ?'))return;control('configure',{directory:$('directory').value,baseline:$('baseline').value,interval:Number($('period').value),create:$('create').checked});});
$('start').addEventListener('click',()=>control('start',{}));$('stop').addEventListener('click',()=>control('stop',{}));
function connection(ok, label) { $('connection').className = 'dot ' + (ok ? 'online' : 'offline'); $('connection-label').textContent = label; }
function drawEvents() {
  const body = $('events'); body.replaceChildren();
  const filter = $('filter').value, search = $('search').value.toLowerCase();
  const events = (report?.events || []).filter(e => (filter === 'ALL' || e.status === filter) && e.path.toLowerCase().includes(search));
  for (const e of events) {
    const row = document.createElement('tr'), a = document.createElement('td'), b = document.createElement('td'), badge = document.createElement('span');
    badge.className = 'pill ' + e.status; badge.textContent = e.status; a.append(badge); b.textContent = e.path; row.append(a,b); body.append(row);
  }
  $('empty').hidden = events.length > 0;
  $('empty').textContent = !report ? 'En attente du premier scan.' : report.events.length ? 'Aucun résultat pour ce filtre.' : 'Aucun écart à la référence.';
}
function chart(history) {
  const svg = $('chart'); svg.replaceChildren();
  const ns = 'http://www.w3.org/2000/svg';
  function el(name, attrs, text) { const n = document.createElementNS(ns,name); Object.entries(attrs).forEach(([k,v])=>n.setAttribute(k,v)); if(text!==undefined)n.textContent=text; svg.append(n); return n; }
  const max = Math.max(3, Math.ceil(Math.max(0,...history.map(p=>p.anomalies))/3)*3);
  for(let i=0;i<4;i++){const y=12+i*37;el('line',{x1:35,y1:y,x2:748,y2:y,stroke:'#25363c'});el('text',{x:28,y:y+4,'text-anchor':'end',fill:'#91a7aa','font-size':10},Math.round(max*(3-i)/3));}
  const pts=history.map((p,i)=>[35+(history.length===1?0:i/(history.length-1)*713),123-p.anomalies/max*111]);
  if(pts.length>1)el('polyline',{points:pts.map(p=>p.join(',')).join(' '),fill:'none',stroke:'#57e7a5','stroke-width':2.5,'stroke-linejoin':'round'});
  if(pts.length){const p=pts.at(-1);el('circle',{cx:p[0],cy:p[1],r:4,fill:'#57e7a5'});}
  $('chart-caption').textContent=history.length ? `${history.length} analyses · ${history.at(-1).anomalies} anomalies au dernier scan (écarts cumulés à la référence, pas de nouveaux événements uniques)` : 'Aucune donnée.';
}
function update(data) {
  state=data; report=data.report;
  if(!initialized){$('directory').value=data.directory;$('baseline').value=data.baseline;$('period').value=data.interval;initialized=true;}
  controls();rows('incident-rows',data.incidents.map(i=>[i.timestamp,i.action,i.status,i.path]));$('incident-empty').hidden=Boolean(data.incidents.length);rows('history-rows',[...data.history].reverse().map(i=>[i.timestamp,i.unchanged,i.anomalies,(i.scan_seconds*1000).toFixed(2)]));
  connection(!data.error, data.error?'ERREUR MOTEUR':data.running?'MOTEUR CONNECTÉ':'MONITORING ARRÊTÉ');
  $('interval').textContent=`Scan automatique : ${data.interval} s après chaque analyse`;
  const hero=document.querySelector('.hero');
  hero.className='hero '+(data.error||!report||!data.running?'pending':report.summary.anomalies?'alert':'');
  $('status').textContent=data.error?'ANALYSE EN ERREUR':!data.running?'MONITORING ARRÊTÉ':!report?'Initialisation…':report.summary.anomalies?'INTÉGRITÉ ALTÉRÉE':'INTÉGRITÉ VÉRIFIÉE';
  $('status-detail').textContent=data.error?data.error+(report?' — dernier rapport valide affiché.':''):!data.running?'Aucun scan automatique en cours ; dernier rapport éventuellement conservé.':!report?'En attente du premier scan.':`${report.summary.anomalies} écart(s) détecté(s) par rapport à la référence SHA-256.`;
  if(report){for(const k of ['unchanged','modified','new','deleted'])$(k).textContent=report.summary[k];$('count').textContent=report.summary.anomalies;$('timestamp').textContent=report.timestamp;$('duration').textContent=(report.scan_seconds*1000).toFixed(2)+' ms';}
  else {for(const k of ['unchanged','modified','new','deleted','count','timestamp','duration'])$(k).textContent='—';}
  drawEvents();chart(data.history);
}
async function refresh(){try{if(busy)return;const res=await fetch('/api/status',{cache:'no-store'});if(!res.ok)throw Error('HTTP '+res.status);const data=await res.json();if(!busy)update(data);}catch(e){connection(false,'HORS LIGNE');document.querySelector('.hero').className='hero pending';$('status').textContent='CONNEXION PERDUE';$('status-detail').textContent='Serveur inaccessible — les données précédentes ne sont plus actualisées.';}finally{setTimeout(refresh,1000);}}
$('filter').addEventListener('change',drawEvents);$('search').addEventListener('input',drawEvents);
$('export').addEventListener('click',e=>{if(!report){e.preventDefault();return;}if(exportUrl)URL.revokeObjectURL(exportUrl);exportUrl=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}));$('export').href=exportUrl;});
refresh();
