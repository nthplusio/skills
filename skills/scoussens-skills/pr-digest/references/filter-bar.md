# Filter bar

Every digest and inventory gets a sticky bar under the synthesis with a
search box and multi-select category chips. A reader looking for one PR, one
person's work, or one theme should not have to scroll the whole page.

## Contract

- **Placement.** Directly under the collapsed synthesis and above the tabs,
  if any. `position: sticky; top: 0`, so it stays reachable while scrolling.
- **Chips come from the section `<h2>` headings.** Each heading that has at
  least one card under it gets a pill chip labeled with the heading text and
  its card count. A heading with no cards, such as a running digest's
  "Refresh log", gets no chip. Never hard-code the category list: sections
  added later, by a refresh or a hand edit, get a chip on the next load.
- **"All" chip.** Pressed when no category is picked. Clicking it clears the
  picks. Chips toggle independently; picking several shows their union.
- **Search.** Matches PR number (with or without `#`), title, author,
  branch, ticket and the card's visible text. Every whitespace-separated term
  must match. It does not search the hidden teach prompt, which repeats file
  paths and fallback instructions and would make every card match words such
  as "artifact" or "diff".
- **Count and empty state.** A "Showing N of M PRs" line updates on every
  change (`aria-live="polite"`). Headings with no visible cards hide. When
  nothing matches, show "No PRs match these filters."
- **Tabs.** With tabs, chips come from the headings in every panel, and each
  tab button shows how many of its cards are visible, so a match in the
  hidden panel is not invisible.
- **Every card is an `<article>` under an `<h2>`.** This holds for compact
  housekeeping rows and light-pass rows too, since Step 7 already puts each
  one on an `<article>`. A card outside any section cannot be filtered.

## Markup

Place this after `</details>` of the synthesis:

```html
<div class="filters">
  <input type="search" id="q" placeholder="Search PRs by title, number, author, ticket or text" aria-label="Search PRs">
  <div class="chips" id="chips" role="group" aria-label="Filter by category"><button class="chip" data-all aria-pressed="true">All</button><span class="fcount" id="fcount" aria-live="polite"></span></div>
</div>
<p class="empty" id="empty" hidden>No PRs match these filters.</p>
```

For tabs, give each tab button an empty `<span class="n"></span>` and an
`aria-controls` naming its panel's `id`.

## Styles

These use the page's palette variables; rename them to match.

```css
.filters{position:sticky;top:0;z-index:2;background:var(--bg);padding:10px 0 12px;margin-bottom:8px;border-bottom:1px solid var(--line)}
.filters input[type=search]{width:100%;font:inherit;padding:8px 12px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink);margin-bottom:8px}
.chips{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.chip{border-radius:999px;padding:4px 12px}
.chip[aria-pressed="true"]{background:var(--accent);border-color:var(--accent);color:var(--card)}
.chip .n,[aria-controls] .n{opacity:.7;margin-left:4px}
.fcount{color:var(--mute);font-size:12px;margin-left:auto}
.empty{color:var(--mute);text-align:center;padding:24px}
[hidden]{display:none!important}
```

## Script

Run it last, at the end of `<body>`, after the teach-button script and the
optional [accepted marks](accepted-marks.md) and
[deployment badges](deployments.md) scripts. Those extend it in three ways:
`data-tokens` on a card adds search terms such as `live:acme-test`;
each function in `window.prDigestPredicates` can hide a card by returning
`false`; and they call `window.prDigestFilter()` when their state changes.

```js
(function(){
  var sections=[],cur=null;
  document.querySelectorAll("h2, article").forEach(function(el){
    if(el.tagName==="H2"){cur={h:el,name:el.textContent.trim(),arts:[]};sections.push(cur);return;}
    if(!cur)return;
    var d=el.dataset,text=Array.prototype.map.call(el.querySelectorAll("h3,.meta,.co,.pill,p"),function(n){return n.textContent;});
    d.search=[d.num,d.title,d.author,d.branch,d.tokens||""].concat(text).join(" ").toLowerCase();
    cur.arts.push(el);
  });
  sections=sections.filter(function(s){return s.arts.length;});
  var chips=document.getElementById("chips"),all=chips.querySelector("[data-all]"),count=document.getElementById("fcount"),
      q=document.getElementById("q"),empty=document.getElementById("empty"),picked=new Set(),total=0;
  sections.forEach(function(s){
    total+=s.arts.length;
    var b=document.createElement("button"),n=document.createElement("span");
    b.className="chip";b.setAttribute("aria-pressed","false");b.textContent=s.name;
    n.className="n";n.textContent=s.arts.length;b.appendChild(n);
    b.addEventListener("click",function(){picked.has(s.name)?picked.delete(s.name):picked.add(s.name);apply();});
    s.btn=b;chips.insertBefore(b,count);
  });
  all.addEventListener("click",function(){picked.clear();apply();});
  q.addEventListener("input",apply);
  window.prDigestFilter=apply;
  function apply(){
    var terms=q.value.toLowerCase().trim().split(/\s+/).filter(Boolean),shown=0;
    sections.forEach(function(s){
      var on=!picked.size||picked.has(s.name),vis=0;
      s.btn.setAttribute("aria-pressed",String(picked.has(s.name)));
      s.arts.forEach(function(a){
        var ok=on&&(window.prDigestPredicates||[]).every(function(p){return p(a);})&&terms.every(function(t){return a.dataset.search.indexOf(t.replace(/^#/,""))>-1;});
        a.hidden=!ok;if(ok)vis++;
      });
      s.h.hidden=!vis;shown+=vis;
    });
    document.querySelectorAll("[aria-controls] .n").forEach(function(n){
      var panel=document.getElementById(n.parentNode.getAttribute("aria-controls"));
      if(panel)n.textContent=panel.querySelectorAll("article:not([hidden])").length;
    });
    all.setAttribute("aria-pressed",String(!picked.size));
    count.textContent="Showing "+shown+" of "+total+" PRs";
    empty.hidden=shown>0;
  }
  apply();
})();
```

## Check before publishing

Open the page in a browser, or with `agent-browser` when available, and
confirm: the chip counts sum to the PR total, picking two chips shows both
sections, searching a PR number with `#` finds that card, a word that occurs
only in the teach prompt (such as `pr-teacher`) matches nothing, and the
empty state appears for nonsense input.
