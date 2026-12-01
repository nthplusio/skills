# Deployment badges

Show where each merged PR is live: one badge per environment on every card,
computed from the commits each environment's services were built from. Use
this when the user gives deployed commits ("this is what's on Acme
Test"), a build or health page, or asks which PRs are live and where. A
running digest keeps the badges current as new PRs merge.

## Input

The user supplies environments and their build commits. Never infer a
deployment from a merge, a branch name, or a release tag alone. Accept a
screenshot of a build page, a pasted table, or text, and write it down as
`environments.json` in the run's scratch directory:

```json
{
  "acme-test": {
    "label": "Acme Test",
    "source": "the health page, checked Nov 30 8:47 PM CST",
    "services": {"web": "1a2b3c4", "api": "5d6e7f8"}
  },
  "production": {
    "label": "Production",
    "source": "the health page, checked Nov 30 9:10 PM CST",
    "services": {"web": "4f1c2aa", "api": "4f1c2aa"}
  }
}
```

- Keep environment IDs short, lowercase and stable. They become search
  tokens and data attributes.
- Keep `source`: it is what the page cites, and the reader needs to know
  how old the information is.
- List every service the environment reports. Services usually build from
  different commits.
- A new message for one environment replaces that environment's entry and
  leaves the others alone. Keep the file with the running digest's source so
  every refresh reuses it.

## Check each PR

Run `bash "$SKILL_DIR/scripts/check_deployed.sh" <target-checkout> merged.json environments.json`.
It needs a full clone of the target repository; `merged.json` is
`find_merged_prs.sh` output, whose `mergeCommit` feeds the check without
one `gh pr view` per PR. For every environment and PR, the output lists the
services whose build contains the PR's merge commit, using
`git merge-base --is-ancestor`. It exits 3 when the clone is shallow or a
build commit can't be found after a fetch. Stop and fix the clone; a
missing commit otherwise reads as "not live."

## Decide what each badge says

Per environment, a PR is:

- **Live** when every service build contains it.
- **Partly live** when some service builds contain it. Name them:
  "API only." When the PR changes nothing in the other service, say so in
  the tooltip, because then it is effectively live. Check the PR's files
  before saying that.
- **Not live** when no build contains it.

Say plainly when a PR changes something the environment's builds don't
cover, such as CI, docs, devtools or a pipeline service with no reported
commit. Those PRs can be live without a deployment or unknowable from the
input; don't call them live because the ancestry check passed.

When a build comes from a release branch that receives cherry-picks, the
ancestry check reports cherry-picked PRs as not live. Say this in the
banner rather than matching by title.

## Markup

Put the data in one JSON block, so a refresh replaces one element instead of
editing every card. Use the full service SHAs the script returns, and give
`short` for display.

```html
<script type="application/json" id="deployments">
{"checked":"Nov 30, 8:50 PM CST","envs":[
  {"id":"acme-test","label":"Acme Test","source":"the health page, checked Nov 30 8:47 PM CST",
   "services":{"web":{"short":"1a2b3c4","built":"Nov 30 6:05 PM"},"api":{"short":"5d6e7f8","built":"Nov 30 6:32 PM"}},
   "prs":{"101":["web","api"],"102":["api"],"103":[]},
   "notes":{"102":"API only; the PR changes no web code."}}
]}
</script>
<div class="deploybar" id="deploybar"></div>
```

Place `#deploybar` under the masthead tiles. Inside `.filters`, after
`.chips`, add the deploy-status filter; the script fills it with one chip per
environment and state that has PRs:

```html
<div class="chips" id="deploychips" role="group" aria-label="Filter by deploy status"><span class="hint">Deploy status:</span></div>
```

Leave out all three elements when no environment is known; the script does
nothing without them.

## Styles

```css
.deploybar{font-size:13px;color:var(--mute);margin:-8px 0 16px}
.deploybar p{margin:2px 0}
.env{display:inline-block;margin-left:6px;padding:1px 8px;border-radius:999px;font-size:11px;font-weight:600;vertical-align:middle;white-space:nowrap}
.env.live{background:#e6f4ea;color:#1e7a3c;border:1px solid #b7dfc3}
.env.partial{background:#fff4dc;color:#8a5a00;border:1px solid #f0d28c}
#deploychips{margin-top:6px}
.env.not{background:transparent;color:var(--mute);border:1px dashed var(--line)}
@media (prefers-color-scheme:dark){.env.live{background:#173b24;color:#8fd6a5;border-color:#2c6b40}.env.partial{background:#3a2c0c;color:#f0c46a;border-color:#6b5218}}
```

## Script

Run it before the filter-bar script. The deploy-status chips are single
choice ("All" or one environment and state) and combine with the category
chips, search and Hide accepted.

```js
(function(){
  var el=document.getElementById("deployments"),bar=document.getElementById("deploybar");
  if(!el||!bar)return;
  var data=JSON.parse(el.textContent),arts=document.querySelectorAll("article[data-num]"),pick="";
  function esc(t){var d=document.createElement("div");d.textContent=t;return d.innerHTML;}
  bar.innerHTML=data.envs.map(function(e){
    var names=Object.keys(e.services),live=0;
    Array.prototype.forEach.call(arts,function(a){if((e.prs[a.dataset.num]||[]).length===names.length)live++;});
    var builds=names.map(function(n){var s=e.services[n];return esc(n)+" <code>"+esc(s.short)+"</code>"+(s.built?" (built "+esc(s.built)+")":"");}).join(", ");
    return "<p><b>"+esc(e.label)+"</b>: "+live+" of "+arts.length+" PRs live. Builds: "+builds+". From "+esc(e.source)+".</p>";
  }).join("")+"<p>Search <code>live:&lt;env&gt;</code>, <code>partial:&lt;env&gt;</code> or <code>notlive:&lt;env&gt;</code>, such as <code>notlive:"+esc(data.envs[0].id)+"</code>. Checked "+esc(data.checked)+".</p>";
  Array.prototype.forEach.call(arts,function(a){
    var meta=a.querySelector(".meta")||a,tokens=[];
    data.envs.forEach(function(e){
      var names=Object.keys(e.services),hits=e.prs[a.dataset.num];
      var b=document.createElement("span"),state,text;
      if(!hits){state="not";text=e.label+": not checked";}
      else if(hits.length===names.length){state="live";text="Live on "+e.label;}
      else if(hits.length){state="partial";text=e.label+": "+hits.join(", ")+" only";}
      else{state="not";text="Not on "+e.label;}
      b.className="env "+state;b.textContent=text;
      b.title=(e.notes&&e.notes[a.dataset.num])||("Builds: "+names.map(function(n){return n+" "+e.services[n].short;}).join(", "));
      meta.appendChild(b);
      tokens.push((state==="live"?"live:":state==="partial"?"partial:":"notlive:")+e.id);
    });
    a.dataset.tokens=((a.dataset.tokens||"")+" "+tokens.join(" ")).trim();
  });
  var chips=document.getElementById("deploychips");
  if(chips){
    var opts=[["","All",arts.length]];
    data.envs.forEach(function(e){
      [["live:","Live on "],["partial:","Partly on "],["notlive:","Not on "]].forEach(function(s){
        var token=s[0]+e.id,n=Array.prototype.filter.call(arts,function(a){return (" "+a.dataset.tokens+" ").indexOf(" "+token+" ")>-1;}).length;
        if(n)opts.push([token,s[1]+e.label,n]);
      });
    });
    var btns=opts.map(function(o){
      var b=document.createElement("button"),c=document.createElement("span");
      b.type="button";b.className="chip";b.textContent=o[1];c.className="n";c.textContent=o[2];b.appendChild(c);
      b.addEventListener("click",function(){pick=o[0];btns.forEach(function(x,i){x.setAttribute("aria-pressed",String(opts[i][0]===pick));});if(window.prDigestFilter)window.prDigestFilter();});
      b.setAttribute("aria-pressed",String(!o[0]));chips.appendChild(b);return b;
    });
    (window.prDigestPredicates=window.prDigestPredicates||[]).push(function(a){return !pick||(" "+a.dataset.tokens+" ").indexOf(" "+pick+" ")>-1;});
  }
})();
```

## Refresh

When the user sends new commits for an environment, update its entry in
`environments.json`, rerun `check_deployed.sh`, and replace the
`#deployments` block. In a running digest, rerun the check on every refresh
even without new commits, so new PRs get a badge, and add a Refresh log line
when an environment's builds change: "Acme Test now web `9a8b7c6`,
API `9e8f7a6`: 8 more PRs live."
