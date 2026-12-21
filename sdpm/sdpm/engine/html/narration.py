# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Narration and captions for HTML decks (deck.json ``"narration": true``, #881).

At build time ``narration_phrases(section)`` turns a slide's ``<aside class="notes">`` into
short phrases, each ``{"caption": …, "speech": …}``:

* blocks (``<p>``, ``<li>``, ``<div>``, ``<br>``, a blank line…) never run together;
* a line of only ``-`` (three or more) or an ``<hr>`` ends what is read: the sources the
  ``speaker-notes`` guide puts after ``---`` stay in the speaker view only;
* ruby: the caption shows the base text, the speech reads the ``<rt>`` reading; ``<rp>`` is
  dropped;
* whitespace and line breaks inside a block collapse to one space, or to nothing between
  two CJK characters;
* a sentence ends at ``。！？!?`` (closing brackets stay with it) or at ``. ``; a sentence
  longer than ``CJK_LIMIT`` (with CJK text) or ``LATIN_LIMIT`` characters is cut after the
  last ``、，,；;`` before the limit, else at the limit, so a caption fits two lines and one
  utterance stays short (Chrome stops long utterances);
* the speech leaves out ``http(s)://`` URLs; the caption keeps them.

``narration_script(slides)`` is the player (``NARRATION_JS``) followed by
``__sdpmNarration({...})`` with every slide's phrases as JSON. The assembler emits it as one
engine script, so the deck CSP's hash covers the phrases too. ``NARRATION_CSS`` is its
``<style id="sdpm-narration-css">``.

The player reads with the Web Speech API and only with an on-device voice
(``localService``) of the deck's language (``<html lang>``, else the browser's): the
language and region matching first, then the language; among equals the voice marked
``default``, then the list order. With none it shows captions only and says why. It never
starts by itself, does not run in the print view, the browser check or the speaker view's
receivers, and keeps no setting.
"""

from __future__ import annotations

import json
import re

from sdpm.engine.html.spacing import INLINE_TAGS

CJK_LIMIT = 40
LATIN_LIMIT = 120

_CJK = re.compile("[\u1100-\u11ff\u2e80-\u303f\u3040-\u30ff\u3130-\u318f\u3400-\u4dbf\u4e00-\u9fff"
                  "\uac00-\ud7af\uf900-\ufaff\uff00-\uffef]")
_DASHES = re.compile(r"^-{3,}$")
_URL = re.compile(r"https?://\S+", re.IGNORECASE)
_SENTENCE_END = frozenset("。！？!?")
_CLOSERS = frozenset("」』）)】〕］]\"'”’")
_SOFT_BREAKS = frozenset("、，,；;")
# Inline elements: text runs on through them. Everything else is a block.
_INLINE = INLINE_TAGS | {"code", "kbd", "samp", "sup", "sub", "img", "wbr"}
_SKIP = frozenset({"script", "style", "template", "rp", "rt", "noscript", "textarea"})
_BREAK = None  # block boundary marker in a unit list
_STOP = "stop"

# A unit is (caption text, speech text): one character of plain text, or one ruby pair.
Unit = tuple[str, str]


def _is_cjk(ch: str) -> bool:
    return bool(ch) and bool(_CJK.match(ch))


def _text(units: list, value: str | None) -> None:
    for ch in value or "":
        units.append((ch, ch))


def _ruby(units: list, ruby) -> None:
    """Base text paired with the ``<rt>`` that follows it (an empty ``<rt>`` reads the base)."""
    pending = ruby.text or ""
    for child in ruby:
        tag = child.tag.lower() if isinstance(child.tag, str) else ""
        if tag == "rt":
            reading = re.sub(r"\s+", "", child.text_content())
            if pending:
                units.append((pending, reading or pending))
            pending = ""
        elif tag and tag not in _SKIP:
            pending += child.text_content()
        pending += child.tail or ""
    _text(units, pending)


def _walk(units: list, el) -> bool:
    """Append ``el``'s units (not its tail); False once a stop (``<hr>``) is met."""
    tag = el.tag.lower() if isinstance(el.tag, str) else ""
    if tag == "hr":
        units.append(_STOP)
        return False
    if tag == "br":
        units.append(_BREAK)
        return True
    if not tag or tag in _SKIP:
        return True
    if tag == "ruby":
        _ruby(units, el)
        return True
    block = tag not in _INLINE
    if block:
        units.append(_BREAK)
    _text(units, el.text)
    for child in el:
        if not _walk(units, child):
            return False
        _text(units, child.tail)
    if block:
        units.append(_BREAK)
    return True


def _blocks(units: list) -> list[list[Unit]]:
    """Blocks of units, up to the first stop; a dash-only line is a stop, a blank line a break."""
    blocks: list[list[Unit]] = []
    block: list[Unit] = []
    line: list[Unit] = []

    def end_line() -> bool:
        nonlocal line, block
        text = "".join(c for c, _ in line).strip()
        if _DASHES.match(text):
            return False
        if text:
            if block:
                block.append(("\n", "\n"))
            block.extend(line)
        elif block:
            blocks.append(block)
            block = []
        line = []
        return True

    for unit in units:
        if unit == _STOP:
            end_line()
            break
        if unit is _BREAK or unit == ("\n", "\n"):
            if not end_line():
                break
            if unit is _BREAK and block:
                blocks.append(block)
                block = []
            continue
        line.append(unit)
    else:
        end_line()
    if block:
        blocks.append(block)
    return blocks


def _collapse(block: list[Unit]) -> list[Unit]:
    """Whitespace runs become one space, or nothing between two CJK characters or at an end."""
    out: list[Unit] = []
    i = 0
    while i < len(block):
        c, s = block[i]
        if c.isspace() and c == s:
            j = i
            while j < len(block) and block[j][0].isspace() and block[j][0] == block[j][1]:
                j += 1
            before = out[-1][0][-1:] if out else ""
            after = block[j][0][:1] if j < len(block) else ""
            if before and after and not (_is_cjk(before) and _is_cjk(after)):
                out.append((" ", " "))
            i = j
            continue
        out.append((c, s))
        i += 1
    return out


def _sentences(block: list[Unit]) -> list[list[Unit]]:
    sentences: list[list[Unit]] = []
    current: list[Unit] = []
    i = 0
    while i < len(block):
        unit = block[i]
        current.append(unit)
        i += 1
        last = unit[0][-1:]
        ends = last in _SENTENCE_END or (last == "." and (i == len(block) or block[i][0] == " "))
        if ends:
            while i < len(block) and (block[i][0] in _CLOSERS or block[i][0] in _SENTENCE_END):
                current.append(block[i])
                i += 1
            sentences.append(current)
            current = []
            while i < len(block) and block[i][0] == " ":
                i += 1
    if current:
        sentences.append(current)
    return sentences


def _cut(sentence: list[Unit]) -> list[list[Unit]]:
    """Cut a sentence longer than the limit into pieces of about equal length.

    A piece ends after a soft break (``、，,；;``), else before a space, else anywhere outside
    a URL; each piece is at most the limit and at least 30 % of it, so no piece is only ``。``
    or a few words. A sentence at most 30 % over the limit with no soft break that leaves such
    pieces stays whole: two caption lines still hold it.
    """
    text = "".join(c for c, _ in sentence)
    limit = CJK_LIMIT if any(_is_cjk(ch) for ch in text) else LATIN_LIMIT
    least = round(limit * 0.3)
    in_url = [False] * len(sentence)
    for match in _URL.finditer(text):
        # Units are one character each except a ruby pair; map text offsets to units.
        pos = 0
        for idx, (c, _) in enumerate(sentence):
            if pos >= match.start() and pos < match.end():
                in_url[idx] = True
            pos += len(c)
    pieces: list[list[Unit]] = []
    rest, offset = sentence, 0
    while True:
        lengths = [len(c) for c, _ in rest]
        size = sum(lengths)
        if size <= limit:
            break
        count = -(-size // limit)
        target = size / count
        best, best_score, soft_ok = None, None, False
        length = 0
        for idx, (c, _) in enumerate(rest[:-1]):
            length += lengths[idx]
            if length > limit:
                break
            if length < least or size - length < least or in_url[offset + idx] and in_url[offset + idx + 1]:
                continue
            if c[-1:] in _SOFT_BREAKS:
                penalty, soft_ok = 0, True
            elif rest[idx + 1][0] == " ":
                # Before a Latin word rather than before a CJK particle ("outline の").
                after = rest[idx + 2][0][:1] if idx + 2 < len(rest) else ""
                penalty = limit / 2.2 if _is_cjk(after) else limit / 3
            else:
                penalty = limit / 2
            score = abs(length - target) / 2 + penalty
            if best_score is None or score < best_score:
                best, best_score = idx, score
        if best is None or (not soft_ok and size <= limit + least):
            break
        pieces.append(rest[:best + 1])
        skip = best + 1
        while skip < len(rest) and rest[skip][0] == " ":
            skip += 1
        rest, offset = rest[skip:], offset + skip
    if rest:
        pieces.append(rest)
    return pieces


def _phrase(units: list[Unit]) -> dict[str, str] | None:
    caption = "".join(c for c, _ in units).strip()
    if not caption:
        return None
    speech = re.sub(r"\s{2,}", " ", _URL.sub("", "".join(s for _, s in units))).strip()
    return {"caption": caption, "speech": speech}


def _notes(section) -> list:
    """The section's notes asides in document order (not one nested in another)."""
    found = []
    for el in section.iter("aside"):
        if "notes" not in (el.get("class") or "").split():
            continue
        if any(el in list(prev.iter()) for prev in found):
            continue
        found.append(el)
    return found


def narration_phrases(section) -> list[dict[str, str]]:
    """The phrases read on a slide (``[]`` when its notes are absent or empty)."""
    units: list = []
    for aside in _notes(section):
        units.append(_BREAK)
        _text(units, aside.text)
        stopped = False
        for child in aside:
            if not _walk(units, child):
                stopped = True
                break
            _text(units, child.tail)
        if stopped:
            units.append(_STOP)
            break
        units.append(_BREAK)
    phrases = []
    for block in _blocks(units):
        for sentence in _sentences(_collapse(block)):
            for piece in _cut(sentence):
                phrase = _phrase(piece)
                if phrase:
                    phrases.append(phrase)
    return phrases


def narration_script(slides: list[tuple[str, list[dict[str, str]]]]) -> str:
    """The player and its data, as one script (before ``inline_js``)."""
    data = {"slides": {slug: phrases for slug, phrases in slides}}
    return NARRATION_JS + "\n__sdpmNarration(" + json.dumps(data, ensure_ascii=False) + ");"


NARRATION_JS = r"""window.__sdpmNarration=function(data){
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
};"""

NARRATION_CSS = """#sdpm-narration{position:fixed;left:50%;bottom:16px;transform:translateX(-50%);z-index:2147483000;display:flex;
align-items:center;gap:10px;font:14px/1.2 system-ui,-apple-system,"Segoe UI",sans-serif;color:#fff;user-select:none;-webkit-user-select:none}
#sdpm-narration[data-pos=top]{top:16px;bottom:auto}
#sdpm-narration[data-pos=mini]{left:16px;bottom:16px;transform:none}
#sdpm-narration[data-pos=mini] .sdpm-nr-grip,#sdpm-narration[data-pos=mini] .sdpm-nr-cc,#sdpm-narration[data-pos=mini] .sdpm-nr-mute,
#sdpm-narration[data-pos=mini] .sdpm-nr-fs,#sdpm-narration[data-pos=mini] .sdpm-nr-speed,#sdpm-narration[data-pos=mini] .sdpm-nr-progress,
#sdpm-narration[data-pos=mini] .sdpm-nr-status{display:none}
#sdpm-narration[data-hidden=true] .sdpm-nr-bar{display:none}
#sdpm-narration .sdpm-nr-bar{display:flex;align-items:center;gap:8px;padding:6px 14px 6px 8px;background:rgba(40,42,48,.92);
border:1px solid rgba(255,255,255,.18);border-radius:999px;box-shadow:0 4px 16px rgba(0,0,0,.35)}
#sdpm-narration button{box-sizing:border-box;margin:0;font:inherit;color:inherit;cursor:pointer}
#sdpm-narration .sdpm-nr-btn{display:inline-flex;align-items:center;justify-content:center;width:40px;height:34px;padding:0;
background:rgba(255,255,255,.12);border:1px solid rgba(255,255,255,.35);border-radius:9px}
#sdpm-narration .sdpm-nr-btn:hover{background:rgba(255,255,255,.22)}
#sdpm-narration .sdpm-nr-btn svg{width:22px;height:22px;fill:currentColor;stroke:currentColor;stroke-width:0}
#sdpm-narration .sdpm-nr-grip{width:22px;background:none;border-color:transparent;cursor:grab;touch-action:none}
#sdpm-narration .sdpm-nr-grip svg{width:18px;height:18px;opacity:.7}
#sdpm-narration .sdpm-nr-slash{display:none;fill:none}
#sdpm-narration .sdpm-nr-mute[aria-pressed=true] .sdpm-nr-slash{display:inline;stroke-width:2}
#sdpm-narration .sdpm-nr-cc[aria-pressed=false],#sdpm-narration .sdpm-nr-mute[aria-pressed=true]{background:rgba(255,255,255,.04);color:#c8c8c8}
#sdpm-narration[data-state=playing] .sdpm-nr-play,#sdpm-narration[data-state=paused] .sdpm-nr-pause{background:rgba(120,170,255,.35)}
#sdpm-narration .sdpm-nr-speed{display:inline-flex;align-items:center;gap:8px;margin-left:4px;white-space:nowrap}
#sdpm-narration .sdpm-nr-speed input{width:110px;accent-color:#6ea8ff}
#sdpm-narration .sdpm-nr-rate{min-width:2.6em;text-align:right}
#sdpm-narration .sdpm-nr-progress,#sdpm-narration .sdpm-nr-status{font-size:12px;color:#e6e6e6;white-space:nowrap}
#sdpm-narration .sdpm-nr-status:empty{display:none}
#sdpm-narration .sdpm-nr-gear{display:inline-flex;align-items:center;justify-content:center;width:40px;height:40px;padding:0;
border-radius:50%;background:#f4f5f7;color:#333;border:1px solid #c9ccd2;box-shadow:0 2px 8px rgba(0,0,0,.25)}
#sdpm-narration .sdpm-nr-gear svg{width:22px;height:22px;fill:currentColor}
#sdpm-narration .sdpm-nr-panel{position:absolute;left:0;bottom:calc(100% + 8px);min-width:230px;padding:6px 0;background:#f7f8fa;color:#1d1d1f;
border:1px solid #d2d5db;border-radius:10px;box-shadow:0 6px 20px rgba(0,0,0,.25)}
#sdpm-narration[data-pos=top] .sdpm-nr-panel{top:calc(100% + 8px);bottom:auto}
#sdpm-narration .sdpm-nr-panel hr{border:0;border-top:1px solid #dcdfe4;margin:4px 0}
#sdpm-narration .sdpm-nr-item{display:block;width:100%;min-height:34px;padding:6px 14px 6px 34px;text-align:left;background:none;border:0;position:relative}
#sdpm-narration .sdpm-nr-item:hover{background:#e8ebf0}
#sdpm-narration .sdpm-nr-item[aria-pressed=true]::before{content:"\\2713";position:absolute;left:14px}
#sdpm-narration .sdpm-nr-voice{display:flex;flex-direction:column;gap:4px;padding:6px 14px}
#sdpm-narration .sdpm-nr-voice select{max-width:280px;font:inherit}
#sdpm-narration :focus-visible{outline:3px solid #ffbf47;outline-offset:2px}
#sdpm-narration input:disabled,#sdpm-narration select:disabled{opacity:.55;cursor:not-allowed}
.sdpm-nr-cap{position:fixed;left:50%;bottom:84px;transform:translateX(-50%);z-index:2147482999;max-width:min(90vw,1400px);
box-sizing:border-box;padding:.3em .7em;background:rgba(0,0,0,.78);color:#fff;border-radius:6px;text-align:center;
font:500 clamp(16px,2.4vw,40px)/1.4 system-ui,-apple-system,"Segoe UI","Hiragino Sans","Yu Gothic UI",sans-serif;
display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;pointer-events:none}
.sdpm-nr-cap[hidden]{display:none}
#sdpm-narration .sdpm-nr-status{max-width:30em;overflow:hidden;text-overflow:ellipsis}
@media (max-width:900px){#sdpm-narration .sdpm-nr-progress{display:none}#sdpm-narration .sdpm-nr-status{max-width:14em}}
@media (max-width:680px){#sdpm-narration .sdpm-nr-status,#sdpm-narration .sdpm-nr-speed>span:first-child{display:none}
#sdpm-narration .sdpm-nr-speed input{width:70px}#sdpm-narration{gap:6px}#sdpm-narration .sdpm-nr-bar{gap:5px;padding:5px 10px 5px 6px}}
@media (max-width:520px){#sdpm-narration .sdpm-nr-speed,#sdpm-narration .sdpm-nr-fs,#sdpm-narration .sdpm-nr-grip{display:none}
#sdpm-narration .sdpm-nr-btn{width:34px;height:32px}}
@media print{#sdpm-narration,.sdpm-nr-cap{display:none!important}}"""


__all__ = ["CJK_LIMIT", "LATIN_LIMIT", "NARRATION_CSS", "NARRATION_JS", "narration_phrases", "narration_script"]
