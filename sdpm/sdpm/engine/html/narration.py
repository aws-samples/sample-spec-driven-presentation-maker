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
(``localService``) of the deck's language (``<html lang>``, else the browser's) whose script
is not another one (language tags keep their region and script; ``zh-TW`` is Hant). It picks
by itself the region matching first, then a preferred name, then the voice marked
``default``, then the list order, and never a novelty voice (``narration_voices.json``); the
reader can pick any of them in the menu, for this session. A new voice list is checked again,
but a voice in use is kept while it reads; one that goes away leaves the next phrases to the
captions. With no voice, or after two phrases in a row whose voice sent no ``start``, it goes
on with captions only and says why (a picked voice tries again). ``speak()`` is never called
without a chosen voice. It never starts by itself, does not run in the print view, the
browser check or the speaker view's receivers, reads through reveal.js's scroll view, and
keeps no setting. In the Web UI's player (which says hello by ``postMessage``) it sends ``S``
up to open the Web UI's speaker view, and on Present hides its own full-screen button.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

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


# The voice table (narration_voices.json) goes into the player itself, so the deck carries it and nothing is
# fetched at run time.
_VOICES = json.loads((Path(__file__).with_name("narration_voices.json")).read_text(encoding="utf-8"))
_PLAYER = r"""window.__sdpmNarration=function(data){
'use strict';
if(/(^#|&)(sdpm-check|print-pdf|sdpm-receiver)([&?]|$)/.test(location.hash)||/[?&]print-pdf(&|$)/.test(location.search))return;
var D=document,ja=/^ja\b/i.test(D.documentElement.lang||navigator.language||''),VOICES=__SDPM_VOICES__;
var T=ja?{group:'読み上げ',play:'再生',pause:'一時停止',stop:'停止',cc:'字幕',mute:'ミュート',fs:'全画面',speed:'速度',grip:'操作バーを移動（矢印キーでも動かせます）',
 menu:'読み上げの設定',show:'操作バーを表示',bottom:'下（既定）',top:'上',mini:'左下に小さく',reset:'位置を元に戻す',voice:'音声',locked:'一時停止してから変えます',
 playing:'再生中',paused:'一時停止中',stopped:'停止中',captionsOnly:'字幕のみ',first:'読み上げを再生',firstCaptions:'字幕で再生',showCc:'字幕を表示',
 noApi:'この環境では音声を使えないため、字幕だけで進めます。',noVoice:function(l){return 'この端末には'+l+'の読み上げ音声がないため、字幕だけで進めます。';},
 special:function(l){return 'この端末の'+l+'の音声は特殊な声だけなので、字幕だけで進めます。音声の一覧から選ぶと読み上げます。';},
 stuck:'音声が応答しません。この句は字幕で進めます。',fixed:'音声が続けて応答しないため、字幕だけで進めます。音声を選び直すと、もう一度試します。',
 lost:'使っていた音声がなくなったため、字幕だけで進めます。',rate:function(r){return r.toFixed(1)+' 倍';},pos:function(h,n,p,m){return h+'/'+n+' 枚目・'+p+'/'+m+' 句';},none:'（なし）'}
:{group:'Narration',play:'Play',pause:'Pause',stop:'Stop',cc:'Captions',mute:'Mute',fs:'Full screen',speed:'Speed',grip:'Move the bar (arrow keys work too)',
 menu:'Narration settings',show:'Show the bar',bottom:'Bottom (default)',top:'Top',mini:'Small, bottom left',reset:'Reset the position',voice:'Voice',locked:'Pause to change this',
 playing:'Playing',paused:'Paused',stopped:'Stopped',captionsOnly:'Captions only',first:'Play narration',firstCaptions:'Play with captions',showCc:'Show captions',
 noApi:'Speech is not available here, so it goes on with captions only.',noVoice:function(l){return 'This device has no '+l+' voice, so it goes on with captions only.';},
 special:function(l){return 'This device has only novelty '+l+' voices, so it goes on with captions only. Pick one in the voice list to hear it.';},
 stuck:'The voice does not respond. This phrase goes on with captions.',fixed:'The voice keeps not responding, so it goes on with captions only. Pick the voice again to retry.',
 lost:'The voice went away, so it goes on with captions only.',rate:function(r){return r.toFixed(1)+' times';},pos:function(h,n,p,m){return 'Slide '+h+'/'+n+' · phrase '+p+'/'+m;},none:'(none)'};
var synth=window.speechSynthesis&&window.SpeechSynthesisUtterance?window.speechSynthesis:null;
var S={state:'stopped',h:0,ph:0,muted:false,cc:true,rate:1.4,voice:null,vkey:null,manual:null,voices:[],special:0,token:0,timer:0,guard:0,own:false,ownUntil:0,
 t0:0,est:0,stuck:false,stuckN:0,fixed:false,lost:false,started:false,host:'',hostFs:false,idleT:0,noteT:0,shown:'',cps:{cjk:8,other:15}};
var CJK=/[\u1100-\u11ff\u2e80-\u303f\u3040-\u30ff\u3130-\u318f\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef]/;
// The slides, taken before reveal.js starts: its scroll view (narrow windows) moves them into pages, where
// Reveal.getSlide() and getHorizontalSlides() no longer find them.
var slides=[].slice.call(D.querySelectorAll('.reveal .slides > section'));
// A language tag as language, script and region. The script and region a tag leaves out are the likely ones
// (Intl.Locale maximize: zh-TW is Hant, ja is Jpan-JP), so zh-TW and zh-CN are not the same writing.
function tag(t){t=String(t||'').replace(/_/g,'-');var o={lang:'',script:'',region:''};if(!t)return o;
 try{var l=new Intl.Locale(t),m=l;try{m=l.maximize();}catch(e){}o.lang=l.language.toLowerCase();o.script=(l.script||m.script||'').toLowerCase();o.region=(l.region||m.region||'').toUpperCase();return o;}
 catch(e){var p=t.split('-');o.lang=p[0].toLowerCase();p.slice(1).forEach(function(x){if(/^[a-z]{4}$/i.test(x))o.script=o.script||x.toLowerCase();else if(/^([a-z]{2}|\d{3})$/i.test(x))o.region=o.region||x.toUpperCase();});return o;}}
var deck=tag(D.documentElement.lang||navigator.language||'');
function langName(){try{return new Intl.DisplayNames([ja?'ja':'en'],{type:'language'}).of(deck.lang)||deck.lang;}catch(e){return deck.lang;}}
function base(name){return String(name||'').replace(/\s+[(\-].*$/,'');}
function special(v){return VOICES.special.indexOf(base(v.name))>=0;}
function preferred(v){return (VOICES.preferred[deck.lang]||[]).indexOf(base(v.name))>=0;}
function el(tag,attrs,parent){var e=D.createElement(tag);for(var k in attrs){if(k==='text')e.textContent=attrs[k];else if(k==='html')e.innerHTML=attrs[k];else e.setAttribute(k,attrs[k]);}if(parent)parent.appendChild(e);return e;}
var I={grip:'<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="9" cy="6" r="1.6"/><circle cx="15" cy="6" r="1.6"/><circle cx="9" cy="12" r="1.6"/><circle cx="15" cy="12" r="1.6"/><circle cx="9" cy="18" r="1.6"/><circle cx="15" cy="18" r="1.6"/></svg>',
 play:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14l11-7z"/></svg>',
 pause:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 5h4v14H7zM13 5h4v14h-4z"/></svg>',
 stop:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6h12v12H6z"/></svg>',
 cc:'<svg viewBox="0 0 24 24" aria-hidden="true"><text x="12" y="16.5" text-anchor="middle" font-size="11" font-weight="700" font-family="system-ui,sans-serif">CC</text></svg>',
 mic:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 14a3 3 0 0 0 3-3V5a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.9V21h2v-3.1A7 7 0 0 0 19 11z"/><path class="sdpm-nr-slash" d="M4 3l17 17" stroke-width="2"/></svg>',
 fs:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9V4h5v2H6v3zm11-5h5v5h-2V6h-3zM4 15h2v3h3v2H4zm14 0h2v5h-5v-2h3z"/></svg>',
 gear:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19.4 13a7.5 7.5 0 0 0 0-2l2.1-1.6-2-3.5-2.5 1a7.4 7.4 0 0 0-1.7-1L15 3h-4l-.4 2.9a7.4 7.4 0 0 0-1.7 1l-2.5-1-2 3.5L6.6 11a7.5 7.5 0 0 0 0 2l-2.1 1.6 2 3.5 2.5-1a7.4 7.4 0 0 0 1.7 1L11 21h4l.4-2.9a7.4 7.4 0 0 0 1.7-1l2.5 1 2-3.5zM13 15.5a3.5 3.5 0 1 1 0-7 3.5 3.5 0 0 1 0 7z" transform="translate(-1 0)"/></svg>'};
var root,bar,panel,gear,cap,status,progress,reason,note,noteText,noteCc,label,B={},range,rateOut,select,pointer=false,swallow=false;
function button(name,label,parent,pressed){var b=el('button',{type:'button','class':'sdpm-nr-btn sdpm-nr-'+name,'aria-label':label,title:label,html:I[name==='mute'?'mic':name]},parent);if(pressed!==undefined)b.setAttribute('aria-pressed',String(pressed));B[name]=b;return b;}
function build(){
 // First in the body, so Tab reaches the bar before the slide controls.
 root=el('div',{id:'sdpm-narration','data-pos':'bottom'});D.body.insertBefore(root,D.body.firstChild);
 gear=el('button',{type:'button','class':'sdpm-nr-gear','aria-label':T.menu,title:T.menu,'aria-expanded':'false','aria-controls':'sdpm-nr-panel',html:I.gear},root);
 panel=el('div',{id:'sdpm-nr-panel','class':'sdpm-nr-panel',role:'group','aria-label':T.menu,hidden:''},root);
 B.show=el('button',{type:'button','class':'sdpm-nr-item','aria-pressed':'true',text:T.show},panel);
 el('hr',{},panel);
 ['bottom','top','mini'].forEach(function(p){B['pos-'+p]=el('button',{type:'button','class':'sdpm-nr-item','data-pos':p,'aria-pressed':String(p==='bottom'),text:T[p]},panel);});
 el('hr',{},panel);
 B.reset=el('button',{type:'button','class':'sdpm-nr-item',text:T.reset},panel);
 el('hr',{},panel);
 var vl=el('label',{'class':'sdpm-nr-voice'},panel);el('span',{text:T.voice},vl);select=el('select',{},vl);
 reason=el('p',{'class':'sdpm-nr-why',hidden:''},panel);
 note=el('div',{'class':'sdpm-nr-note',role:'status','aria-live':'polite',hidden:''},root);noteText=el('span',{},note);
 noteCc=el('button',{type:'button','class':'sdpm-nr-note-cc',text:T.showCc,hidden:''},note);
 bar=el('div',{'class':'sdpm-nr-bar',role:'group','aria-label':T.group},root);
 button('grip',T.grip,bar);
 button('play',T.play,bar);label=el('span',{'class':'sdpm-nr-label'},B.play);button('pause',T.pause,bar);button('stop',T.stop,bar);
 button('cc',T.cc,bar,true);button('mute',T.mute,bar,false);button('fs',T.fs,bar);
 var sp=el('label',{'class':'sdpm-nr-speed'},bar);el('span',{text:T.speed},sp);
 range=el('input',{type:'range',min:'0.5',max:'2',step:'0.1',value:'1.4'},sp);
 rateOut=el('span',{'class':'sdpm-nr-rate','aria-hidden':'true',text:'1.4x'},sp);
 progress=el('span',{'class':'sdpm-nr-progress'},bar);
 status=el('span',{'class':'sdpm-nr-status',role:'status','aria-live':'polite'},bar);
 cap=el('div',{'class':'sdpm-nr-cap',hidden:''},D.body);
 if(S.hostFs)root.setAttribute('data-host-fs','true');
 wire();setRate(1.4);
}
function scrolling(){return !!(Reveal.isScrollView&&Reveal.isScrollView());}
function list(h){var s=slides[h];var slug=s&&s.getAttribute('data-slug');return (slug&&data.slides[slug])||[];}
function total(){return slides.length;}
function canSpeak(){return !!(synth&&S.voice&&!S.fixed);}
function why(){if(!synth)return T.noApi;if(S.fixed)return T.fixed;if(S.lost)return T.lost;
 if(!S.voice&&S.loaded)return S.special?T.special(langName()):T.noVoice(langName());if(S.stuck)return T.stuck;return '';}
function setStatus(){var n=list(S.h).length;progress.textContent=T.pos(S.h+1,total(),n?Math.min(S.ph+1,n):0,n);
 var w=why(),t=S.state==='playing'?T.playing:S.state==='paused'?T.paused:T.stopped;var text=w?t+' · '+T.captionsOnly:t;if(status.textContent!==text)status.textContent=text;
 if(reason.textContent!==w)reason.textContent=w;if(w)reason.removeAttribute('hidden');else reason.setAttribute('hidden','');
 if(w&&w!==S.shown&&S.state==='playing'){S.shown=w;notify(w);}if(!w)S.shown='';
 var first=!S.started,l=first?(canSpeak()||!S.loaded&&synth?T.first:T.firstCaptions):'';
 if(label.textContent!==l){label.textContent=l;B.play.setAttribute('aria-label',l||T.play);B.play.title=l||T.play;}
 if(first)B.play.setAttribute('data-first','true');else B.play.removeAttribute('data-first');
 var playing=S.state==='playing';range.disabled=playing;select.disabled=playing||!S.voices.length;
 [range.parentNode,select.parentNode].forEach(function(n){if(playing)n.title=T.locked;else n.removeAttribute('title');});
 root.setAttribute('data-state',S.state);}
// A reason the reader should see once: above the bar, with "Show captions" when they are off.
function notify(text){noteText.textContent=text;if(S.cc)noteCc.setAttribute('hidden','');else noteCc.removeAttribute('hidden');
 note.removeAttribute('hidden');cap.setAttribute('data-raised','true');wake();clearTimeout(S.noteT);S.noteT=setTimeout(unnote,S.cc?8000:15000);}
function unnote(){clearTimeout(S.noteT);note.setAttribute('hidden','');cap.removeAttribute('data-raised');}
function caption(text){cap.textContent=text||'';if(S.cc&&text)cap.removeAttribute('hidden');else cap.setAttribute('hidden','');}
// The voices: on-device ones of the deck's language whose writing is not a different one. The reader's pick
// (this session) comes first, then the best of the others; novelty voices only when picked by hand.
function candidates(){var all=[],seen={};try{all=synth.getVoices()||[];}catch(e){}
 var c=[];all.forEach(function(v,i){if(!v||v.localService!==true||!v.lang)return;var t=tag(v.lang);if(t.lang!==deck.lang)return;
  if(t.script&&deck.script&&t.script!==deck.script)return;
  var k=(v.voiceURI||'')+'|'+v.name+'|'+v.lang;seen[k]=(seen[k]||0)+1;if(seen[k]>1)k+='#'+seen[k];
  c.push({v:v,i:i,key:k,region:t.region&&t.region===deck.region?0:1,special:special(v),pref:preferred(v)?0:1});});
 var allDefault=c.length>0&&c.every(function(x){return x.v['default'];});
 c.sort(function(a,b){if(a.special!==b.special)return a.special?1:-1;if(a.region!==b.region)return a.region-b.region;if(a.pref!==b.pref)return a.pref-b.pref;
  if(!allDefault){var da=a.v['default']?0:1,db=b.v['default']?0:1;if(da!==db)return da-db;}return a.i-b.i;});
 return {all:all,c:c};}
function loadVoices(){
 if(!synth)return;var r=candidates(),c=r.c;S.voices=c;S.special=c.length&&c.every(function(x){return x.special;});
 if(S.state==='playing'){var same=S.vkey&&c.filter(function(x){return x.key===S.vkey;})[0];
  // While it reads, keep the voice; one that went away leaves the rest to the captions.
  if(same)S.voice=same.v;else if(S.voice){S.voice=null;S.vkey=null;S.lost=true;}}
 else{var m=S.manual&&c.filter(function(x){return x.key===S.manual;})[0];if(!m)S.manual=null;
  var pick=m||c.filter(function(x){return !x.special;})[0]||null;S.voice=pick?pick.v:null;S.vkey=pick?pick.key:null;S.lost=false;}
 while(select.firstChild)select.removeChild(select.firstChild);
 if(!c.length)el('option',{value:'',text:T.none},select);
 if(!S.vkey&&c.length)el('option',{value:'',text:T.none},select);
 c.forEach(function(x){var o=el('option',{value:x.key,text:x.v.name+' ('+x.v.lang+')'},select);if(x.key===S.vkey)o.selected=true;});
 if(c.length||r.all.length)S.loaded=true;setStatus();}
function estimate(p){var t=p.caption||'',cps=CJK.test(t)?S.cps.cjk:S.cps.other;return Math.max(1200,t.length/(cps*S.rate)*1000);}
function learn(p,ms){if(ms<300)return;var t=p.caption||'',k=CJK.test(t)?'cjk':'other',v=t.length/(ms/1000)/S.rate;if(v>0&&isFinite(v))S.cps[k]=S.cps[k]*0.7+v*0.3;}
function clear(){clearTimeout(S.timer);clearTimeout(S.guard);S.timer=S.guard=0;}
function hush(){S.token++;clear();if(synth){try{synth.cancel();}catch(e){}}}
function goto(h){var s=slides[h];if(!s)return;var f=-1;s.querySelectorAll('.fragment').forEach(function(x){var i=parseInt(x.getAttribute('data-fragment-index'),10);if(i>f)f=i;});
 var at=Reveal.getIndices();
 if(scrolling()){if(at.h===h)return;var pg=s.closest('.scroll-page')||s;S.ownUntil=Date.now()+1000;
  // The scroll view shows a page's fragments as it scrolls: its end shows them all.
  try{pg.scrollIntoView({block:f>=0?'end':'start',behavior:'instant'});}catch(e){pg.scrollIntoView(f<0);}return;}
 S.own=true;try{if(f>=0){if(at.h!==h||(at.f===undefined?-1:at.f)<f)Reveal.slide(h,0,f);}else if(at.h!==h)Reveal.slide(h);}finally{S.own=false;}}
function wait(token,ms,then){S.timer=setTimeout(function(){if(token===S.token)then();},ms);}
function run(){
 clear();var token=++S.token,items=list(S.h);goto(S.h);setStatus();
 if(!items.length){caption('');wait(token,2000/S.rate,nextSlide);return;}
 if(S.ph>=items.length){nextSlide();return;}
 var p=items[S.ph];S.est=estimate(p);S.t0=Date.now();
 // Never speak without a chosen on-device voice: the browser would pick one, maybe an online one.
 if(!canSpeak()||S.muted||!p.speech){caption(p.caption);wait(token,S.est,advance);return;}
 var u=new SpeechSynthesisUtterance(p.speech),started=false;u.voice=S.voice;u.lang=S.voice.lang;u.rate=S.rate;u.pitch=1.05;
 u.onstart=function(){if(token!==S.token)return;started=true;S.stuck=false;S.stuckN=0;S.t0=Date.now();caption(p.caption);setStatus();clearTimeout(S.guard);
  S.guard=setTimeout(function(){if(token!==S.token)return;var t=++S.token;try{synth.cancel();}catch(e){}advanceIf(t);},S.est*1.5+2000);};
 u.onend=function(){if(token!==S.token)return;if(started)learn(p,Date.now()-S.t0);advance();};
 u.onerror=function(){if(token!==S.token)return;var t=++S.token;clear();caption(p.caption);wait(t,Math.max(0,S.est-(Date.now()-S.t0)),advance);};
 // A voice that sends no start in 3 s: this phrase goes on with captions; after two in a row, all do.
 S.guard=setTimeout(function(){if(token!==S.token||started)return;var t=++S.token;try{synth.cancel();}catch(e){}
  S.stuck=true;S.stuckN++;if(S.stuckN>=2)S.fixed=true;caption(p.caption);setStatus();wait(t,S.est,advance);},3000);
 try{synth.speak(u);}catch(e){u.onerror();}
}
function advanceIf(t){if(t===S.token)advance();}
function advance(){S.ph++;run();}
function nextSlide(){if(S.h>=total()-1){stop();return;}S.h++;S.ph=0;run();}
function play(){if(S.state==='playing')return;if(synth){try{synth.cancel();}catch(e){}loadVoices();}S.started=true;S.state='playing';wake();run();}
function pause(){if(S.state!=='playing')return;hush();S.state='paused';setStatus();wake();}
function stop(){if(S.state==='stopped')return;hush();S.state='stopped';S.ph=0;S.h=Reveal.getIndices().h;caption('');setStatus();wake();}
function setRate(r){S.rate=Math.round(Math.min(2,Math.max(0.5,r))*10)/10;range.value=String(S.rate);rateOut.textContent=S.rate.toFixed(1)+'x';range.setAttribute('aria-valuetext',T.rate(S.rate));}
function setMuted(m){S.muted=m;B.mute.setAttribute('aria-pressed',String(m));
 if(m&&S.state==='playing'&&synth){var t=++S.token;clearTimeout(S.guard);try{synth.cancel();}catch(e){}clearTimeout(S.timer);wait(t,Math.max(0,S.est-(Date.now()-S.t0)),advance);}}
function setCc(on){S.cc=on;B.cc.setAttribute('aria-pressed',String(on));caption(cap.textContent);if(on)noteCc.setAttribute('hidden','');}
function place(pos){root.setAttribute('data-pos',pos);root.style.left=root.style.top=root.style.right=root.style.bottom=root.style.transform='';
 ['bottom','top','mini'].forEach(function(p){B['pos-'+p].setAttribute('aria-pressed',String(p===pos));});}
function moveBy(dx,dy){var r=root.getBoundingClientRect();moveTo(r.left+dx,r.top+dy);}
function moveTo(x,y){var r=root.getBoundingClientRect(),w=D.documentElement.clientWidth,h=D.documentElement.clientHeight;
 x=Math.max(0,Math.min(w-r.width,x));y=Math.max(0,Math.min(h-r.height,y));root.style.transform='none';root.style.right=root.style.bottom='auto';root.style.left=x+'px';root.style.top=y+'px';}
function openPanel(open){if(open){panel.removeAttribute('hidden');unnote();wake();}else panel.setAttribute('hidden','');gear.setAttribute('aria-expanded',String(open));}
// While it reads, the bar fades after 3 s with no pointer and no focus in it, so it covers less of the slide;
// the captions then sit lower. A pointer move, a touch or the keyboard brings it back.
function wake(){clearTimeout(S.idleT);if(root.hasAttribute('data-idle')){root.removeAttribute('data-idle');cap.removeAttribute('data-low');}
 if(S.state==='playing')S.idleT=setTimeout(idle,3000);}
function idle(){if(S.state!=='playing'||!panel.hasAttribute('hidden')||!note.hasAttribute('hidden')||root.contains(D.activeElement)&&D.activeElement!==D.body)return;
 root.setAttribute('data-idle','true');cap.setAttribute('data-low','true');}
function fullscreen(){var d=D.documentElement;try{if(D.fullscreenElement||D.webkitFullscreenElement){(D.exitFullscreen||D.webkitExitFullscreen).call(D);}
 else{var p=(d.requestFullscreen||d.webkitRequestFullscreen).call(d);if(p&&p.catch)p.catch(function(){});}}catch(e){}}
function wire(){
 B.play.onclick=play;B.pause.onclick=pause;B.stop.onclick=stop;
 B.cc.onclick=function(){setCc(!S.cc);};B.mute.onclick=function(){setMuted(!S.muted);};B.fs.onclick=fullscreen;
 noteCc.onclick=function(){setCc(true);unnote();};
 range.oninput=function(){setRate(parseFloat(range.value));};
 // A voice picked by hand: kept for this session, and a voice that stopped responding is tried again.
 select.onchange=function(){var x=S.voices.filter(function(y){return y.key===select.value;})[0];if(!x)return;
  S.manual=x.key;S.voice=x.v;S.vkey=x.key;S.fixed=S.stuck=S.lost=false;S.stuckN=0;setStatus();};
 gear.onclick=function(){openPanel(panel.hasAttribute('hidden'));};
 B.show.onclick=function(){var on=root.getAttribute('data-hidden')==='true';root.setAttribute('data-hidden',String(!on));B.show.setAttribute('aria-pressed',String(on));};
 ['bottom','top','mini'].forEach(function(p){B['pos-'+p].onclick=function(){place(p);};});
 B.reset.onclick=function(){place('bottom');};
 var drag=null;
 B.grip.addEventListener('pointerdown',function(e){var r=root.getBoundingClientRect();drag={dx:e.clientX-r.left,dy:e.clientY-r.top};try{B.grip.setPointerCapture(e.pointerId);}catch(x){}e.preventDefault();});
 B.grip.addEventListener('pointermove',function(e){if(drag)moveTo(e.clientX-drag.dx,e.clientY-drag.dy);});
 B.grip.addEventListener('pointerup',function(){drag=null;});
 B.grip.addEventListener('keydown',function(e){var s=e.shiftKey?40:8,m={ArrowLeft:[-s,0],ArrowRight:[s,0],ArrowUp:[0,-s],ArrowDown:[0,s]}[e.key];if(m){moveBy(m[0],m[1]);e.preventDefault();}});
 // A touch on the faded bar only brings it back: the button under it is not pressed.
 root.addEventListener('pointerdown',function(e){pointer=true;if(root.hasAttribute('data-idle')&&e.pointerType!=='mouse')swallow=true;wake();},true);
 root.addEventListener('click',function(e){if(swallow){swallow=false;e.stopPropagation();e.preventDefault();}},true);
 root.addEventListener('focusin',wake);root.addEventListener('focusout',function(){setTimeout(wake,0);});
 root.addEventListener('keydown',function(e){pointer=false;wake();
  if(e.key==='Escape'&&!panel.hasAttribute('hidden')){openPanel(false);gear.focus();e.stopPropagation();e.preventDefault();return;}
  if(/^( |Spacebar|Enter|Escape|Home|End|PageUp|PageDown|ArrowLeft|ArrowRight|ArrowUp|ArrowDown)$/.test(e.key))e.stopPropagation();});
 root.addEventListener('click',function(e){if(!pointer)return;pointer=false;var t=e.target.closest&&e.target.closest('button');
  if(t&&t!==gear&&!panel.contains(t))setTimeout(function(){if(root.contains(D.activeElement))D.activeElement.blur();},0);});
 range.addEventListener('change',function(){if(pointer){pointer=false;range.blur();}});
 D.addEventListener('pointerdown',function(e){if(!root.contains(e.target))openPanel(false);});
 D.addEventListener('pointermove',wake,{passive:true});D.addEventListener('keydown',function(e){if(e.key==='Tab')wake();},true);
}
// The Web UI's player says hello: it opens the speaker view itself (the deck's own S is off there), and on its
// Present page it has its own full screen, so the bar's is not shown.
// The host's origin is not known in advance (local or the AWS stack), so the message is taken only from
// window.parent, as a short JSON string of fixed flags; its origin is kept and the reply goes only there.
window.addEventListener('message',function(e){if(e.source!==window.parent||window.parent===window||typeof e.data!=='string'||e.data.length>200||!e.origin||e.origin==='null')return; // nosemgrep: insufficient-postmessage-origin-validation — only window.parent is heard, only fixed flags are read, and its origin is kept for the reply
 var m;try{m=JSON.parse(e.data);}catch(x){return;}if(!m||m.namespace!=='sdpm-host'||m.host!=='web-ui')return;
 S.host=e.origin;S.hostFs=m.fullscreen===true;if(root){if(S.hostFs)root.setAttribute('data-host-fs','true');else root.removeAttribute('data-host-fs');}});
D.addEventListener('keydown',function(e){if(!S.host||e.key!=='s'&&e.key!=='S'||e.altKey||e.ctrlKey||e.metaKey||e.repeat)return;
 var t=e.target;if(t&&(t.isContentEditable||/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName||'')))return;
 window.parent.postMessage(JSON.stringify({namespace:'sdpm',event:'speaker-view'}),S.host);},true);
function start(){
 if(Reveal.isPrintView()||(Reveal.isSpeakerNotes&&Reveal.isSpeakerNotes()))return;
 if(!slides.length)slides=Reveal.getHorizontalSlides();
 build();S.h=Reveal.getIndices().h;
 Reveal.on('slidechanged',function(e){if(S.own||Date.now()<S.ownUntil)return;var h=e.indexh;if(h===S.h)return;S.h=h;S.ph=0;
  if(S.state==='playing'){hush();run();}else setStatus();});
 Reveal.on('paused',pause);Reveal.on('overviewshown',pause);
 if(synth){loadVoices();try{synth.addEventListener('voiceschanged',loadVoices);}catch(e){}setTimeout(function(){S.loaded=true;loadVoices();},2000);}
 setStatus();
 window.addEventListener('pagehide',function(){if(synth){try{synth.cancel();}catch(e){}}});
}
if(Reveal.isReady&&Reveal.isReady())start();else Reveal.on('ready',start);
};"""
NARRATION_JS = _PLAYER.replace("__SDPM_VOICES__", json.dumps(
    {"special": _VOICES["special"], "preferred": _VOICES["preferred"]}, ensure_ascii=False, separators=(",", ":")))

NARRATION_CSS = """#sdpm-narration{position:fixed;left:50%;bottom:16px;transform:translateX(-50%);z-index:2147483000;display:flex;
align-items:center;gap:10px;font:14px/1.2 system-ui,-apple-system,"Segoe UI",sans-serif;color:#fff;user-select:none;-webkit-user-select:none;visibility:visible}
#sdpm-narration[data-pos=top]{top:16px;bottom:auto}
#sdpm-narration[data-pos=mini]{left:16px;bottom:16px;transform:none}
#sdpm-narration[data-pos=mini] .sdpm-nr-grip,#sdpm-narration[data-pos=mini] .sdpm-nr-cc,#sdpm-narration[data-pos=mini] .sdpm-nr-mute,
#sdpm-narration[data-pos=mini] .sdpm-nr-fs,#sdpm-narration[data-pos=mini] .sdpm-nr-speed,#sdpm-narration[data-pos=mini] .sdpm-nr-progress,
#sdpm-narration[data-pos=mini] .sdpm-nr-status,#sdpm-narration[data-host-fs=true] .sdpm-nr-fs{display:none}
#sdpm-narration[data-hidden=true] .sdpm-nr-bar{display:none}
#sdpm-narration .sdpm-nr-bar{display:flex;align-items:center;gap:8px;padding:6px 14px 6px 8px;background:rgba(40,42,48,.92);
border:1px solid rgba(255,255,255,.18);border-radius:999px;box-shadow:0 4px 16px rgba(0,0,0,.35)}
#sdpm-narration .sdpm-nr-bar,#sdpm-narration .sdpm-nr-gear{transition:opacity .3s}
#sdpm-narration[data-idle=true] .sdpm-nr-bar,#sdpm-narration[data-idle=true] .sdpm-nr-gear{opacity:0}
#sdpm-narration button{box-sizing:border-box;margin:0;font:inherit;color:inherit;cursor:pointer}
#sdpm-narration .sdpm-nr-btn{display:inline-flex;align-items:center;justify-content:center;width:40px;height:34px;padding:0;
background:rgba(255,255,255,.12);border:1px solid rgba(255,255,255,.35);border-radius:9px}
#sdpm-narration .sdpm-nr-btn:hover{background:rgba(255,255,255,.22)}
#sdpm-narration .sdpm-nr-btn svg{width:22px;height:22px;flex:none;fill:currentColor;stroke:currentColor;stroke-width:0}
#sdpm-narration .sdpm-nr-play[data-first]{width:auto;gap:4px;padding:0 12px 0 8px}
#sdpm-narration .sdpm-nr-label{white-space:nowrap}
#sdpm-narration .sdpm-nr-label:empty{display:none}
#sdpm-narration .sdpm-nr-grip{width:22px;background:none;border-color:transparent;cursor:grab;touch-action:none}
#sdpm-narration .sdpm-nr-grip svg{width:18px;height:18px;opacity:.7}
#sdpm-narration .sdpm-nr-slash{display:none;fill:none}
#sdpm-narration .sdpm-nr-mute[aria-pressed=true] .sdpm-nr-slash{display:inline;stroke-width:2}
#sdpm-narration .sdpm-nr-cc[aria-pressed=false],#sdpm-narration .sdpm-nr-mute[aria-pressed=true]{background:rgba(255,255,255,.04);color:#c8c8c8}
#sdpm-narration[data-state=playing] .sdpm-nr-play,#sdpm-narration[data-state=paused] .sdpm-nr-pause{background:rgba(120,170,255,.35)}
#sdpm-narration .sdpm-nr-speed{display:inline-flex;align-items:center;gap:8px;margin-left:4px;white-space:nowrap}
#sdpm-narration .sdpm-nr-speed input{width:110px;accent-color:#6ea8ff}
#sdpm-narration .sdpm-nr-rate{min-width:2.6em;text-align:right}
#sdpm-narration .sdpm-nr-progress,#sdpm-narration .sdpm-nr-status{font-size:14px;color:#ececec;white-space:nowrap}
#sdpm-narration .sdpm-nr-status{min-width:5.5em}
#sdpm-narration .sdpm-nr-status:empty{display:none}
#sdpm-narration .sdpm-nr-gear{display:inline-flex;align-items:center;justify-content:center;width:40px;height:40px;padding:0;
border-radius:50%;background:#f4f5f7;color:#333;border:1px solid #c9ccd2;box-shadow:0 2px 8px rgba(0,0,0,.25)}
#sdpm-narration .sdpm-nr-gear svg{width:22px;height:22px;fill:currentColor}
#sdpm-narration .sdpm-nr-panel{position:absolute;left:0;bottom:calc(100% + 8px);min-width:230px;max-height:calc(100vh - 88px);overflow:auto;
box-sizing:border-box;padding:6px 0;background:#f7f8fa;color:#1d1d1f;border:1px solid #d2d5db;border-radius:10px;box-shadow:0 6px 20px rgba(0,0,0,.25)}
#sdpm-narration[data-pos=top] .sdpm-nr-panel{top:calc(100% + 8px);bottom:auto}
#sdpm-narration .sdpm-nr-panel hr{border:0;border-top:1px solid #dcdfe4;margin:4px 0}
#sdpm-narration .sdpm-nr-item{display:block;width:100%;min-height:34px;padding:6px 14px 6px 34px;text-align:left;background:none;border:0;position:relative}
#sdpm-narration .sdpm-nr-item:hover{background:#e8ebf0}
#sdpm-narration .sdpm-nr-item[aria-pressed=true]::before{content:"\\2713";position:absolute;left:14px}
#sdpm-narration .sdpm-nr-voice{display:flex;flex-direction:column;gap:4px;padding:6px 14px}
#sdpm-narration .sdpm-nr-voice select{max-width:280px;font:inherit}
#sdpm-narration .sdpm-nr-why{max-width:280px;margin:0;padding:2px 14px 6px;font-size:13px;line-height:1.4;color:#5a1f00;user-select:text;-webkit-user-select:text}
#sdpm-narration .sdpm-nr-note{position:absolute;left:50%;bottom:calc(100% + 8px);transform:translateX(-50%);display:flex;align-items:center;gap:10px;
box-sizing:border-box;width:max-content;max-width:min(560px,calc(100vw - 32px));padding:8px 12px;background:#f7f8fa;color:#1d1d1f;
border:1px solid #d2d5db;border-radius:10px;box-shadow:0 6px 20px rgba(0,0,0,.25);line-height:1.4;user-select:text;-webkit-user-select:text}
#sdpm-narration .sdpm-nr-note[hidden]{display:none}
#sdpm-narration[data-pos=top] .sdpm-nr-note{top:calc(100% + 8px);bottom:auto}
#sdpm-narration[data-pos=mini] .sdpm-nr-note{left:0;transform:none}
#sdpm-narration .sdpm-nr-note-cc{flex:none;padding:4px 10px;background:#fff;border:1px solid #9aa0a8;border-radius:6px}
#sdpm-narration :focus-visible{outline:3px solid #ffbf47;outline-offset:2px}
#sdpm-narration input:disabled,#sdpm-narration select:disabled{opacity:.55;cursor:not-allowed}
.sdpm-nr-cap{position:fixed;left:50%;bottom:84px;transform:translateX(-50%);z-index:2147482999;width:max-content;max-width:min(90vw,1400px);visibility:visible;
box-sizing:border-box;padding:.3em .7em;background:rgba(0,0,0,.78);color:#fff;border-radius:6px;text-align:center;
font:500 clamp(16px,2.4vw,40px)/1.4 system-ui,-apple-system,"Segoe UI","Hiragino Sans","Yu Gothic UI",sans-serif;
display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;max-height:calc(2.8em + .6em);overflow:hidden;pointer-events:none;transition:bottom .3s}
.sdpm-nr-cap[hidden]{display:none}
.sdpm-nr-cap[data-low=true],#sdpm-narration[data-pos=top]~.sdpm-nr-cap{bottom:16px}
.sdpm-nr-cap[data-raised=true]{bottom:136px}
#sdpm-narration[data-pos=top]~.sdpm-nr-cap[data-raised=true]{bottom:16px}
#sdpm-narration .sdpm-nr-status{max-width:30em;overflow:hidden;text-overflow:ellipsis}
@media (max-width:1000px){#sdpm-narration[data-pos=bottom]{left:calc(50% - 50px)}
#sdpm-narration .sdpm-nr-panel{font-size:13px}#sdpm-narration .sdpm-nr-item{min-height:28px;padding-top:4px;padding-bottom:4px}}
@media (max-width:900px){#sdpm-narration .sdpm-nr-progress{display:none}#sdpm-narration .sdpm-nr-speed input{width:80px}}
@media (max-width:760px){#sdpm-narration .sdpm-nr-status,#sdpm-narration .sdpm-nr-speed>span:first-child{display:none}
#sdpm-narration .sdpm-nr-speed input{width:70px}#sdpm-narration{gap:6px}#sdpm-narration .sdpm-nr-bar{gap:5px;padding:5px 10px 5px 6px}}
@media (max-width:520px){#sdpm-narration .sdpm-nr-speed,#sdpm-narration .sdpm-nr-fs,#sdpm-narration .sdpm-nr-grip{display:none}
#sdpm-narration[data-pos=bottom]{left:50%}#sdpm-narration .sdpm-nr-btn{width:34px;height:32px}.sdpm-nr-cap{-webkit-line-clamp:3;max-height:calc(4.2em + .6em)}}
@media (prefers-reduced-motion:reduce){#sdpm-narration .sdpm-nr-bar,#sdpm-narration .sdpm-nr-gear,.sdpm-nr-cap{transition:none}}
@media print{#sdpm-narration,.sdpm-nr-cap{display:none!important}}"""


__all__ = ["CJK_LIMIT", "LATIN_LIMIT", "NARRATION_CSS", "NARRATION_JS", "narration_phrases", "narration_script"]
