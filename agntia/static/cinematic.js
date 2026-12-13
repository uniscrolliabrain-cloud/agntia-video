'use strict';
const $=id=>document.getElementById(id);
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
let selected=new Set(),offset=0,total=0,current=null,busy=false,searchGeneration=0,sourceGeneration=0;
const pageSize=48;
const axes={framing:'Encuadre',angle:'Angulación',camera:'Cámara',composition:'Composición',depth:'Profundidad',focus:'Enfoque',lighting:'Iluminación',movement:'Movimiento',temporal_rhythm:'Ritmo temporal',editing:'Montaje'};
const scalar={title:'Título',summary:'Descripción',setting:'Entorno',style:'Estética',mood:'Emoción',audio:'Sonido',recreation_prompt:'Prompt de recreación'};
const arrays={subjects:'Sujetos',actions:'Acciones',palette:'Paleta',artifacts:'Artefactos',tags:'Etiquetas',suggested_uses:'Usos',uncertainty:'Incertidumbres'};
function notice(text){$('notice').textContent=text;$('notice').hidden=false;}
function act(fn){return async e=>{try{await fn(e);}catch(err){notice(err.message);}};}
async function api(path,method='GET',body){
    const opts={method};
    if(body instanceof FormData)opts.body=body;
    else if(body!==undefined){opts.headers={'Content-Type':'application/json'};opts.body=JSON.stringify(body);}
    const res=await fetch(path,opts);
    if(res.status===401){if(!$('login').open)$('login').showModal();throw Error('Introduce el token del estudio');}
    if(!res.ok){const data=await res.json().catch(()=>({}));throw Error(typeof data.detail==='string'?data.detail:'Error HTTP '+res.status);}
    return res.json();
}
async function projects(preferred){
    const list=await api('/api/projects'), old=preferred||$('project').value;
    $('project').replaceChildren(...list.map(p=>{const o=el('option',p.name);o.value=p.id;return o;}));
    if(list.some(p=>p.id===old))$('project').value=old;
    await sources();
}
async function sources(){
    const generation=++sourceGeneration,pid=$('project').value;
    $('sources').replaceChildren();
    if(!pid)return;
    const p=await api('/api/projects/'+pid);
    if(generation!==sourceGeneration)return;
    for(const a of p.assets.filter(a=>a.has_video)){
        const label=el('label',undefined,'check-label'),check=el('input');check.type='checkbox';check.value=a.id;
        label.append(check,document.createTextNode(' '+a.name));$('sources').append(label);
    }
}
async function collections(preferred){
    const list=await api('/api/cinematic/collections'), old=preferred||$('collection').value;
    $('collection').replaceChildren(...[{id:'',name:'Todas'},...list].map(c=>{const o=el('option',c.name);o.value=c.id;return o;}));
    if(list.some(c=>c.id===old))$('collection').value=old;
}
async function search(){
    const generation=++searchGeneration;
    const analyzed=$('analyzed').value,collection=$('collection').value;
    const res=await api('/api/cinematic/search','POST',{query:$('query').value,offset,limit:pageSize,
        ...(analyzed?{analyzed:analyzed==='true'}:{}),...(collection?{collection}:{})});
    if(generation!==searchGeneration)return;
    total=res.total;
    $('count').textContent=total+' planos · '+selected.size+' seleccionados';
    $('prev').disabled=offset===0;$('next').disabled=offset+pageSize>=total;
    $('grid').replaceChildren();
    for(const {clip:c} of res.items){
        const item=el('article',undefined,'cine-item'),preview=el('button',undefined,'cine-preview');
        const image=el('img');image.loading='lazy';image.alt='';image.src='/api/cinematic/clips/'+c.id+'/thumbnail';
        preview.append(image);preview.setAttribute('aria-label','Abrir '+(c.cinematography?.title||'plano'));preview.onclick=act(()=>openClip(c.id));
        const info=el('div',undefined,'cine-item-info');
        info.append(el('h3',c.cinematography?.title||'Plano sin ficha'),el('p',c.media.duration.toFixed(2)+' s · '+(c.cinematography?'Con ficha':'Pendiente de análisis'),'muted'));
        const label=el('label',undefined,'check-label'),check=el('input');check.type='checkbox';check.checked=selected.has(c.id);
        check.onchange=()=>{if(check.checked)selected.add(c.id);else selected.delete(c.id);$('count').textContent=total+' planos · '+selected.size+' seleccionados';};
        label.append(check,document.createTextNode(' Seleccionar'));info.append(label);item.append(preview,info);$('grid').append(item);
    }
    if(!res.items.length)$('grid').append(el('p','No hay planos para esta búsqueda.','muted'));
}
async function wait(pid,jid){
    for(;;){
        const job=await api('/api/projects/'+pid+'/jobs/'+jid);
        $('progress').textContent=job.message;
        if(job.status==='error')throw Error(job.message);
        if(job.status==='done')return job;
        await new Promise(resolve=>setTimeout(resolve,1000));
    }
}
async function process(){
    if(busy)return;
    const pid=$('project').value,files=[...$('files').files];
    if(!pid)throw Error('Crea o selecciona un proyecto');
    const ids=new Set([...$('sources').querySelectorAll('input:checked')].map(n=>n.value));
    if(ids.size+files.length>100)throw Error('Máximo 100 vídeos por lote');
    if(!ids.size&&!files.length)throw Error('Selecciona vídeos nuevos o existentes');
    busy=true;$('process').disabled=true;$('project').disabled=true;$('new-project').disabled=true;
    try{
        for(let i=0;i<files.length;i++){
            $('progress').textContent='Subiendo '+(i+1)+'/'+files.length+': '+files[i].name;
            const form=new FormData();form.append('file',files[i]);
            const asset=await api('/api/projects/'+pid+'/upload','POST',form);
            if(!asset.has_video)throw Error('El archivo no contiene vídeo: '+files[i].name);
            ids.add(asset.id);
        }
        $('files').value='';
        const job=await api('/api/projects/'+pid+'/cinematic/batch','POST',{asset_ids:[...ids],analyze:$('ai').checked});
        const done=await wait(pid,job.id);
        $('progress').textContent='Lote '+(done.batch_status==='done'?'completado':done.batch_status==='partial'?'parcial':'con errores')+' · '+done.clip_count+' clips. '+(done.results||[]).flatMap(r=>r.errors||[]).map(e=>e.message).join(' ');
        await sources();offset=0;await search();
    }finally{busy=false;$('process').disabled=false;$('project').disabled=false;$('new-project').disabled=false;}
}
function field(key,label,value,list=false){
    const l=el('label',label),input=el('textarea');input.name=key;input.value=list?(value||[]).join('\n'):(value||'');if(list)input.placeholder='Un elemento por línea';l.append(input);$('fields').append(l);
}
async function openClip(cid){
    const c=await api('/api/cinematic/clips/'+cid);current=c;
    $('detail-title').textContent=c.cinematography?.title||'Plano sin ficha';
    $('video').src='/api/cinematic/clips/'+cid+'/media';$('download').href=$('video').src;
    $('origin').textContent=c.sources.map(s=>s.name+' · '+s.start.toFixed(2)+'–'+s.end.toFixed(2)+' s').join(' | ');
    $('fields').replaceChildren();
    const card=c.cinematography||{};
    for(const [k,v] of Object.entries(scalar))field(k,v,card[k]);
    for(const [k,v] of Object.entries(axes))field('axes.'+k,v,card.axes?.[k]);
    for(const [k,v] of Object.entries(arrays))field(k,v,card[k],true);
    if(!$('detail').open)$('detail').showModal();
}
$('card-form').onsubmit=act(async e=>{
    e.preventDefault();if(!current)return;
    const data=new FormData(e.target),card={axes:{}};
    for(const k of Object.keys(scalar))card[k]=String(data.get(k)||'').trim();
    for(const k of Object.keys(axes))card.axes[k]=String(data.get('axes.'+k)||'').trim();
    for(const k of Object.keys(arrays))card[k]=String(data.get(k)||'').split('\n').map(s=>s.trim()).filter(Boolean);
    if(Object.values(card.axes).some(v=>!v)||Object.keys(scalar).some(k=>!card[k]))throw Error('Completa los campos descriptivos; indica no determinable si procede');
    const cid=current.id;await api('/api/cinematic/clips/'+cid+'/card','PUT',card);await openClip(cid);await search();notice('Ficha guardada');
});
$('analyze').onclick=act(async()=>{
    if(!current||busy)return;
    const cid=current.id,pid=current.sources[0]?.project_id;
    if(!pid)throw Error('No hay proyecto de origen');
    if(!confirm('Se enviará un proxy del clip a Gemini y puede tener coste. ¿Continuar?'))return;
    busy=true;$('analyze').disabled=true;$('process').disabled=true;
    try{
        const job=await api('/api/projects/'+pid+'/cinematic/clips/'+cid+'/analyze','POST',{force:false});
        await wait(pid,job.id);if($('detail').open&&current?.id===cid)await openClip(cid);await search();notice('Ficha disponible');
    }finally{busy=false;$('analyze').disabled=false;$('process').disabled=false;}
});
$('detail').addEventListener('close',()=>{$('video').pause();$('video').removeAttribute('src');$('video').load();current=null;});
$('close-detail').onclick=()=>$('detail').close();
$('new-project').onclick=act(async()=>{const name=prompt('Nombre del proyecto');if(name?.trim()){const p=await api('/api/projects','POST',{name:name.trim()});await projects(p.id);}});
$('project').onchange=act(sources);
$('process').onclick=act(process);
$('refresh').onclick=act(async()=>{await projects();await collections();await search();});
$('search-form').onsubmit=act(async e=>{e.preventDefault();offset=0;await search();});
$('prev').onclick=act(async()=>{offset=Math.max(0,offset-pageSize);await search();});
$('next').onclick=act(async()=>{offset+=pageSize;await search();});
$('save-collection').onclick=act(async()=>{if(!selected.size)throw Error('Selecciona algunos planos');const name=prompt('Nombre de la colección');if(!name?.trim())return;const c=await api('/api/cinematic/collections','POST',{name:name.trim(),clip_ids:[...selected]});selected.clear();await collections(c.id);offset=0;await search();});
$('login-form').onsubmit=act(async e=>{e.preventDefault();await api('/api/login','POST',{token:$('token').value});$('token').value='';$('login').close();await projects();await collections();await search();});
act(async()=>{await projects();await collections();await search();})();
