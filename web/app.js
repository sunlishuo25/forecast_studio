export function mountForecast(root, fetch, echarts) {
const el=id=>root.getElementById(id);
let file, result, chart, profile, groups=[];
const demoTask={time_col:"日期",need_sort:false,granularity:"1D",id_col:null,target_cols:["销量甲"],past_covariates:[],known_future_covariates:["活动","星期"],prediction_length:7,cleaning_ops:[]};
const pretty=x=>JSON.stringify(x,null,2);
function busy(on){for(const id of ["file","demo","parse","run","provider"])el(id).disabled=on;}
async function work(fn){busy(true);try{await fn();}catch(e){el("status").textContent=e.message;}finally{busy(false);}}
async function post(path,data){
  const resp=await fetch("/api/"+path,{method:"POST",body:data});
  const json=await resp.json();if(!resp.ok)throw Error(typeof json.detail==="string"?json.detail:json.msg || pretty(json.detail));return json;
}
function form(){if(!file)throw Error("请先选择文件");const data=new FormData();data.append("file",file);return data;}
function clearResult(){result=null;el("export").disabled=true;el("series").hidden=true;if(chart){chart.dispose();chart=null;}el("chart").textContent="等待预测";el("analysis").textContent="等待预测结果";}
async function load(f,demo=false){
  file=f;clearResult();el("audit").textContent="";el("task").value="";el("status").textContent="正在提取画像…";
  profile=await post("profile",form());el("audit").textContent=pretty(profile);
  if(demo){el("task").value=pretty(demoTask);el("demand").value="预测销量甲未来七天，参考已排好的活动和星期。";el("provider").value="local";}
  el("status").textContent=f.name+" · "+profile.profile.rows+" 行。"+(demo?"示例任务已载入，可直接运行。":"请解析任务，或编辑任务 JSON。");
}
el("file").onchange=e=>e.target.files.length&&work(()=>load(e.target.files[0]));
el("demo").onclick=()=>work(async()=>{const r=await fetch("/example");if(!r.ok)throw Error("示例加载失败");el("file").value="";await load(new File([await r.blob()],"日销量与排期.xlsx"),true);});
el("parse").onclick=()=>work(async()=>{
  if(el("provider").value==="local"){
    el("taskbox").open=true;
    if(!el("task").value)el("task").value=pretty({...demoTask,time_col:"",target_cols:[],known_future_covariates:[]});
    el("status").textContent="请根据画像中的列名编辑任务。";
    return;
  }
  const data=form();
  data.append("provider",el("provider").value);
  data.append("demand",el("demand").value);
  el("status").textContent="正在解析需求…";
  try {
    const task=await post("parse",data);
    el("task").value=pretty(task);
    el("taskbox").open=true;
    el("status").textContent="解析完成，可检查字段后运行预测。";
  } catch(error) {
    throw Error("解析失败："+error.message);
  }
});
el("run").onclick=()=>work(async()=>{
  const data=form();if(!el("task").value)throw Error("请先解析或编辑任务");JSON.parse(el("task").value);
  data.append("task",el("task").value);data.append("provider",el("provider").value);
  data.append("settings",JSON.stringify({context_length:+el("ctx").value||null,prediction_length:+el("h").value||null,inference_mode:el("mode").value,quantile_levels:el("qs").value.split(",").map(Number),cross_learning:el("cross").checked}));
  clearResult();el("status").textContent="Chronos-2 正在推理…";result=await post("predict",data);
  groups=result.analysis.rows;el("series").replaceChildren(...groups.map((g,i)=>new Option(g.series+" · "+g.target,i)));el("series").hidden=false;
  el("export").disabled=false;el("audit").textContent=pretty({model:result.model,settings:result.settings,task:result.task,cleaning:result.cleaning,profile});
  el("status").textContent="预测完成 · "+result.forecast.length+" 条";draw();
});
function draw(){
  const g=groups[+el("series").value],match=r=>r.item_id===g.series&&r.target_name===g.target;
  const hist=result.history.filter(match),pred=result.forecast.filter(match);
  const times=[...hist,...pred].map(r=>r.timestamp.replace("T"," ").slice(0,19));
  const q=result.settings.quantile_levels,lo=q[0],hi=q[q.length-1];
  const pad=Array(hist.length).fill(null),future=key=>pad.concat(pred.map(r=>r[key]));
  const line=(name,data,color)=>({type:"line",name,data,showSymbol:false,lineStyle:{color},itemStyle:{color}});
  const series=[line("历史值",hist.map(r=>r.value),"#65776c"),line("预测中位数",future("0.5"),"#007e69")];
  if(q.length>1){
    series.unshift({...line("下界",future(lo),"transparent"),stack:"band",stackStrategy:"all",silent:true,tooltip:{show:false}},
      {...line("预测区间",pad.concat(pred.map(r=>r[hi]-r[lo])),"transparent"),stack:"band",stackStrategy:"all",areaStyle:{color:"#80c9b0",opacity:.45},silent:true,tooltip:{show:false}});
  }
  chart=chart||echarts.init(el("chart"));chart.setOption({animation:false,grid:{left:56,right:20,bottom:70,top:60},legend:{data:["历史值","预测中位数"]},tooltip:{trigger:"axis",renderMode:"richText"},xAxis:{type:"category",data:times,boundaryGap:false},yAxis:{type:"value",scale:true},dataZoom:[{type:"inside"},{type:"slider",height:18}],series},true);
  const p=document.createElement("p");p.className="fact";p.textContent=g.series+" · "+g.target+"｜近 "+g.history_count+" 个有效观测均值 "+g.history_mean+"，未来 "+g.steps+" 步预测中位数均值 "+g.forecast_mean+"，"+g.direction+"。"+g.advice+"。";
  el("analysis").replaceChildren(document.createTextNode(result.analysis.status+(q.length>1?" · 图中阴影为 "+lo+" 至 "+hi+" 分位数区间":"")),p);
}
el("series").onchange=draw;const resize=()=>chart?.resize();window.addEventListener("resize",resize);
el("export").onclick=()=>work(async()=>{const r=await fetch("/api/export",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(result)});if(!r.ok)throw Error("导出失败");const url=URL.createObjectURL(await r.blob());const a=document.createElement("a");a.href=url;a.download="时序预测结果.xlsx";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
return () => {window.removeEventListener("resize",resize);chart?.dispose();};
}
