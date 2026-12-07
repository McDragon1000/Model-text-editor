// Eval pages: makes the options under "## Questions" tappable and builds one
// line of answers to paste into the chat. No answer key ever reaches the page.
(function(){
document.addEventListener('DOMContentLoaded',function(){
  var art=document.querySelector('article.page'), bar=document.querySelector('.quiz-bar');
  if(!art||!bar) return;
  var sm=location.pathname.match(/session0*(\d+)/), tag=sm?'S'+sm[1]+' eval':'Eval';
  var key='bp-eval:'+location.pathname, saved={};
  try{saved=JSON.parse(localStorage.getItem(key)||'{}')||{};}catch(e){}

  // collect questions: a <p> starting "Qn." inside the Questions section, then the first <ul> after it
  var qs=[], inQ=false, cur=null;
  Array.prototype.forEach.call(art.children,function(el){
    if(el.tagName==='H2'){inQ=/^questions/i.test(el.textContent.trim()); cur=null; return;}
    if(!inQ) return;
    if(el.tagName==='P'){
      var m=el.textContent.trim().match(/^Q(\d+)\b/);
      if(m){cur={id:'Q'+m[1], multi:/select all/i.test(el.textContent), opts:[]}; qs.push(cur);}
      return;
    }
    if(el.tagName==='UL'&&cur&&!cur.ul){cur.ul=el; wire(cur);}
  });
  if(!qs.length){bar.remove(); return;}

  function wire(q){
    q.ul.classList.add('quiz');
    Array.prototype.forEach.call(q.ul.children,function(li){
      var m=li.textContent.trim().match(/^\(([a-z])\)/i); if(!m) return;
      var letter=m[1].toLowerCase(), lab=document.createElement('label'), inp=document.createElement('input');
      inp.type=q.multi?'checkbox':'radio'; inp.name='quiz-'+q.id; inp.value=letter;
      inp.checked=(saved[q.id]||[]).indexOf(letter)>=0;
      var txt=document.createElement('span');   // one flex item, so inline code stays inline
      while(li.firstChild) txt.appendChild(li.firstChild);
      lab.appendChild(inp); lab.appendChild(txt); li.appendChild(lab); li.classList.add('quiz-opt');
      li.classList.toggle('on',inp.checked);
      inp.addEventListener('change',update);
      q.opts.push({letter:letter, inp:inp, li:li});
    });
  }

  var out=bar.querySelector('code'), count=bar.querySelector('.quiz-count');
  function picks(q){return q.opts.filter(function(o){return o.inp.checked;}).map(function(o){return o.letter;});}
  function line(){return tag+': '+qs.map(function(q){var p=picks(q);return q.id+' '+(p.length?p.join(','):'–');}).join(' · ');}
  function update(){
    var s={}, done=0;
    qs.forEach(function(q){var p=picks(q); if(p.length){s[q.id]=p; done++;} q.opts.forEach(function(o){o.li.classList.toggle('on',o.inp.checked);});});
    try{localStorage.setItem(key,JSON.stringify(s));}catch(e){}
    out.textContent=line(); count.textContent=done+'/'+qs.length+' answered';
  }
  bar.querySelector('.quiz-copy').addEventListener('click',function(){
    var b=this, txt=line(), ok=function(){b.textContent='Copied'; setTimeout(function(){b.textContent='Copy answers';},1500);};
    if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(txt).then(ok,fallback);} else fallback();
    function fallback(){var r=document.createRange(); r.selectNodeContents(out); var sel=getSelection(); sel.removeAllRanges(); sel.addRange(r);
      try{document.execCommand('copy'); ok();}catch(e){b.textContent='Select + copy';}}
  });
  bar.querySelector('.quiz-clear').addEventListener('click',function(){
    if(!confirm('Clear all answers on this page?')) return;
    qs.forEach(function(q){q.opts.forEach(function(o){o.inp.checked=false;});}); update();
  });
  bar.hidden=false; update();
});
})();
