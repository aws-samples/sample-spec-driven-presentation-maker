window.__sdpmNarration=function(data){
'use strict';
if(/(^#|&)(sdpm-check|print-pdf|sdpm-receiver)([&?]|$)/.test(location.hash)||/[?&]print-pdf(&|$)/.test(location.search))return;
var D=document,ja=/^ja\b/i.test(D.documentElement.lang||navigator.language||'');
var T=ja?{group:'読み上げ',play:'再生',pause:'一時停止',stop:'停止',cc:'字幕',mute:'ミュート',fs:'全画面',speed:'速度',grip:'操作バーを移動（矢印キーでも動かせます）',
 menu:'読み上げの設定',show:'操作バーを表示',bottom:'下（既定）',top:'上',mini:'左下に小さく',reset:'位置を元に戻す',voice:'音声',locked:'一時停止してから変えます',
 playing:'再生中',paused:'一時停止中',stopped:'停止中',noApi:'この環境では音声を使えません（字幕のみ）',noVoice:function(l){return 'この端末には'+l+'の読み上げ音声がありません（字幕のみ）';},
 stuck:'音声が応答しません（字幕のみで進めます）',rate:function(r){return r.toFixed(1)+' 倍';},pos:function(h,n,p,m){return h+'/'+n+' 枚目・'+p+'/'+m+' 句';},none:'（なし）'}
:{group:'Narration',play:'Play',pause:'Pause',stop:'Stop',cc:'Captions',mute:'Mute',fs:'Full screen',speed:'Speed',grip:'Move the bar (arrow keys work too)',
 menu:'Narration settings',show:'Show the bar',bottom:'Bottom (default)',top:'Top',mini:'Small, bottom left',reset:'Reset the position',voice:'Voice',locked:'Pause to change this',
 playing:'Playing',paused:'Paused',stopped:'Stopped',noApi:'Speech is not available here (captions only)',noVoice:function(l){return 'This device has no '+l+' voice (captions only)';},
 stuck:'The voice does not respond (captions only)',rate:function(r){return r.toFixed(1)+' times';},pos:function(h,n,p,m){return 'Slide '+h+'/'+n+' · phrase '+p+'/'+m;},none:'(none)'};
var synth=window.speechSynthesis&&window.SpeechSynthesisUtterance?window.speechSynthesis:null;
var S={state:'stopped',h:0,ph:0,muted:false,cc:true,rate:1.4,voice:null,voices:[],token:0,timer:0,guard:0,own:false,t0:0,est:0,stuck:false,cps:{cjk:8,other:15}};
var CJK=/[\u1100-\u11ff\u2e80-\u303f\u3040-\u30ff\u3130-\u318f\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef]/;
function norm(t){t=String(t||'').replace(/_/g,'-').split('-').slice(0,2).join('-');if(!t)return '';try{t=Intl.getCanonicalLocales(t)[0]||t;}catch(e){}return t.toLowerCase();}
var deckLang=norm(D.documentElement.lang||navigator.language||''),primary=deckLang.split('-')[0];
function langName(){try{return new Intl.DisplayNames([ja?'ja':'en'],{type:'language'}).of(primary)||primary;}catch(e){return primary;}}
function el(tag,attrs,parent){var e=D.createElement(tag);for(var k in attrs){if(k==='text')e.textContent=attrs[k];else if(k==='html')e.innerHTML=attrs[k];else e.setAttribute(k,attrs[k]);}if(parent)parent.appendChild(e);return e;}
var I={grip:'<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="9" cy="6" r="1.6"/><circle cx="15" cy="6" r="1.6"/><circle cx="9" cy="12" r="1.6"/><circle cx="15" cy="12" r="1.6"/><circle cx="9" cy="18" r="1.6"/><circle cx="15" cy="18" r="1.6"/></svg>',
 play:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14l11-7z"/></svg>',
 pause:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 5h4v14H7zM13 5h4v14h-4z"/></svg>',
 stop:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6h12v12H6z"/></svg>',
 cc:'<svg viewBox="0 0 24 24" aria-hidden="true"><text x="12" y="16.5" text-anchor="middle" font-size="11" font-weight="700" font-family="system-ui,sans-serif">CC</text></svg>',
 mic:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 14a3 3 0 0 0 3-3V5a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.9V21h2v-3.1A7 7 0 0 0 19 11z"/><path class="sdpm-nr-slash" d="M4 3l17 17" stroke-width="2"/></svg>',
 fs:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9V4h5v2H6v3zm11-5h5v5h-2V6h-3zM4 15h2v3h3v2H4zm14 0h2v5h-5v-2h3z"/></svg>',
 gear:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19.4 13a7.5 7.5 0 0 0 0-2l2.1-1.6-2-3.5-2.5 1a7.4 7.4 0 0 0-1.7-1L15 3h-4l-.4 2.9a7.4 7.4 0 0 0-1.7 1l-2.5-1-2 3.5L6.6 11a7.5 7.5 0 0 0 0 2l-2.1 1.6 2 3.5 2.5-1a7.4 7.4 0 0 0 1.7 1L11 21h4l.4-2.9a7.4 7.4 0 0 0 1.7-1l2.5 1 2-3.5zM13 15.5a3.5 3.5 0 1 1 0-7 3.5 3.5 0 0 1 0 7z" transform="translate(-1 0)"/></svg>'};
var root,bar,panel,gear,cap,status,progress,B={},range,rateOut,select,pointer=false;
function button(name,label,parent,pressed){var b=el('button',{type:'button','class':'sdpm-nr-btn sdpm-nr-'+name,'aria-label':label,title:label,html:I[name==='mute'?'mic':name]},parent);if(pressed!==undefined)b.setAttribute('aria-pressed',String(pressed));B[name]=b;return b;}
function build(){
 root=el('div',{id:'sdpm-narration','data-pos':'bottom'},D.body);
 gear=el('button',{type:'button','class':'sdpm-nr-gear','aria-label':T.menu,title:T.menu,'aria-expanded':'false','aria-controls':'sdpm-nr-panel',html:I.gear},root);
 panel=el('div',{id:'sdpm-nr-panel','class':'sdpm-nr-panel',role:'group','aria-label':T.menu,hidden:''},root);
 B.show=el('button',{type:'button','class':'sdpm-nr-item','aria-pressed':'true',text:T.show},panel);
 el('hr',{},panel);
 ['bottom','top','mini'].forEach(function(p){B['pos-'+p]=el('button',{type:'button','class':'sdpm-nr-item','data-pos':p,'aria-pressed':String(p==='bottom'),text:T[p]},panel);});
 el('hr',{},panel);
 B.reset=el('button',{type:'button','class':'sdpm-nr-item',text:T.reset},panel);
 el('hr',{},panel);
 var vl=el('label',{'class':'sdpm-nr-voice'},panel);el('span',{text:T.voice},vl);select=el('select',{},vl);
 bar=el('div',{'class':'sdpm-nr-bar',role:'group','aria-label':T.group},root);
 button('grip',T.grip,bar);
 button('play',T.play,bar);button('pause',T.pause,bar);button('stop',T.stop,bar);
 button('cc',T.cc,bar,true);button('mute',T.mute,bar,false);button('fs',T.fs,bar);
 var sp=el('label',{'class':'sdpm-nr-speed'},bar);el('span',{text:T.speed},sp);
 range=el('input',{type:'range',min:'0.5',max:'2',step:'0.1',value:'1.4'},sp);
 rateOut=el('span',{'class':'sdpm-nr-rate','aria-hidden':'true',text:'1.4x'},sp);
 progress=el('span',{'class':'sdpm-nr-progress'},bar);
 status=el('span',{'class':'sdpm-nr-status',role:'status','aria-live':'polite'},bar);
 cap=el('div',{'class':'sdpm-nr-cap',hidden:''},D.body);
 wire();setRate(1.4);
}
function list(h){var s=Reveal.getSlide(h);var slug=s&&s.getAttribute('data-slug');return (slug&&data.slides[slug])||[];}
function total(){return Reveal.getHorizontalSlides().length;}
function canSpeak(){return !!(synth&&S.voice);}
function why(){if(!synth)return T.noApi;if(!S.voice&&S.loaded)return T.noVoice(langName());if(S.stuck)return T.stuck;return '';}
function setStatus(){var n=list(S.h).length;progress.textContent=T.pos(S.h+1,total(),n?Math.min(S.ph+1,n):0,n);
 var w=why(),t=S.state==='playing'?T.playing:S.state==='paused'?T.paused:T.stopped;var text=w?t+' · '+w:t;if(status.textContent!==text)status.textContent=text;
 var playing=S.state==='playing';range.disabled=playing;select.disabled=playing||!S.voices.length;
 [range.parentNode,select.parentNode].forEach(function(n){if(playing)n.title=T.locked;else n.removeAttribute('title');});
 root.setAttribute('data-state',S.state);}
function caption(text){cap.textContent=text||'';if(S.cc&&text)cap.removeAttribute('hidden');else cap.setAttribute('hidden','');}
function loadVoices(){
 if(!synth)return;var all=[];try{all=synth.getVoices()||[];}catch(e){}
 var c=[];all.forEach(function(v,i){if(v&&v.localService===true&&v.lang&&norm(v.lang).split('-')[0]===primary)c.push({v:v,i:i});});
 var allDefault=c.length>0&&c.every(function(x){return x.v['default'];});
 c.sort(function(a,b){var ra=norm(a.v.lang)===deckLang?0:1,rb=norm(b.v.lang)===deckLang?0:1;if(ra!==rb)return ra-rb;
  if(!allDefault){var da=a.v['default']?0:1,db=b.v['default']?0:1;if(da!==db)return da-db;}return a.i-b.i;});
 S.voices=c.map(function(x){return x.v;});
 var keep=S.voice&&S.voices.filter(function(v){return v.name===S.voice.name;})[0];
 S.voice=keep||S.voices[0]||null;
 while(select.firstChild)select.removeChild(select.firstChild);
 if(!S.voices.length)el('option',{value:'',text:T.none},select);
 S.voices.forEach(function(v){var o=el('option',{value:v.name,text:v.name+' ('+v.lang+')'},select);if(v===S.voice)o.selected=true;});
 if(S.voices.length||all.length)S.loaded=true;setStatus();}
function estimate(p){var t=p.caption||'',cps=CJK.test(t)?S.cps.cjk:S.cps.other;return Math.max(1200,t.length/(cps*S.rate)*1000);}
function learn(p,ms){if(ms<300)return;var t=p.caption||'',k=CJK.test(t)?'cjk':'other',v=t.length/(ms/1000)/S.rate;if(v>0&&isFinite(v))S.cps[k]=S.cps[k]*0.7+v*0.3;}
function clear(){clearTimeout(S.timer);clearTimeout(S.guard);S.timer=S.guard=0;}
function hush(){S.token++;clear();if(synth){try{synth.cancel();}catch(e){}}}
function goto(h){var s=Reveal.getSlide(h);if(!s)return;var f=-1;s.querySelectorAll('.fragment').forEach(function(x){var i=parseInt(x.getAttribute('data-fragment-index'),10);if(i>f)f=i;});
 var at=Reveal.getIndices();S.own=true;try{if(f>=0){if(at.h!==h||(at.f===undefined?-1:at.f)<f)Reveal.slide(h,0,f);}else if(at.h!==h)Reveal.slide(h);}finally{S.own=false;}}
function wait(token,ms,then){S.timer=setTimeout(function(){if(token===S.token)then();},ms);}
function run(){
 clear();var token=++S.token,items=list(S.h);goto(S.h);setStatus();
 if(!items.length){caption('');wait(token,2000/S.rate,nextSlide);return;}
 if(S.ph>=items.length){nextSlide();return;}
 var p=items[S.ph];S.est=estimate(p);S.t0=Date.now();
 if(!canSpeak()||S.muted||!p.speech){caption(p.caption);wait(token,S.est,advance);return;}
 var u=new SpeechSynthesisUtterance(p.speech),started=false;u.voice=S.voice;u.lang=S.voice.lang;u.rate=S.rate;u.pitch=1.05;
 u.onstart=function(){if(token!==S.token)return;started=true;S.stuck=false;S.t0=Date.now();caption(p.caption);setStatus();clearTimeout(S.guard);
  S.guard=setTimeout(function(){if(token!==S.token)return;var t=++S.token;try{synth.cancel();}catch(e){}advanceIf(t);},S.est*1.5+2000);};
 u.onend=function(){if(token!==S.token)return;if(started)learn(p,Date.now()-S.t0);advance();};
 u.onerror=function(){if(token!==S.token)return;var t=++S.token;clear();caption(p.caption);wait(t,Math.max(0,S.est-(Date.now()-S.t0)),advance);};
 S.guard=setTimeout(function(){if(token!==S.token||started)return;var t=++S.token;try{synth.cancel();}catch(e){}S.stuck=true;caption(p.caption);setStatus();wait(t,S.est,advance);},3000);
 try{synth.speak(u);}catch(e){u.onerror();}
}
function advanceIf(t){if(t===S.token)advance();}
function advance(){S.ph++;run();}
function nextSlide(){if(S.h>=total()-1){stop();return;}S.h++;S.ph=0;run();}
function play(){if(S.state==='playing')return;if(synth){try{synth.cancel();}catch(e){}}S.state='playing';run();}
function pause(){if(S.state!=='playing')return;hush();S.state='paused';setStatus();}
function stop(){if(S.state==='stopped')return;hush();S.state='stopped';S.ph=0;S.h=Reveal.getIndices().h;caption('');setStatus();}
function setRate(r){S.rate=Math.round(Math.min(2,Math.max(0.5,r))*10)/10;range.value=String(S.rate);rateOut.textContent=S.rate.toFixed(1)+'x';range.setAttribute('aria-valuetext',T.rate(S.rate));}
function setMuted(m){S.muted=m;B.mute.setAttribute('aria-pressed',String(m));
 if(m&&S.state==='playing'&&synth){var t=++S.token;clearTimeout(S.guard);try{synth.cancel();}catch(e){}clearTimeout(S.timer);wait(t,Math.max(0,S.est-(Date.now()-S.t0)),advance);}}
function setCc(on){S.cc=on;B.cc.setAttribute('aria-pressed',String(on));caption(cap.textContent);}
function place(pos){root.setAttribute('data-pos',pos);root.style.left=root.style.top=root.style.right=root.style.bottom=root.style.transform='';
 ['bottom','top','mini'].forEach(function(p){B['pos-'+p].setAttribute('aria-pressed',String(p===pos));});}
function moveBy(dx,dy){var r=root.getBoundingClientRect();moveTo(r.left+dx,r.top+dy);}
function moveTo(x,y){var r=root.getBoundingClientRect(),w=D.documentElement.clientWidth,h=D.documentElement.clientHeight;
 x=Math.max(0,Math.min(w-r.width,x));y=Math.max(0,Math.min(h-r.height,y));root.style.transform='none';root.style.right=root.style.bottom='auto';root.style.left=x+'px';root.style.top=y+'px';}
function openPanel(open){if(open)panel.removeAttribute('hidden');else panel.setAttribute('hidden','');gear.setAttribute('aria-expanded',String(open));}
function fullscreen(){var d=D.documentElement;try{if(D.fullscreenElement||D.webkitFullscreenElement){(D.exitFullscreen||D.webkitExitFullscreen).call(D);}
 else{var p=(d.requestFullscreen||d.webkitRequestFullscreen).call(d);if(p&&p.catch)p.catch(function(){});}}catch(e){}}
function wire(){
 B.play.onclick=play;B.pause.onclick=pause;B.stop.onclick=stop;
 B.cc.onclick=function(){setCc(!S.cc);};B.mute.onclick=function(){setMuted(!S.muted);};B.fs.onclick=fullscreen;
 range.oninput=function(){setRate(parseFloat(range.value));};
 select.onchange=function(){var v=S.voices.filter(function(x){return x.name===select.value;})[0];if(v)S.voice=v;};
 gear.onclick=function(){openPanel(panel.hasAttribute('hidden'));};
 B.show.onclick=function(){var on=root.getAttribute('data-hidden')==='true';root.setAttribute('data-hidden',String(!on));B.show.setAttribute('aria-pressed',String(on));};
 ['bottom','top','mini'].forEach(function(p){B['pos-'+p].onclick=function(){place(p);};});
 B.reset.onclick=function(){place('bottom');};
 var drag=null;
 B.grip.addEventListener('pointerdown',function(e){var r=root.getBoundingClientRect();drag={dx:e.clientX-r.left,dy:e.clientY-r.top};try{B.grip.setPointerCapture(e.pointerId);}catch(x){}e.preventDefault();});
 B.grip.addEventListener('pointermove',function(e){if(drag)moveTo(e.clientX-drag.dx,e.clientY-drag.dy);});
 B.grip.addEventListener('pointerup',function(){drag=null;});
 B.grip.addEventListener('keydown',function(e){var s=e.shiftKey?40:8,m={ArrowLeft:[-s,0],ArrowRight:[s,0],ArrowUp:[0,-s],ArrowDown:[0,s]}[e.key];if(m){moveBy(m[0],m[1]);e.preventDefault();}});
 root.addEventListener('pointerdown',function(){pointer=true;},true);
 root.addEventListener('keydown',function(e){pointer=false;
  if(e.key==='Escape'&&!panel.hasAttribute('hidden')){openPanel(false);gear.focus();e.stopPropagation();e.preventDefault();return;}
  if(/^( |Spacebar|Enter|Escape|Home|End|PageUp|PageDown|ArrowLeft|ArrowRight|ArrowUp|ArrowDown)$/.test(e.key))e.stopPropagation();});
 root.addEventListener('click',function(e){if(!pointer)return;pointer=false;var t=e.target.closest&&e.target.closest('button');
  if(t&&t!==gear&&!panel.contains(t))setTimeout(function(){if(root.contains(D.activeElement))D.activeElement.blur();},0);});
 range.addEventListener('change',function(){if(pointer){pointer=false;range.blur();}});
 D.addEventListener('pointerdown',function(e){if(!root.contains(e.target))openPanel(false);});
}
function start(){
 if(Reveal.isPrintView()||(Reveal.isSpeakerNotes&&Reveal.isSpeakerNotes()))return;
 build();S.h=Reveal.getIndices().h;
 Reveal.on('slidechanged',function(e){if(S.own)return;var h=e.indexh;if(h===S.h&&S.state!=='playing')return;S.h=h;S.ph=0;
  if(S.state==='playing'){hush();run();}else setStatus();});
 Reveal.on('paused',pause);Reveal.on('overviewshown',pause);
 if(synth){loadVoices();try{synth.addEventListener('voiceschanged',loadVoices);}catch(e){}setTimeout(function(){S.loaded=true;loadVoices();},2000);}
 setStatus();
 window.addEventListener('pagehide',function(){if(synth){try{synth.cancel();}catch(e){}}});
}
if(Reveal.isReady&&Reveal.isReady())start();else Reveal.on('ready',start);
};
