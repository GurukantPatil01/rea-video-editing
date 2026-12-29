const slider = document.getElementById('slider')
const points = document.querySelectorAll('button[data-frame]')
const metric = {title:'Text width · px',move:'Center X · fraction',cut:'Changed area · fraction'}[kind] || 'Mean luma · 0–255'
document.getElementById('metric').textContent=metric
function value(row){
  if(kind==='title') return row.box?.type==='glyphs'?row.box.width_px:0
  if(kind==='move') return row.box?.cx ?? 0
  if(kind==='cut') return row.change ?? 0
  return row.luma
}
const max=frames.reduce((m,row)=>Math.max(m,value(row)),.001)
const x=i=>320*i/Math.max(1,frames.length-1)
const poly=frames.map((r,i)=>x(i)+','+(68-value(r)*63/max)).join(' ')
function show(id){
  slider.value=id
  const index=Number(slider.value)-Number(slider.min)
  const row=frames[index], box=row.box
  document.getElementById('pic').src='frames/'+String(row.frame).padStart(8,'0')+'.jpg'
  document.getElementById('timestamp').textContent='f'+row.frame+' · '+row.time_s.toFixed(4)+' s'
  const pct=n=>(n*100).toFixed(1)+'%'
  const pairs=[['Band / object',box?box.width_px+' × '+box.height_px+' px':'—'],
      ['Center',box?pct(box.cx)+' / '+pct(box.cy):'—'],['Mean luma',row.luma.toFixed(1)],
      ['Changed area',row.change===null?'—':pct(row.change)]]
  document.getElementById('readout').innerHTML=pairs.map(([key,val])=>'<div>'+key+'<strong>'+val+'</strong></div>').join('')
  document.getElementById('chart').innerHTML='<polyline fill="none" stroke="#006c5d" stroke-width="2" points="'+poly+'"/><path stroke="#d86828" stroke-width="2" d="M'+x(index)+' 0v72"/>'
  points.forEach(btn=>btn.classList.toggle('active',btn.dataset.frame===slider.value))
}
slider.oninput=()=>show(slider.value)
points.forEach(btn=>btn.onclick=()=>show(btn.dataset.frame))
document.getElementById('prev').onclick=()=>show(Number(slider.value)-1)
document.getElementById('next').onclick=()=>show(Number(slider.value)+1)
show(slider.value)
