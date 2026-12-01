# Accepted marks

Per-viewer "Accepted" checkboxes for a reader who validates merged PRs in a
deployed app. Each mark lives in the reader's browser or in a file they keep,
never in the published page, so two readers never see each other's marks.

Add this to a merged-PR digest when the reader asks to track validation,
acceptance or sign-off. It needs the filter bar
([filter-bar.md](filter-bar.md)), which hides accepted cards on request.

## Where marks can be saved

The same page has to work as an exported HTML file, on a normal web host, as
a hosted Amp artifact and in other tools' sandboxed HTML views. Those
differ:

| Capability | Exported file or web host | Hosted Amp artifact |
| --- | --- | --- |
| localStorage and every other browser storage | Works | Blocked: the page runs in a sandboxed frame with no origin |
| `<a download>` on a Blob | Normal download | Amp's injected bootstrap turns it into an MCP Apps `ui/download-file` request, and Amp asks "Download file?" |
| `<input type=file>` | Works | Works |
| `confirm()`, `alert()` | Works | Return at once with no dialog |
| Clipboard API, `window.open`, `fetch` | Works | Blocked |
| URL `#hash` | Read on load | Not passed in from the outer page |

Nothing in a hosted Amp artifact survives a reload except a file the reader
saves, so the design is one in-memory set of marks with three ways in and
out:

- **Autosave** to localStorage when a probe write succeeds.
- **Save progress / Load progress**: a small JSON file. One `<a download>`
  click covers browsers, Amp, and other MCP Apps hosts whose bootstrap does
  the same. Load replaces the current marks with the file's, so restoring an
  older file also restores its unchecked PRs.
- **Progress code**: the accepted PR numbers as plain text, such as
  `3801,3809`, shown in a selectable box with an Apply button. It works in
  any host, including one that blocks downloads and file pickers. An
  exported page also reads `#accepted=3801,3809` from its URL on load.

Reset uses a two-click confirm, because `confirm()` returns `false` silently
in a sandbox. A status line says which kind of saving this view has.

## Markup

Put the bar inside `.filters`, after `.chips`. Set `data-key` to
`pr-digest:<owner/repo>:<branch>:accepted`; keep it namespaced because
every artifact a host serves from one origin shares one localStorage.

```html
<div class="accbar" data-key="pr-digest:OWNER/REPO:BRANCH:accepted">
  <span id="acount" aria-live="polite"></span>
  <label><input type="checkbox" id="hideacc"> Hide accepted</label>
  <button type="button" id="accsave">Save progress</button>
  <button type="button" id="accload">Load progress</button>
  <input type="file" id="accfile" accept="application/json,.json,.txt" hidden>
  <button type="button" id="accreset">Reset accepted</button>
  <details class="acccode"><summary>Progress code</summary>
    <textarea id="acctext" rows="2" spellcheck="false" aria-label="Progress code: accepted PR numbers"></textarea>
    <button type="button" id="accapply">Apply code</button>
  </details>
  <span class="accstatus" id="accstatus" aria-live="polite"></span>
</div>
```

## Styles

```css
.accept{float:right;display:flex;align-items:center;gap:6px;font-size:13px;color:var(--mute);cursor:pointer;margin-left:12px;user-select:none}
.accept input{width:16px;height:16px;accent-color:#2e8b57;cursor:pointer}
article.accepted{border-color:#2e8b57;box-shadow:inset 4px 0 0 #2e8b57}
article.accepted .accept{color:#2e8b57;font-weight:600}
.accbar{display:flex;flex-wrap:wrap;gap:8px 10px;align-items:center;margin-top:8px;font-size:13px;color:var(--mute)}
.accbar label{display:flex;align-items:center;gap:6px;cursor:pointer;white-space:nowrap}
.acccode{flex-basis:100%}
.acccode summary{cursor:pointer}
.acccode textarea{width:100%;font:12px ui-monospace,monospace;margin:6px 0;padding:6px 8px;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--ink)}
.accstatus{flex-basis:100%}
.accstatus.warn{color:#b8860b}
```

## Script

Run it before the filter-bar script. It registers a filter predicate that
hides accepted cards while Hide accepted is on, and calls
`window.prDigestFilter()`, which the filter bar defines, when marks change.

```js
(function(){
  var bar=document.querySelector(".accbar");if(!bar)return;
  var KEY=bar.dataset.key,$=function(id){return document.getElementById(id);};
  var arts=Array.prototype.slice.call(document.querySelectorAll("article[data-num]"));
  var store=null;
  try{localStorage.setItem(KEY+":probe","1");localStorage.removeItem(KEY+":probe");store=localStorage;}catch(e){}
  var marks={};
  if(store)try{marks=JSON.parse(store.getItem(KEY)||"{}")||{};}catch(e){marks={};}
  var hash=/[#&]accepted=([\d,]+)/.exec(location.hash);
  if(hash)hash[1].split(",").forEach(function(n){if(n&&!marks[n])marks[n]=new Date().toISOString();});
  var status=$("accstatus");
  function say(text,warn){status.textContent=text;status.classList.toggle("warn",!!warn);}
  var baseline=store?"Marks are saved in this browser.":"This view can't save marks by itself. Use Save progress before you close it, then Load progress or a progress code to bring them back.";
  function persist(){if(store)try{store.setItem(KEY,JSON.stringify(marks));}catch(e){}}
  function count(n){return n+(n===1?" mark":" marks");}
  function code(){return Object.keys(marks).sort(function(a,b){return a-b;}).join(",");}
  function render(){
    arts.forEach(function(a){var on=!!marks[a.dataset.num];a._acc.checked=on;a.classList.toggle("accepted",on);});
    var n=arts.filter(function(a){return marks[a.dataset.num];}).length;
    $("acount").textContent=n+" of "+arts.length+" accepted";
    if(document.activeElement!==$("acctext"))$("acctext").value=code();
    if(window.prDigestFilter)window.prDigestFilter();
  }
  function replace(next,source){marks=next;persist();render();say("Loaded "+count(Object.keys(next).length)+" from "+source+". "+baseline,!store);}
  function parse(text){
    var next={},now=new Date().toISOString(),data=null;
    try{data=JSON.parse(text);}catch(e){}
    if(data&&data.accepted&&typeof data.accepted==="object"){
      if(data.key&&data.key!==KEY)throw new Error("That file is for "+data.key.replace(/:accepted$/,"")+".");
      Object.keys(data.accepted).forEach(function(n){if(/^\d+$/.test(n))next[n]=data.accepted[n]||now;});
    }else(String(text).match(/\d+/g)||[]).forEach(function(n){next[n]=now;});
    return next;
  }
  arts.forEach(function(a){
    var l=document.createElement("label"),cb=document.createElement("input");
    l.className="accept";l.title="Mark as validated in the deployed app";
    cb.type="checkbox";l.appendChild(cb);l.appendChild(document.createTextNode("Accepted"));
    a.insertBefore(l,a.firstChild);a._acc=cb;
    cb.addEventListener("change",function(){
      if(cb.checked)marks[a.dataset.num]=new Date().toISOString();else delete marks[a.dataset.num];
      persist();render();
    });
  });
  (window.prDigestPredicates=window.prDigestPredicates||[]).push(function(a){return !($("hideacc").checked&&a.classList.contains("accepted"));});
  $("hideacc").addEventListener("change",function(){if(window.prDigestFilter)window.prDigestFilter();});
  $("accsave").addEventListener("click",function(){
    var body=JSON.stringify({key:KEY,saved:new Date().toISOString(),accepted:marks},null,2);
    var link=document.createElement("a");
    link.href=URL.createObjectURL(new Blob([body],{type:"application/json"}));
    link.download=KEY.replace(/:accepted$/,"").replace(/[^\w.-]+/g,"-")+"-accepted.json";
    document.body.appendChild(link);link.click();link.remove();
    setTimeout(function(){URL.revokeObjectURL(link.href);},10000);
    $("acctext").closest("details").open=!store;
    say("Saving "+count(Object.keys(marks).length)+". If no file appears, copy the progress code below instead.",!store);
  });
  $("accload").addEventListener("click",function(){$("accfile").value="";$("accfile").click();});
  $("accfile").addEventListener("change",function(){
    var f=this.files&&this.files[0];if(!f)return;
    f.text().then(function(t){replace(parse(t),f.name);}).catch(function(e){say("Couldn't load "+f.name+": "+e.message,true);});
  });
  $("accapply").addEventListener("click",function(){
    try{replace(parse($("acctext").value),"the progress code");}catch(e){say(e.message,true);}
  });
  var armed=null,reset=$("accreset");
  reset.addEventListener("click",function(){
    if(!armed){
      reset.textContent="Click again to clear "+count(Object.keys(marks).length);
      armed=setTimeout(function(){armed=null;reset.textContent="Reset accepted";},4000);
      return;
    }
    clearTimeout(armed);armed=null;reset.textContent="Reset accepted";
    marks={};persist();render();say("Cleared every accepted mark. "+baseline,!store);
  });
  say(baseline,!store);
  render();
})();
```

## Check before publishing

Verify both places, because they save differently:

- **Exported file** (open the HTML directly): check two PRs and reload; both
  stay checked. Hide accepted removes them from view and the count. Reset
  needs two clicks.
- **Hosted artifact:** the status line says the view can't save by itself.
  Save progress brings up Amp's "Download file?" dialog. Load progress with
  that file, or Apply with a code such as `3801,3809`, restores the marks.
