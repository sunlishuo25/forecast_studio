<script setup>
import ForecastChart from './ForecastChart.vue'
import {computed,ref,watch} from 'vue'
const props=defineProps({result:Object,fileName:String,busy:Boolean});defineEmits(['download'])
const query=ref(''),page=ref(1),section=ref('预测明细');const report=computed(()=>props.result.report),summary=computed(()=>report.value['分析报告'][0]);const data=computed(()=>report.value[section.value]);const columns=computed(()=>Object.keys(data.value[0]??{}));const matches=computed(()=>{const terms=query.value.trim().toLowerCase().split(/\s+/).filter(Boolean);return !terms.length?data.value:data.value.filter(row=>{const text=Object.values(row).join(' ').toLowerCase();return terms.every(t=>text.includes(t))})});watch([query,section],()=>page.value=1)
const cell=(key,v)=>key==='预测时间'?v.replace('T',' ').replace(/\.000$/,''):typeof v==='number'?v.toLocaleString('zh-CN',{maximumFractionDigits:4}):v
const curveIndex=ref(0)
const chart=computed(()=>props.result.chart)
const choices=computed(()=>chart.value.series.map((s,i)=>({label:[...s.keys,s.target].join(' · '),value:i})))
const plot=computed(()=>{
  const c=chart.value,s=c.series[curveIndex.value];if(!s)return null
  const group={series:JSON.stringify(s.keys),target:s.target}, ids={item_id:group.series,target_name:s.target}
  const start=Date.parse(s.start.endsWith('Z')||/[+-]\d\d:\d\d$/.test(s.start)?s.start:s.start+'Z')
  const history=s.values.map((value,i)=>({...ids,value,timestamp:new Date(start+i*c.step_ms).toISOString()}))
  const forecast=report.value['预测明细'].filter(r=>r['预测目标']===s.target&&c.ids.every((col,i)=>r[col]===s.keys[i])).map(r=>({...ids,timestamp:r['预测时间'],...Object.fromEntries(c.levels.map(q=>[String(q),r[q===0.5?'预测值（P50）':`P${Number((q*100).toPrecision(6))}`]]))}))
  return {group,result:{history,forecast,settings:{quantile_levels:c.levels}}}
})
</script>
<template><n-card v-if="plot" title="历史与预测曲线" size="small" :segmented="true"><n-select v-model:value="curveIndex" filterable :options="choices" aria-label="选择预测序列"/><ForecastChart :result="plot.result" :group="plot.group" /></n-card><n-card title="预测结果" size="small" :segmented="true"><template #header-extra><n-button type="primary" size="small" :loading="busy" @click="$emit('download')">下载完整 Excel</n-button></template>
<n-space vertical :size="14"><strong v-if="result.window">统一预测期：{{ result.window.forecast_start.replace('T',' ').replace(/ 00:00:00$/,'') }} 至 {{ result.window.forecast_end.replace('T',' ').replace(/ 00:00:00$/,'') }}</strong><n-text depth="3">{{ fileName }} · 成功 {{ result.successful_groups }} 组 · 跳过 {{ result.skipped_count }} 组 · 共 {{ result.count }} 条预测。每行对应一个分组、一个目标的一个预测步。</n-text><n-space align="center"><n-radio-group v-model:value="section" size="small"><n-radio-button value="预测明细">预测明细</n-radio-button><n-radio-button value="跳过分组">跳过分组</n-radio-button></n-radio-group><n-input v-model:value="query" clearable placeholder="搜索分组值、预测日期或目标" style="width:min(310px,76vw)"/><n-text depth="3">匹配 {{ matches.length }} 条</n-text></n-space>
<div v-if="matches.length" class="scroll"><n-table size="small" :single-line="false"><thead><tr><th v-for="c in columns" :key="c">{{ c }}</th></tr></thead><tbody><tr v-for="(r,i) in matches.slice((page-1)*25,page*25)" :key="i"><td v-for="c in columns" :key="c">{{ cell(c,r[c]) }}</td></tr></tbody></n-table></div><n-empty v-else description="没有匹配记录"/><n-pagination v-if="matches.length>25" v-model:page="page" :page-count="Math.ceil(matches.length/25)"/></n-space></n-card>
<n-card title="大模型分析报告" size="small" :segmented="true"><n-space vertical><n-text depth="3">{{ summary['状态'] }} · {{ summary['输入说明'] }}</n-text><n-text v-if="summary['预测需求']">预测需求：{{ summary['预测需求'] }}</n-text><div class="prose">{{ summary['报告'] }}</div></n-space></n-card></template>
<style scoped>.scroll{overflow:auto;max-height:560px}.scroll th,.scroll td{white-space:nowrap;font-variant-numeric:tabular-nums}.prose{white-space:pre-wrap;line-height:1.8;overflow-wrap:anywhere}</style>
