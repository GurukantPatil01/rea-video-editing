const get = id => document.getElementById(id)
const total = study.seconds.at(-1).end_s
const scrub = get('scrub')
const facts = new Map(study.findings.map(f=>[f.id,f]))
for (const [key,label] of Object.entries(study.names)){
  const row = document.createElement('div')
  row.className='lane'
  const link=document.createElement('a')
  link.href='#area-'+key
  link.textContent=label
  const track=document.createElement('div')
  track.className='track '+key
  track.onclick=event=>{
    const box=track.getBoundingClientRect()
    show(Math.floor(total*(event.clientX-box.left)/box.width))
  }
  for (const item of study.findings.filter(f=>f.area===key)){
    const bar=document.createElement('i')
    bar.style.left=(100*item.start_s/total)+'%'
    bar.style.width=(100*(item.end_s-item.start_s)/total)+'%'
    bar.title=item.label
    if(key==='color')bar.style.background=item.metrics.dominant_rgb
    if(item.kind==='quiet_mix')bar.style.opacity=.12
    track.append(bar)
  }
  if(key==='sound' && study.levels.length){
    const canvas=document.createElement('canvas')
    canvas.width=900
    canvas.height=40
    const ctx=canvas.getContext('2d')
    ctx.fillStyle='#0b5f57'
    study.levels.forEach((db,i)=>{
      const y=Math.max(0,(db+60)/60)*40
      ctx.fillRect(i*900/study.levels.length,20-y/2,Math.max(1,900/study.levels.length),y)
    })
    track.append(canvas)
  }
  row.append(link,track)
  get('tracks').append(row)
}
function show(index){
  index=Math.max(0,Math.min(study.seconds.length-1,index))
  scrub.value=index
  const s=study.seconds[index]
  get('still').src='seconds/'+index+'.jpg'
  get('interval').textContent=s.start_s.toFixed(3)+' – '+s.end_s.toFixed(3)+' s'
  get('back').disabled=index===0
  get('forward').disabled=index===study.seconds.length-1
  get('tracks').style.setProperty('--left',s.start_s*100/total+'%')
  get('tracks').style.setProperty('--width',(s.end_s-s.start_s)*100/total+'%')
  get('hits').replaceChildren()
  for(const id of s.finding_ids){
    const f=facts.get(id)
    const anchor=document.createElement('a')
    anchor.href='#'+id
    anchor.title=f.label
    anchor.textContent=study.names[f.area]+' · '+f.start_s.toFixed(3)+'–'+f.end_s.toFixed(3)+' s'
    get('hits').append(anchor)
  }
}
function reveal(){
  const target=get(location.hash.slice(1))
  if(!target)return
  const detail=target.closest('details')
  if(detail?.hidden)get("filters").reset()
  if(detail){detail.open=true;target.scrollIntoView()}
}
get('back').onclick=()=>show(Number(scrub.value)-1)
get('forward').onclick=()=>show(Number(scrub.value)+1)
scrub.oninput=()=>show(Number(scrub.value))
document.querySelectorAll('[data-jump]').forEach(a=>a.onclick=()=>show(Number(a.dataset.jump)))
window.addEventListener('hashchange',reveal)
show(0)
document.addEventListener('DOMContentLoaded',()=>{
  const filters=get('filters')
  if(filters){
    const rules=[...document.querySelectorAll('#rules details')]
    function filter(area,scope){
      let count=0
      for(const rule of rules){
        rule.hidden=Boolean((area && rule.dataset.area!==area) || (scope && rule.dataset.scope!==scope))
        if(!rule.hidden)count++
      }
      get('match-count').textContent=count+' of '+rules.length+' shown'
    }
    filters.hidden=false
    filters.onchange=()=>filter(get('category').value,get('scope').value)
    filters.onreset=()=>filter('','')
    filters.onchange()
  }
  reveal()
})
