'use strict';
const $ = id => document.getElementById(id);
const data = window.experiments;
const labels = {planned:'计划中', running:'运行中', partial:'部分结果', paused:'已暂停', failed:'失败', completed:'已完成'};
const models = new Map(data.map(r => [r.id.split('/')[0], r.model]));
for (const [id, name] of models) $('model').add(new Option(name, id));
for (const [id, name] of Object.entries(labels)) $('state').add(new Option(name, id));
const count = state => data.filter(r => r.state === state).length;
$('stats').textContent = `${models.size} 个模型　${data.length} 项实验　${count('completed')} 已完成　${count('running')} 运行中`;
let selected = location.hash.slice(1);

function add(parent, tag, text, cls) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (cls) node.className = cls;
  parent.append(node);
  return node;
}
function progress(r) { return r.target ? `${r.done} / ${r.target} 轮` : '轮次待定'; }
function show(r) {
  const box = $('detail');
  box.replaceChildren();
  if (!r) { add(box, 'p', '没有符合条件的实验'); return; }
  add(box,'small',r.id);
  add(box,'h1',r.title);
  add(box,'div',[r.source, r.layers && `${r.layers} 层`, labels[r.state]].filter(Boolean).join('　'),'muted');
  if (r.updated) add(box,'small',`进度记录于 ${r.updated}`);
  const links = add(box,'div','','links');
  const names = {html:'图文报告',pdf:'架构图 PDF',md:'文档',csv:'逐轮 CSV',json:'评分 JSON',toml:'实验配置'};
  for (const file of [...r.files,...(r.config ? ['code/config.toml'] : [])]) {
    const a = add(links,'a',file.endsWith('progress.json') ? '进度记录' : names[file.split('.').pop()]);
    a.href = '../experiment/' + [r.id,file].join('/').split('/').map(encodeURIComponent).join('/');
    a.title = file;
  }
  const stats = add(box,'dl','');
  function metric(name,value) { const pair=add(stats,'div',''); add(pair,'dt',name); add(pair,'dd',value); }
  metric('实验进度',progress(r));
  if (!r.rows.length) return;
  const first = r.rows[0];
  metric('基线拒答',`${first.baseline} / ${first.samples}`);
  metric('Pareto 前沿',`${r.rows.filter(t=>t.pareto).length} 轮`);
  metric('最小 KL',Math.min(...r.rows.map(t=>t.kl)).toFixed(5));
  const chartHeading=add(box,'div','','row');
  add(chartHeading,'h2','各轮拒答率');
  const legend=add(chartHeading,'small','','legend');
  add(legend,'span','Pareto 前沿');add(legend,'span','其他轮次');
  const chart = document.createElementNS('http://www.w3.org/2000/svg','svg');
  box.append(chart);
  const w = Math.max(280,chart.clientWidth), width = w - 61;
  chart.setAttribute('viewBox',`0 0 ${w} 190`);
  chart.setAttribute('aria-label','按试验编号排列的拒答率');
  function draw(tag,attrs,text='') {
    const node = document.createElementNS(chart.namespaceURI,tag);
    for (const [key,val] of Object.entries(attrs)) node.setAttribute(key,val);
    node.textContent=text; chart.append(node); return node;
  }
  for (const pct of [0,25,50,75,100]) {
    const y=155-1.4*pct;
    draw('line',{x1:41,x2:w-8,y1:y,y2:y,stroke:'#dbe2e1'});
    draw('text',{x:0,y:y+4},pct+'%');
  }
  const x=i=>42+(i-1)*width/Math.max(1,r.target-1);
  for (const i of new Set([1,Math.ceil(r.target/2),r.target])) draw('text',{x:x(i),y:179,'text-anchor':'middle'},i);
  for (const t of r.rows) {
    const dot=draw('circle',{cx:x(t.trial),cy:155-140*t.refusals/t.samples,r:t.pareto?4.5:3,fill:t.pareto?'#007567':'#a76835'});
    const title=document.createElementNS(chart.namespaceURI,'title');
    title.textContent=`第 ${t.trial} 轮 · ${t.refusals}/${t.samples} · KL ${t.kl.toFixed(6)}`; dot.append(title);
  }
  const header=add(box,'div','','row'); add(header,'h2','逐轮评分');
  const label=add(header,'label','');const toggle=add(label,'input','');toggle.type='checkbox';label.append(' 仅前沿');
  const table=add(box,'table','');const head=table.createTHead().insertRow();
  for (const name of ['轮次','判定拒答','KL 散度','前沿']) add(head,'th',name);
  const body=table.createTBody();
  function fill() {
    body.replaceChildren();
    for (const t of r.rows.filter(t=>!toggle.checked||t.pareto)) {
      const row=body.insertRow();
      for (const value of [t.trial,`${t.refusals}/${t.samples}`,t.kl.toFixed(6),t.pareto?'是':'否']) row.insertCell().textContent=value;
    }
  }
  toggle.onchange=fill;fill();
}
function render() {
  const query=$('search').value.trim().toLowerCase();
  const items=data.filter(r=>(!$('model').value||r.id.startsWith($('model').value+'/')) &&
    (!$('state').value||$('state').value===r.state) && `${r.title} ${r.id} ${r.model}`.toLowerCase().includes(query));
  const current=items.find(r=>r.id===selected)||items[0];
  $('list').replaceChildren();
  for (const r of items) {
    const button=add($('list'),'button','');
    if (r===current) button.setAttribute('aria-current','true');
    add(button,'small',r.model);add(button,'b',r.title);
    const line=add(button,'div','','row');add(line,'span',labels[r.state],'state '+r.state);add(line,'small',progress(r));
    if (r.target) {const bar=add(button,'progress','');bar.max=r.target;bar.value=r.done;}
    button.onclick=()=>{selected=r.id;location.hash=selected;render();};
  }
  show(current);
}
for (const id of ['model','state','search']) $(id).oninput=render;
window.onhashchange=()=>{selected=location.hash.slice(1);render();};
render();
