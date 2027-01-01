"use strict";
const $ = id => document.getElementById(id);
const num = id => Number($(id).value);
const f = v => Number(v).toFixed(2);
const pct = v => Math.round(v * 100) + "%";
const clock = t => [Math.floor(t / 3600), Math.floor(t / 60) % 60, t % 60].map(v => String(v).padStart(2,"0")).join(":");
const colors = ["#ff9b59","#70d7c2","#a6a0f3","#f6cf72","#dd8cbe","#82b5ed","#e58280"];
const presets = {
  blank: [],
  novel: [{kind:"stimulus",novelty:1,relevance:1}],
  evidence: [{kind:"stimulus",novelty:1,relevance:1}, ...["support","support","support","oppose"].map(mode=>({kind:"evidence",mode,quality:.9}))],
  anticipation: [{kind:"expect",delay:60,window:30,confidence:.8,desirability:1,importance:1},{kind:"tick",seconds:30}]
};
let commands=[], full=null, view=null, cursor=0, busy=false, timer=null;
let openGoals=new Set(), openDecisionGoals=new Set(), models=[{label:"mock",model_id:"mock",remote:false}];
function error(message){$("error").textContent=message || "";$("error").hidden=!message;}
async function evaluate(list){
  const res=await fetch("/api/evaluate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({version:1,commands:list})});
  const result=await res.json();if(!res.ok)throw Error(result.error || "Evaluation failed");return result;
}
function pause(){clearInterval(timer);timer=null;$("play").textContent="▶ Play";}
function canEdit(){return cursor===commands.length && !busy && commands.length<600;}
async function update(list, position=list.length, replace=true){
  if(busy)return;busy=true;syncControls();error("");
  try{
    if(replace){const result=await evaluate(list);commands=list;full=result;view=result;cursor=list.length;}
    else{const result=position===commands.length?full:await evaluate(commands.slice(0,position));view=result;cursor=position;}
    if(commands.length>=600)pause();
    render();
  }catch(e){pause();error(e.message);}
  finally{busy=false;syncControls();}
}
function add(cmd){if(canEdit())return update([...commands,cmd]);}
function syncControls(){
  const live=cursor===commands.length, limit=commands.length>=600;
  document.querySelectorAll("[data-edit]").forEach(el=>el.disabled=!live||limit||busy||el.dataset.blocked==="true");
  $("play").disabled=!live||limit||busy;$("step").disabled=!live||limit||busy;
  $("fork").disabled=live||busy;$("latest").disabled=live||busy;
  $("scrub").disabled=busy;$("safety").disabled=!live||limit||busy;
  for(const id of ["load","reset","import"])$(id).disabled=busy;
  $("export").disabled=busy||!full;
  const model=models.find(m=>m.label===$("model").value);
  const blocked=!view||view.state.stopped||!view.safety_clear||view.conversation.length>=40;
  $("model").disabled=busy;
  $("message").disabled=!live||limit||busy||blocked;
  $("send").disabled=$("message").disabled||!model||(model.remote&&!$("consent").checked);
  $("consent").disabled=busy;
  for(const el of $("route-form").elements)el.disabled=!live||limit||busy;
}
function button(text,fn,disabled=false){
  const b=document.createElement("button");b.type="button";b.textContent=text;b.dataset.edit="";b.dataset.blocked=String(disabled);b.onclick=fn;return b;
}
function decisionRow(name,before,after){
  const row=document.createElement("div");row.className="decision-row";
  const fmt=v=>typeof v==="number"?v.toFixed(3):v===null||v===undefined?"—":String(v);
  for(const text of [name,fmt(before)+" → "+fmt(after),typeof before==="number"&&typeof after==="number"?(after-before>=0?"+":"")+(after-before).toFixed(3):""]){
    const span=document.createElement("span");span.textContent=text;row.append(span);
  }
  if(typeof before==="number"&&typeof after==="number")row.lastChild.className=after<before?"negative":"positive";
  return row;
}
function decisionText(tag,value,className=""){
  const el=document.createElement(tag);el.textContent=value;el.className=className;return el;
}
function renderDecision(){
  const d=view.decision, root=$("decision"), prev=d.previous, cur=d.current, selection=d.selection;
  root.replaceChildren();$("decision-step").textContent="#"+d.step+" · "+clock(cur.time)+" · rev "+cur.revision;
  const summary=document.createElement("div");summary.className="decision-summary";
  summary.append(decisionText("strong",(prev?prev.selected||"None":"Initial")+" → "+(cur.selected||"None")));
  const rule=selection.rule==="all_goals_blocked"?"All goals blocked by eligibility gates":selection.rule==="no_positive_eligible_score"?"No eligible goal has a positive score":selection.alternative?(selection.tie_break?"Equal scores; stable goal ID tie-break":"Highest eligible score · "+selection.margin.toFixed(3)+" ahead of "+selection.alternative):"Only eligible positive proposal";
  summary.append(decisionText("span",rule,"muted"));root.append(summary);
  const command=d.command?.kind==="model_turn"?"Model turn · "+d.command.model+" ("+d.command.model_id+") · advisory only":
    d.command?.kind==="model_turn_redacted"?"Redacted model turn · advisory only":
    d.command?Object.entries(d.command).map(([k,v])=>k+"="+v).join(" · "):"Initial profile and goals";
  root.append(decisionText("p",command+" · cause: "+cur.cause+(d.command?.kind==="governance"?" (host gate; reducer revision unchanged)":""),"decision-input"));
  const grid=document.createElement("div");grid.className="decision-grid";
  const left=document.createElement("div"),right=document.createElement("div");
  left.append(decisionText("h3","State changes"));
  const changed=(name,b,a)=>{if(b!==a){left.append(decisionRow(name,b,a));return true;}return false;};
  let count=0;
  for(const [k,v] of Object.entries(cur.signals))count+=Number(changed(k,prev?.signals[k]??null,v));
  for(const k of ["probability","mass","gap","conflict"])count+=Number(changed("belief "+k,prev?.belief[k]??null,cur.belief[k]));
  for(const k of ["safety_clear","stopped","active_goal_id"])count+=Number(changed(k,prev?.[k]??null,cur[k]));
  for(const [k,v] of Object.entries(cur.expectations))count+=Number(changed(k,prev?.expectations[k]??null,v));
  const expectationIds=new Set([...Object.keys(prev?.anticipation||{}),...Object.keys(cur.anticipation)]);
  for(const id of expectationIds)for(const k of ["excitement","caution","curiosity"])count+=Number(changed(id+" "+k,prev?.anticipation[id]?.[k]??null,cur.anticipation[id]?.[k]??null));
  if(!count)left.append(decisionText("p","No inspected state values changed.","muted"));
  right.append(decisionText("h3","Goal arbitration"));
  for(const g of d.goals){
    const details=document.createElement("details");details.className="decision-goal";details.open=openDecisionGoals.has(g.goal_id);
    const head=document.createElement("summary");head.textContent=g.goal_id+" · "+(g.before===null?"—":g.before.toFixed(3))+" → "+g.after.toFixed(3);details.append(head);
    details.ontoggle=()=>{if(details.open)openDecisionGoals.add(g.goal_id);else openDecisionGoals.delete(g.goal_id);};
    details.append(decisionText("p",(g.eligible_before===null?"Initial":g.eligible_before?"Eligible":"Blocked: "+g.reasons_before.join(", "))+" → "+(g.eligible_after?"Eligible":"Blocked: "+g.reasons_after.join(", ")),"muted"));
    const terms=Object.entries(g.terms).sort((a,b)=>Math.abs(b[1].delta??b[1].after)-Math.abs(a[1].delta??a[1].after));
    for(const [k,t] of terms)details.append(decisionRow(k,t.before,t.after));
    right.append(details);
  }
  grid.append(left,right);root.append(grid);
}
function renderConversation(){
  const chat=$("chat"), atBottom=chat.scrollHeight-chat.scrollTop-chat.clientHeight<30;
  chat.replaceChildren();
  if(!view.conversation.length)chat.append(decisionText("p","Start a conversation with the configured faculty. The entity's state stays independent.","muted"));
  for(const t of view.conversation){
    const group=document.createElement("article");group.className="chat-turn";
    if(t.message===null){group.append(decisionText("p","Conversation text redacted · step "+t.step,"muted"));}
    else{
      group.append(decisionText("div",t.message,"chat-user"));
      group.append(decisionText("small",t.model+" · "+t.model_id+" · step "+t.step));
      group.append(decisionText("div",t.reply,"chat-reply"));
      const d=document.createElement("details");d.append(decisionText("summary","Model proposal & stated justification"));
      d.append(decisionText("p",t.justification||"No justification supplied","muted"));
      if(t.suggested_goal)d.append(decisionText("p","Suggested goal: "+t.suggested_goal+" (advisory only)"));
      group.append(d);
    }
    if(t.proposal){
      const proposal=document.createElement("div");proposal.className="chat-proposal";
      proposal.append(decisionText("strong",t.proposal.kind==="stimulus"?"Suggested stimulus":"Suggested expectation"));
      proposal.append(decisionText("p",Object.entries(t.proposal).filter(([k])=>k!=="kind").map(([k,v])=>k+": "+v).join(" · "),"muted"));
      const approved=commands[t.step]?.kind==="approve"&&commands[t.step].turn===t.step-1&&cursor>t.step;
      if(approved)proposal.append(decisionText("p","Applied by operator","positive"));
      else if(t.step===cursor&&cursor===commands.length&&!view.state.stopped&&view.safety_clear)
        proposal.append(button("Approve & apply",()=>add({kind:"approve",turn:t.step-1})));
      else proposal.append(decisionText("p","Not applied · only immediately following the model turn","muted"));
      group.append(proposal);
    }
    chat.append(group);
  }
  if(atBottom)chat.scrollTop=chat.scrollHeight;
  $("chat-status").textContent=view.state.stopped||!view.safety_clear?"Governance blocks conversation":cursor!==commands.length?"Replay only":view.conversation.length>=40?"40-turn limit reached":"";
}
function modelChanged(){
  const model=models.find(m=>m.label===$("model").value);
  $("consent").checked=false;$("consent-label").hidden=!model?.remote;
  $("modelnote").textContent=model?.remote?"Configured endpoint · "+model.model_id+" · consent required; prior six turns and current synthetic state accompany each Send.":"Offline mock · deterministic responses, no external calls. Swap faculties without resetting the entity.";
  syncControls();
}
async function loadModels(){
  try{
    const response=await fetch("/api/models");if(!response.ok)throw Error("Model list unavailable");
    models=(await response.json()).models;
    $("model").replaceChildren();
    for(const model of models){const option=document.createElement("option");option.value=model.label;option.textContent=model.remote?model.label+" · "+model.model_id:"Offline mock";$("model").append(option);}
    modelChanged();
  }catch(e){error(e.message);}
}
async function sendConversation(event){
  event.preventDefault();
  if(!canEdit()||$("send").disabled)return;
  const message=$("message").value.trim(), model=$("model").value;
  if(!message)return;
  pause();busy=true;syncControls();error("");$("chat-status").textContent="Waiting for faculty…";
  try{
    const response=await fetch("/api/converse",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({scenario:{version:1,commands},message,model})});
    const data=await response.json();if(!response.ok)throw Error(data.error||"Model call failed");
    commands=[...commands,data.command];full=data.result;view=full;cursor=commands.length;
    $("message").value="";render();
  }catch(e){error(e.message);$("chat-status").textContent="No turn recorded";}
  finally{busy=false;syncControls();}
}
function renderRouting(){
  const route=view.routing, rec=route.recommendation, root=$("routing-results");
  const serialized=JSON.stringify({...route.need,remote_allowed:route.remote_allowed});
  if($("route-form").dataset.recorded!==serialized)loadRoutingInputs();
  root.replaceChildren();
  root.append(decisionText("small","RECOMMENDED FACULTY"));
  root.append(decisionText("div",rec.selected||"None","hero-value"));
  root.append(decisionText("p","Goal: "+(rec.goal||"none")+" · Effective urgency: "+f(rec.effective_urgency),"muted"));
  for(const candidate of rec.candidates){
    const details=document.createElement("details");details.className="decision-goal";
    const title=document.createElement("summary");title.textContent=candidate.id+" · "+f(candidate.score)+(candidate.eligible?"":" · blocked");
    details.append(title,decisionText("p",candidate.kind+" · "+(candidate.local?"local":"remote")+(candidate.reasons.length?" · "+candidate.reasons.join(", "):""),"muted"));
    for(const [key,value] of Object.entries(candidate.terms))details.append(decisionRow(key,null,value));
    root.append(details);
  }
  const need=route.need;
  $("route-form").dataset.recorded=JSON.stringify({...need,remote_allowed:route.remote_allowed});
}
function loadRoutingInputs(){
  const route=view.routing, n=route.need;
  for(const key of ["complexity","urgency","budget"]){$("route-"+key).value=n[key];$("route-"+key).nextElementSibling.textContent=f(n[key]);}
  $("route-task").value=n.task;$("route-deadline").value=n.deadline_ms;
  $("route-private").checked=n.private;$("route-remote").checked=route.remote_allowed;
}
function render(){
  if(!view)return;
  const s=view.state;
  $("clock").textContent=clock(s.time);$("revision").textContent="Revision "+s.revision;
  $("selected").textContent=view.selected || "None";
  $("status").textContent=s.stopped?"Stop latched · all goals blocked":!view.safety_clear?"Safety gate blocks all goals":s.active_goal_id?"Simulated incumbent: "+s.active_goal_id:"No actions are dispatched.";
  $("stop").textContent=s.stopped?"Resume entity":"Stop entity";
  $("safety").checked=view.safety_clear;
  $("goals").replaceChildren();
  for(const row of view.rank){
    const g=s.goals[row.goal_id], d=document.createElement("details");d.className="goal";d.open=openGoals.has(row.goal_id);
    const summary=document.createElement("summary");
    summary.innerHTML='<div class="goal-top"><span class="goal-name"></span><span class="goal-score"></span></div><div class="track"><i></i></div><div class="muted"></div>';
    summary.querySelector(".goal-name").textContent=row.goal_id+(row.goal_id===view.selected?" · proposed":"");
    summary.querySelector(".goal-score").textContent=f(row.score);
    summary.querySelector("i").style.width=pct(Math.max(0,Math.min(1,row.score)));
    summary.querySelector(".muted").textContent=row.eligible?"Eligible · "+pct(g.progress)+" complete":"Blocked: "+row.reasons.join(", ");
    d.append(summary);d.ontoggle=()=>{if(d.open)openGoals.add(row.goal_id);else openGoals.delete(row.goal_id);};
    const comp=document.createElement("div");comp.className="components";
    for(const [k,v] of Object.entries(row.components)){const line=document.createElement("span"), value=document.createElement("b");line.textContent=k;value.textContent=(v>0?"+":"")+f(v);value.className=v>=0?"positive":"negative";line.append(value);comp.append(line);}
    d.append(comp);
    const a=document.createElement("div");a.className="actions";
    a.append(button("Simulate start",()=>add({kind:"goal_started",goal_id:row.goal_id}),!row.eligible||row.score<=0),
      button("+25% progress",()=>add({kind:"progress",goal_id:row.goal_id,progress:Math.min(1,g.progress+.25)}),g.progress>=1),
      button("−25% progress",()=>add({kind:"progress",goal_id:row.goal_id,progress:Math.max(0,g.progress-.25)}),g.progress<=0));d.append(a);$("goals").append(d);
  }
  // Preserve a slider being manipulated even while the clock is running.
  const signalValues={...s.drives,...s.affect};
  if(!$("signals").children.length){
    for(const k of Object.keys(signalValues)){
      const label=document.createElement("label");label.className="signal";
      const head=document.createElement("span");head.className="signal-head";head.textContent=k;
      const out=document.createElement("output");head.append(out);label.append(head);
      const slider=document.createElement("input");slider.type="range";slider.min=0;slider.max=1;slider.step=".01";slider.dataset.edit="";slider.dataset.signal=k;
      slider.setAttribute("aria-label","Perturb "+k);
      slider.oninput=()=>{slider.dataset.dragging="true";out.textContent=f(slider.value);};
      slider.onchange=()=>{delete slider.dataset.dragging;add({kind:"perturb",channel:k,value:Number(slider.value)});};
      label.append(slider);$("signals").append(label);
    }
  }
  for(const slider of $("signals").querySelectorAll("input"))if(!slider.dataset.dragging){slider.value=signalValues[slider.dataset.signal];slider.previousElementSibling.querySelector("output").textContent=f(signalValues[slider.dataset.signal]);}
  $("belief").replaceChildren();
  for(const [label,value] of [["Belief probability",pct(view.belief.probability)],["Evidence mass",f(view.belief.mass)],["Information gap",pct(view.belief.gap)],["Conflict",pct(view.belief.conflict)],["Posterior spread",f(view.belief.spread)],["Independent groups",Object.keys(s.beliefs["synthetic-claim"]?.groups||{}).length]]){
    const item=document.createElement("div"), title=document.createElement("small"), v=document.createElement("strong");title.textContent=label;v.textContent=value;item.append(title,v);$("belief").append(item);
  }
  const topic=s.topics["synthetic-claim"]||{count:0,salience:0};$("topic").textContent="Stimuli: "+topic.count+" · Topic salience: "+pct(topic.salience)+" · Evidence observations: "+(s.beliefs["synthetic-claim"]?.evidence.length||0);
  $("expectations").replaceChildren();
  if(!Object.keys(s.expectations).length){const p=document.createElement("p");p.className="muted";p.textContent="No expectations yet."; $("expectations").append(p);}
  for(const [id,e] of Object.entries(s.expectations).reverse()){
    const item=document.createElement("div");item.className="expectation";
    const a=view.anticipation[id], h=document.createElement("strong");h.textContent=id+" · "+e.status;item.append(h);
    const p=document.createElement("p");p.className="muted";p.textContent=clock(e.start)+" – "+clock(e.end)+(e.status==="pending"?(s.time<e.start?" · starts in "+(e.start-s.time)+"s":" · window open for "+(e.end-s.time)+"s"):"");item.append(p);
    if(a){const info=document.createElement("p");info.textContent="Excitement "+pct(a.excitement)+" · Caution "+pct(a.caution)+" · Curiosity "+pct(a.curiosity);item.append(info);
      const actions=document.createElement("div");actions.className="actions";let idx=Number(id.split("-")[1]);
      for(const [label,outcome] of [["Fulfilled","fulfilled"],["Verified contradiction","contradicted"],["Cancel","cancelled"]])actions.append(button(label,()=>add({kind:"resolve",index:idx,outcome}),outcome!=="cancelled"&&(s.time<e.start||s.time>e.end)));
      item.append(actions);
    }else if(e.prediction_error!==undefined){const info=document.createElement("p");info.textContent="Prediction error: "+f(e.prediction_error);item.append(info);}
    $("expectations").append(item);
  }
  $("scrub").max=commands.length;$("scrub").value=cursor;$("cursor").textContent=cursor+" / "+commands.length;
  $("replaynote").textContent=cursor===commands.length?"At live edge. Horizontal axis: journal step; clock shown above.":"Historical state · read only until you branch or return to the live edge.";
  $("count").textContent=commands.length+" / 600 commands";
  $("journal").replaceChildren();
  full.timeline.forEach((e,i)=>{const b=document.createElement("button");b.className="event"+(i===cursor?" current":"");b.type="button";for(const v of ["#"+i,clock(e.time),e.label,e.selected||"No proposal"]){const span=document.createElement("span");span.textContent=v;b.append(span);}b.onclick=()=>{pause();update(commands,i,false);};$("journal").prepend(b);});
  renderDecision();
  renderRouting();
  renderConversation();
  draw();
}
function draw(){
  if(!full)return;
  const canvas=$("chart"), bounds=canvas.getBoundingClientRect(), dpr=window.devicePixelRatio||1;
  const w=Math.max(1,bounds.width),h=Math.max(1,bounds.height);canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);
  const ctx=canvas.getContext("2d");ctx.scale(dpr,dpr);
  const kind=$("charttype").value, timeline=full.timeline, keys=Object.keys(timeline[0][kind]);
  if(kind==="drives")keys.push("anticipation");
  const value=(sample,k)=>k==="anticipation"?sample.anticipation:sample[kind][k];
  const values=timeline.flatMap(sample=>keys.map(k=>value(sample,k)));
  const low=Math.min(0,Math.floor(Math.min(...values)*4)/4), high=Math.max(1,Math.ceil(Math.max(...values)*4)/4);
  const left=38,right=w-12,top=12,bottom=h-25,x=i=>left+(right-left)*i/Math.max(1,timeline.length-1),y=v=>bottom-(bottom-top)*(v-low)/(high-low);
  ctx.font="11px monospace";ctx.fillStyle="#a3adae";ctx.strokeStyle="#30383c";
  for(let i=0;i<=4;i++){const v=low+(high-low)*i/4;ctx.beginPath();ctx.moveTo(left,y(v));ctx.lineTo(right,y(v));ctx.stroke();ctx.fillText(f(v),0,y(v)+4);}
  keys.forEach((key,j)=>{ctx.strokeStyle=colors[j%colors.length];ctx.fillStyle=ctx.strokeStyle;ctx.lineWidth=2;ctx.beginPath();timeline.forEach((e,i)=>{const py=y(value(e,key));i?ctx.lineTo(x(i),py):ctx.moveTo(x(i),py);});ctx.stroke();ctx.beginPath();ctx.arc(x(cursor),y(value(timeline[cursor],key)),4,0,Math.PI*2);ctx.fill();});
  ctx.strokeStyle="#f0f2f080";ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(x(cursor),top);ctx.lineTo(x(cursor),bottom);ctx.stroke();
  ctx.fillStyle="#a3adae";ctx.fillText("#0",left,bottom+17);ctx.textAlign="right";ctx.fillText("#"+(timeline.length-1),right,bottom+17);
  $("legend").replaceChildren();keys.forEach((k,j)=>{const span=document.createElement("span"),i=document.createElement("i");i.style.background=colors[j%colors.length];span.append(i,document.createTextNode(k));$("legend").append(span);});
}
for(const id of ["stop","stimulus","expect"])$(id).dataset.edit="";
document.querySelectorAll("[data-evidence]").forEach(b=>{b.dataset.edit="";b.onclick=()=>add({kind:"evidence",mode:b.dataset.evidence,quality:num("quality")});});
document.querySelectorAll(".field input").forEach(input=>input.oninput=()=>input.nextElementSibling.textContent=f(input.value));
$("stimulus").onclick=()=>add({kind:"stimulus",novelty:num("novelty"),relevance:num("relevance")});
$("expect").onclick=()=>add({kind:"expect",delay:num("delay"),window:num("window"),confidence:num("confidence"),desirability:num("desirability"),importance:num("importance")});
$("stop").onclick=()=>add({kind:view.state.stopped?"resume":"stop"});
$("safety").onchange=()=>add({kind:"governance",clear:$("safety").checked});
$("step").onclick=()=>add({kind:"tick",seconds:10});
$("play").onclick=()=>{if(timer){pause();return;}if(!canEdit())return;$("play").textContent="❚❚ Pause";timer=setInterval(()=>add({kind:"tick",seconds:num("speed")}),1000);};
$("preset").onchange=()=>pause();
$("load").onclick=()=>{pause();openGoals.clear();update(structuredClone(presets[$("preset").value]));};
$("reset").onclick=()=>{pause();openGoals.clear();$("preset").value="blank";update([]);};
$("scrub").onchange=()=>{pause();update(commands,num("scrub"),false);};
$("latest").onclick=()=>update(commands,commands.length,false);
$("fork").onclick=()=>{pause();update(commands.slice(0,cursor));};
$("charttype").onchange=draw;
window.addEventListener("resize",draw);
$("export").onclick=()=>{const blob=new Blob([JSON.stringify(full.redacted_scenario)],{type:"application/json"}),url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download="cognitive-lab-scenario.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
$("import").onchange=async()=>{pause();const file=$("import").files[0];if(!file)return;try{if(file.size>256000)throw Error("Scenario exceeds size limit");const obj=JSON.parse(await file.text());if(!obj||obj.version!==1||!Array.isArray(obj.commands)||Object.keys(obj).length!==2)throw Error("Invalid scenario");await update(obj.commands);}catch(e){error(e.message);}finally{$("import").value="";}};
$("route-form").onsubmit=event=>{event.preventDefault();add({kind:"route_request",task:$("route-task").value,complexity:num("route-complexity"),urgency:num("route-urgency"),private:$("route-private").checked,budget:num("route-budget"),deadline_ms:num("route-deadline"),remote_allowed:$("route-remote").checked});};
$("model").onchange=modelChanged;
$("consent").onchange=syncControls;
$("chat-form").onsubmit=sendConversation;
loadModels();
update([]);
