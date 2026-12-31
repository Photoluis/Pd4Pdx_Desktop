/**
 * Pd4Pdx Desktop - feedback server (Google Apps Script, bound to a Google Sheet).
 * Installed by the author on his own Google account: see SETUP.md.
 *
 * POST (text/plain JSON) {action:"feedback", token, call, name, public, email, id, time, kind, module, rating,
 *                         text, version, os}  ->  {ok:true, points:<total of this user>}
 * GET  ?action=leaderboard                    ->  {ok:true, rows:[{call, points, medals, medal_keys, first, last}]}
 *                                                  (public users only)
 * GET  (no action)                             ->  public page: leaderboard, scroll (PNG / PDF) and medals (PNG)
 *                                                  drawn in the browser with the callsign and the date
 *
 * v0.67.0 (only the stations that gave their consent in the program; never in the public page or in the leaderboard):
 * POST {action:"station", token, call, version, os, cpu, threads, ram_gb, gpu, score, class, rate, rate_pct, cpu_load}
 *      {action:"station_forget", token}        ->  the row of that PC is deleted
 * GET  ?action=stations                       ->  private page: asks for the key (Script property STATIONS_KEY)
 *
 * Sheets (created at the first call): Feedback, Users, Stations.
 */
var KINDS = {rating: 1, comment: 5, idea: 5, bug: 10, review: 10};
var MIN_TEXT = {comment: 20, idea: 20, bug: 40, review: 40};
var MAX_PER_DAY = 30;

function pointsOf(kind, text) {
  if (!(kind in KINDS) || kind === 'rating') return 1;
  if (String(text || '').trim().length < (MIN_TEXT[kind] || 0)) return 1;
  return KINDS[kind];
}

function sheet_(name, header) {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sh = ss.getSheetByName(name);
  if (!sh) {
    sh = ss.insertSheet(name);
    sh.appendRow(header);
    sh.setFrozenRows(1);
  }
  return sh;
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

function clean_(s, n) {
  s = String(s == null ? '' : s).slice(0, n);
  return /^[=+\-@]/.test(s) ? "'" + s : s;          // never a formula in the sheet
}

function doPost(e) {
  var lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    var d = JSON.parse(e.postData.contents);
    if (d.action === 'station' || d.action === 'station_forget') return json_(station_(d));
    if (d.action !== 'feedback') return json_({ok: false, error: 'action'});
    if (!/^[0-9a-f]{32}$/.test(String(d.token))) return json_({ok: false, error: 'token'});
    var call = String(d.call || '').toUpperCase();
    if (!/^[A-Z0-9\/]{3,12}$/.test(call)) return json_({ok: false, error: 'callsign'});
    var fb = sheet_('Feedback', ['received', 'id', 'time', 'token', 'call', 'kind', 'module', 'rating', 'points',
                                 'text', 'version', 'os']);
    var rows = fb.getDataRange().getValues();
    var today = Utilities.formatDate(new Date(), 'UTC', 'yyyy-MM-dd'), perDay = 0, total = 0;
    for (var i = 1; i < rows.length; i++) {
      if (rows[i][3] !== d.token) continue;
      if (rows[i][1] === d.id) return json_({ok: true, points: totalOf_(rows, d.token), duplicate: true});
      if (Utilities.formatDate(new Date(rows[i][0]), 'UTC', 'yyyy-MM-dd') === today) perDay++;
    }
    if (perDay >= MAX_PER_DAY) return json_({ok: false, error: 'too many feedbacks today'});
    var pts = pointsOf(d.kind, d.text);
    fb.appendRow([new Date(), clean_(d.id, 40), clean_(d.time, 30), d.token, call, clean_(d.kind, 12),
                  clean_(d.module, 40), Number(d.rating) || 0, pts, clean_(d.text, 4000), clean_(d.version, 20),
                  clean_(d.os, 40)]);
    var us = sheet_('Users', ['token', 'call', 'name', 'public', 'email', 'first', 'last']);
    var u = us.getDataRange().getValues(), found = false;
    for (var j = 1; j < u.length; j++) {
      if (u[j][0] === d.token) {
        us.getRange(j + 1, 2, 1, 6).setValues([[call, clean_(d.name, 60), !!d.public, clean_(d.email, 80),
                                                 u[j][5], new Date()]]);
        found = true;
        break;
      }
    }
    if (!found) us.appendRow([d.token, call, clean_(d.name, 60), !!d.public, clean_(d.email, 80), new Date(),
                              new Date()]);
    return json_({ok: true, points: totalOf_(fb.getDataRange().getValues(), d.token)});
  } catch (err) {
    return json_({ok: false, error: String(err)});
  } finally {
    lock.releaseLock();
  }
}

// --- v0.67.0: stations (private) -------------------------------------------------------------------------------------
var STATION_COLS = ['token', 'call', 'version', 'os', 'cpu', 'threads', 'ram_gb', 'gpu', 'score', 'class', 'rate',
                    'rate_pct', 'cpu_load', 'first', 'last', 'starts'];
var MAX_STATIONS = 5000;

/** One row per PC (token), updated at every message. */
function station_(d) {
  if (!/^[0-9a-f]{32}$/.test(String(d.token))) return {ok: false, error: 'token'};
  var sh = sheet_('Stations', STATION_COLS), rows = sh.getDataRange().getValues(), at = 0;
  for (var i = 1; i < rows.length; i++) if (rows[i][0] === d.token) { at = i + 1; break; }
  if (d.action === 'station_forget') {
    if (at) sh.deleteRow(at);
    return {ok: true};
  }
  var call = String(d.call || '').toUpperCase();
  if (!/^[A-Z0-9\/]{3,12}$/.test(call)) return {ok: false, error: 'callsign'};
  if (!at && rows.length > MAX_STATIONS) return {ok: false, error: 'full'};
  function num(x) { return x == null || x === '' || !isFinite(Number(x)) ? '' : Number(x); }
  var cls = ['LOW', 'MEDIUM', 'HIGH'].indexOf(d['class']) >= 0 ? d['class'] : '';
  var row = [d.token, call, clean_(d.version, 20), clean_(d.os, 60), clean_(d.cpu, 80), num(d.threads), num(d.ram_gb),
             clean_(d.gpu, 120), num(d.score), cls, num(d.rate), num(d.rate_pct), num(d.cpu_load),
             at ? rows[at - 1][13] : new Date(), new Date(), at ? (Number(rows[at - 1][15]) || 0) + 1 : 1];
  if (at) sh.getRange(at, 1, 1, row.length).setValues([row]);
  else sh.appendRow(row);
  return {ok: true};
}

/** Called by the private page. The key is the Script property STATIONS_KEY (16 characters or more), set by the author. */
function stationsRows(key) {
  var want = PropertiesService.getScriptProperties().getProperty('STATIONS_KEY') || '';
  if (want.length < 16) return {ok: false, error: 'STATIONS_KEY not set (16 characters or more): see SETUP.md'};
  if (String(key) !== want) {
    Utilities.sleep(2000);
    return {ok: false, error: 'wrong key'};
  }
  var rows = sheet_('Stations', STATION_COLS).getDataRange().getValues().slice(1).map(function (r) {
    var o = {};
    STATION_COLS.forEach(function (c, i) { if (c !== 'token') o[c] = r[i]; });
    o.first = day_(r[13]);
    o.last = day_(r[14]);
    return o;
  });
  return {ok: true, rows: rows};
}

function totalOf_(rows, token) {
  var t = 0;
  for (var i = 1; i < rows.length; i++) if (rows[i][3] === token) t += Number(rows[i][8]) || 0;
  return t;
}


// v0.47.0: same tables as host/feedback.py (RANKS, REVIEW_MODULES, medals_of)
var RANKS = [[0, 'Recluta'], [5, 'Caporale'], [15, 'Sergente'], [30, 'Maresciallo'], [50, 'Sottotenente'],
             [80, 'Tenente'], [120, 'Capitano'], [170, 'Maggiore'], [240, 'Colonnello'], [350, 'Generale']];
var REVIEW_MODULES = ['DATV TX', 'DATV RX', 'Spectrum / band plan', 'DATV TROPO', 'QSO log (ADIF)', 'SSTV', 'SSDV',
                      'CW TX', 'CW RX', 'Voice (FM · AM · SSB)', 'MONITOR SDR', 'Satellites', 'Rotator',
                      'Telemetry UmKA-1', 'APRS / packet', 'BPSK beacons', 'HSmodem', 'Installer'];
var MEDAL_ORDER = ['first', 'bug_hunter', 'five_bugs', 'reviewer', 'all_modules', 'ten', 'ideas', 'qo100', 'sat',
                   'general'];

function rankOf_(points) {
  var idx = 0;
  for (var i = 0; i < RANKS.length; i++) if (points >= RANKS[i][0]) idx = i;
  return idx;
}

function medalsOf_(items, points) {
  var reviewed = {}, bugs = 0, ideas = 0, got = {};
  items.forEach(function (h) {
    if (h.kind === 'review' && h.points >= 10) reviewed[h.module] = 1;
    if (h.kind === 'bug' && h.points >= 10) bugs++;
    if (h.kind === 'idea') ideas++;
  });
  var nrev = Object.keys(reviewed).length;
  if (items.length) got.first = 1;
  if (bugs >= 1) got.bug_hunter = 1;
  if (bugs >= 5) got.five_bugs = 1;
  if (nrev >= 5) got.reviewer = 1;
  if (REVIEW_MODULES.every(function (m) { return reviewed[m]; })) got.all_modules = 1;
  if (items.length >= 10) got.ten = 1;
  if (ideas >= 5) got.ideas = 1;
  if (reviewed['DATV TX'] || reviewed['DATV RX'] || reviewed['MONITOR SDR']) got.qo100 = 1;
  if (reviewed['Satellites'] || reviewed['Rotator'] || reviewed['Telemetry UmKA-1']) got.sat = 1;
  if (points >= RANKS[RANKS.length - 1][0]) got.general = 1;
  return MEDAL_ORDER.filter(function (k) { return got[k]; });
}

function day_(d) {
  try { return Utilities.formatDate(new Date(d), 'UTC', 'yyyy-MM-dd'); } catch (err) { return ''; }
}

/** Public users only: callsign, points, rank, medals, first and last feedback day. Never name, e-mail or text. */
function board_() {
  var fb = sheet_('Feedback', ['received']).getDataRange().getValues();
  var us = sheet_('Users', ['token']).getDataRange().getValues();
  var pub = {}, call = {};
  for (var j = 1; j < us.length; j++) { pub[us[j][0]] = us[j][3] === true; call[us[j][0]] = us[j][1]; }
  var per = {};
  for (var i = 1; i < fb.length; i++) {
    var t = fb[i][3];
    if (!pub[t]) continue;
    var p = per[t] = per[t] || {points: 0, items: [], first: fb[i][0], last: fb[i][0]};
    p.points += Number(fb[i][8]) || 0;
    p.items.push({kind: fb[i][5], module: fb[i][6], points: Number(fb[i][8]) || 0});
    if (new Date(fb[i][0]) < new Date(p.first)) p.first = fb[i][0];
    if (new Date(fb[i][0]) > new Date(p.last)) p.last = fb[i][0];
  }
  var rows = Object.keys(per).map(function (t) {
    var p = per[t], keys = medalsOf_(p.items, p.points);
    return {call: String(call[t]), points: p.points, rank: RANKS[rankOf_(p.points)][1], rank_idx: rankOf_(p.points),
            medals: keys.length, medal_keys: keys, first: day_(p.first), last: day_(p.last)};
  });
  rows.sort(function (a, b) { return b.points - a.points || (a.first < b.first ? -1 : 1); });
  return rows.slice(0, 100);
}

function doGet(e) {
  var action = e && e.parameter ? e.parameter.action : '';
  if (action === 'leaderboard') return json_({ok: true, rows: board_()});
  if (action === 'stations') {
    return HtmlService.createHtmlOutput(STATIONS_PAGE_).setTitle('Pd4Pdx Desktop · stations (private)')
        .addMetaTag('viewport', 'width=device-width, initial-scale=1');
  }
  if (action) return json_({ok: false, error: 'action'});
  var data = JSON.stringify(board_()).replace(/</g, '\\x3c');
  return HtmlService.createHtmlOutput(PAGE_.replace('/*DATA*/[]', data))
      .setTitle('Pd4Pdx Desktop · leaderboard')
      .addMetaTag('viewport', 'width=device-width, initial-scale=1');
}

var PAGE_ = String.raw`<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
body{margin:0;background:#0d1117;color:#dfe6ee;font:15px/1.45 "Segoe UI",Roboto,Arial,sans-serif}
header{padding:22px 28px 10px;border-bottom:4px solid;border-image:linear-gradient(90deg,#e8382d 0 33%,#f2c428 33% 66%,#2a64c8 66%) 1}
h1{margin:0;font:700 34px/1 "Courier New",monospace;letter-spacing:1px}
h1 .r{background:linear-gradient(90deg,#ff4040,#ffb000,#ffe000,#40d040,#3090ff,#b060ff);-webkit-background-clip:text;color:transparent}
header p{margin:6px 0 0;color:#9aa7b4}
main{padding:18px 28px;max-width:1100px}
table{border-collapse:collapse;width:100%}
th,td{padding:8px 10px;border-bottom:1px solid #253041;text-align:left}
th{color:#f2c428;font-weight:600}
tr:hover td{background:#151d28}
td.n{text-align:right;font-variant-numeric:tabular-nums}
button{background:#1e46aa;color:#fff;border:1px solid #3f6fe0;border-radius:5px;padding:5px 10px;margin:2px;cursor:pointer}
button:hover{background:#2a59d0}
.med{display:inline-block;width:22px;height:22px;vertical-align:middle;margin-right:2px}
#panel{display:none;margin-top:22px;padding:16px;border:1px solid #2a3647;border-radius:8px;background:#111821}
#panel canvas{max-width:100%;border:1px solid #2a3647;margin:8px 0}
.small{color:#8996a4;font-size:13px}
.empty{padding:30px;color:#8996a4}
</style></head><body>
<header><h1>Pd4Pdx <span class="r">DESKTOP</span></h1>
<p id="sub"></p></header>
<main>
<table id="t"><thead><tr><th>#</th><th id="hc"></th><th id="hr"></th><th id="hp"></th><th id="hm"></th><th></th></tr></thead><tbody></tbody></table>
<div id="panel"><div id="ptitle"></div>
<canvas id="scroll" width="1754" height="1240"></canvas>
<div><button id="png"></button><button id="pdf"></button></div>
<div id="medals"></div>
<p class="small" id="note"></p></div>
</main>
<script>
var ROWS = /*DATA*/[];
var IT = /^it/i.test(navigator.language || '');
var L = IT ? {
  sub: 'Classifica pubblica dei collaudatori · pergamene e medaglie con nominativo e data',
  call: 'Nominativo', rank: 'Grado', pts: 'Punti', med: 'Medaglie', open: 'Pergamena e medaglie',
  png: 'Scarica la pergamena PNG', pdf: 'Scarica la pergamena PDF', mpng: 'PNG', empty: 'Nessun collaudatore in classifica, per ora.',
  cert: 'ATTESTATO DI COLLAUDATORE', given: 'conferito a', with: 'con il grado di', points: 'punti',
  medals: 'Medaglie', since: 'collaudatore dal', date: 'Generato il',
  note: 'Pergamena e medaglie sono disegnate nel tuo browser: nessun dato viene inviato.',
  first: 'Primo feedback', bug_hunter: 'Cacciatore di errori', five_bugs: 'Sterminatore', reviewer: 'Recensore',
  all_modules: 'Collaudatore sul campo', ten: 'Fedele', ideas: 'Inventore', qo100: 'Operatore QO-100',
  sat: 'Inseguitore di satelliti', general: 'Generale'
} : {
  sub: 'Public leaderboard of the testers · scrolls and medals with callsign and date',
  call: 'Callsign', rank: 'Rank', pts: 'Points', med: 'Medals', open: 'Scroll and medals',
  png: 'Download the scroll as PNG', pdf: 'Download the scroll as PDF', mpng: 'PNG', empty: 'Nobody in the leaderboard yet.',
  cert: 'TESTER CERTIFICATE', given: 'awarded to', with: 'with the rank of', points: 'points',
  medals: 'Medals', since: 'tester since', date: 'Generated on',
  note: 'Scroll and medals are drawn in your browser: nothing is sent.',
  first: 'First feedback', bug_hunter: 'Bug hunter', five_bugs: 'Exterminator', reviewer: 'Reviewer',
  all_modules: 'Field tester', ten: 'Loyal', ideas: 'Inventor', qo100: 'QO-100 operator',
  sat: 'Satellite chaser', general: 'General'
};
var GOLD = '#f2c428', DARK = '#182234';
var MCOL = {first:'#3fa7ff', bug_hunter:'#e8382d', five_bugs:'#a0201a', reviewer:'#40c060', all_modules:'#1f8a40',
            ten:'#b060ff', ideas:'#ffb000', qo100:'#2a64c8', sat:'#20b8c8', general:'#f2c428'};

function $(id){return document.getElementById(id)}
function txt(id,s){$(id).textContent=s}
function esc(s){return String(s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
function today(){var d=new Date();return d.getUTCFullYear()+'-'+('0'+(d.getUTCMonth()+1)).slice(-2)+'-'+('0'+d.getUTCDate()).slice(-2)}

function star(g,x,y,r,col){g.beginPath();for(var i=0;i<10;i++){var rr=i%2?r*.42:r,a=i*Math.PI/5;g.lineTo(x+rr*Math.sin(a),y-rr*Math.cos(a))}
  g.closePath();g.fillStyle=col;g.fill();g.lineWidth=Math.max(1,r*.08);g.strokeStyle='#3c2800';g.stroke()}

function badge(g,cx,cy,w,idx){ // as paint_badge of feedback_window.py
  g.beginPath();g.arc(cx,cy,w/2,0,7);g.fillStyle=DARK;g.fill();g.lineWidth=Math.max(2,w*.03);g.strokeStyle=GOLD;g.stroke();
  if(idx===0){g.fillStyle=GOLD;g.font='bold '+Math.round(w*.38)+'px sans-serif';g.textAlign='center';g.textBaseline='middle';g.fillText('R',cx,cy)}
  else if(idx<=3){g.lineWidth=w*.07;g.lineCap='round';g.lineJoin='round';g.strokeStyle=GOLD;
    for(var i=0;i<idx;i++){var y=cy-w*.12*(idx-1)/2+i*w*.12-w*.04;g.beginPath();g.moveTo(cx-w*.25,y);g.lineTo(cx,y+w*.14);g.lineTo(cx+w*.25,y);g.stroke()}}
  else if(idx<9){var n=idx-3,rs=w*(n<=3?.13:n==4?.1:.082);for(var k=0;k<n;k++)star(g,cx+(k-(n-1)/2)*rs*2.1,cy,rs,GOLD)}
  else{g.lineWidth=w*.03;g.strokeStyle=GOLD;for(var d=160;d<=380;d+=18){if(Math.abs(d-270)<8)continue;var a=d*Math.PI/180;
    g.beginPath();g.arc(cx+Math.cos(a)*w*.36,cy-Math.sin(a)*w*.36,w*.04,0,7);g.stroke()}star(g,cx,cy,w*.22,GOLD)}
}

function medal(g,cx,cy,w,key){
  var col=MCOL[key]||GOLD;
  g.fillStyle=col;g.beginPath();g.moveTo(cx-w*.22,cy-w*.62);g.lineTo(cx-w*.05,cy-w*.62);g.lineTo(cx+w*.02,cy-w*.3);g.lineTo(cx-w*.15,cy-w*.3);g.fill();
  g.beginPath();g.moveTo(cx+w*.22,cy-w*.62);g.lineTo(cx+w*.05,cy-w*.62);g.lineTo(cx-w*.02,cy-w*.3);g.lineTo(cx+w*.15,cy-w*.3);g.fill();
  var gr=g.createRadialGradient(cx-w*.1,cy-w*.1,w*.05,cx,cy,w*.4);gr.addColorStop(0,'#fff2b0');gr.addColorStop(.6,GOLD);gr.addColorStop(1,'#a07810');
  g.beginPath();g.arc(cx,cy,w*.36,0,7);g.fillStyle=gr;g.fill();g.lineWidth=w*.025;g.strokeStyle='#6a4c00';g.stroke();
  g.beginPath();g.arc(cx,cy,w*.26,0,7);g.fillStyle=col;g.fill();
  star(g,cx,cy,w*.17,'#fff6d0');
}

function stripes(g,x,y,w,h){var c=['#e8382d','#f2c428','#2a64c8'];for(var i=0;i<3;i++){g.fillStyle=c[i];g.fillRect(x+i*w/3,y,w/3,h)}}

function drawScroll(r){
  var c=$('scroll'),g=c.getContext('2d'),W=c.width,H=c.height;
  var bg=g.createLinearGradient(0,0,W,H);bg.addColorStop(0,'#f6ecd2');bg.addColorStop(.5,'#efe0bc');bg.addColorStop(1,'#e6d3a6');
  g.fillStyle=bg;g.fillRect(0,0,W,H);
  g.strokeStyle='#7a5a20';g.lineWidth=10;g.strokeRect(40,40,W-80,H-80);g.lineWidth=3;g.strokeRect(62,62,W-124,H-124);
  stripes(g,62,62,W-124,14);stripes(g,62,H-76,W-124,14);
  g.textAlign='center';g.textBaseline='alphabetic';
  g.fillStyle='#1b2a44';g.font='bold 96px "Courier New",monospace';g.fillText('Pd4Pdx DESKTOP',W/2,230);
  g.fillStyle='#7a5a20';g.font='600 50px Georgia,serif';g.fillText(L.cert,W/2,320);
  g.fillStyle='#3a3020';g.font='italic 40px Georgia,serif';g.fillText(L.given,W/2,410);
  g.fillStyle='#8a1a12';g.font='bold 150px "Courier New",monospace';g.fillText(r.call,W/2,560);
  g.fillStyle='#3a3020';g.font='italic 40px Georgia,serif';g.fillText(L.with,W/2,640);
  g.fillStyle='#1b2a44';g.font='bold 70px Georgia,serif';g.fillText(r.rank.toUpperCase()+'  ·  '+r.points+' '+L.points,W/2+90,735);
  badge(g,W/2-g.measureText(r.rank.toUpperCase()+'  ·  '+r.points+' '+L.points).width/2-40,710,120,r.rank_idx);
  var keys=r.medal_keys||[],n=keys.length,mw=110,x0=W/2-(n-1)*mw*.65;
  for(var i=0;i<n;i++)medal(g,x0+i*mw*1.3,900,mw,keys[i]);
  if(n){g.fillStyle='#3a3020';g.font='26px Georgia,serif';for(var j=0;j<n;j++){g.fillText(L[keys[j]],x0+j*mw*1.3,990+(j%2)*30)}}
  g.font='32px Georgia,serif';g.fillStyle='#3a3020';
  g.textAlign='left';g.fillText(L.since+' '+(r.first||'-'),120,H-130);
  g.textAlign='right';g.fillText(L.date+' '+today(),W-120,H-130);
  g.textAlign='center';g.font='bold 34px Georgia,serif';g.fillStyle='#1b2a44';g.fillText('Pd4Pdx Desktop by IZ7PDX',W/2,H-130);
}

function save(url,name){var a=document.createElement('a');a.href=url;a.download=name;document.body.appendChild(a);a.click();a.remove()}

function pdfFromCanvas(c){ // one A4 landscape page with the scroll as a JPEG
  var jpg=atob(c.toDataURL('image/jpeg',.92).split(',')[1]),W=842,H=595,parts=[],off=[],len=0;
  function add(s){parts.push(s);len+=s.length}
  var draw='q '+W+' 0 0 '+H+' 0 0 cm /Im0 Do Q';
  add('%PDF-1.4\n%\xe2\xe3\xcf\xd3\n');
  var objs=['<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 '+W+' '+H+'] /Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>',
    null,'<< /Length '+draw.length+' >>\nstream\n'+draw+'\nendstream'];
  for(var i=0;i<objs.length;i++){off.push(len);
    if(i===3)add('4 0 obj\n<< /Type /XObject /Subtype /Image /Width '+c.width+' /Height '+c.height+' /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length '+jpg.length+' >>\nstream\n'+jpg+'\nendstream\nendobj\n');
    else add((i+1)+' 0 obj\n'+objs[i]+'\nendobj\n')}
  var x=len,xr='xref\n0 6\n0000000000 65535 f \n';off.forEach(function(o){xr+=('000000000'+o).slice(-10)+' 00000 n \n'});
  add(xr+'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n'+x+'\n%%EOF');
  var s=parts.join(''),b=new Uint8Array(s.length);for(var k=0;k<s.length;k++)b[k]=s.charCodeAt(k)&255;
  return URL.createObjectURL(new Blob([b],{type:'application/pdf'}));
}

function open_(i){
  var r=ROWS[i],base='Pd4Pdx_'+r.call.replace(/\//g,'-')+'_'+today();
  $('panel').style.display='block';$('ptitle').innerHTML='<b>'+esc(r.call)+'</b> · '+esc(r.rank)+' · '+r.points+' '+L.points;
  drawScroll(r);
  $('png').onclick=function(){save($('scroll').toDataURL('image/png'),base+'_scroll.png')};
  $('pdf').onclick=function(){save(pdfFromCanvas($('scroll')),base+'_scroll.pdf')};
  var m=$('medals');m.innerHTML='';
  var all=[['rank',-1]].concat((r.medal_keys||[]).map(function(k){return [k,0]}));
  all.forEach(function(it){
    var c=document.createElement('canvas');c.width=c.height=512;var g=c.getContext('2d');
    if(it[0]==='rank')badge(g,256,256,440,r.rank_idx);else medal(g,256,300,400,it[0]);
    g.fillStyle='#dfe6ee';g.font='bold 30px sans-serif';g.textAlign='center';
    g.fillText(r.call+' · '+today(),256,500);
    var box=document.createElement('span');box.style.display='inline-block';box.style.textAlign='center';box.style.margin='6px';
    c.style.width='110px';box.appendChild(c);
    var b=document.createElement('button');b.textContent=(it[0]==='rank'?r.rank:L[it[0]])+' · '+L.mpng;
    b.onclick=function(){save(c.toDataURL('image/png'),base+'_'+it[0]+'.png')};
    box.appendChild(document.createElement('br'));box.appendChild(b);m.appendChild(box)});
  $('panel').scrollIntoView({behavior:'smooth'});
}

txt('sub',L.sub);txt('hc',L.call);txt('hr',L.rank);txt('hp',L.pts);txt('hm',L.med);
txt('png',L.png);txt('pdf',L.pdf);txt('note',L.note);
var tb=document.querySelector('#t tbody');
if(!ROWS.length)tb.innerHTML='<tr><td colspan="6" class="empty">'+L.empty+'</td></tr>';
ROWS.forEach(function(r,i){
  var tr=document.createElement('tr'),mk=(r.medal_keys||[]).map(function(k){return '<span class="med" title="'+esc(L[k])+'" style="background:radial-gradient(circle,'+MCOL[k]+' 45%,#f2c428 47% 70%,transparent 72%)"></span>'}).join('');
  tr.innerHTML='<td class="n">'+(i+1)+'</td><td><b>'+esc(r.call)+'</b></td><td>'+esc(r.rank)+'</td><td class="n">'+r.points+'</td><td>'+mk+'</td><td><button>'+L.open+'</button></td>';
  tr.querySelector('button').onclick=function(){open_(i)};tb.appendChild(tr)});
</script></body></html>`;

var STATIONS_PAGE_ = String.raw`<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
body{margin:0;background:#0d1117;color:#dfe6ee;font:14px/1.45 "Segoe UI",Roboto,Arial,sans-serif}
main{padding:18px 24px}
h1{font:700 26px/1 "Courier New",monospace;margin:0 0 12px}
input,button{font:inherit;padding:7px 10px;border-radius:5px;border:1px solid #3a4658;background:#151d28;color:#dfe6ee}
button{background:#1e46aa;cursor:pointer}
table{border-collapse:collapse;width:100%;margin-top:14px}
th,td{padding:7px 9px;border-bottom:1px solid #253041;text-align:left;white-space:nowrap}
td.w{white-space:normal;min-width:180px}
th{color:#f2c428;cursor:pointer}
td.n{text-align:right;font-variant-numeric:tabular-nums}
a{color:#6fb0ff}
.sum{display:flex;flex-wrap:wrap;gap:10px;margin:14px 0}
.sum div{background:#151d28;border:1px solid #253041;border-radius:8px;padding:8px 14px}
.sum b{display:block;font-size:22px}
.HIGH{color:#3cdc78}.MEDIUM{color:#ffd23c}.LOW{color:#ff7a5c}
#msg{color:#ffb020;margin-left:10px}
.scroll{overflow-x:auto}
</style></head><body><main>
<h1>Pd4Pdx DESKTOP · stazioni</h1>
<form id="f"><input id="k" type="password" autocomplete="current-password" placeholder="chiave privata" size="34">
<button>APRI</button><span id="msg"></span></form>
<div id="out" hidden>
<div class="sum" id="sum"></div>
<input id="q" placeholder="cerca nominativo, CPU, GPU…" size="34">
<div class="scroll"><table><thead><tr id="h"></tr></thead><tbody id="b"></tbody></table></div>
<p>Indice = spettri da 8192 punti al millisecondo su un core. Classe: BASSA / MEDIA / ALTA dal programma (indice, core, RAM).
Righe/s = velocità misurata della cascata, con la percentuale di quella attesa.</p>
</div></main>
<script>
var COL=[['call','Nominativo'],['class','Classe'],['score','Indice',1],['cpu','CPU',0,1],['threads','Thread',1],['ram_gb','RAM GB',1],
 ['gpu','GPU',0,1],['rate','Righe/s',1],['rate_pct','% attesa',1],['cpu_load','CPU %',1],['os','Sistema'],['version','Versione'],
 ['first','Prima volta'],['last','Ultima'],['starts','Invii',1]];
var IT={HIGH:'ALTA',MEDIUM:'MEDIA',LOW:'BASSA'},ROWS=[],by='last',up=false;
function $(i){return document.getElementById(i)}
function el(t,s,c){var e=document.createElement(t);e.textContent=s==null?'':s;if(c)e.className=c;return e}
function card(v,l,c){var d=document.createElement('div');d.appendChild(el('b',v,c));d.appendChild(el('span',l));return d}
function draw(){
  var q=$('q').value.toLowerCase(),b=$('b');b.textContent='';
  ROWS.filter(function(r){return !q||JSON.stringify(r).toLowerCase().indexOf(q)>=0})
   .sort(function(x,y){var a=x[by],c=y[by];return (a===c?0:a<c?-1:1)*(up?1:-1)}).forEach(function(r){
    var tr=document.createElement('tr');
    COL.forEach(function(c){var v=r[c[0]],td;
      if(c[0]==='call'){td=el('td');var a=el('a',v);a.href='https://www.qrz.com/db/'+encodeURIComponent(String(v).split('/')[0]);a.target='_blank';a.rel='noopener';td.appendChild(a)}
      else td=el('td',c[0]==='class'?IT[v]||'':v,(c[2]?'n':c[3]?'w':'')+(c[0]==='class'?v:''));
      tr.appendChild(td)});
    b.appendChild(tr)})}
function show(a){
  if(!a.ok){$('msg').textContent=a.error;return}
  $('msg').textContent='';ROWS=a.rows;$('f').hidden=true;$('out').hidden=false;
  var s=$('sum'),calls={},n={HIGH:0,MEDIUM:0,LOW:0},ram=0,slow=0;
  ROWS.forEach(function(r){calls[r.call]=1;if(r['class'] in n)n[r['class']]++;ram+=Number(r.ram_gb)||0;if(r.rate_pct!==''&&r.rate_pct<90)slow++});
  s.appendChild(card(Object.keys(calls).length,'nominativi'));s.appendChild(card(ROWS.length,'PC'));
  ['HIGH','MEDIUM','LOW'].forEach(function(k){s.appendChild(card(n[k],'PC classe '+IT[k],k))});
  s.appendChild(card(ROWS.length?(ram/ROWS.length).toFixed(0)+' GB':'-','RAM media'));
  s.appendChild(card(slow,'PC con la cascata lenta (< 90 %)'));
  COL.forEach(function(c){var h=el('th',c[1]);h.onclick=function(){up=by===c[0]?!up:true;by=c[0];draw()};$('h').appendChild(h)});
  draw()}
$('q').oninput=draw;
$('f').onsubmit=function(e){e.preventDefault();$('msg').textContent='…';
  google.script.run.withSuccessHandler(show).withFailureHandler(function(x){$('msg').textContent=x.message}).stationsRows($('k').value)};
</script></body></html>`;
