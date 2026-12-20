'use strict';
const $=(q,p=document)=>p.querySelector(q), $$=(q,p=document)=>[...p.querySelectorAll(q)]
const main=$('#main'), modal=$('#modal'), sub=$('#sub'), side=$('#side')
const token=location.hash.slice(1)||sessionStorage.getItem('litora')
sessionStorage.setItem('litora',token)
history.replaceState(null,'','/')
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const icon=(i,size=18)=>`<svg aria-hidden="true" width="${size}" height="${size}" class="icon"><use href="icons.svg#${i}"/></svg>`
const btn=(a,i,label,cl='',v='',hide=false)=>`<button type="button" class="${cl} ${hide?'square':''}" data-a="${a}" data-v="${esc(v)}" aria-label="${esc(label)}" title="${esc(label)}">${i?icon(i):''}${hide?'':esc(label)}</button>`
const opt=(v,t,active)=>`<option value="${esc(v)}" ${active===v?'selected':''}>${esc(t)}</option>`
const safe=url=>/^https?:\/\/[^"\s<>]+$/i.test(url||'')?esc(url):''
const link=(url,title,i='arrow-up-right')=>safe(url)?`<a class="btn" href="${safe(url)}" target="_blank" rel="noopener noreferrer">${esc(title)}${icon(i,15)}</a>`:''
const loading=(s='正在加载…')=>`<div class="empty" role="status">${icon('loader-circle',25)}${esc(s)}</div>`
const blank=(title,msg,actions='')=>`<div class="empty">${icon('file-search',33)}<b>${esc(title)}</b><span>${esc(msg)}</span>${actions}</div>`
let S={},mode='home',source='',term='',format=localStorage.getItem('format')||'grid',epoch=0,shown=[],current=null,toastId,online=true,syncing=false,filter='',graphCleanup,previewObserver,pdfObserver
const nav={home:['compass','今日推荐'],radar:['radar','论文雷达'],calendar:['calendar-days','会议日历'],saved:['bookmark','收藏书单'],wiki:['orbit','知识星图'],feeds:['rss','信息源'],settings:['settings','设置'],usage:['chart-column','Token 用量'],search:['search','搜索结果']}
let readingStates={},poll,editionDay,feedVersion=0,rotating=false
const sourceNames=()=>[...new Set(S.feeds.map(f=>f.name.startsWith('cs.')?'arXiv':['OpenAI','Google DeepMind'].includes(f.name)?'研究博客':f.name))]
const subjects=()=>Object.entries(S.subjects).map(([k,about])=>({name:'cs.'+k,about}))
const checks=cats=>`<div class="checks chips">${subjects().map(f=>`<label title="${esc(f.about)}"><input name="cats" type="checkbox" value="${f.name}" ${cats?.includes(f.name)?'checked':''}>${f.name}</label>`).join('')}</div>`
function badge(n){
 const name=n.startsWith('cs.')?'arXiv':n
 let mark={'arXiv':'<b class="arx">χ</b>','Hugging Face':'<span class="hf">HF</span>','GitHub Trending':icon('github',16),'OpenReview':icon('graduation-cap',17)}[name]||icon('globe',16)
 return `<span class="mark">${mark}</span>${esc(name)}`
}
function toast(t){clearTimeout(toastId);let node=$('#toast');(sub.open?sub:modal.open?modal:document.body).append(node);node.textContent=t;node.classList.add('on');toastId=setTimeout(()=>node.classList.remove('on'),3400)}
async function api(a,obj={},signal){
 const res=await fetch('/api/'+a,{method:'POST',signal,headers:{'Content-Type':'application/json','X-Litora':token},body:JSON.stringify({user:S.user?.name,...obj})})
 const data=await res.json()
 if(!res.ok)throw Error(data.error||'本地服务连接失败，请重新打开 Litora。')
 return data
}
const busy=async(el,fn)=>{if(el.disabled)return;el.disabled=true;el.classList.add('busy');try{return await fn()}catch(e){toast(e.message)}finally{el.disabled=false;el.classList.remove('busy')}}
function close(d){if($('#toast',d))document.body.append($('#toast'));d.close();d.innerHTML='';if(d===modal){pdfObserver?.disconnect();current=null}}
function dialog(d,title,body,cl=''){
 if($('#toast',d))document.body.append($('#toast'))
 d.className=cl;d.innerHTML=`<div class="dh"><h2 id="${d.id==='modal'?'dialog-title':'sub-title'}">${esc(title)}</h2>${btn('close','x','关闭','', '',true)}</div><section class="db">${body}</section>`
 if(!d.open)d.showModal()
}
for(const d of [modal,sub]){d.oncancel=e=>{e.preventDefault();if(d===modal&&$('#dock:not([hidden])')){foldChat();return}close(d)};d.onclick=e=>{if(e.target===d&&e.clientX!==0){const r=d.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)close(d)}}}
function shell(){
 document.documentElement.lang=S.config.language==='en'?'en':'zh-CN'
 document.title=english()?'Litora · Research desk':'Litora · 论文研究工作台'
 $('#scrim').ariaLabel=english()?'Close navigation':'关闭导航' 
 const item=k=>`<button data-a="nav" data-v="${k}" class="nav ${mode===k?'active':''}">${icon(nav[k][0],19)}${nav[k][1]}${k==='saved'?'<small>'+Object.keys(S.shelf).length+'</small>':''}</button>`
 side.innerHTML=`<div class="brand"><img src="logo.svg" alt="">Litora</div><nav aria-label="主导航">
 <div class="group">探索</div>${['home','radar','calendar'].map(item).join('')}
 <div class="group">我的研究</div>${['saved','wiki'].map(item).join('')}
 <div class="group">信息源 ${btn('nav','sliders-horizontal','管理信息源','','feeds',true)}</div>
 ${sourceNames().map(n=>`<button class="nav src ${mode==='source'&&n===source?'active':''}" data-a="source" data-v="${esc(n)}">${badge(n)}</button>`).join('')}
 </nav><div class="foot">${item('settings')}<button class="who" data-a="profiles"><span class="avatar">${esc(S.user.name[0].toUpperCase())}</span><span><strong>${esc(S.user.name)}</strong><small>研究画像</small></span>${icon('chevrons-up-down',16)}</button></div>`
 const bar=$('#bar')
 bar.hidden=mode!=='home'
 if(bar.hidden){bar.replaceChildren();return}
 bar.innerHTML=`${btn('menu','menu','导航','hamb','',true)}${searchForm(true)}
 <div class="actions">${btn('refresh','refresh-cw','同步信息源',syncing?'busy':'','',true)}<span class="sep"></span>${btn('ask','sparkles','智能助手','shine')}</div>`
 bindSearch()
}
function go(k,n='',q=''){
 mode=k;source=n;term=q;filter='';document.body.classList.remove('menu')
 main.scrollTop=0;shell();render()
}
function heading(title,subtitle='',right=''){
 return `<div class="heading">${mode==='home'?'':btn('menu','menu','导航','hamb','',true)}<div class="headingText"><h1>${esc(title)}</h1><div class="caption">${subtitle}</div></div>${right}</div>`
}
function tabs(items,active,a='filter'){return `<div class="tabs">${items.map(([v,t])=>btn(a,'',t,active===v?'active':'',v)).join('')}</div>`}
function card(p){
 let name=p.sources?.[0]||'arXiv', saved=S.shelf[p.id], category=p.tags?.[0]||p.sources?.find(x=>x.startsWith('cs.'))||'论文'
 let zh=mode==='radar'?'':p.title_zh||'',title=p.title.replace(/\{?\\(Omega|alpha|beta|gamma|Delta|Sigma|pi|mu|phi|lambda|tau)\}?/g,(_,k)=>({Omega:'Ω',alpha:'α',beta:'β',gamma:'γ',Delta:'Δ',Sigma:'Σ',pi:'π',mu:'μ',phi:'φ',lambda:'λ',tau:'τ'})[k])
 if(zh&&zh.includes('：')&&/^[a-z\d.-]+：/i.test(zh))zh=zh.slice(zh.indexOf('：')+1)
 let label=zh||p.authors?.slice(0,3).join(' · ')||p.url?.split('/')[2]||name
 const hf=p.sources?.includes('Hugging Face')&&/^\d{4}\.\d+$/.test(p.arxiv_id)
 const preview=p.local_cover?'':safe(p.figure)||safe(p.preview_url)||(hf&&!p.title_zh?'https://cdn-thumbnails.huggingface.co/social-thumbnails/papers/'+p.arxiv_id+'.png':'')
 return `<article class="card" data-id="${esc(p.id)}"><div class="visual"><div class="art" style="--h:${(p.title.length*17)%180+170}">${icon(p.tags?.includes('开源项目')?'github':'file-text',44)}</div>
 ${preview?`<img loading="lazy" decoding="async" ${preview.startsWith('https://arxiv.org/')?'crossorigin="anonymous"':''} class="poster" alt="" src="${preview}">`:''}
 <span class="badge">${badge(name)}</span>${p.video?'<span class="play">'+icon('play',12)+'</span>':''}</div>
 <div class="copy"><h2><button data-a="paper" data-v="${esc(p.id)}" title="${esc(title)}">${esc(title)}</button></h2>
 <p title="${esc(label)}">${esc(label)}</p><div class="meta"><span class="tag">${esc(category)}</span><time>${esc(p.date?.slice(0,10))}</time>${mode==='home'?`<small class="prep">${prepLabel(readingStates[p.id])}</small>`:''}${p.votes?'<span>↑ '+Number(p.votes)+'</span>':''}
 ${mode==='home'?btn('why','ellipsis','推荐理由与反馈',p.feedback?'lit':'',p.id,true):''}${btn('save','bookmark',saved?'管理收藏':'加入书单',saved?'saved':'',p.id,true)}</div></div></article>`
}
let cacheEpoch=0
function cacheFigure(img){
 const el=img.closest('.card'),generation=cacheEpoch
 if(!el||!img.naturalWidth)return
 requestIdleCallback(()=>{
  if(generation!==cacheEpoch||!el.isConnected||!img.isConnected||main.classList.contains('scrolling'))return
  const scale=Math.min(1,720/img.naturalWidth,480/img.naturalHeight)
  const canvas=document.createElement('canvas')
  canvas.width=Math.max(1,Math.round(img.naturalWidth*scale))
  canvas.height=Math.max(1,Math.round(img.naturalHeight*scale))
  const ctx=canvas.getContext('2d',{alpha:false})
  ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,canvas.height)
  ctx.drawImage(img,0,0,canvas.width,canvas.height)
  canvas.toBlob(blob=>{
   if(!blob||blob.size>135000)return
   const reader=new FileReader()
   reader.onload=()=>{
    if(generation!==cacheEpoch||!el.isConnected)return
    api('thumbnail',{id:el.dataset.id,image:reader.result.split(',')[1]}).catch(()=>{})
   }
   reader.readAsDataURL(blob)
  },'image/jpeg',.82)
 },{timeout:1400})
}
document.addEventListener('load',e=>{
 const img=e.target
 if(img.matches?.('img.poster[crossorigin]'))cacheFigure(img)
},true)
const coverQueue=new Map(),coverJobs=new Map()
function resetCovers(){
 previewObserver?.disconnect()
 coverQueue.clear()
 for(const job of coverJobs.values())job.abort()
 coverJobs.clear()
}
function pumpCovers(){
 while(coverJobs.size<5&&coverQueue.size){
  const [el,p]=coverQueue.entries().next().value
  coverQueue.delete(el)
  if(!el.isConnected||coverJobs.has(el))continue
  const job=new AbortController()
  coverJobs.set(el,job)
  void (async()=>{
   try{
    const {cover}=await api('cover',{id:p.id,retry:!!p.preview_url},job.signal)
    if(job.signal.aborted||!el.isConnected)return
    el.coverStarted=true
    previewObserver?.unobserve(el)
    if(!cover||$('.poster',el))return
    const img=new Image()
    img.fetchPriority=el.getBoundingClientRect().top<innerHeight?'high':'low'
    img.decoding='async';img.className='poster';img.alt=''
    img.dataset.resolved='1'
    $('.visual',el).append(img)
    // Browser decoding and remote downloads must not occupy a discovery slot.
    if(cover.startsWith('https://arxiv.org/'))img.crossOrigin='anonymous'
    img.src=cover
   }catch{}finally{
    if(coverJobs.get(el)===job)coverJobs.delete(el)
    pumpCovers()
   }
  })()
 }
}
function mediaCards(nodes,rows){
 if(!previewObserver)previewObserver=new IntersectionObserver(entries=>{
  for(const {target:el,isIntersecting} of entries){
   if(!isIntersecting||!el.isConnected){
    coverQueue.delete(el)
    coverJobs.get(el)?.abort()
    coverJobs.delete(el)
    continue
   }
   if(!$('.poster',el)&&!el.coverStarted&&!coverJobs.has(el)&&(el.paperData?.local_cover||el.paperData?.arxiv_id||el.paperData?.title_zh||el.paperData?.prepared))coverQueue.set(el,el.paperData)
   else previewObserver.unobserve(el)
  }
  pumpCovers()
 },{root:main,rootMargin:'170px'})
 nodes.forEach((el,i)=>{
  const p=rows[i],v=$('.visual',el)
  el.paperData=p
  previewObserver.observe(el)
  let timer
  const start=()=>{
   if(matchMedia('(prefers-reduced-motion:reduce)').matches)return
   clearTimeout(timer)
   timer=setTimeout(async()=>{
    if(main.classList.contains('scrolling')||!el.isConnected||modal.open||sub.open)return
    if(!p.video&&(p.title_zh||p.arxiv_id)&&!p.tried){p.tried=true;try{Object.assign(p,await api('video',{id:p.id}))}catch{}}
    if(p.video&&!$('.play',v))v.insertAdjacentHTML('beforeend','<span class="play">'+icon('play',12)+'</span>')
    if(main.classList.contains('scrolling')||modal.open||sub.open||!safe(p.video)||!el.matches(':hover,:focus-within')||$('video',v)||!el.isConnected)return
    $$('article video').forEach(video=>video.remove())
    let video=document.createElement('video');video.muted=video.loop=video.playsInline=true;video.src=p.video
    video.onplaying=()=>video.classList.add('playing');v.append(video);video.play().catch(()=>video.remove())
   },320)
  }
  const stop=()=>{clearTimeout(timer);$('video',v)?.remove()}
  el.onmouseenter=el.onfocusin=start;el.onmouseleave=el.onfocusout=stop
 })
}
document.addEventListener('error',e=>{
 const img=e.target
 if(!img.matches?.('img.poster'))return
 const el=img.closest('.card')
 if(img.hasAttribute('crossorigin')){
  const url=img.src
  img.removeAttribute('crossorigin')
  img.src=url
  return
 }
 img.remove()
 if(!img.dataset.resolved&&el?.isConnected&&el.paperData){
  previewObserver?.unobserve(el)
  previewObserver?.observe(el)
 }
},true)
function drawCards(append=null){
 const grid=$('#cards')
 if(!grid)return
 grid.className='cards '+format
 if(!append){resetCovers();grid.replaceChildren()}
 const offset=grid.childElementCount,rows=append||shown
 grid.insertAdjacentHTML('beforeend',rows.map(card).join(''))
 mediaCards(Array.from(grid.children).slice(offset),rows)
}
let radarWindow='7d',radarTimer,radarState={},radarRequest=0,radarManual=false
const radarText=(zh,en)=>english()?en:zh
function radarRange(){
 if(mode!=='radar'||filter!=='hot')return ''
 return '<div class="radarRange">'+tabs([['24h',radarText('近 24 小时','24 hours')],['7d',radarText('近 7 天','7 days')],['all',radarText('全部','All time')]],radarWindow,'radarWindow')+'</div>'
}
function paintRadar(info){
 const state=$('#radarStatus'),button=$('[data-a=radarRefresh]')
 if(!state||!button)return
 const hot=filter==='hot'
 const source=hot?'Hugging Face':radarText('全部信息源','All sources')
 let stamp=info.updated?new Date(info.updated*1000).toLocaleString(english()?'en-US':'zh-CN',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false}):''
 let message=info.busy?radarText('正在同步…','Syncing…'):stamp?radarText('上次更新 ','Updated ')+stamp:radarText('尚未同步','Not synced yet')
 if(!info.enabled)message=radarText('未启用信息源','No active sources')
 state.textContent=source+' · '+message
 const failed=info.failed||[]
 if(failed.length&&!info.busy){
  const warning=document.createElement('span')
  warning.className='radarWarn'
  warning.textContent=hot?radarText('暂用缓存','Cached data'):radarText(failed.length+' 个源未更新',failed.length+' failed')
  warning.title=failed.join(' · ');state.append(warning)
 }
 button.disabled=info.busy||!info.enabled
 button.classList.toggle('busy',!!info.busy)
 button.setAttribute('aria-busy',String(!!info.busy))
}
async function watchRadar(ver,op='status'){
 if(mode!=='radar'||ver!==epoch)return
 clearTimeout(radarTimer)
 const req=++radarRequest,valid=()=>ver===epoch&&req===radarRequest&&mode==='radar'
 let delay=15000
 try{
  if(document.hidden||modal.open||sub.open){delay=4000;return}
  if(op==='refresh')paintRadar({...radarState,busy:true})
  const data=await api('radar',{mode:filter==='hot'?'hot':'latest',op,window:radarWindow,since:radarState.checked,revision:radarState.revision})
  if(!valid())return
  paintRadar(data)
  if(op==='refresh'){
   if(data.status==='cooldown')toast(radarText('刚刚同步过或来源限流，请稍后重试','Recently synced or rate limited. Try again later.'))
   else radarManual=data.status==='started'||data.busy
  }
  if(data.busy){delay=1800;return}
  if(modal.open||sub.open||document.hidden){delay=3000;return}
  const changed=data.revision!==radarState.revision
  if(radarManual||(changed&&(!shown.length||(!data.fresh&&filter==='hot'&&main.scrollTop<20)))){
   if(radarManual)toast(data.failed?.length?radarText('部分来源未更新，已保留缓存','Some sources failed. Cached results kept.'):radarText('雷达已更新','Radar updated'))
   main.scrollTop=0;await render();return
  }
  if(changed){
   radarState.revision=data.revision
   const n=data.fresh||0,notice=$('#radarNotice')
   if(notice){
    notice.hidden=!n
    notice.textContent=radarText('↑  有 '+n+' 篇新论文','↑  '+n+' new '+(n===1?'paper':'papers'))
   }
  }
 }catch{
  if(valid()){paintRadar(radarState);if(op==='refresh')toast(radarText('暂时无法同步，已保留当前列表','Sync unavailable. Keeping this list.'))}
 }finally{
  if(valid())radarTimer=setTimeout(()=>watchRadar(ver),delay)
 }
}
async function feed(ver,more=false){
 let q={mode:mode==='radar'?(filter==='hot'?'hot':'latest'):mode,q:term,source:mode==='source'?source:filter,offset:more?shown.length:0}
 if(mode==='home'&&rotating&&!more){q.rotate=true;rotating=false}
 if(mode==='radar'){
  q.source='';q.window=radarWindow
  if(more)q.shown=shown.map(p=>p.id)
 }
 if(mode==='source'&&source==='arXiv')q.source=filter||'arXiv'
 if(mode==='source'&&source==='研究博客')q.source=filter||'研究博客'
 let r=await api('list',q)
 if(ver!==epoch)return
 if(mode==='home'){
  editionDay=r.day;feedVersion=r.revision||0
  readingStates=more?{...readingStates,...r.states}:r.states||{}
  watchReadings(ver)
 }
 shown=more?[...shown,...r.rows]:r.rows

 if(!more){
 let title=nav[mode]?.[1]||source
 let date=new Date(),human=`${date.getFullYear()}年${date.getMonth()+1}月${date.getDate()}日  星期${'日一二三四五六'[date.getDay()]}`
 if(english())human=date.toLocaleDateString('en-US',{weekday:'long',year:'numeric',month:'long',day:'numeric'})
 let caption=mode==='home'?`${icon('calendar-days',15)}${human}<i></i>${r.total} 篇论文`:mode==='radar'?'按发布时间或 Hugging Face 社区热度浏览':`共 ${r.total} 条`
 let choices=[]
 if(mode==='saved')choices=[['','全部收藏'],...S.books.map(v=>[v,v])]
 if(mode==='radar')choices=[['','最新发布'],['hot','社区热门']]
 if(mode==='source')choices=source==='arXiv'?[['','全部'],...S.feeds.filter(x=>x.name.startsWith('cs.')).map(x=>[x.name,x.name])]:source==='研究博客'?[['','全部'],...S.feeds.filter(x=>['OpenAI','Google DeepMind'].includes(x.name)).map(x=>[x.name,x.name])]:[]
 const view=`<div class="switch">${btn('view','layout-grid','网格视图',format==='grid'?'active':'','grid',true)}${btn('view','list','列表视图',format==='list'?'active':'','list',true)}</div>`
 const action=mode==='radar'?btn('radarRefresh','refresh-cw',radarText('刷新雷达','Refresh'),'glass-refresh'):mode==='saved'?btn('books','folder-plus','管理书单','glass-refresh'):mode==='home'?`<div class="homeTools">${btn('rotate','refresh-cw','刷新推荐','glass-refresh')}${view}</div>`:''
 main.innerHTML=heading(title,mode==='radar'?'<span id="radarStatus" role="status"></span>':caption,action)+(mode==='home'?'':`<div class="toolbar">${tabs(choices,filter)}${radarRange()}<div class="tools">${view}</div></div>`)+(mode==='radar'?'<div class="radarAnchor"><button id="radarNotice" class="primary" data-a="radarNew" hidden></button></div>':'')+'<div id="cards"></div><div id="more"></div>'
 }
 if(mode==='radar'&&!more){
  radarState=r.radar;radarManual=false;paintRadar(radarState);void watchRadar(ver,'check')
 }
 drawCards(more?r.rows:null)
 if(q.rotate&&r.total)toast('已换一批新论文')
 if(mode==='source'&&source==='OpenReview'&&S.feeds.find(f=>f.name===source)?.error){
   $('.caption').insertAdjacentHTML('beforeend',' · 实时接口受限，显示 ICLR 会议目录 '+link('https://openreview.net/','访问 OpenReview'))}
 if(mode==='saved')$('.toolbar .active')?.scrollIntoView({block:'nearest',inline:'nearest'})
 if(!shown.length)$('#cards').innerHTML=blank(mode==='saved'?'书单还没有论文':mode==='home'&&S.feeds.length&&!S.feeds.some(f=>f.ts)?'正在更新今日论文…':'暂无匹配内容',mode==='saved'?'在论文卡片上点击书签，保存到自己的书单。':'调整筛选条件或同步信息源。',mode==='saved'?btn('nav','compass','发现论文','primary','home'):btn('refresh','refresh-cw','同步信息源','primary'))
 if(mode==='radar'&&!shown.length){
  const hot=filter==='hot',off=!radarState.enabled
  $('#cards').innerHTML=blank(radarText('暂无匹配论文','No matching papers'),off?radarText(hot?'请在信息源中启用 Hugging Face。':'请先启用信息源。',hot?'Enable Hugging Face in Sources.':'Enable a feed in Sources.'):radarText('已排除当前画像推荐过的论文。','Earlier picks for this profile are excluded.'),off?btn('nav','rss',radarText('管理信息源','Manage sources'),'primary','feeds'):hot&&radarWindow!=='all'?btn('radarWindow','clock-3',radarText('查看全部时间','Show all time'),'','all'):'')
 }
 if(mode==='home'&&!shown.length&&S.feeds.some(f=>f.ts))$('#cards').innerHTML=blank('近七天暂无更多新论文','已排除本画像看过的推荐与收藏。同步信息源后可再试。',btn('refresh','refresh-cw','同步信息源','primary'))
 $('#more').innerHTML=shown.length<r.total?btn('more','chevron-down','加载更多'):''
}
async function render(){
 clearTimeout(radarTimer);clearTimeout(poll);const ver=++epoch;graphCleanup?.();calendarObserver?.disconnect();resetCovers()
 main.className=mode;const title=mode==='home'?'':heading(nav[mode]?.[1]||source,source==='GitHub Trending'?(english()?'New repositories by stars, last 7 days':'近 7 天新项目 · 按星标排序'):'')
 main.innerHTML=title+loading()
 try{
  if(mode==='wiki')return await wiki(ver)
  if(mode==='settings')return settings()
  if(mode==='usage')return await usage(ver)
  if(mode==='feeds')return feeds()
  if(mode==='calendar')return await calendar(ver)
  if(mode==='search')return await searchPage(ver)
  await feed(ver)
 }catch(e){if(epoch===ver)main.innerHTML=title+blank('暂时无法加载',e.message,btn('retry','refresh-cw','重试'))}
}

const md=window.markdownit({html:false,breaks:true,linkify:false})
md.disable('image')
function prose(text,cite=false){
 text=String(text||'').replace(/^(?:[A-Z]:\\|file:\/\/|\/(?:home|mnt|Users)\/).*$/gmi,'').replace(/^```(?:json|ya?ml)[\s\S]*?^```/gm,'')
 text=text.split('\n').map(line=>{
  if(line.length<145||/^[|#`>]/.test(line)||!/[一-龥]/.test(line))return line
  let n=0,out=''
  for(const ch of line){out+=ch;n++;if(n>82&&'。！？；'.includes(ch)){out+='\n\n';n=0}}
  return out.trim()
 }).join('\n')
 let html=md.render(text)
 if(cite)html=html.replace(/（原文 PDF 第 (\d+) 页）|原文 PDF 第 (\d+) 页/g,(_,a,b)=>btn('cite','file-text','原文第 '+(a||b)+' 页','cite',a||b))
 return html.replace(/<a /g,'<a target="_blank" rel="noopener noreferrer" ').replace(/<table>/g,'<div class="scroll"><table>').replace(/<\/table>/g,'</table></div>')
}
function paperResources(p,l,ready){
 const seen=new Set()
 function resource(url,title,glyph){
  if(!safe(url)||seen.has(url))return ''
  seen.add(url)
  return `<a class="btn square" href="${safe(url)}" title="${esc(title)}" aria-label="${esc(title)}" target="_blank" rel="noopener noreferrer">${icon(glyph)}</a>`
 }
 const ref=shown.find(x=>x.id===p.id)
 const links=[
  resource(l.project_url||p.project||ref?.project,'项目主页','globe'),
  resource(l.github_url||p.repo||ref?.repo,'GitHub','github'),
  resource(l.paper_url||p.url,'原始页面','external-link'),
  resource(p.pdf_url,'PDF 文件','file-text'),
  resource(p.video||p.watch,'演示视频','circle-play')
 ]
 if(!p.video&&!p.watch)links.push(btn('probe','scan-search','查找项目视频','',p.id,true))
 if(ready)links.push(btn('download','download','导出 Markdown','','',true))
 return `<div class="paperResources">${links.join('')}</div><div id="film"></div>`
}
async function paper(id,generate=false,openReading=false){
 current=id
 const opening=!modal.open||(!generate&&!openReading&&!$('#preparing'))
 if(opening)dialog(modal,'论文详情',loading(),'reader')
 const r=await api(generate?'generate':'paper',{id}).catch(e=>{if(opening&&current===id)close(modal);throw e})
 if(current!==id||!modal.open)return
 const p=r.paper,ready=!!r.markdown,radar=mode==='radar'
 const preview=radar&&!generate&&!openReading
 const has=ready&&!preview
 const preparing=mode==='home'&&!has&&readingStates[id]==='pending'
 const warning=mode==='home'&&!has&&!preparing?`<p class="warn">${esc(readingStates[id]==='idle'?(S.config.model?'此篇暂无可用缓存，可手动生成讲解。':'请先配置模型连接。'):readingStates[id])}</p>`:''
 if(generate){
  Object.assign(p,await api('paper',{id}).then(x=>x.paper))
  if(current!==id||!modal.open)return
  render()
 }
 const authors=p.authors||[]
 const by=authors.length>5?`<details><summary>${esc(authors.slice(0,4).join(' · '))} 等 ${authors.length} 位作者</summary>${esc(authors.join(' · '))}</details>`:esc(authors.join(' · '))
 const summary=`<h2>${p.abstract?'原始摘要':'暂未提供摘要'}</h2><p>${esc(p.abstract||'来源未提供摘要。')}</p>`
 const actions=`<div class="links explainActions">${p.abstract?btn('overview','languages','用中文讲解摘要','',id):''}${ready?btn('openReading','book-open','查看中文解读','primary',id):p.pdf_url?btn('generate','sparkles','从 PDF 生成中文解读','primary',id):''}</div><div id="overview"></div>`
 const body=has?prose(r.markdown,true):preparing?`<div id="preparing">${loading('正在准备全文解读和 PDF，完成后自动显示…')}</div>${summary}`:warning+summary+actions
 const tabsHtml=has&&!radar?tabs([['brief','中文解读'],['abstract','原文摘要']],'brief','readtab'):''
 const back=radar&&has?btn('backSummary','arrow-left','返回摘要','',id):''
 dialog(modal,'论文详情',`<div id="reading" class="${has?'split':''}"><div id="text" tabindex="0">
 <h1>${esc(preview?p.title:p.title_zh||p.title)}</h1><div class="by">${by}<time>${esc(p.date)}</time></div>
 ${paperResources(p,r.links||{},ready)}
 <div id="brief" class="prose">${body}</div>
 ${tabsHtml?`<div id="abstract" class="prose" hidden><h2>${esc(p.title)}</h2><p>${esc(p.abstract||'来源未提供摘要。')}</p></div>`:''}
 </div>${has?'<div id="pdf" role="region" aria-label="PDF 原文" tabindex="0">'+loading('正在打开 PDF…')+'</div>':''}</div>`,'reader')
 $('.reader .dh h2').insertAdjacentHTML('afterend',`<div class="rd-top">${tabsHtml}${back}<div class="actions">${has?btn('togglePdf','panel-right','查看 PDF','mobilePdf','',true):''}${btn('save','bookmark',S.shelf[id]?'管理收藏':'加入书单',S.shelf[id]?'saved':'',id,true)}</div></div>`)
 const area=$('#reading')
 area.insertAdjacentHTML('beforeend',btn('ask','sparkles','问论文','floatAsk',id))
 const launch=$('.floatAsk',area)
 launch.setAttribute('aria-expanded','false')
 placeFloat(launch)
 floatDrag(launch,launch)
 if(has)$('#pdf').ready=pages(id)
}
function togglePdf(open){
 const reading=$('#reading'),button=$('[data-a=togglePdf]')
 if(!button)return
 reading.classList.toggle('pdfOpen',open)
 button.ariaPressed=String(open)
 button.title=button.ariaLabel=translate(open?'返回讲解':'查看 PDF')
 button.innerHTML=icon(open?'arrow-left':'panel-right')
}
async function pages(id){
 let area=$('#pdf');pdfObserver?.disconnect()
 async function page(el,n,first){
  try{
   let x=await api('page',{id,page:n})
   if(!area.isConnected)return
   if(first){
    area.innerHTML=Array.from({length:x.total_pages},(_,i)=>`<div class="page" data-n="${i+1}">${i+1} / ${x.total_pages}</div>`).join('')
    el=area.firstElementChild
    const pending=new Set()
    let running=0
    function pump(){
     while(pending.size&&running<2&&area.isConnected){
      const node=pending.values().next().value;pending.delete(node)
      if(node.loading||node.firstElementChild)continue
      node.loading=true;running++
      page(node,+node.dataset.n).finally(()=>{running--;if(!node.inView){node.textContent=node.dataset.n;node.loading=false}pump()})
     }
    }
    pdfObserver=new IntersectionObserver(entries=>{for(const {target,isIntersecting} of entries){
     target.inView=isIntersecting
     if(isIntersecting)pending.add(target)
     else{pending.delete(target);if(!target.loading&&target.firstElementChild)target.textContent=target.dataset.n}
    }pump()},{root:area,rootMargin:'520px'})
    $$('.page',area).forEach(n=>pdfObserver.observe(n))
   }
   const img=x.pages[0];el.style.aspectRatio=img.width+'/'+img.height
   el.innerHTML=`<img decoding="async" alt="PDF 第 ${n} 页" src="data:image/jpeg;base64,${img.base64}">`;el.loading=false
  }catch(e){if(el)el.loading=false;(el||area).innerHTML=blank('PDF 暂不可用',e.message,btn('reloadpdf','refresh-cw','重新加载'))}
 }
 await page(null,1,true)
}
function manageBooks(){
 const counts=new Map()
 for(const names of Object.values(S.shelf))for(const name of names)counts.set(name,(counts.get(name)||0)+1)
 const list=S.books.map((name,i)=>{
  const count=counts.get(name)||0
  const controls=i?btn('renameBook','pencil','重命名书单','',name,true)+btn('deleteBook','trash-2','删除书单','danger',name,true):''
  return `<div class="bookRow">${icon('folder')}<div class="grow"><b dir="auto">${esc(name)}</b><small>${count} 篇论文</small></div>${controls}</div>`
 }).join('')
 dialog(modal,'管理书单',`<form class="newBook" id="newBook"><input name="name" aria-label="新建书单" placeholder="输入新书单名称" maxlength="48" required><button class="primary">${icon('plus',16)}新建书单</button></form><div class="bookRows">${list}</div>`,'bookManager')
 $('#newBook').onsubmit=e=>{
  e.preventDefault()
  busy(e.submitter,()=>changeBook('create',e.target.elements.name.value.trim()))
 }
}
function editBook(name,remove){
 const body=remove?`<p class="bookName">${esc(name)}</p><p class="bookNote">只删除书单，保留收藏。仅在此书单中的论文会移入默认书单，其他书单不受影响。</p>`:field('name','书单名称',name,'','required maxlength="48"')
 dialog(sub,remove?'删除书单':'重命名书单',`<form id="bookEdit" class="form">${body}<div class="right">${btn('close','','取消')}<button class="${remove?'removeBook':'primary'}">${remove?'确认删除':'保存'}</button></div></form>`)
 if(!remove)$('#bookEdit input').select()
 $('#bookEdit').onsubmit=e=>{
  e.preventDefault()
  const next=remove?'':e.target.elements.name.value.trim()
  if(!remove&&next===name)return close(sub)
  busy(e.submitter,()=>changeBook(remove?'delete':'rename',name,next))
 }
}
async function changeBook(operation,name,next=''){
 const owner=S.user.name
 const state=await api('book',{operation,name,new:next})
 if(S.user.name!==owner)return
 Object.assign(S,state)
 if(mode==='saved'){
  if(filter===name)filter=next
  shell();render()
 }
 if(sub.open)close(sub)
 if(modal.open&&modal.classList.contains('bookManager'))manageBooks()
 toast({create:'书单已创建',rename:'书单已重命名',delete:'书单已删除，收藏已保留'}[operation])
}
function savedDialog(id){
 let values=S.shelf[id]||[],all=S.books
 dialog(sub,'收藏书单',`<form id="saveform" class="form"><div class="checks">${all.map(t=>`<label><input type="checkbox" name="books" value="${esc(t)}" ${(values.length?values:[all[0]]).includes(t)?'checked':''}>${icon('folder')}${esc(t)}</label>`).join('')}</div>
 <label>新建书单<input maxlength="48" name="book" placeholder="输入新书单名称"></label><div class="right">${values.length?btn('unsave','trash-2','取消收藏','danger',id):''}<button class="primary" type="submit">保存</button></div></form>`)
 const form=$('#saveform')
 if(!values.length){
  form.elements.book.oninput=()=>{$('input[name=books]',form).checked=!form.elements.book.value.trim()}
  $('.checks',form).onchange=()=>{form.elements.book.oninput=null}
 }
 $('#saveform').onsubmit=e=>{e.preventDefault();let f=new FormData(e.target),books=f.getAll('books')
 if(f.get('book').trim())books.push(f.get('book').trim())
 if(!books.length)return toast('请选择或创建书单')
 busy(e.submitter,()=>save(id,books))}
}
async function save(id,books){
 Object.assign(S,await api('save',{id,books}));close(sub)
 const control=$('[data-a="save"]',modal)
 if(control){
  control.classList.toggle('saved',books.length>0)
  control.title=control.ariaLabel=translate(books.length?'管理收藏':'加入书单')
 }
 shell();if(['saved','wiki'].includes(mode)){render()}else{
 const bookmark=$$('.card [data-a=save]').find(b=>b.dataset.v===id)
 if(bookmark){bookmark.classList.toggle('saved',!!S.shelf[id]);bookmark.title=bookmark.ariaLabel=translate(S.shelf[id]?'管理收藏':'加入书单')}
 }
 toast(books.length?'已加入收藏书单':'已取消收藏')
}
const templates=[
 ['三维视觉','3D reconstruction, Gaussian splatting, neural rendering, SLAM','cs.CV cs.GR'],
 ['大语言模型','language model, reasoning, agent, alignment, retrieval','cs.CL cs.AI'],
 ['具身智能','robotics, manipulation, embodied, world model, navigation','cs.RO cs.CV'],
 ['训练系统','distributed training, inference, GPU, parallelism, architecture','cs.DC cs.LG cs.NE']]
function bindProfileDrop(host,existingName='',direct=false){
 if(!host)return
 const mark=on=>host.classList.toggle('dropReady',on)
 host.ondragover=e=>{if([...(e.dataTransfer?.types||[])].includes('Files')){e.preventDefault();mark(true)}}
 host.ondragleave=e=>{if(!host.contains(e.relatedTarget))mark(false)}
 host.ondrop=e=>{
  e.preventDefault();mark(false)
  const file=e.dataTransfer?.files?.[0]
  if(file)void importProfileFile(file,existingName,direct)
 }
}
async function importProfileFile(file,existingName='',direct=false,trigger=null){
 if(!file)return
 if(file.size>65536){toast(translate('模板文件为空或过大（上限 64 KB）。'));return}
 const run=async()=>{
  const r=await api('profile_import',{markdown:await file.text(),apply:direct&&!existingName})
  if(r.applied&&r.state){
   Object.assign(S,r.state);close(modal);go('home')
   toast(translate('已导入并切换 · ')+S.user.name)
   return
  }
  edit(existingName||'',r.profile)
  if(!existingName)$('#profile [name=name]')?.focus()
  toast(translate(existingName?'已导入模板内容，核对后保存':r.exists?'画像名称已存在，请修改名称后保存':direct?'请补充画像名称后保存':'已读取模板，核对后点击保存并切换'))
 }
 if(trigger)return busy(trigger,run)
 try{await run()}catch(err){toast(err.message)}
}
function profiles(){
 dialog(modal,'切换研究画像',`<div class="choices">${S.profiles.map(p=>`<div class="row"><button class="grow" data-a="switch" data-v="${esc(p.name)}"><span class="avatar">${esc(p.name[0].toUpperCase())}</span>${esc(p.name)} ${p.name===S.user.name?icon('check'):''}</button>${btn('exportProfile','download','导出模板','',p.name,true)}${btn('edit','pencil','编辑画像','',p.name,true)}</div>`).join('')}</div><div class="pair profileActions">${btn('importProfile','file-text','导入模板 (.md)','btn','__direct__')}${btn('edit','plus','新建研究画像','primary')}</div><div class="dropZone">拖入 .md 模板文件即可快速导入</div>`)
 bindProfileDrop($('.db',modal),'',true)
}
const field=(name,title,value='',placeholder='',attrs='')=>`<label>${esc(title)}<input name="${name}" value="${esc(value)}" placeholder="${esc(placeholder)}" ${attrs}></label>`
function edit(name,draft=null){
 const existing=S.profiles.find(x=>x.name===name)||{}
 const p=draft?{...existing,...draft,name:name||draft.name||''}:existing
 dialog(modal,name?'编辑研究画像':'新建研究画像',`<form id="profile" class="form"><div class="templateRow"><label>从模板开始<select id="template"><option value="">自定义研究方向</option>${templates.map(([k],i)=>opt(i,k)).join('')}</select></label>${btn('importProfile','file-text','导入模板 (.md)','btn',name||'')}</div>
 ${field('name','画像名称',name||p.name||'','例如 机器人感知',name?'readonly':'maxlength="45" required')}
 <label>关注学科</label>${checks(p.cats)}
 <label>研究背景<textarea name="background" rows="2" placeholder="研究经历、代表作、当前项目">${esc(p.background)}</textarea></label>
 ${field('focus','优先解决的问题',p.focus,'例如 metric accuracy, large scale, real time')}
 <small>每行填写英文关键词，用逗号分隔。四项合计 100%，候选不足时由其他方向补足。</small>
 ${['terms','related','broad','hot'].map((k,i)=>`<div class="tier"><label>${['P0 · 核心研究','P1 · 交叉方向','P2 · 基础技术','P3 · 前沿探索'][i]}<textarea name="${k}" rows="${i===0?4:2}" maxlength="3200">${esc(p[k])}</textarea></label><label>占比 %<input type="number" name="weights" min="0" max="100" required value="${Number((p.weights||[55,25,12,8])[i])}"></label></div>`).join('')}
  ${field('authors','重点作者或团队',p.authors,'作者姓名，用逗号分隔')}${field('exclude','过滤关键词',p.exclude,'不想看到的主题')}
 ${field('goal','阅读目标',p.goal,'例如 关注开源代码与复现实验')}<button class="primary">保存并切换</button></form>`)
 let f=$('#profile')
 bindProfileDrop(f,name||'',false)
 $('#template').onchange=e=>{let t=templates[e.target.value];if(!t)return;if(!name)f.elements.name.value=t[0];f.elements.terms.value=t[1]
 const related=['spatial intelligence, world model, 3D generation, embodied AI','multimodal, retrieval, tool use, coding agent','3D perception, SLAM, spatial reasoning, simulation','quantization, attention, memory, long context']
 f.elements.related.value=related[+e.target.value]
 f.elements.broad.value='foundation model, transformer, reinforcement learning, reasoning, inference'
 f.elements.hot.value='breakthrough, open weights, benchmark, state of the art'
 f.elements.focus.value=['metric accuracy, real time, large scale, LiDAR, feed forward','accuracy, reasoning, long context, throughput','real robot, sim to real, generalization','latency, scalability, efficiency, memory footprint'][+e.target.value]
 $$('input[name=cats]',f).forEach(c=>c.checked=t[2].includes(c.value))}
 f.onsubmit=e=>{e.preventDefault();let data=new FormData(f);const extra={};if(draft?.dailyLimit)extra.dailyLimit=draft.dailyLimit;if(draft?.updateAt)extra.updateAt=draft.updateAt
 busy(e.submitter,()=>change({...Object.fromEntries(data),...extra,weights:data.getAll('weights').map(Number),cats:data.getAll('cats'),existing:!!name,edit:true}))}
}
function pickProfileTemplate(target='',trigger=null){
 const direct=target==='__direct__',existingName=direct?'':target
 const input=document.createElement('input')
 input.type='file';input.accept='.md,.markdown,.txt,text/markdown,text/plain'
 input.onchange=()=>{const file=input.files?.[0];if(file)void importProfileFile(file,existingName,direct,trigger)}
 input.click()
}
function exportProfileTemplate(name){
 const p=S.profiles.find(x=>x.name===name)
 if(!p)return
 const w=(p.weights||[55,25,12,8]).join(', '),cats=(p.cats||[]).join(', ')
 const limit=p.dailyLimit||S.config.limit||12,at=p.updateAt||'08:00'
 const text=english()
  ?`# Litora Research Profile Template

## Profile
- Name: ${p.name}
- Subjects: ${cats}
- Daily papers: ${limit}
- Local update time: ${at}
- Weights: ${w}

## Background
${p.background||''}

## Priority topics
${p.focus||''}

## P0 · Core research
${p.terms||''}

## P1 · Related topics
${p.related||''}

## P2 · Foundations
${p.broad||''}

## P3 · Discovery
${p.hot||''}

## Preferred authors or teams
${p.authors||''}

## Excluded keywords
${p.exclude||''}

## Reading goals
${p.goal||''}
`
  :`# Litora 研究画像模板

## 基本信息
- 画像名称: ${p.name}
- 关注学科: ${cats}
- 每日推荐篇数: ${limit}
- 本机更新时间: ${at}
- 方向占比: ${w}

## 研究背景
${p.background||''}

## 优先解决的问题
${p.focus||''}

## P0 · 核心研究
${p.terms||''}

## P1 · 交叉方向
${p.related||''}

## P2 · 基础技术
${p.broad||''}

## P3 · 前沿探索
${p.hot||''}

## 重点作者或团队
${p.authors||''}

## 过滤关键词
${p.exclude||''}

## 阅读目标
${p.goal||''}
`
 const url=URL.createObjectURL(new Blob([text],{type:'text/markdown;charset=utf-8'}))
 const a=document.createElement('a');a.href=url;a.download=(p.name.replace(/[\/:*?"<>|]/g,'_')||'litora-profile')+'.md';a.click()
 setTimeout(()=>URL.revokeObjectURL(url),5000)
 toast(translate('已导出研究画像模板'))
}
async function change(b){Object.assign(S,await api('profile',b));close(modal);go('home');toast('当前画像 · '+S.user.name)}
const presets={
 '自定义 / LiteLLM':['openai','',''],'OpenAI':['openai','https://api.openai.com/v1','gpt-4.1'],
 'Anthropic Claude':['anthropic','https://api.anthropic.com','claude-sonnet-4-5'],
 'Google Gemini':['openai','https://generativelanguage.googleapis.com/v1beta/openai','gemini-2.5-flash'],
 'DeepSeek':['openai','https://api.deepseek.com','deepseek-chat'],
 '通义千问':['openai','https://dashscope.aliyuncs.com/compatible-mode/v1','qwen-plus'],
 'Kimi':['openai','https://api.moonshot.cn/v1','kimi-k2.5'],
 '智谱 GLM':['openai','https://open.bigmodel.cn/api/paas/v4','glm-4.6'],
 '豆包 · 火山方舟':['openai','https://ark.cn-beijing.volces.com/api/v3',''],
 '腾讯混元':['openai','https://api.hunyuan.cloud.tencent.com/v1','hunyuan-turbos-latest'],
 'MiniMax':['openai','https://api.minimaxi.com/v1','MiniMax-M2.5'],
 '百度千帆':['openai','https://qianfan.baidubce.com/v2',''],
 'xAI Grok':['openai','https://api.x.ai/v1','grok-4'],
 'Mistral':['openai','https://api.mistral.ai/v1','mistral-large-latest'],
 'OpenRouter':['openai','https://openrouter.ai/api/v1',''],
 '硅基流动':['openai','https://api.siliconflow.cn/v1',''],
 'Ollama':['ollama','http://localhost:11434','qwen3:8b'],
 'LM Studio':['openai','http://localhost:1234/v1','']}
function settings(){
 const c=S.config
 main.innerHTML=heading('设置','模型、阅读偏好与使用记录')+`<div class="settingsgrid"><form id="provider" class="panel form"><h2>${icon('circuit-board',20)}模型连接</h2>
 <label>服务商<select name="provider">${Object.keys(presets).map(k=>opt(k,k,c.provider)).join('')}</select></label>
 ${field('base','API 地址',c.base,'https://…/v1','type="url" required')}
 ${field('token','API 密钥','',c.keySet?'已配置，留空保留':'本机模型可留空','type="password" autocomplete="new-password"')}
 <label class="check"><input type="checkbox" name="clear">清除已保存的密钥</label>
 <label>可用模型<select id="models"><option>正在读取模型…</option></select></label>
 ${field('model','模型 ID',c.model,'输入模型或部署 ID','required')}
 <small>预设可编辑，请使用账号有权访问的模型 ID。密钥仅保存在本机。</small>
 <div class="schedule">${field('timeout','请求超时（秒）',c.timeout,'','min="5" max="600" type="number" required')}
 <label>界面与助手语言<select name="language">${opt('zh','简体中文',c.language)}${opt('en','English',c.language)}</select></label></div>
 <input type="hidden" name="limit" value="${esc(c.limit)}">
 <label class="check"><input type="checkbox" name="acceleration" ${c.acceleration?'checked':''}>硬件加速（重启后生效，关闭可降低内存占用）</label>
 <div class="right">${btn('aliases','list','刷新模型')}${btn('test','circuit-board','测试已保存连接')}<button class="primary">保存设置</button></div></form>
 <form id="weights" class="panel form"></form>
 <section class="panel form cachePanel"><div class="weighthead"><h2>${icon('hard-drive',20)}论文缓存</h2><strong id="cacheSize" aria-live="polite">…</strong></div>
 <small>未收藏的 PDF、讲解、摘要和缩略图会在 3 天后自动清理。收藏和书单始终保留。</small>
 <div class="row"><small id="cacheInfo"></small>${btn('clearcache','trash-2','清理缓存')}</div></section>
 <section class="panel form workPanel"><h2>${icon('panels-top-left',20)}研究工作台</h2>
 <div class="quickLinks">${btn('profiles','user-round','研究画像 · '+S.user.name)}${btn('nav','rss','管理信息源','','feeds')}${btn('nav','chart-column','Token 用量','','usage')}${btn('daily','refresh-cw','立即更新每日推荐')}</div></section>
 </div><footer class="settingsFoot"><div class="credit"><small>Litora v1.6.3</small></div><small>推荐页会自动调用模型生成中文解读，产生相应的 API 用量。收藏和画像保存在本机。</small></footer>`
 weightEditor();cacheStats()
 let f=$('#provider');f.elements.provider.onchange=e=>{let [kind,base,model]=presets[e.target.value];f.elements.base.value=base;f.elements.model.value=model;f.elements.token.value='';f.elements.token.placeholder=kind==='ollama'?'无需密钥':'请输入此服务的密钥';schedule()}
 let timer
 const schedule=()=>{clearTimeout(timer);f.requestId=(f.requestId||0)+1;$('#models',f).innerHTML=opt('','等待连接');timer=setTimeout(()=>discover(f),800)}
 for(let k of ['token','clear'])f.elements[k].oninput=schedule
 f.elements.base.oninput=()=>{f.requestId++;clearTimeout(timer);$('#models',f).innerHTML=opt('','等待连接')}
 f.elements.base.onchange=schedule
 $('#models').onchange=e=>{if(e.target.value)f.elements.model.value=e.target.value}
 discover(f)
 f.onsubmit=e=>{e.preventDefault();let data=Object.fromEntries(new FormData(f));busy(e.submitter,async()=>{S.config=await api('settings',{...data,kind:presets[data.provider][0]});shell();settings();toast('设置已保存')})}
}
function feeds(){
 main.innerHTML=heading('信息源','各来源独立更新，连接失败时保留上次的数据。',`<div class=actions>${btn('refresh','refresh-cw','全部同步')}${btn('addfeed','plus','添加信息源','primary')}</div>`)+`<div class="panel rows feedslist">${S.feeds.map(f=>`<div class="row"><div class="grow"><b>${esc(f.name)}</b><small>${esc(f.name==='GitHub Trending'?(english()?'New repositories by stars · Official ranking on GitHub':'近 7 天新项目按星标排序 · 原榜单见官网'):f.about||f.url)}</small></div><small class="${f.error?'warn':''}">${esc(f.error||(!f.ts?'尚未同步':f.n+' 条'))} ${f.ts?' · '+new Date(f.ts*1000).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'}):''}</small>${link(f.url,'官网')}${btn('refresh','refresh-cw','同步 '+f.name,'',f.name,true)}${btn('dropfeed','x','删除 '+f.name,'',f.name,true)}</div>`).join('')||blank('还没有信息源','添加 RSS 或恢复内置源。')}</div>${S.removed.length?`<h2 class="restore">已移除的内置源</h2><div class="links">${S.removed.map(n=>btn('restorefeed','plus','恢复 '+n,'',n)).join('')}</div>`:''}`
}
async function usage(ver,period='day'){
 let data=await api('usage');if(ver!==epoch)return
 let rows=data.buckets[period].slice(-30),max=Math.max(1,...rows.map(x=>x.total_tokens))
 main.innerHTML=heading('Token 用量','仅统计本地已记录的请求',btn('nav','arrow-left','设置','','settings'))+tabs([['day','按日'],['month','按月'],['year','按年']],period,'period')+`<div class="panel rows"><h2>${data[period].period}　${data[period].total_tokens.toLocaleString()} tokens</h2>
 ${rows.reverse().map(r=>`<div class="meter"><b>${r.period}</b><div><i style="width:${r.input_tokens*100/max}%"></i><i style="width:${r.output_tokens*100/max}%"></i></div><small>输入 ${r.input_tokens} · 输出 ${r.output_tokens} · ${r.requests} 次</small></div>`).join('')}</div>`
}
function searchForm(home=false){
 const hint=english()?'Title, topic, author, DOI or arXiv ID':'标题、关键词、作者、DOI 或 arXiv ID'
 return `<form id="search" role="search">${icon('search',17)}<input type="search" aria-label="搜索论文" placeholder="${hint}" maxlength="320" required value="${esc(term)}">
 <select aria-label="搜索范围">${opt('web','全网',online?'web':'local')}${opt('local','本地',online?'web':'local')}</select>
 ${home?'<kbd>Ctrl K</kbd>':''}<button type="submit" class="square" aria-label="搜索论文" title="搜索论文">${icon('arrow-right',17)}</button></form>`
}
function bindSearch(){
 const f=$('#search'),input=$('input',f),scope=$('select',f)
 if(CSS.supports('appearance','base-select')){
  for(const item of scope.options)item.insertAdjacentHTML('afterbegin',icon(item.value==='web'?'globe':'hard-drive',15))
 }
 scope.onchange=()=>{
  online=scope.value==='web'
  if(mode==='search'&&input.value.trim())go('search','',input.value.trim())
 }
 f.onsubmit=e=>{
  e.preventDefault()
  const query=input.value.trim()
  if(query)go('search','',query)
 }
 input.onsearch=()=>{if(!input.value&&mode==='search')go('home')}
}
function searchRow(p){
 const saved=!!S.shelf[p.id],names=(p.authors||[]).slice(0,5).join(' · ')
 return `<article class="card result" data-id="${esc(p.id)}"><div class="resultBody">
 <div class="resultMeta">${esc((p.sources||[]).join(' · '))}${p.date?'<time>'+esc(p.date.slice(0,10))+'</time>':''}${p.pdf_url?'<span>PDF</span>':''}</div>
 <h2><button data-a="paper" data-v="${esc(p.id)}">${esc(p.title)}</button></h2>
 ${names?'<p>'+esc(names)+'</p>':''}${p.snippet?'<p class="snippet">'+esc(p.snippet)+'</p>':''}</div>
 ${btn('save','bookmark',saved?'管理收藏':'加入书单',saved?'saved':'',p.id,true)}</article>`
}
let searchLimit=24,searchFormat='list'
function drawResults(){
 const grid=$('#cards')
 if(searchFormat==='grid'){
  drawCards();grid.className='cards grid'
 }else{
  resetCovers()
  grid.className='cards results'
  grid.innerHTML=shown.map(searchRow).join('')
 }
}
function searchPage(ver){
 searchLimit=24
 shown=[]
 main.innerHTML=heading('论文搜索',english()?'Search by topic, title, author or identifier':'支持关键词、完整标题、作者、DOI 和 arXiv 编号')+
 searchForm()+`<div class="toolbar"><div id="searchStatus" role="status"></div><div class="switch">${btn('view','list','列表视图',searchFormat==='list'?'active':'','list',true)}${btn('view','layout-grid','网格视图',searchFormat==='grid'?'active':'','grid',true)}</div></div>
 <div id="searchHelp"></div><div id="cards">${loading()}</div><div id="more"></div>`
 bindSearch()
 return results(ver)
}
async function results(ver,retry=false,more=false){
 clearTimeout(poll)
 const limit=searchLimit
 const r=await api('search',{q:term,online,limit,retry,more})
 if(ver!==epoch||limit!==searchLimit)return
 const en=english(),waiting=r.pending.length>0
 const count=en?r.total+' results':r.total+' 条结果'
 const update=waiting?(en?'Searching ':'正在搜索 ')+r.pending.join(' · '):''
 const status=$('#searchStatus')
 status.textContent=[count,r.expanded,update||r.done.join(' · ')].filter(Boolean).join('  ·  ')
 status.classList.toggle('waiting',waiting)
 $('#searchHelp').innerHTML=r.failed.length?`<div class="lookupWarn"><span>${esc(r.failed.join(' · '))} ${en?'unavailable':'暂时不可用'}</span>${waiting?'':btn('retrySearch','refresh-cw','重试')}</div>`:''
 const changed=r.rows.length!==shown.length||r.rows.some((p,i)=>p.id!==shown[i].id||p.sources?.join()!==shown[i].sources?.join())
 shown=r.rows
 if(!shown.length){
  if(waiting)$('#cards').innerHTML=loading(en?'Searching academic indexes…':'正在检索学术数据库…')
  else{
   const offline=online&&!r.done.length&&r.failed.length
   $('#cards').innerHTML=blank(offline?(en?'Sources unavailable':'暂时无法连接学术数据库'):'暂无匹配内容',
    en?'Try fewer keywords or paste a DOI or arXiv ID.':'试试更短的关键词，或粘贴 DOI、arXiv 编号或论文链接。',
    !online?btn('searchWeb','globe','全网搜索','primary'):'')
  }
 }else if(changed)drawResults()
 $('#more').innerHTML=shown.length<r.total?btn('more','chevron-down','加载更多'):!waiting&&r.more?btn('continueSearch','globe','继续联网检索'):''
 if(waiting)poll=setTimeout(()=>results(ver).catch(e=>{if(ver===epoch)toast(e.message)}),480)
}
let calendarObserver
function drawDeadlines(events,initial){
 calendarObserver?.disconnect()
 const host=$('#calendarBody'),fmt=new Intl.DateTimeFormat(undefined,{dateStyle:'medium',timeStyle:'medium'})
 if(!events.length){host.innerHTML=blank('暂无会议','请稍后重试');return}
 host.innerHTML='<div class="rows panel"></div><button class="full"></button>'
 const rows=host.firstElementChild,more=host.lastElementChild
 let next=0
 function append(){
  if(!host.isConnected)return
  const batch=events.slice(next,next+(next?36:Math.max(36,initial)))
  rows.insertAdjacentHTML('beforeend',batch.map(x=>`<div class="row"><div class="grow"><b>${esc(x.name)} · ${esc(x.deadline_label)}</b><small>${fmt.format(new Date(x.deadline_utc))} ${x.estimated?' · 预计':''}　${esc(x.location)}</small></div><span class="tag">剩余 ${Math.ceil(x.remaining_seconds/86400)} 天</span>${link(x.official_url,'官网')}</div>`).join(''))
  next+=batch.length
  if(next>=events.length){calendarObserver.disconnect();more.remove()}
  else more.textContent=english()?'Show more deadlines':'加载更多日程'
 }
 more.onclick=append
 calendarObserver=new IntersectionObserver(items=>{if(items.some(x=>x.isIntersecting))append()},{root:main,rootMargin:'600px'})
 calendarObserver.observe(more)
 append()
}
async function calendar(ver,refresh=false){
 const en=english()
 let wait=false
 do{
  const r=await api('deadlines',{refresh:refresh&&!wait,wait}).catch(e=>{
   if(ver===epoch&&$('#calendarBody')){
    const b=$('[data-a=calendarRefresh]')
    b.disabled=false;b.classList.remove('busy');$('.caption',main).textContent=e.message
    return null
   }
   throw e
  })
  if(ver!==epoch||!r)return
  if(r.unchanged)continue
  const stamp=r.fetched_at?new Date(r.fetched_at).toLocaleString():''
  const status=r.pending?(en?'Updating…':'正在更新…'):r.failed?(en?'Update failed':'更新失败'):''
  const subtitle=['CCFDDL',stamp?(en?'Updated ':'更新于 ')+stamp:'',status,en?'Local time · Verify deadlines on the conference site':'本机时间 · 截止日期以会议官网为准'].filter(Boolean).join('  ·  ')
  if(!$('#calendarBody')){
   main.innerHTML=heading('会议日历','',btn('calendarRefresh','refresh-cw','刷新','glass-refresh'))+'<div id="calendarBody"></div>'
  }
  $('.caption',main).textContent=subtitle
  const button=$('[data-a=calendarRefresh]'),host=$('#calendarBody')
  button.disabled=r.pending
  button.classList.toggle('busy',r.pending)
  const label=translate(r.failed?'重试':'刷新')
  button.lastChild.textContent=label
  button.title=button.ariaLabel=label
  if(r.fetched_at){
   if(host.dataset.version!==r.fetched_at){
    const anchor=$('.row',host)?.getBoundingClientRect().top
    const visible=anchor!=null&&anchor<0?[...host.querySelectorAll('.row')].find(n=>n.getBoundingClientRect().bottom>0):null
    const pos=visible?.getBoundingClientRect().top
    const count=visible?host.querySelectorAll('.row').length:0
    host.dataset.version=r.fetched_at
    drawDeadlines(r.events,count)
    if(visible){
     const row=[...host.querySelectorAll('.row')].find(n=>n.querySelector('.grow').textContent===visible.querySelector('.grow').textContent)
     if(row)main.scrollTop+=row.getBoundingClientRect().top-pos
    }
   }
  }else host.innerHTML=r.pending?loading(en?'Loading the first calendar…':'首次获取会议日程…'):blank('暂时无法加载',en?'Check your connection and retry.':'请检查网络后重试。')
  wait=r.pending
 }while(wait)
}

async function wiki(ver){
 let {nodes,edges}=await api('graph');if(epoch!==ver)return
 main.innerHTML=heading('知识星图',nodes.length+' 个节点 · '+edges.length+' 条关联',btn('rebuild','refresh-cw','更新 Wiki'))+
 `<div class="galaxy"><canvas aria-label="论文、推荐批次和书单关系图"></canvas><div class="gtools">${btn('zoom','plus','放大','','1.25',true)}${btn('zoom','minus','缩小','','0.8',true)}${btn('zoom','scan','居中','','0',true)}</div>
 <div class="key"><i></i>论文<i></i>推荐批次<i></i>书单</div><div class="finder"><input type="search" id="find" placeholder="查找知识节点" aria-label="查找知识节点"><div id="hits"></div></div></div>`
 if(!nodes.length){$('.galaxy').innerHTML=blank('星图从一篇收藏开始','收藏论文后，它会和所属的书单相连。',btn('nav','compass','发现论文','primary','home'));return}
 let cv=$('canvas'),ctx=cv.getContext('2d'),w,h,dpr=Math.min(devicePixelRatio,2),z=1,x=0,y=0,pointer=null,hover=null,frame=0
 let map=new Map(nodes.map(n=>[n.id,n])),adj=new Map(nodes.map(n=>[n,[]])),pairs=[]
 for(let [a,b] of edges){let l=map.get(a),r=map.get(b);if(l&&r){adj.get(l).push(r);adj.get(r).push(l);pairs.push([l,r])}}
 const hubs=nodes.filter(n=>['trajectory','book'].includes(n.kind)||adj.get(n).length>=6)
 const groups=hubs.length?hubs:[nodes[0]]
 groups.forEach((n,i)=>{let a=i*2.4,r=groups.length===1?0:Math.sqrt((i+.2)/groups.length);n.x=315*r*Math.cos(a);n.y=215*r*Math.sin(a);n.big=true})
 let counts=new Map()
 nodes.filter(n=>!n.big).forEach((n,i)=>{let parent=adj.get(n).find(v=>v.big)||groups[i%groups.length],index=counts.get(parent)||0;counts.set(parent,index+1)
 let a=index*2.4+i*.04,r=36+Math.sqrt(index)*17;n.x=parent.x+r*Math.cos(a);n.y=parent.y+r*Math.sin(a)})
 for(let k=0;k<22;k++)for(let i=0;i<nodes.length;i++)for(let j=i+1;j<nodes.length;j++){
  let a=nodes[i],b=nodes[j],dx=a.x-b.x,dy=a.y-b.y;if(Math.abs(dx)>38||Math.abs(dy)>38)continue
  let d=Math.hypot(dx,dy)||1,f=Math.max(0,(a.big||b.big?35:24)-d)*.4/d
  a.x+=dx*f;a.y+=dy*f;b.x-=dx*f;b.y-=dy*f
 }
 const color=n=>n.kind==='book'?'#60e5cf':n.big?'#af91ff':n.kind==='saved'?'#7ff4dc':'#80baff'
 function draw(){
  frame=0;ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h)
  for(let i=1;i<350;i++){ctx.fillStyle='rgba(173,198,255,'+(i%7+1)/27+')';ctx.fillRect((i*7919%991)/991*w,(i*i*1193%997)/997*h,1.2,1.2)}
  ctx.translate(w/2+x,h/2+y);ctx.scale(z,z)
  let near=hover?adj.get(hover):[]
  for(let [a,b] of pairs){ctx.strokeStyle=hover===a||hover===b?'#9ec8ff':hover?'#363d6344':'#718cd966';ctx.lineWidth=1/z;ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke()}
  for(let n of nodes){
   ctx.globalAlpha=hover&&hover!==n&&!near.includes(n)?.33:1
   ctx.fillStyle=color(n);ctx.shadowColor=color(n);ctx.shadowBlur=n.big?20:10
   ctx.beginPath();ctx.arc(n.x,n.y,(n.big?7:3.4)+(hover===n?2:0),0,Math.PI*2);ctx.fill();ctx.shadowBlur=0
   if(n.big||n===hover||z>2.4){
    ctx.font=(12/z)+'px Inter, sans-serif';ctx.fillStyle='#dfe8ff';ctx.textAlign='center'
    ctx.fillText(n===hover?n.title.slice(0,65):n.title.replace(/Daily push push_(\d{4})(\d\d)(\d\d)_(\d\d)(\d\d).*/,'$2/$3 · $4:$5').slice(0,18),n.x,n.y+23/z)
   }
  }ctx.globalAlpha=1
 }
 function paint(){if(!frame)frame=requestAnimationFrame(draw)}
 function fit(){w=cv.clientWidth;h=cv.clientHeight;cv.width=w*dpr;cv.height=h*dpr;x=y=0;z=Math.max(.2,Math.min(w/(2*Math.max(...nodes.map(n=>Math.abs(n.x)))+65),h/(2*Math.max(...nodes.map(n=>Math.abs(n.y)))+90)));paint()}
 function zoom(f,px=0,py=0){if(!f)return fit();let next=Math.min(6,Math.max(.15,z*f));x=px-(px-x)*next/z;y=py-(py-y)*next/z;z=next;paint()}
 $$('.gtools button').forEach(el=>el.onclick=()=>zoom(+el.dataset.v))
 cv.onwheel=e=>{e.preventDefault();zoom(e.deltaY>0?.89:1.12,e.offsetX-w/2,e.offsetY-h/2)}
 function hit(e){return nodes.find(n=>Math.hypot(n.x*z+x+w/2-e.offsetX,n.y*z+y+h/2-e.offsetY)<12)}
 cv.onpointerdown=e=>{pointer={x:e.offsetX,y:e.offsetY,hit:hit(e),moved:false};cv.setPointerCapture(e.pointerId)}
 cv.onpointermove=e=>{if(pointer){let dx=e.offsetX-pointer.x,dy=e.offsetY-pointer.y;if(Math.abs(dx)+Math.abs(dy)>2)pointer.moved=true
  if(pointer.hit){pointer.hit.x+=dx/z;pointer.hit.y+=dy/z}else{x+=dx;y+=dy}pointer.x=e.offsetX;pointer.y=e.offsetY
 }else{hover=hit(e);cv.style.cursor=hover?'pointer':'grab'}paint()}
 cv.onpointerup=()=>{if(pointer?.hit&&!pointer.moved)openNode(pointer.hit);pointer=null}
 cv.onpointercancel=()=>pointer=null
 cv.onpointerleave=()=>{hover=null;paint()}
 function openNode(n){if(n.kind==='saved')return paper(n.id.slice(5)).catch(e=>toast(e.message))
  dialog(modal,'知识节点',`<h2>${esc(n.title)}</h2><div class="prose">${prose(n.body)}</div><h3>相邻节点</h3><div class="choices">${adj.get(n).map(v=>btn('node','orbit',v.title,'',v.id)).join('')}</div>`)
  $$('[data-a=node]',modal).forEach(el=>el.onclick=()=>openNode(map.get(el.dataset.v)))}
 let input=$('#find')
 function results(){let q=input.value.toLowerCase(),hits=nodes.filter(n=>(n.title+' '+n.body).toLowerCase().includes(q)).slice(0,30)
 $('#hits').innerHTML=hits.map(n=>btn('node','orbit',n.title,'',n.id)).join('')||'<small>无匹配节点</small>'
 $$('#hits button').forEach(el=>el.onclick=()=>{let n=map.get(el.dataset.v);hover=n;x=-n.x*z;y=-n.y*z;paint();openNode(n)})}
 input.onfocus=input.oninput=results
 let ro=new ResizeObserver(fit);ro.observe(cv);fit();graphCleanup=()=>{ro.disconnect();cancelAnimationFrame(frame)}
}
function assistant(id){
 const content=`<div class="chatShell"><div class="chatTools"><small class="chatScope"></small>${btn('history','clock-3','聊天记录','','',true)}${btn('newChat','plus','新对话','','',true)}</div><div class="chatArchive" hidden><input type="search" aria-label="搜索聊天记录" placeholder="搜索标题、论文或消息"><div class="chatList"></div></div><div class="conversation"></div><form id="chat"><textarea maxlength="4000" aria-label="问题" required rows="2"></textarea><button class="primary" aria-label="发送">${icon('send-horizontal')}</button></form></div>`
 if(id&&$('#reading')){
  const launch=$('.floatAsk')
  if(!launch)return
  launch.hidden=true
  launch.setAttribute('aria-expanded','true')
  if($('#dock')){
   const panel=$('#dock')
   panel.hidden=false;placeFloat(panel)
   $('textarea',panel).focus({preventScroll:true});return
  }
  $('#reading').insertAdjacentHTML('beforeend',`<aside id="dock" aria-label="论文助手"><div class="docktitle" title="拖动小窗">${icon('sparkles')}<b>论文助手</b>${btn('growchat','maximize-2','放大小窗','','',true)}${btn('undock','minus','收起助手','','',true)}</div>${content}</aside>`)
  const panel=$('#dock')
  floatDrag(panel,$('.docktitle',panel));placeFloat(panel)
 }else dialog(sub,'智能助手',content,'chatbox')
 let root=id?$('#dock'):sub,area=$('.conversation',root),form=$('#chat',root),field=$('textarea',form)
 const bar=$('.chatTools',root),drawer=$('.chatArchive',root),list=$('.chatList',drawer),search=$('input',drawer)
 const scope=$('.chatScope',root),back=$('[data-a=history]',root),send=form.lastElementChild
 const source=()=>meta?.source|| (meta?.paper?'论文助手':meta?'智能助手':id?'回答基于这篇论文的本地 PDF':'结合当前画像的 Wiki 和收藏回答')
 let meta=null,before=null,revision=0,timer,offset=0
 const conversations=(op,data={})=>api('chats',{op,...data})
 const control=(a,i,t,v='')=>btn(a,i,t,'',v,true)
 const currentPaper=()=>meta?meta.paper:id
 function tools(){
  const text=source()
  scope.textContent=translate(text);scope.title=translate(text)
  field.placeholder=translate(currentPaper()?'这篇论文的方法有哪些局限？':'向 Litora 提问…')
 }
 function showList(open){
  drawer.hidden=!open
  area.hidden=form.hidden=open
  back.setAttribute('aria-expanded',String(open))
  back.innerHTML=icon(open?'arrow-left':'clock-3')
  back.title=back.ariaLabel=translate(open?'返回对话':'聊天记录')
  if(open){scope.textContent=translate('聊天记录');search.focus();search.value='';loadList()}
  else{revision++;clearTimeout(timer);tools();field.focus({preventScroll:true})}
 }
 function bubble(t){
  return `<div class="bubble ${t.role} prose">${prose(t.content)}${(t.refs||[]).map(x=>btn('chatCite','file-text','第 '+x.page+' 页','cite',x.page)).join('')}</div>`
 }
 function display(r){
  meta=r.meta||null;before=r.before
  area.innerHTML=(before?btn('earlier','','查看更早消息'):'')+(r.messages||[]).map(bubble).join('')
  field.value='';showList(false)
  area.scrollTop=area.scrollHeight
 }
 async function loadList(more=false){
  const seq=++revision
  if(!more){offset=0;list.innerHTML=loading()}
  try{
   const r=await conversations('list',{q:search.value,offset})
   if(seq!==revision)return
   if(!more)list.replaceChildren()
   $('[data-a=olderChats]',list)?.remove()
   for(const x of r.rows){
    const time=new Date(x.updated*1000).toLocaleDateString()
    const subtitle=time+' · '+(x.source||translate(x.paper?'论文助手':'智能助手'))
    list.insertAdjacentHTML('beforeend',`<div class="chatEntry ${x.id===meta?.id?'selected':''}"><button data-a="resume" data-v="${x.id}"><b>${esc(x.title)}</b><small title="${esc(subtitle)}">${esc(subtitle)}</small></button>${control('renameChat','pencil','重命名',x.id)}${control('deleteChat','trash-2','删除',x.id)}</div>`)
   }
   offset+=r.rows.length
   if(r.more)list.insertAdjacentHTML('beforeend',btn('olderChats','','更多对话','full'))
   if(!offset)list.innerHTML='<small class="noChats">'+translate(search.value?'没有匹配的对话':'暂无聊天记录')+'</small>'
  }catch(e){if(seq===revision)list.textContent=e.message}
 }
 search.oninput=()=>{revision++;clearTimeout(timer);timer=setTimeout(()=>loadList(),160)}
 function edit(el,remove){
  const row=el.closest('.chatEntry'),v=el.dataset.v
  const title=$('b',row).textContent
  const form=document.createElement('form')
  form.className='chatEdit'
  form.innerHTML=(remove?'<small>'+translate('删除此对话及全部消息？')+'</small>':'<input required maxlength="100" aria-label="'+translate('对话标题')+'" value="'+esc(title)+'">')+btn('cancelChat','x','取消','',v,true)+'<button class="'+(remove?'danger':'primary')+'">'+translate(remove?'确认删除':'保存')+'</button>'
  row.replaceWith(form)
  $('input',form)?.select()
  form.onsubmit=e=>{
   e.preventDefault()
   busy(e.submitter,async()=>{
    const title=$('input',form)?.value.trim()
    await conversations(remove?'delete':'rename',{thread:v,title})
    if(remove&&meta?.id===v){meta=null;before=null;area.replaceChildren();field.value=''}
    await loadList()
   })
  }
 }
 root.querySelector('.chatShell').onclick=async e=>{
  const el=e.target.closest('button[data-a]');if(!el)return
  const {a,v}=el.dataset
  if(a==='history')showList(drawer.hidden)
  if(a==='newChat')display({})
  if(a==='olderChats')await busy(el,()=>loadList(true))
  if(a==='cancelChat')loadList()
  if(a==='renameChat'||a==='deleteChat')edit(el,a==='deleteChat')
  if(a==='resume')await busy(el,async()=>{
   const seq=++revision
   const r=await conversations('open',{thread:v})
   if(seq===revision)display(r)
  })
  if(a==='earlier')await busy(el,async()=>{
   const r=await conversations('open',{thread:meta.id,before})
   if(meta?.id!==r.meta.id||!el.isConnected)return
   const height=area.scrollHeight
   before=r.before
   el.insertAdjacentHTML('afterend',r.messages.map(bubble).join(''))
   if(!before)el.remove()
   area.scrollTop+=area.scrollHeight-height
  })
  if(a==='chatCite'&&currentPaper())await busy(el,async()=>{
   const key=currentPaper()
   if(sub.open)close(sub)
   if(current!==key||!$('#pdf'))await paper(key,false,true)
   await $('#pdf')?.ready
   if(current!==key)return
   if($('#dock'))foldChat()
   if(innerWidth<760)togglePdf(true)
   const page=$('.page[data-n="'+v+'"]')
   if(page)page.scrollIntoView({block:'start'})
   else toast(translate('请先打开原论文 PDF。'))
  })
 }
 function lock(value){
  for(const b of $$('button',bar))b.disabled=value
  send.disabled=value
 }
 tools();lock(true)
 conversations('latest',{paper:id}).then(r=>{if(form.isConnected&&r.meta)display(r)}).catch(e=>toast(e.message)).finally(()=>lock(false))
 field.focus({preventScroll:true})
 field.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();if(!send.disabled)form.requestSubmit(send)}}
 form.onsubmit=e=>{
  e.preventDefault()
  const question=field.value.trim()
  if(!question||send.disabled)return
  busy(send,async()=>{
   lock(true);field.value=''
   area.insertAdjacentHTML('beforeend',bubble({role:'user',content:question})+loading('正在查阅…'))
   area.scrollTop=area.scrollHeight
   try{
    const r=await api('ask',{id:currentPaper(),question,thread:meta?.id})
    meta=r.meta
    const bottom=area.scrollHeight-area.scrollTop-area.clientHeight<80
    area.lastElementChild.remove()
    area.insertAdjacentHTML('beforeend',bubble({role:'assistant',content:r.answer,refs:r.citations}))
    if(bottom)area.scrollTop=area.scrollHeight
    tools()
    window.chrome?.webview?.postMessage('answer:'+r.answer.slice(0,64))
   }catch(e){
    area.lastElementChild?.remove();area.lastElementChild?.remove()
    field.value=question+(field.value?'\n'+field.value:'');throw e
   }finally{lock(false)}
  })
 }
}
async function refresh(name){
 if(syncing)return
 syncing=true;shell()
 try{let r=await api('refresh',{source:name});S.feeds=r.feeds;let errors=S.feeds.filter(f=>f.error&&(!name||f.name===name))
 if(!['wiki','settings','usage','calendar'].includes(mode)&&!modal.open)await render()
 toast(errors.length?'同步完成，'+errors.map(x=>x.name+' '+x.error).join('、'):'同步完成')}
 finally{syncing=false;shell()}
}
document.addEventListener('click',async e=>{
 const el=e.target.closest('button[data-a]');if(!el||el.disabled)return
 let a=el.dataset.a,v=el.dataset.v,d=el.closest('dialog')
 try{switch(a){
 case 'menu':document.body.classList.toggle('menu');break
 case 'nav':go(v);break
 case 'source':go('source',v);break
 case 'view':if(mode==='search'){searchFormat=v;if(shown.length)drawResults()}else{format=v;localStorage.setItem('format',v);$('#cards').className='cards '+format}$$('.switch button').forEach(n=>n.classList.toggle('active',n===el));break
 case 'filter':filter=v;render();break
 case 'radarWindow':radarWindow=v;main.scrollTop=0;await render();break
 case 'radarNew':main.scrollTop=0;await render();break
 case 'radarRefresh':await watchRadar(epoch,'refresh');break
 case 'searchWeb':online=true;render();break
 case 'continueSearch':searchLimit+=24;await busy(el,()=>results(epoch,false,true));break
 case 'retrySearch':await busy(el,()=>results(epoch,true));break
 case 'calendarRefresh':if(!el.disabled)await calendar(epoch,true);break
 case 'more':await busy(el,()=>{if(mode!=='search')return feed(epoch,true);searchLimit+=24;return results(epoch)});break
 case 'close':close(d);break
 case 'retry':render();break
 case 'paper':await paper(v);break
 case 'overview':await busy(el,async()=>{let r=await api('overview',{id:v});if(current===v&&$('#overview'))$('#overview').innerHTML='<small>仅依据来源摘要 · 未核对 PDF 全文</small>'+prose(r.text)});break
 case 'generate':await busy(el,()=>paper(v,true));break
 case 'openReading':await busy(el,()=>paper(v,false,true));break
 case 'backSummary':await paper(v);break
 case 'togglePdf':togglePdf(!$('#reading').classList.contains('pdfOpen'));break
 case 'readtab':
 togglePdf(false)
 $('#reading').dataset.tab=v;$$('.rd-top .tabs button').forEach(n=>n.classList.toggle('active',n===el))
 for(let k of ['brief','abstract'])$('#'+k).hidden=v!==k
 $('#text').scrollTop=0;break
 case 'reloadpdf':pages(current);break
 case 'cite':if(el.closest('#dock'))foldChat();if(d===sub)close(sub);if(innerWidth<760)togglePdf(true);$('.page[data-n="'+v+'"]')?.scrollIntoView({block:'start'});break
 case 'download':{
 let r=await api('paper',{id:current}),url=URL.createObjectURL(new Blob([r.markdown],{type:'text/markdown;charset=utf-8'}))
 let a=document.createElement('a');a.href=url;a.download=(r.paper.acronym||'Litora')+'.md';a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);break}
 case 'probe':await busy(el,async()=>{let r=await api('video',{id:v});if(!r.video&&!r.watch)return toast('未找到可验证的公开视频');if(current!==v||!$('#film'))return;$('#film').innerHTML=r.video?`<video controls src="${safe(r.video)}"></video>`:link(r.watch,'观看演示');$('#film').scrollIntoView({block:'nearest'})});break
 case 'why':{
  const p=shown.find(x=>x.id===v)
  if(!p)break
  const tier=['核心研究','交叉方向','基础技术','前沿探索'][+p.tier?.slice(1)]||''
  dialog(modal,'推荐理由与反馈',`<div class="form feedback"><b>${esc(p.title)}</b>
   <span>${esc(translate(tier))}</span><div class="signals">${p.reason.split(/ · |, /).map(t=>`<span>${esc(translate(t))}</span>`).join('')}</div>
   <small>反馈只影响当前画像，从下一批推荐开始生效。</small>
   <div class="links">${btn('prefer','plus','多推荐这类',p.feedback===1?'primary':'',p.id)}${btn('avoid','minus','减少这类',p.feedback===-1?'primary':'',p.id)}${p.feedback?btn('undoFeedback','rotate-ccw','撤销反馈','',p.id):''}</div></div>`)
  break
 }
 case 'prefer':case 'avoid':case 'undoFeedback':
  await busy(el,async()=>{
   const p=shown.find(x=>x.id===v)
   const r=await api('feedback',{id:v,value:a==='prefer'?1:a==='avoid'?-1:0})
   if(p)p.feedback=r.value
   $$('.card [data-a=why]').find(x=>x.dataset.v===v)?.classList.toggle('lit',!!r.value)
   close(modal);toast(r.value?'已记录偏好，下一批推荐生效':'已撤销反馈')
  });break
 case 'books':manageBooks();break
 case 'renameBook':editBook(v,false);break
 case 'deleteBook':editBook(v,true);break
 case 'save':savedDialog(v);break
 case 'unsave':await busy(el,()=>save(v,[]));break
 case 'profiles':profiles();break
 case 'switch':await busy(el,()=>change({name:v}));break
 case 'edit':edit(v);break
 case 'importProfile':pickProfileTemplate(v,el);break
 case 'exportProfile':exportProfileTemplate(v);break
 case 'clearcache':
 dialog(modal,'清理缓存',`<p>清理所有画像中未收藏的论文缓存？已收藏的文件、书单和研究画像会保留。</p><p>清理后，当前推荐的讲解需手动重新生成。正在处理的文件会跳过。</p><div class="right">${btn('close','','取消')}${btn('purge','trash-2','确认清理','primary')}</div>`);break
 case 'purge':await busy(el,async()=>{cacheEpoch++;const result=await api('cache',{operation:'clear'});close(modal);readingStates={};await cacheStats();toast(translate('已清理')+' '+byteSize(result.bytes)+(result.skipped?' · '+translate('部分文件正在使用'):''))});break
 case 'rotate':await busy(el,async()=>{rotating=true;main.scrollTop=0;await render()});break
 case 'addfeed':addFeed();break
 case 'restorefeed':await busy(el,()=>subscription({name:v,restore:true}));break
 case 'dropfeed':dialog(modal,'删除信息源',`<p>${esc(v)}</p><p>停止同步此来源，保留已有的收藏与讲解。</p>${btn('confirmdrop','x','确认删除','primary',v)}`);break
 case 'confirmdrop':await busy(el,()=>subscription({name:v,remove:true}));break
 case 'undock':foldChat();break
 case 'growchat':{
  const panel=$('#dock'),large=panel.classList.toggle('large')
  el.innerHTML=icon(large?'minimize-2':'maximize-2')
  el.title=el.ariaLabel=translate(large?'缩小窗口':'放大小窗')
  placeFloat(panel);break
 }
 case 'refresh':await busy(el,()=>refresh(v));break
 case 'period':await usage(epoch,v);break
 case 'ask':assistant(v);break
 case 'test':await busy(el,async()=>toast((await api('test')).message));break
 case 'aliases':await busy(el,()=>discover($('#provider'),true));break
 case 'rebuild':await busy(el,async()=>{await render();toast('Wiki 已更新')});break
 case 'daily':await busy(el,async()=>{await api('daily');toast('每日任务已结束')});break
 }}catch(err){toast(err.message)}
})
document.addEventListener('keydown',e=>{if(e.key==='Escape')document.body.classList.remove('menu')
 if((e.ctrlKey||e.metaKey)&&e.key==='k'&&!modal.open&&!sub.open){e.preventDefault();if(!$('#search'))go('home');$('#search input').focus();$('#search input').select()}})
async function boot(){
 try{S=await api('boot');shell()
 await render()}
 catch(err){main.innerHTML=blank('无法连接本地服务',err.message,btn('retry','refresh-cw','重新连接'));$('button',main).onclick=e=>{e.stopPropagation();boot()}}
}
boot()

function prepLabel(v){
 if(v==='ready')return ''
 if(v==='pending')return '解读中'
 return v&&v!=='idle'?'待重试':''
}
function watchReadings(ver){
 clearTimeout(poll)
 let ids=Object.keys(readingStates).filter(k=>readingStates[k]==='pending')
 if(!ids.length)return
 poll=setTimeout(async()=>{
  try{
   const states=await api('progress',{ids:ids.slice(0,24)})
   if(ver!==epoch)return
   Object.assign(readingStates,states)
   for(const card of $$('.card[data-id]')){
    const el=$('.prep',card)
    if(!el||!states[card.dataset.id]||states[card.dataset.id]==='pending')continue
    el.textContent=prepLabel(readingStates[card.dataset.id])
    if(states[card.dataset.id]==='ready'&&!$('.poster',card)){
     card.coverStarted=false
     card.paperData.prepared=true
     previewObserver?.observe(card)
    }
   }
   if(current&&$('#preparing')&&states[current]&&states[current]!=='pending'){
    const dock=$('#dock'),tab=$('#reading')?.dataset.tab
    await paper(current)
    if(dock&&$('#reading')){
     $('#reading').append(dock)
     $('.floatAsk').hidden=!dock.hidden
     $('.floatAsk').setAttribute('aria-expanded',String(!dock.hidden))
     if(!dock.hidden)placeFloat(dock)
    }
    if(tab&&tab!=='brief')$('[data-a=readtab][data-v="'+tab+'"]')?.click()
   }
  }catch(err){if(ver===epoch)toast(err.message)}
  if(ver===epoch)watchReadings(ver)
 },4500)
}
function addFeed(){
 dialog(modal,'添加信息源',`<form class="form" id="addfeed">${field('name','信息源名称','','例如 arXiv 信息检索','required maxlength="45"')}
 ${field('url','RSS / Atom 地址','','https://rss.arxiv.org/rss/cs.IR','type="url" required')}<small>仅支持公开 HTTPS 订阅。添加前会验证内容。</small><button class="primary">验证并添加</button></form>`)
 $('#addfeed').onsubmit=e=>{e.preventDefault();busy(e.submitter,()=>subscription(Object.fromEntries(new FormData(e.target))))}
}
async function subscription(b){
 Object.assign(S,await api('subscription',b))
 if(modal.open)close(modal)
 shell();await render();toast(b.remove?'已删除信息源':'已添加信息源')
 if(b.restore)await refresh(b.name)
}
async function checkEdition(){
 if(mode==='radar'&&$('#radarStatus')&&!document.hidden){void watchRadar(epoch,'check');return}
 if(!S.user||mode!=='home'||modal.open||syncing||document.hidden)return
 try{
  const ver=epoch,r=await api('revision')
  if(ver===epoch&&r.revision!==feedVersion&&!modal.open){
   S=await api('boot');shell();await render();toast('今日推荐已更新')
  }
 }catch{}
}
setInterval(()=>{if(mode!=='radar')checkEdition()},15000)
document.addEventListener('visibilitychange',checkEdition)
window.addEventListener('focus',checkEdition)

async function discover(f,explicit=false){
 if(!f?.isConnected)return
 const select=$('#models',f),data=Object.fromEntries(new FormData(f)),kind=presets[data.provider][0]
 const ticket=f.requestId=(f.requestId||0)+1
 select.disabled=true
 if(!data.base||data.clear||(!explicit&&!data.token&&(!S.config.keySet||data.base.replace(/\/$/,'')!==S.config.base.replace(/\/$/,''))&&!/^https?:\/\/(?:localhost|127\.0\.0\.1|\[::1\])(:|\/|$)/i.test(data.base))){
  select.innerHTML=opt('','请填写地址与密钥');return
 }
 select.innerHTML=opt('','正在读取模型…')
 try{
  const {models}=await api('aliases',{...data,kind})
  if(ticket!==f.requestId||!f.isConnected)return
  const types={chat:'对话',embedding:'向量',image:'图像',audio:'音频',rerank:'其他',other:'其他'}
  select.innerHTML=opt('','选择模型或手动填写 ID')+Object.entries(types).map(([k,label])=>{
   const rows=models.filter(x=>x.kind===k)
   return !rows.length?'':`<optgroup label="${esc(translate(label))} · ${rows.length}" ${k!=='chat'?'disabled':''}><legend>${esc(translate(label))} · ${rows.length}</legend>${rows.map(x=>opt(x.id,x.id,f.elements.model.value)).join('')}</optgroup>`
  }).join('')
  select.disabled=false
 }catch(err){if(ticket===f.requestId){select.innerHTML=opt('','请手动填写模型 ID');if(explicit)toast(err.message)}}
}

// Keep the overlay inside the reader without resizing either document pane.
let floatSpot={x:1,y:1}
function placeFloat(panel){
 if(!panel||panel.hidden||!panel.isConnected)return
 const r=panel.parentElement,gap=r.clientWidth<600?10:16
 panel.style.left=(gap+Math.max(0,r.clientWidth-panel.offsetWidth-2*gap)*floatSpot.x)+'px'
 panel.style.top=(gap+Math.max(0,r.clientHeight-panel.offsetHeight-2*gap)*floatSpot.y)+'px'
}
function floatDrag(panel,handle){
 let drag=null,suppress=false
 handle.addEventListener('pointerdown',e=>{
  if(e.button!==0||!e.isPrimary||(handle!==panel&&e.target.closest('button')))return
  suppress=false
  drag={id:e.pointerId,x:e.clientX,y:e.clientY,l:panel.offsetLeft,t:panel.offsetTop}
  handle.setPointerCapture(e.pointerId)
 })
 handle.addEventListener('pointermove',e=>{
  if(!drag||e.pointerId!==drag.id)return
  const dx=e.clientX-drag.x,dy=e.clientY-drag.y
  if(!suppress&&Math.hypot(dx,dy)<5)return
  suppress=true;panel.classList.add('moving')
  const r=panel.parentElement,gap=r.clientWidth<600?10:16
  const frac=(a,max)=>Math.max(0,Math.min(1,(a-gap)/Math.max(max-gap*2,1)))
  floatSpot={x:frac(drag.l+dx,r.clientWidth-panel.offsetWidth),y:frac(drag.t+dy,r.clientHeight-panel.offsetHeight)}
  placeFloat(panel)
 })
 handle.addEventListener('lostpointercapture',()=>{drag=null;panel.classList.remove('moving')})
 handle.addEventListener('click',e=>{if(suppress&&e.detail){e.preventDefault();e.stopPropagation();suppress=false}},true)
}
function foldChat(){
 const panel=$('#dock'),launch=$('.floatAsk')
 if(!panel||!launch)return
 panel.hidden=true;launch.hidden=false
 launch.setAttribute('aria-expanded','false')
 placeFloat(launch);launch.focus({preventScroll:true})
}
window.addEventListener('resize',()=>placeFloat($('#dock:not([hidden])')||$('.floatAsk')))
const scrollTimers=new WeakMap()
document.addEventListener('scroll',e=>{
 const el=e.target===document?document.scrollingElement:e.target
 if(!el?.classList)return
 if(!el.classList.contains('scrolling')){
  el.classList.add('scrolling')
  if(el===main)for(const video of $$('article video',main)){video.pause();video.remove()}
 }
 clearTimeout(scrollTimers.get(el))
 scrollTimers.set(el,setTimeout(()=>{el.classList.remove('scrolling');scrollTimers.delete(el)},760))
},{capture:true,passive:true})

function divide(total,ratios){
 if(!ratios.length)return []
 let sum=ratios.reduce((a,b)=>a+b,0)
 if(!sum)return divide(total,ratios.map(()=>1))
 const result=ratios.map(x=>Math.floor(x*total/sum))
 const remainder=ratios.map((x,i)=>[i,(x*total)%sum]).sort((a,b)=>b[1]-a[1])
 for(const [i] of remainder.slice(0,total-result.reduce((a,b)=>a+b,0)))result[i]++
 return result
}
function weightEditor(){
 const form=$('#weights'),person=S.user
 const defaults=[55,25,12,8]
 let dailyLimit=Number(person.dailyLimit||S.config.limit||12),updateAt=person.updateAt||'08:00'
 let ratios=[...(person.weights||defaults)]
 const names=['P0 · 核心研究','P1 · 交叉方向','P2 · 基础技术','P3 · 前沿探索']
 const detail=['terms','related','broad','hot'].map(k=>person[k]||'')
 const colors=['#8dafff','#9b91fd','#54cfb4','#f2b57b','#ea8cba','#69c3eb']
 function paint(){
  const values=ratios,counts=divide(dailyLimit,values)
  $$('.ratio',form).forEach((row,i)=>{
   const slider=$('[type=range]',row),number=$('[type=number]',row)
   slider.value=values[i];slider.style.setProperty('--percent',values[i]+'%')
   if(document.activeElement!==number)number.value=values[i]
   $('output',row).textContent=english()?counts[i]+' papers':'约 '+counts[i]+' 篇'
  })
  $('.spectrum',form).innerHTML=values.map((v,i)=>`<i style="flex:${v};background:${colors[i%colors.length]}"></i>`).join('')
 }
 function renderWeights(){
  const list=names
  form.innerHTML=`<div class="weighthead"><h2>${icon('sliders-horizontal',20)}推荐权重</h2><small>${esc(person.name)}</small></div>
  <div class="schedule">${field('dailyLimit','每日推荐篇数',dailyLimit,'','type="number" required min="1" max="1000"')}${field('updateAt','本机更新时间',updateAt,'','type="time" required')}</div>
  <small>应用运行时自动更新，休眠或退出后下次打开补更。</small>
  <div class="spectrum" aria-hidden="true"></div>
  ${list.map((name,i)=>{
   const text=detail[i]
   return `<div class="ratio" style="--tone:${colors[i%colors.length]}"><div><b>${esc(name)}</b><output></output></div>
   ${text?`<small title="${esc(text)}">${esc(text)}</small>`:''}
   <div><input aria-label="${esc(name)}" type="range" min="0" max="100" step="1" data-index="${i}" ${list.length===1?'disabled':''}>
   <input aria-label="${esc(translate(name))} %" type="number" min="0" max="100" step="1" data-index="${i}" required ${list.length===1?'readonly':''}><span>%</span></div></div>`
  }).join('')}
  <small>合计 100% · 候选不足时由其他已启用方向补足。</small>
  <div class="right"><button type="button" id="resetRatio">恢复默认</button><button class="primary">保存推荐设置</button></div>`
  $('#resetRatio').onclick=()=>{ratios=[...defaults];paint()}
  form.elements.dailyLimit.oninput=e=>{if(e.target.validity.valid){dailyLimit=Number(e.target.value);paint()}}
  form.elements.updateAt.oninput=e=>{if(e.target.value)updateAt=e.target.value}
  for(const input of $$('.ratio input',form)){
   const i=Number(input.dataset.index)
   const base=()=>{input.basis=ratios.map((n,j)=>j===i?0:n)}
   input.onfocus=base;input.onpointerdown=base
   input.oninput=()=>{
    if(input.value===''||!input.validity.valid)return
    if(!input.basis)base()
    let value=Number(input.value)
    const rest=divide(100-value,input.basis.filter((_,j)=>i!==j))
    rest.splice(i,0,value);ratios=rest;paint()
   }
   input.onblur=()=>{input.value=ratios[i]}
  }
  paint()
 }
 renderWeights()
 form.onsubmit=e=>{
  e.preventDefault()
  const payload={dailyLimit,updateAt,weights:ratios}
  busy(e.submitter,async()=>{
   const updated=await api('weights',payload)
   if(S.user.name!==person.name)return
   Object.assign(S,updated)
   toast('推荐设置已保存，返回首页查看新推荐')
  })
 }
}

function byteSize(n){
 const unit=n>=1073741824?'GB':n>=1048576?'MB':'KB'
 return n? (n/({GB:1073741824,MB:1048576,KB:1024}[unit])).toFixed(1)+' '+unit:'0 KB'
}
async function cacheStats(){
 const button=$('[data-a=clearcache]'),size=$('#cacheSize'),info=$('#cacheInfo')
 if(!button)return
 button.disabled=true
 try{
  const result=await api('cache')
  size.textContent=byteSize(result.bytes)
  info.textContent=result.count?(english()?result.count+' cached items':result.count+' 项缓存'):'暂无可清理的缓存'
  button.disabled=!result.count
 }catch{size.textContent='—';info.textContent=translate('无法读取缓存');button.disabled=false}
}
