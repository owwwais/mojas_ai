const $ = id => document.getElementById(id);
const categories = {all:'الكل',urgent:'عاجل',good:'أخبار سارة',bad:'أخبار تعيسة',normal:'أخبار عادية'};
let items = [], filter = 'all', installPrompt;
const elem = (tag, text, cls) => { const node = document.createElement(tag); if(text) node.textContent=text; if(cls) node.className=cls; return node; };
const safeURL = value => {try {const u=new URL(value); return u.protocol==='https:' && !u.username && !u.password ? u.href : null;} catch {return null;}};
const dateFormat=new Intl.DateTimeFormat('ar-YE',{dateStyle:'medium',timeStyle:'short',timeZone:'Asia/Riyadh'});
$('date').textContent=new Intl.DateTimeFormat('ar-YE',{dateStyle:'full',timeZone:'Asia/Riyadh'}).format(new Date());
function notice(title,text){$('noticeTitle').textContent=title;$('noticeText').textContent=text;$('notice').hidden=false;$('reader').hidden=true;}
function render(){
  const cards=items.filter(n=>filter==='all'||(filter==='urgent'?n.urgent:n.category===filter));
  $('empty').hidden=cards.length>0;$('grid').replaceChildren();
  for(const n of cards){
    const card=elem('article',null,'card');const src=safeURL(n.image);
    if(src){const img=elem('img');img.loading='lazy';img.alt='';img.referrerPolicy='no-referrer';img.onerror=()=>img.remove();img.src=src;card.append(img);}
    const copy=elem('div',null,'copy'), meta=elem('div',null,'meta');
    meta.append(elem('b',(n.urgent?'عاجل · ':'')+categories[n.category]),elem('time',dateFormat.format(n.date*1000)));
    const refs=elem('div',null,'refs');for(const source of n.sources){const url=safeURL(source.url);if(!url)continue;const a=elem('a',source.name+' ↗','source');a.href=url;a.target='_blank';a.rel='noopener noreferrer';refs.append(a);}
    copy.append(meta,elem('h2',n.title),elem('p',n.summary),refs);card.append(copy);$('grid').append(card);
  }
  for(const button of $('filters').children)button.setAttribute('aria-pressed',button.dataset.key===filter);
}
for(const [key,label] of Object.entries(categories)){const btn=elem('button',label);btn.dataset.key=key;btn.onclick=()=>{filter=key;render()};$('filters').append(btn);}
async function refresh(){
  $('refresh').disabled=true;
  try{
    const token=new URLSearchParams(location.hash.slice(1)).get('login');
    if(token){history.replaceState(null,'',location.pathname);const r=await fetch('/api/login',{method:'POST',body:token});if(!r.ok)throw Error('login');}
    const r=await fetch('/api/news');if(r.status===401)throw Error('login');if(!r.ok)throw Error();
    items=await r.json();render();$('reader').hidden=false;$('notice').hidden=true;$('refresh').hidden=false;
  }catch(e){if(e.message==='login')notice('افتح نشرتك الخاصة','اضغط «افتح مِرقاب» في بوت تيليجرام لفتح نشرتك برابط دخول خاص.');else{notice('تعذّر تحديث النشرة','تحقّق من اتصالك ثم أعد المحاولة.');$('refresh').hidden=false;}}
  finally{$('refresh').disabled=false;}
}
$('refresh').onclick=refresh;refresh();
window.addEventListener('beforeinstallprompt',e=>{e.preventDefault();installPrompt=e;$('install').hidden=false});
$('install').onclick=async()=>{if(installPrompt){await installPrompt.prompt();installPrompt=null;$('install').hidden=true}};
if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{});
